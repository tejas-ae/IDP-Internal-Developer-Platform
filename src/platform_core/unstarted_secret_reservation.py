"""Separate one-use Secret journal; saved metadata cannot restore its sender."""

import json
import os
import stat
from copy import deepcopy

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.publication_fence import durable_save
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_custody_walk import custody_read
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import _hash


class UnstartedSecretReservation:
    def __init__(self, custody, body_sha256):
        require(
            type(custody) is UnstartedPodCustody and _hash(body_sha256), "unstarted_secret_original_custody"
        )
        custody.current()
        self.custody = self._original_custody = custody
        self.body_sha256 = body_sha256
        self.binding = deepcopy(custody.creation.binding)
        self._parent_scope = custody.creation.scope
        self._parent_record = custody.expected_record_hash
        key = checksum(
            {
                "binding": self.binding,
                "parent_scope": self._parent_scope,
                "parent_record_sha256": self._parent_record,
            }
        )
        self.directory = (
            custody.creation.selection.root / ".local/cloud/writer-unstarted-secret-reservations" / key
        )
        self._directory = self.directory
        self.scope = self._scope = checksum(self._selection())
        self.used = False
        self.pinned = None
        self._nonce = self._original_nonce = None
        self._handoff = None
        self.poisoned = False

    def _selection(self):
        return {
            "binding": self.binding,
            "parent_scope": self._parent_scope,
            "parent_record_sha256": self._parent_record,
            "directory": str(self.directory),
            "custody_scope": self.custody.scope,
            "body_sha256": self.body_sha256,
        }

    def reserve(self):
        require(not self.used, "unstarted_secret_reservation_used")
        self.used = True
        require(
            self.custody is self._original_custody
            and self.scope == self._scope == checksum(self._selection())
            and self.directory == self._directory,
            "unstarted_secret_reservation_changed",
        )
        self.custody.current()
        require(
            self.custody.creation.scope == self._parent_scope
            and self.custody.expected_record_hash == self._parent_record,
            "unstarted_secret_parent_changed",
        )
        observation = self.custody.observe()
        parent = self.directory.parent
        require(
            parent.resolve() == parent and self.directory.resolve() == self.directory,
            "unstarted_secret_directory",
        )
        parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = parent.lstat()
        require(
            stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700 and info.st_uid == os.getuid(),
            "unstarted_secret_directory",
        )
        self.directory.mkdir(mode=0o700)
        record = {
            "schema": 1,
            "purpose": "original-pod-secret-successor-reservation",
            "selection": self._selection(),
            "scope_sha256": self.scope,
            "original_pod_uid": self.custody.selected["pod"]["uid"],
            "observed_at": observation["observed_at"],
            "state": "reserved",
            "native_send_authorized": False,
            "slots": {
                "secret": {
                    "body_sha256": self.body_sha256,
                    "dispatched": False,
                    "send_claimed": False,
                    "acknowledged": None,
                }
            },
        }
        fd = os.open(
            self.directory / "reservation.json",
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
        )
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")).encode())
            handle.flush()
            os.fsync(handle.fileno())
        for path in (self.directory, parent):
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        self.custody.current()
        _, digest = _private_json(self.directory / "reservation.json")
        self.pinned = _PinnedFile(self.directory / "reservation.json", digest)
        self._nonce = self._original_nonce = object()
        self._read()
        return deepcopy(record)

    @custody_read
    def _read(self):
        require(
            self.used
            and not self.poisoned
            and self._nonce is not None
            and self._nonce is self._original_nonce
            and self.pinned is not None,
            "unstarted_secret_original_reservation_required",
        )
        require(
            self.custody is self._original_custody
            and self.scope == self._scope == checksum(self._selection())
            and self.directory == self._directory,
            "unstarted_secret_reservation_changed",
        )
        self.custody.current()
        info = self.directory.lstat()
        require(
            self.directory.resolve() == self.directory
            and stat.S_ISDIR(info.st_mode)
            and stat.S_IMODE(info.st_mode) == 0o700
            and info.st_uid == os.getuid()
            and {p.name for p in self.directory.iterdir()} == {"reservation.json"},
            "unstarted_secret_directory_changed",
        )
        self.pinned.read()
        record, digest = _private_json(self.directory / "reservation.json")
        require(
            digest == self.pinned.digest
            and record["selection"] == self._selection()
            and record["scope_sha256"] == self.scope
            and record["native_send_authorized"] is False
            and record["original_pod_uid"] == self.custody.selected["pod"]["uid"]
            and record["slots"]["secret"]["body_sha256"] == self.body_sha256,
            "unstarted_secret_record_changed",
        )
        return record

    def _save(self, record):
        self._read()
        try:
            durable_save(self.directory / "reservation.json", record)
            actual, digest = _private_json(self.directory / "reservation.json")
            require(actual == record, "unstarted_secret_persistence_readback")
            self.pinned = _PinnedFile(self.directory / "reservation.json", digest)
            self._read()
        except BaseException:
            self.poisoned = True
            raise

    def bind(self, handoff):
        from platform_core.writer_secret_release import PreparedSecretRelease

        self._read()
        require(
            type(handoff) is PreparedSecretRelease
            and self._handoff is None
            and handoff.creation is self.custody.creation
            and handoff.startup.selected == self.custody.selected
            and checksum(handoff._body) == self.body_sha256,
            "unstarted_secret_original_handoff",
        )
        self._handoff = handoff

    def _slot(self, handoff, body):
        require(
            handoff is self._handoff
            and handoff is not None
            and handoff.creation is self.custody.creation
            and checksum(body) == self.body_sha256,
            "unstarted_secret_original_handoff",
        )
        return self._read()

    def dispatch(self, handoff, body):
        record = self._slot(handoff, body)
        slot = record["slots"]["secret"]
        require(
            not slot["dispatched"] and not slot["send_claimed"] and slot["acknowledged"] is None,
            "unstarted_secret_no_resend",
        )
        slot["dispatched"] = True
        self._save(record)

    def claim_send(self, handoff, body):
        record = self._slot(handoff, body)
        slot = record["slots"]["secret"]
        require(
            slot["dispatched"] and not slot["send_claimed"] and slot["acknowledged"] is None,
            "unstarted_secret_no_resend",
        )
        slot["send_claimed"] = True
        self._save(record)

    def acknowledge(self, handoff, body, returned):
        record = self._slot(handoff, body)
        slot = record["slots"]["secret"]
        require(
            slot["dispatched"] and slot["send_claimed"] and slot["acknowledged"] is None,
            "unstarted_secret_original_dispatch",
        )
        require(
            returned.get("apiVersion") == "v1"
            and all(
                returned.get("metadata", {}).get(k) == body["metadata"].get(k)
                for k in ("labels", "annotations", "ownerReferences", "finalizers")
            )
            and all(returned.get(k) == body[k] for k in ("type", "immutable", "data")),
            "unstarted_secret_response_changed",
        )
        plan = self.custody.creation.active_plan()
        slot["acknowledged"] = self.custody.creation._pin(
            "secret", object_pin(returned, "Secret", plan.secret_name, plan.namespace)
        )
        self._save(record)
