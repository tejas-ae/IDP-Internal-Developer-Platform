"""One durable image-update attempt under the original creation journal's lock.

This records delivery and independent observations, never starts a holder or
changes the original creation record. Cloud authorization remains external.
"""

import hashlib
import os
import re
import stat
import threading
from copy import deepcopy
from functools import wraps

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_image_revision import HolderImageRevision, _version
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_messages import _json
from platform_core.writer_operator import _private_json
from platform_core.writer_pod import validate_pending_holder


def _serialized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        require(self.mutex.acquire(blocking=False), "holder_update_busy")
        try:
            require(self.creation.mutex.acquire(blocking=False), "holder_update_creation_busy")
            try:
                return method(self, *args, **kwargs)
            finally:
                self.creation.mutex.release()
        finally:
            self.mutex.release()

    return call


class HolderImageUpdateJournal:
    """The open original creation journal supplies the cross-process action lock.

    The canonical directory must already exist privately. A new journal cannot
    replace an earlier attempt, even if its request was never acknowledged.
    """

    def __init__(self, revision, *, create=False):
        require(
            isinstance(revision, HolderImageRevision) and type(create) is bool,
            "holder_update_original_revision",
        )
        revision._current()
        self.revision = self._revision = revision
        self.creation = self._creation = revision.creation
        require(self.creation.fd is not None, "holder_update_creation_lock_required")
        self.creation_fd = self.creation.fd
        self.lock_identity = os.fstat(self.creation_fd)
        self.scope, self.binding = revision.scope, deepcopy(revision.binding)
        self.request = revision.request()
        self.create = create
        self.directory = (
            self.creation.selection.root / ".local/cloud/holder-image-updates" / checksum(self.binding)
        )
        self.identity = self.pinned = None
        self.used = self.closed = self.poisoned = False
        self.mutex = threading.Lock()

    def __repr__(self):
        return "HolderImageUpdateJournal(private=True, startup_authorized=False)"

    def _files(self):
        # Response custody checks local integrity before any catalog/time guard.
        require(not self.closed and not self.poisoned, "holder_update_closed_or_unresolved")
        require(
            self.revision is self._revision
            and self.creation is self._creation
            and self.revision.creation is self.creation
            and self.scope == self.revision.scope == checksum(self.revision._scope())
            and self.binding == self.revision.binding
            and self.request
            == {
                "method": "PATCH",
                "path": f"/api/v1/namespaces/{self.revision.original.namespace}/pods/{self.revision.original.name}",
                "content_type": "application/json-patch+json",
                "body": self.revision._patch,
            }
            and self.creation.fd == self.creation_fd
            and not self.creation.closed
            and self.directory
            == self.creation.selection.root / ".local/cloud/holder-image-updates" / checksum(self.binding)
            and self.directory.resolve() == self.directory,
            "holder_update_original_scope",
        )
        opened = os.fstat(self.creation_fd)
        named = (self.creation.directory / "creation.lock").lstat()
        self.creation._file(opened)
        self.creation._file(named)
        require(
            (opened.st_dev, opened.st_ino)
            == (named.st_dev, named.st_ino)
            == (self.lock_identity.st_dev, self.lock_identity.st_ino)
            and opened.st_size == named.st_size == 0,
            "holder_update_original_lock",
        )
        self.creation.pinned.read()
        info = self.directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and (self.identity is None or self.identity == (info.st_dev, info.st_ino))
            and {p.name for p in self.directory.iterdir()} <= {"update.json"},
            "holder_update_private_directory",
        )
        if self.pinned is not None:
            self.creation._file((self.directory / "update.json").lstat())
            self.pinned.read()
        return info.st_dev, info.st_ino

    def _current(self):
        self._files()
        self.revision._current()

    def _pin(self, pin):
        require(
            isinstance(pin, dict)
            and set(pin) == {"kind", "name", "namespace", "uid", "definition_sha256"}
            and pin["kind"] == "Pod"
            and pin["name"] == self.revision.original.name
            and pin["namespace"] == self.revision.original.namespace
            and canonical_uuid(pin["uid"])
            and isinstance(pin["definition_sha256"], str)
            and re.fullmatch(r"[a-f0-9]{64}", pin["definition_sha256"]),
            "holder_update_response_pin",
        )

    def _validate(self, record):
        require(
            isinstance(record, dict)
            and set(record)
            == {
                "schema",
                "binding",
                "revision_scope_sha256",
                "request",
                "dispatched",
                "send_claimed",
                "returned",
                "observation",
            }
            and type(record["schema"]) is int
            and record["schema"] == 1
            and record["binding"] == self.binding
            and record["revision_scope_sha256"] == self.scope
            and record["request"] == self.request
            and type(record["dispatched"]) is bool
            and type(record["send_claimed"]) is bool
            and (not record["send_claimed"] or record["dispatched"]),
            "holder_update_original_record",
        )
        returned = record["returned"]
        if returned is not None:
            require(
                record["send_claimed"]
                and isinstance(returned, dict)
                and set(returned)
                == {"status_code", "body_sha256", "body_complete", "pod", "resource_version", "never_started"}
                and type(returned["status_code"]) is int
                and 100 <= returned["status_code"] <= 599
                and isinstance(returned["body_sha256"], str)
                and re.fullmatch(r"[a-f0-9]{64}", returned["body_sha256"])
                and type(returned["body_complete"]) is bool
                and type(returned["never_started"]) is bool
                and (not returned["never_started"] or returned["pod"] is not None)
                and ((returned["pod"] is None) == (returned["resource_version"] is None)),
                "holder_update_returned_record",
            )
            if returned["pod"] is not None:
                self._pin(returned["pod"])
                _version({"metadata": {"resourceVersion": returned["resource_version"]}})
                require(returned["body_complete"], "holder_update_incomplete_pin")
        observed = record["observation"]
        if observed is not None:
            require(
                record["dispatched"]
                and isinstance(observed, dict)
                and set(observed)
                == {
                    "selected",
                    "revision_scope_sha256",
                    "same_pod_uid",
                    "scheduled_never_started",
                    "secret_observed_absent",
                    "update_delivery_verified",
                    "startup_authorized",
                }
                and observed["revision_scope_sha256"] == self.scope
                and observed["startup_authorized"] is False
                and all(
                    observed[k] is True
                    for k in ("same_pod_uid", "scheduled_never_started", "secret_observed_absent")
                )
                and observed["update_delivery_verified"] is self._acknowledged(returned),
                "holder_update_observation_record",
            )
            selected = observed["selected"]
            expected = deepcopy(self.revision.original.selected)
            expected["pod"] = self.revision.expected
            require(selected == expected, "holder_update_observed_identity")

    def _read(self, *, custody=False):
        require(self.used and self.pinned is not None, "holder_update_not_open")
        self._files() if custody else self._current()
        record, digest = _private_json(self.directory / "update.json")
        require(digest == self.pinned.digest, "holder_update_record_changed")
        self._validate(record)
        return record

    def _save(self, record, *, custody=False):
        self._files() if custody else self._current()
        self._validate(record)
        try:
            durable_save(self.directory / "update.json", record)
            actual, digest = _private_json(self.directory / "update.json")
            require(actual == record, "holder_update_persistence_readback")
            self.pinned = _PinnedFile(self.directory / "update.json", digest)
            self._files()
        except BaseException:
            self.poisoned = True
            raise

    @_serialized
    def __enter__(self):
        require(not self.used, "holder_update_already_used")
        self.used = True
        try:
            self._current()
            self.identity = self._files()
            require(
                {p.name for p in self.directory.iterdir()} == (set() if self.create else {"update.json"}),
                "holder_update_existing_attempt",
            )
            if self.create:
                self._save(
                    {
                        "schema": 1,
                        "binding": self.binding,
                        "revision_scope_sha256": self.scope,
                        "request": self.request,
                        "dispatched": False,
                        "send_claimed": False,
                        "returned": None,
                        "observation": None,
                    }
                )
            else:
                _, digest = _private_json(self.directory / "update.json")
                self.pinned = _PinnedFile(self.directory / "update.json", digest)
                self._read()
            self._current()
            return self
        except BaseException:
            self.closed = True
            raise

    @_serialized
    def dispatch(self, request):
        record = self._read()
        require(
            request == self.request and not record["dispatched"], "holder_update_no_resend_or_changed_request"
        )
        record["dispatched"] = True
        self._save(record)
        self._current()

    @_serialized
    def claim_send(self, request):
        record = self._read()
        require(
            request == self.request and record["dispatched"] and not record["send_claimed"],
            "holder_update_send_already_consumed_or_changed",
        )
        record["send_claimed"] = True
        self._save(record)
        self._current()

    @_serialized
    def record_response(self, status_code, raw, *, complete=True):
        """Save bounded custody before any later original-action/deadline check."""
        require(
            type(status_code) is int
            and 100 <= status_code <= 599
            and isinstance(raw, bytes)
            and len(raw) <= 1048576
            and type(complete) is bool,
            "holder_update_bounded_response",
        )
        record = self._read(custody=True)
        require(
            record["send_claimed"] and record["returned"] is None,
            "holder_update_response_already_retained_or_unsent",
        )
        pin = version = None
        never_started = False
        if complete:
            try:
                value = _json(raw)
                pin = object_pin(value, "Pod", self.revision.original.name, self.revision.original.namespace)
                self._pin(pin)
                version = _version(value)
            except Rejected, ValueError, TypeError, KeyError, AttributeError:
                pin = version = None
            if pin is not None:
                try:
                    validate_pending_holder(value)
                    never_started = True
                except Rejected, ValueError, TypeError, KeyError, AttributeError:
                    pass
        record["returned"] = {
            "status_code": status_code,
            "body_sha256": hashlib.sha256(raw).hexdigest(),
            "body_complete": complete,
            "pod": pin,
            "resource_version": version,
            "never_started": never_started,
        }
        self._save(record, custody=True)
        self._current()

    def _acknowledged(self, returned):
        return bool(
            returned is not None
            and returned["body_complete"]
            and returned["never_started"]
            and returned["status_code"] == 200
            and returned["pod"] == self.revision.expected
            and returned["resource_version"] != _version(self.revision.before)
        )

    @_serialized
    def observe_updated(self, **observations):
        record = self._read()
        require(record["dispatched"], "holder_update_original_dispatch_required")
        observed = self.revision.inspect_updated(**observations)
        observed["update_delivery_verified"] = self._acknowledged(record["returned"])
        record["observation"] = observed
        self._save(record)
        self._current()
        return deepcopy(observed)

    def __exit__(self, *_):
        self.closed = True
