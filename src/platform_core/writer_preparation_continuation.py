"""One explicitly selected child of a retained, never-completed preparation.

Entering is read-only. Explicit initialization consumes a private one-shot claim
before child journals. Orchestration separately authorizes the canonical empty
directory; no cloud object, credential or missing history is reconstructed.
"""

import json
import os
import stat
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_custody_walk import custody_check
from platform_core.writer_operator import _private_json
from platform_core.writer_preparation_review import FILES, _locked_preparation

RECEIPT = "preparation.json"


def _runner_identity(selected):
    """Only documented observation clocks vary; policy/data fields stay exact."""
    result = deepcopy(selected)
    result.pop("selected_at", None)
    observation = result.get("state_observation", {})
    observation.pop("started_at", None)
    observation.pop("observed_at", None)
    return result


class OriginalPreparationContinuation:
    """Hold the original four-file parent, never make another retry location.

    create=False permits validating an existing complete child. It cannot open
    creation gates or recreate missing histories/held session objects.
    """

    def __init__(self, resources, expected_hashes, *, create=True, mount_review=None):
        from platform_core.writer_sources import OriginalWriterResources

        require(
            isinstance(resources, OriginalWriterResources)
            and resources.operator is None
            and type(create) is bool
            and isinstance(expected_hashes, dict)
            and set(expected_hashes) == FILES
            and all(
                isinstance(v, str) and len(v) == 64 and set(v) <= set("0123456789abcdef")
                for v in expected_hashes.values()
            ),
            "writer_continuation_original_components",
        )
        from platform_core.writer_mount_custody import ReviewedMountCustody

        require(
            mount_review is None or type(mount_review) is ReviewedMountCustody and create is False,
            "writer_continuation_existing_only_mount_review",
        )
        self.mount_review = self._original_mount_review = mount_review
        self.resources = self._original_resources = resources
        self.create = self._original_create = create
        self.selection, self.catalog = resources.identity.selection, resources.catalog
        self.binding = deepcopy(resources.binding)
        self.hashes = deepcopy(expected_hashes)
        self.parent = self.selection.root / ".local/cloud/writer-actions" / checksum(self.binding)
        self.directory = (
            self.selection.root / ".local/cloud/writer-action-continuations" / checksum(self.binding)
        )
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())
        self.used = self.closed = False
        self._stack = self._view = None
        self._claim = self._original_claim = None
        self._claim_value = None
        self._claim_value_digest = None

    def __repr__(self):
        return "OriginalPreparationContinuation(parent_retained=True, automatic_retry=False)"

    def _scope(self):
        return {
            "schema": 1,
            "binding": self.binding,
            "parent": str(self.parent),
            "parent_hashes": self.hashes,
            "directory": str(self.directory),
            "claim_path": str(self.claim_path),
            "selection_scope": self.selection.scope,
        }

    def _components(self):
        require(
            self.mount_review is self._original_mount_review
            and self.resources is self._original_resources
            and self.create is self._original_create
            and self.resources.identity.selection is self.selection
            and self.resources.catalog is self.catalog
            and self.resources.binding == self.binding
            and self.scope == self._original_scope == checksum(self._scope()),
            "writer_continuation_scope_changed",
        )

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            self._view = self._stack.enter_context(
                _locked_preparation(self.resources, self.hashes, native=self.create)
            )
            if not self.create:
                self._load_claim()
            self.current()
            if self.create:
                self.unprogressed()
            else:
                self._complete_child()
            return self
        except BaseException:
            self.close()
            raise

    @custody_check
    def current(self):
        require(self.used and not self.closed and self._view is not None, "writer_continuation_not_open")
        self._components()
        require(
            self._view.resources is self.resources
            and self._view.directory == self.parent
            and self._view.hashes == self.hashes,
            "writer_continuation_parent_changed",
        )
        self._parent_current()
        require(self._claim is self._original_claim, "writer_continuation_claim_changed")
        if self._claim is not None:
            require(
                checksum(self._claim_value) == self._claim_value_digest, "writer_continuation_claim_changed"
            )
            require(self._claim.path == self.claim_path, "writer_continuation_claim_changed")
            self._claim.read()
            self._child_directory()
            info = self.directory.lstat()
            if self.mount_review is not None:
                self.mount_review.match(
                    self.directory, self.claim_path, self._claim_value, self._claim.digest
                )
            else:
                require(
                    [info.st_dev, info.st_ino] == self._claim_value["directory_identity"],
                    "writer_continuation_claim_directory_changed",
                )
        elif self.create:
            require(
                not self.claim_path.exists() and not self.claim_path.is_symlink(),
                "writer_continuation_child_claimed",
            )

    def _parent_current(self):
        self._view.current()

    def _child_directory(self):
        require(self.directory.resolve() == self.directory, "writer_continuation_child_directory")
        info = self.directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
            "writer_continuation_private_child",
        )

    def unprogressed(self):
        self.current()
        require(self.create, "writer_continuation_existing_only")
        require(self._claim is None, "writer_continuation_child_claimed")
        if self.directory.exists() or self.directory.is_symlink():
            self._child_directory()
            require(not any(self.directory.iterdir()), "writer_continuation_child_consumed")

    def match(self, selection, catalog, binding):
        self.current()
        require(
            selection is self.selection and catalog is self.catalog and binding == self.binding,
            "writer_continuation_original_action",
        )

    def match_sources(self, selection, catalog, sources):
        self.match(selection, catalog, catalog.binding)
        require(
            checksum(sources.publisher_selected) == checksum(self._view.publisher["component"]["target"])
            and checksum(_runner_identity(sources.runner_selected))
            == checksum(_runner_identity(self._view.runner["target"])),
            "writer_continuation_original_targets",
        )

    def receipt(self):
        self.current()
        return {
            "schema": 1,
            "binding": deepcopy(self.binding),
            "scope_sha256": self.scope,
            "parent": str(self.parent),
            "parent_hashes": deepcopy(self.hashes),
            "directory": str(self.directory),
            "created_at": self.catalog.clock().isoformat(),
        }

    def validate_receipt(self, value):
        # receipt() performs the fresh current check before returning its fields.
        expected = self.receipt()
        require(
            isinstance(value, dict)
            and set(value) == set(expected)
            and checksum({k: v for k, v in value.items() if k != "created_at"})
            == checksum({k: v for k, v in expected.items() if k != "created_at"}),
            "writer_continuation_receipt_changed",
        )
        try:
            created = datetime.fromisoformat(value["created_at"])
            require(
                created.tzinfo is not None and created <= self.catalog.clock(),
                "writer_continuation_receipt_time",
            )
            if self._claim_value is not None:
                require(
                    created >= datetime.fromisoformat(self._claim_value["receipt"]["created_at"]),
                    "writer_continuation_receipt_time",
                )
        except ValueError, TypeError:
            require(False, "writer_continuation_receipt_time")

    def _claim_file(self, value):
        require(self.claim_path.resolve() == self.claim_path, "writer_continuation_claim_path")
        info = self.claim_path.parent.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and not stat.S_IMODE(info.st_mode) & 0o022,
            "writer_continuation_claim_directory",
        )
        fd = os.open(
            self.claim_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600
        )
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
            handle.flush()
            os.fsync(handle.fileno())
        fd = os.open(self.claim_path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def claim_child(self):
        """Consume one local initialization before any child journal is opened."""
        self.unprogressed()
        self._child_directory()
        info = self.directory.lstat()
        value = {"schema": 1, "receipt": self.receipt(), "directory_identity": [info.st_dev, info.st_ino]}
        self._claim_file(value)
        saved, digest = _private_json(self.claim_path)
        require(saved == value, "writer_continuation_claim_readback")
        self._claim_value = deepcopy(saved)
        self._claim_value_digest = checksum(saved)
        self._claim = self._original_claim = _PinnedFile(self.claim_path, digest)
        self.current()

    def _load_claim(self):
        self._view.current()
        value, digest = _private_json(self.claim_path)
        require(
            isinstance(value, dict)
            and set(value) == {"schema", "receipt", "directory_identity"}
            and type(value["schema"]) is int
            and value["schema"] == 1
            and isinstance(value["directory_identity"], list)
            and len(value["directory_identity"]) == 2
            and all(type(v) is int and v >= 0 for v in value["directory_identity"]),
            "writer_continuation_claim_changed",
        )
        self.validate_receipt(value["receipt"])
        self._claim_value = deepcopy(value)
        self._claim_value_digest = checksum(value)
        self._claim = self._original_claim = _PinnedFile(self.claim_path, digest)

    def _complete_child(self):
        from platform_core.writer_bootstrap import JOURNALS, LOCKS

        self._child_directory()
        require(
            {p.name for p in self.directory.iterdir()} == JOURNALS | LOCKS | {RECEIPT},
            "writer_continuation_incomplete_child",
        )
        for path in self.directory.iterdir():
            info = path.lstat()
            require(
                stat.S_ISREG(info.st_mode)
                and info.st_uid == os.getuid()
                and info.st_nlink == 1
                and stat.S_IMODE(info.st_mode) == 0o600,
                "writer_continuation_private_child_file",
            )
        self.validate_receipt(_private_json(self.directory / RECEIPT)[0])

    def close(self):
        self.closed = True
        if self._stack is not None:
            self._stack.close()

    def __exit__(self, *args):
        self.close()
