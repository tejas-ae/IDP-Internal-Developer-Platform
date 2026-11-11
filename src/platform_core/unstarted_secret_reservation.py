"""Separate one-use reservation metadata; no native transport is exposed."""

import json
import os
import stat
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.unstarted_pod_custody import UnstartedPodCustody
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
        return deepcopy(record)
