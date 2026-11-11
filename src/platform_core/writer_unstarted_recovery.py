"""Exact custody and a separate coordinator after unstarted preparation.

No old sender, missing journal or native permission is reconstructed here.
"""

import fcntl
import hashlib
import json
import os
import stat
from contextlib import ExitStack, contextmanager
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import ATTRS, _hash, _locked_partial_successor, _receipt
from platform_core.writer_preparation_continuation import RECEIPT
from platform_core.writer_startup_successor import StartupPreparationSuccessor

FILES = {"operator.lock", RECEIPT, "publisher-fence.json"}
LOCKS = {"operator.lock"}


class _HistoricalUnstartedPreparation(StartupPreparationSuccessor):
    def __enter__(self):
        raise Rejected("writer_unstarted_review_context_required")


@contextmanager
def _locked_unstarted_preparation(
    resources,
    parent_hashes,
    child_hashes,
    child_claim_hash,
    prior_hashes,
    prior_claim_hash,
    partial_hashes,
    partial_claim_hash,
    *,
    mount_review=None,
):
    require(
        type(partial_hashes) is dict
        and set(partial_hashes) == FILES
        and all(_hash(v) for v in [*partial_hashes.values(), partial_claim_hash]),
        "writer_partial_expected_hashes",
    )
    expected_hashes = deepcopy(partial_hashes)
    with ExitStack() as stack:
        ancestor, ancestry = stack.enter_context(
            _locked_partial_successor(
                resources,
                parent_hashes,
                child_hashes,
                child_claim_hash,
                prior_hashes,
                prior_claim_hash,
                mount_review=mount_review,
            )
        )
        ancestor_current = ancestor.current
        # Constructor derives the historical path/scope only. Never enter this
        # capability: its normal existing-child gate must still reject eight files.
        shape = _HistoricalUnstartedPreparation(
            resources,
            parent_hashes,
            child_hashes,
            child_claim_hash,
            prior_hashes,
            prior_claim_hash,
            create=False,
            mount_review=mount_review,
        )
        directory = shape.directory
        require(directory.resolve() == directory, "writer_partial_directory")
        original = directory.lstat()
        require(
            stat.S_ISDIR(original.st_mode)
            and original.st_uid == os.getuid()
            and stat.S_IMODE(original.st_mode) == 0o700,
            "writer_partial_directory",
        )
        claim_pin = _PinnedFile(shape.claim_path, partial_claim_hash)
        claim, claim_digest = _private_json(shape.claim_path)
        require(
            claim_digest == partial_claim_hash
            and type(claim) is dict
            and set(claim) == {"schema", "receipt", "directory_identity"}
            and type(claim["schema"]) is int
            and claim["schema"] == 1
            and type(claim["directory_identity"]) is list
            and len(claim["directory_identity"]) == 2
            and all(type(v) is int and v >= 0 for v in claim["directory_identity"])
            and claim["directory_identity"] == [original.st_dev, original.st_ino]
            and claim_pin.read() == json.dumps(claim, sort_keys=True, separators=(",", ":")).encode(),
            "writer_partial_claim_changed",
        )
        expected_receipt = {
            "schema": 1,
            "binding": deepcopy(shape.binding),
            "scope_sha256": shape.scope,
            "parent": str(shape.parent),
            "parent_hashes": deepcopy(shape.hashes),
            "directory": str(directory),
        }
        claimed_at = _receipt(claim["receipt"], expected_receipt, resources.catalog.clock())
        held, pins = {}, {}

        def inventory():
            ancestor_current()
            info = directory.lstat()
            require(
                directory.resolve() == directory
                and (info.st_dev, info.st_ino, info.st_mode, info.st_uid)
                == (original.st_dev, original.st_ino, original.st_mode, original.st_uid)
                and set(p.name for p in directory.iterdir()) == FILES,
                "writer_partial_inventory_changed",
            )
            claim_pin.read()
            require(
                shape.claim_path.resolve() == shape.claim_path
                and tuple(getattr(shape.claim_path.lstat(), k) for k in ATTRS)
                == tuple(claim_pin.identity[i] for i in (0, 1, 2, 3, 5, 6, 7, 8)),
                "writer_partial_claim_changed",
            )
            for name, digest in expected_hashes.items():
                path = directory / name
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
                with os.fdopen(fd, "rb") as handle:
                    before = os.fstat(handle.fileno())
                    require(
                        stat.S_ISREG(before.st_mode)
                        and before.st_uid == os.getuid()
                        and stat.S_IMODE(before.st_mode) == 0o600
                        and before.st_nlink == 1
                        and before.st_size <= 131072,
                        "writer_partial_private_file",
                    )
                    raw = handle.read(131073)
                    after, named = os.fstat(handle.fileno()), path.lstat()
                pin = tuple(getattr(before, k) for k in ATTRS)
                require(
                    pin == tuple(getattr(after, k) for k in ATTRS) == tuple(getattr(named, k) for k in ATTRS)
                    and pins.setdefault(name, pin) == pin
                    and len(raw) == before.st_size
                    and hashlib.sha256(raw).hexdigest() == digest,
                    "writer_partial_file_changed",
                )
                if name in LOCKS:
                    require(before.st_size == 0, "writer_partial_lock_changed")
                if name in held:
                    opened = os.fstat(held[name])
                    require(
                        (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                        "writer_partial_lock_changed",
                    )

        inventory()
        for name in sorted(LOCKS):
            fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_partial_busy") from None
            held[name] = fd
        inventory()
        publisher = _private_json(directory / "publisher-fence.json")[0]
        require(
            publisher == ancestor._view.publisher
            and type(publisher["schema"]) is int
            and type(publisher["component"]["schema"]) is int
            and publisher["component"]["steps"] == {},
            "writer_unstarted_publisher_changed",
        )
        receipt, _ = _private_json(directory / RECEIPT)
        require(
            _receipt(receipt, expected_receipt, resources.catalog.clock()) >= claimed_at,
            "writer_partial_receipt_order",
        )
        inventory()
        report = {
            "schema": 1,
            "binding_sha256": checksum(shape.binding),
            "historical_scope_sha256": shape.scope,
            "ancestor_review_sha256": checksum(ancestry),
            "partial_hashes": expected_hashes,
            "partial_claim_sha256": partial_claim_hash,
            "missing_journals_preserved": True,
            "existing_ancestor_locks": 7,
            "local_progress_absent": True,
            "native_state_verified": False,
            "remote_credentials_absent_proven": False,
            "normal_reopen_supported": False,
            "retry_authorized": False,
            "new_journals_created": 0,
        }
        # Open only a historical, existing-only view under the locks already
        # held above. Its inherited complete-child gate remains unchanged.
        shape.used = True
        shape._view = ancestor._view
        shape._retained_preparation = shape._original_retained_preparation = ancestor
        shape._custody_check = shape._original_custody_check = inventory
        try:
            shape._load_claim()
            shape.current()
            yield shape, deepcopy(report)
        finally:
            try:
                inventory()
            finally:
                shape.close()


@contextmanager
def review_unstarted_preparation(*args, **kwargs):
    """Return observations only, never a sender or retry capability."""
    with _locked_unstarted_preparation(*args, **kwargs) as (_, report):
        yield deepcopy(report)


class UnstartedPreparationSuccessor(StartupPreparationSuccessor):
    """One new canonical claim; native send authority remains separate."""

    def __init__(
        self,
        resources,
        parent_hashes,
        child_hashes,
        child_claim_hash,
        prior_hashes,
        prior_claim_hash,
        unstarted_hashes,
        unstarted_claim_hash,
        *,
        create=True,
        mount_review=None,
    ):
        require(
            type(unstarted_hashes) is dict
            and set(unstarted_hashes) == FILES
            and all(_hash(v) for v in [*unstarted_hashes.values(), unstarted_claim_hash]),
            "writer_unstarted_expected_hashes",
        )
        self.unstarted_hashes = deepcopy(unstarted_hashes)
        self.unstarted_claim_hash = unstarted_claim_hash
        super().__init__(
            resources,
            parent_hashes,
            child_hashes,
            child_claim_hash,
            prior_hashes,
            prior_claim_hash,
            create=create,
            mount_review=mount_review,
        )
        key = checksum({"binding": self.binding, "unstarted_claim_sha256": unstarted_claim_hash})
        self.directory = self.selection.root / ".local/cloud/writer-unstarted-recoveries" / key
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def _scope(self):
        return {
            **super()._scope(),
            "unstarted_hashes": self.unstarted_hashes,
            "unstarted_claim_sha256": self.unstarted_claim_hash,
        }

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            ancestor, _ = self._stack.enter_context(
                _locked_unstarted_preparation(
                    self.resources,
                    self.hashes,
                    self.child_hashes,
                    self.parent_claim_hash,
                    self.partial_hashes,
                    self.partial_claim_hash,
                    self.unstarted_hashes,
                    self.unstarted_claim_hash,
                    mount_review=self.parent_mount_review,
                )
            )
            self._retained_preparation = self._original_retained_preparation = ancestor
            self._view = ancestor._view
            self._custody_check = self._original_custody_check = ancestor.current
            if not self.create:
                self._load_claim()
            self.current()
            if self.create:
                self.unprogressed()
                self._fresh_unowned_fences()
                self.current()
            else:
                self._complete_child()
            return self
        except BaseException:
            self.close()
            raise
