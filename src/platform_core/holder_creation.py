"""Retain one Pod and Secret creation attempt before any external request.

This journal performs no Kubernetes request or action activation. The future
installer supplies the exact proposal and records its returned UID; lost replies
remain uncertain, even when a later object has a matching definition.
"""

import fcntl
import json
import os
import stat
import threading
from copy import deepcopy
from functools import wraps

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_operator import RetainedWriterSelection, _private_json
from platform_core.writer_pod import RunnerHolderPod, admitted_holder_labels


def _serialized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        require(self.mutex.acquire(blocking=False), "holder_creation_busy")
        try:
            return method(self, *args, **kwargs)
        finally:
            self.mutex.release()

    return call


class HolderCreationJournal:
    """One guarded original-action directory, retained across uncertain replies."""

    def __init__(self, selection, plan, *, create=False):
        require(
            isinstance(selection, RetainedWriterSelection)
            and isinstance(plan, RunnerHolderPod)
            and type(create) is bool,
            "holder_creation_original_components",
        )
        self.selection, self.plan, self.create = selection, plan, create
        self.binding = deepcopy(plan.binding)
        self.scope = checksum({"binding": self.binding, "plan": plan.scope, "pod": plan.manifest()})
        self.directory = selection.root / ".local/cloud/holder-creations" / checksum(self.binding)
        self.fd = self.identity = self.pinned = None
        self.used = self.closed = self.poisoned = False
        self.mutex = threading.Lock()
        self._holder_selection = self._original_holder_selection = None
        self._holder_selection_scope = None

    def __repr__(self):
        return f"HolderCreationJournal(open={self.fd is not None}, cloud_requests=0)"

    @staticmethod
    def _file(info):
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and stat.S_IMODE(info.st_mode) == 0o600,
            "holder_creation_private_file",
        )

    def _guard(self):
        require(not self.closed and not self.poisoned, "holder_creation_closed_or_unresolved")
        self.selection.current()
        self.plan._current()
        require(
            self.plan.catalog.expected == self.selection.expected
            and self.plan.binding == self.binding
            and self.scope
            == checksum({"binding": self.binding, "plan": self.plan.scope, "pod": self.plan.manifest()})
            and self.directory
            == self.selection.root / ".local/cloud/holder-creations" / checksum(self.binding)
            and self.directory.resolve() == self.directory,
            "holder_creation_original_scope",
        )
        info = self.directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and (self.identity is None or self.identity == (info.st_dev, info.st_ino)),
            "holder_creation_original_directory",
        )
        if self.fd is not None:
            names = {p.name for p in self.directory.iterdir()}
            require(
                names <= {"creation.lock", "creation.json"}
                and (self.pinned is None or names == {"creation.lock", "creation.json"}),
                "holder_creation_original_inventory",
            )
            opened, named = os.fstat(self.fd), (self.directory / "creation.lock").lstat()
            self._file(opened)
            self._file(named)
            require(
                (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino)
                and opened.st_size == named.st_size == 0,
                "holder_creation_lock_changed",
            )
        if self.pinned is not None:
            self.pinned.read()
        return info.st_dev, info.st_ino

    def _validate(self, record):
        require(
            isinstance(record, dict)
            and set(record) == {"schema", "binding", "scope_sha256", "slots"}
            and type(record["schema"]) is int
            and record["schema"] == 1
            and record["binding"] == self.binding
            and record["scope_sha256"] == self.scope
            and isinstance(record["slots"], dict)
            and set(record["slots"]) == {"pod", "secret"},
            "holder_creation_original_record",
        )
        for kind, slot in record["slots"].items():
            if slot is None:
                continue
            require(
                isinstance(slot, dict)
                and (
                    set(slot)
                    == {"body_sha256", "dispatched", "send_claimed", "acknowledged", "last_observation"}
                    or kind == "secret"
                    and set(slot)
                    == {
                        "body_sha256",
                        "dispatched",
                        "send_claimed",
                        "acknowledged",
                        "last_observation",
                        "holder_update",
                    }
                )
                and isinstance(slot["body_sha256"], str)
                and len(slot["body_sha256"]) == 64
                and set(slot["body_sha256"]) <= set("0123456789abcdef")
                and type(slot["dispatched"]) is bool,
                "holder_creation_slot",
            )
            if "holder_update" in slot:
                proof = slot["holder_update"]
                require(
                    isinstance(proof, dict)
                    and set(proof) == {"schema", "review", "update_sha256", "selected"}
                    and type(proof["schema"]) is int
                    and proof["schema"] == 1,
                    "holder_creation_update_selection_record",
                )
            require(
                type(slot["send_claimed"]) is bool and (not slot["send_claimed"] or slot["dispatched"]),
                "holder_creation_send_without_intent",
            )
            if slot["acknowledged"] is not None:
                require(slot["send_claimed"], "holder_creation_ack_without_dispatch")
                self._pin(kind, slot["acknowledged"])
            observed = slot["last_observation"]
            if observed is not None:
                require(
                    set(observed) == {"present", "pin"}
                    and type(observed["present"]) is bool
                    and observed["present"] == (observed["pin"] is not None),
                    "holder_creation_observation",
                )
                if observed["pin"] is not None:
                    self._pin(kind, observed["pin"])
        if record["slots"]["secret"] is not None:
            require(
                record["slots"]["pod"] is not None and record["slots"]["pod"]["acknowledged"] is not None,
                "holder_creation_pod_ack_required",
            )

    def _pin(self, kind, pin):
        name = self.plan.name if kind == "pod" else self.plan.secret_name
        require(
            isinstance(pin, dict)
            and set(pin) == {"kind", "name", "namespace", "uid", "definition_sha256"}
            and pin["kind"] == {"pod": "Pod", "secret": "Secret"}[kind]
            and pin["name"] == name
            and pin["namespace"] == self.plan.namespace
            and canonical_uuid(pin["uid"])
            and isinstance(pin["definition_sha256"], str)
            and len(pin["definition_sha256"]) == 64
            and set(pin["definition_sha256"]) <= set("0123456789abcdef"),
            "holder_creation_returned_identity",
        )
        return pin

    def _read(self):
        require(self.fd is not None, "holder_creation_not_open")
        self._guard()
        record, digest = _private_json(self.directory / "creation.json")
        require(self.pinned is not None and digest == self.pinned.digest, "holder_creation_record_changed")
        self._validate(record)
        return record

    def _save(self, record):
        self._guard()
        self._validate(record)
        require(
            len(json.dumps(record, sort_keys=True, indent=2).encode()) + 1 <= 65536,
            "holder_creation_record_limit",
        )
        durable_save(self.directory / "creation.json", record)
        actual, digest = _private_json(self.directory / "creation.json")
        require(actual == record, "holder_creation_persistence_readback")
        self.pinned = _PinnedFile(self.directory / "creation.json", digest)
        self._guard()

    @_serialized
    def __enter__(self):
        require(not self.used, "holder_creation_already_used")
        self.used = True
        try:
            self.identity = self._guard()
            actual = {p.name for p in self.directory.iterdir()}
            require(
                actual == (set() if self.create else {"creation.lock", "creation.json"}),
                "holder_creation_original_inventory",
            )
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
            if self.create:
                flags |= os.O_CREAT | os.O_EXCL
            self.fd = os.open(self.directory / "creation.lock", flags, 0o600)
            self._file(os.fstat(self.fd))
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("holder_creation_busy") from None
            if self.create:
                self._save(
                    {
                        "schema": 1,
                        "binding": self.binding,
                        "scope_sha256": self.scope,
                        "slots": {"pod": None, "secret": None},
                    }
                )
            else:
                _, digest = _private_json(self.directory / "creation.json")
                self.pinned = _PinnedFile(self.directory / "creation.json", digest)
                self._read()
            return self
        except BaseException:
            self.close()
            raise

    def _prepare(self, kind, body, *, holder_update=None):
        record = self._read()
        require(record["slots"][kind] is None, "holder_creation_slot_already_retained")
        record["slots"][kind] = {
            "body_sha256": checksum(body),
            "dispatched": False,
            "send_claimed": False,
            "acknowledged": None,
            "last_observation": None,
        }
        if holder_update is not None:
            require(kind == "secret", "holder_creation_configuration_selection_only")
            record["slots"][kind]["holder_update"] = deepcopy(holder_update)
        self._save(record)
        return body

    @_serialized
    def prepare_pod(self):
        return self._prepare("pod", self.plan.manifest())

    @_serialized
    def prepare_secret(self, sources, endpoint, ca):
        record = self._read()
        plan = self.active_plan()
        require(
            plan.selected is not None
            and record["slots"]["pod"] is not None
            and record["slots"]["pod"]["acknowledged"] is not None
            and record["slots"]["pod"]["acknowledged"]["uid"] == plan.selected["pod"]["uid"],
            "holder_creation_original_pod_selection",
        )
        require(record["slots"]["secret"] is None, "holder_creation_slot_already_retained")
        body = plan.configuration(sources, endpoint, ca)
        proof = None if self._holder_selection is None else self._holder_selection.record
        self.active_plan()
        return self._prepare("secret", body, holder_update=proof)

    @_serialized
    def adopt_image_update(self, update, **observations):
        """Retain a verified new selection without changing the original plan."""
        from platform_core.holder_startup_selection import UpdatedHolderSelection

        record = self._read()
        require(
            record["slots"]["secret"] is None and self._holder_selection is None,
            "holder_creation_selection_already_retained",
        )
        selection = UpdatedHolderSelection.from_update(self, update, **observations)
        self._holder_selection = self._original_holder_selection = selection
        self._holder_selection_scope = selection.scope
        self.active_plan()
        # The old update client/driver is no longer usable. Startup uses a new
        # client with the new selection, after its separate reviewed checks.
        update.closed = True
        return selection.current()

    def selection_scope(self):
        """Restore retained configuration metadata, never infer a fresh Pod read."""
        record = self._read()
        secret = record["slots"]["secret"]
        proof = None if secret is None else secret.get("holder_update")
        if self._holder_selection is None and proof is not None:
            from platform_core.holder_startup_selection import UpdatedHolderSelection

            require(self._original_holder_selection is None, "holder_creation_selection_removed")
            selection = UpdatedHolderSelection(self, proof)
            self._holder_selection = self._original_holder_selection = selection
            self._holder_selection_scope = selection.scope
        require(
            self._holder_selection is self._original_holder_selection, "holder_creation_selection_changed"
        )
        if self._holder_selection is not None:
            require(
                self._holder_selection.scope == self._holder_selection_scope,
                "holder_creation_selection_changed",
            )
            self._holder_selection.current()
        return self._holder_selection_scope

    def active_plan(self):
        self.selection_scope()
        if self._holder_selection is not None:
            return self._holder_selection.current()
        update = (
            self.selection.root / ".local/cloud/holder-image-updates" / checksum(self.binding) / "update.json"
        )
        require(
            not update.exists() and not update.is_symlink(),
            "holder_creation_verified_update_selection_required",
        )
        return self.plan

    @_serialized
    def dispatch(self, kind, body):
        require(kind in {"pod", "secret"}, "holder_creation_kind")
        if kind == "secret":
            self.active_plan()
        record = self._read()
        slot = record["slots"][kind]
        require(
            slot is not None and not slot["dispatched"] and slot["body_sha256"] == checksum(body),
            "holder_creation_no_resend_or_changed_body",
        )
        slot["dispatched"] = True
        try:
            self._save(record)
        except BaseException:
            self.poisoned = True
            raise

    @_serialized
    def acknowledge(self, kind, body, returned):
        require(kind in {"pod", "secret"}, "holder_creation_kind")
        if kind == "secret":
            self.active_plan()
        record = self._read()
        slot = record["slots"][kind]
        require(
            slot is not None
            and slot["dispatched"]
            and slot["send_claimed"]
            and slot["acknowledged"] is None
            and slot["body_sha256"] == checksum(body),
            "holder_creation_original_dispatch",
        )
        name = self.plan.name if kind == "pod" else self.plan.secret_name
        expected_labels = admitted_holder_labels(body) if kind == "pod" else body["metadata"].get("labels")
        require(
            returned.get("apiVersion") == "v1"
            and returned.get("metadata", {}).get("labels") == expected_labels
            and all(
                returned.get("metadata", {}).get(k) == body["metadata"].get(k)
                for k in ("annotations", "ownerReferences", "finalizers")
            ),
            "holder_creation_response_metadata",
        )
        pin = self._pin(
            kind, object_pin(returned, {"pod": "Pod", "secret": "Secret"}[kind], name, self.plan.namespace)
        )
        if kind == "secret":
            require(
                all(returned.get(k) == body[k] for k in ("type", "immutable", "data")),
                "holder_creation_secret_response_changed",
            )
        slot["acknowledged"] = pin
        self._save(record)
        return deepcopy(pin)

    @_serialized
    def claim_send(self, kind, body):
        """Consume the sole HTTP attempt before authentication or network dispatch."""
        require(kind in {"pod", "secret"}, "holder_creation_kind")
        if kind == "secret":
            self.active_plan()
        record = self._read()
        slot = record["slots"][kind]
        require(
            slot is not None
            and slot["dispatched"]
            and not slot["send_claimed"]
            and slot["body_sha256"] == checksum(body),
            "holder_creation_send_already_consumed_or_changed",
        )
        slot["send_claimed"] = True
        try:
            self._save(record)
        except BaseException:
            self.poisoned = True
            raise

    @_serialized
    def observe(self, kind, value):
        require(kind in {"pod", "secret"}, "holder_creation_kind")
        record = self._read()
        slot = record["slots"][kind]
        require(slot is not None and slot["dispatched"], "holder_creation_dispatch_required")
        pin = None
        if value is not None:
            name = self.plan.name if kind == "pod" else self.plan.secret_name
            pin = self._pin(
                kind, object_pin(value, {"pod": "Pod", "secret": "Secret"}[kind], name, self.plan.namespace)
            )
        slot["last_observation"] = {"present": value is not None, "pin": pin}
        self._save(record)
        return {
            "present": pin is not None,
            "returned_uid_matches": None
            if slot["acknowledged"] is None
            else pin is not None and pin["uid"] == slot["acknowledged"]["uid"],
            "acknowledged": slot["acknowledged"] is not None,
            "resend_permitted": False,
        }

    def close(self):
        self.closed = True
        if self.fd is not None:
            descriptor, self.fd = self.fd, None
            os.close(descriptor)

    def __exit__(self, *_):
        self.close()
