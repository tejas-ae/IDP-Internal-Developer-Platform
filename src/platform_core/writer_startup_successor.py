"""One fresh coordinator after an exact retained startup-stop boundary.

All ancestors remain locked and unchanged. This creates no native resources,
repairs no partial journal and grants no approval to execute a live window.
"""

from contextlib import ExitStack
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_partial_successor_review import FILES, _hash, _locked_partial_successor
from platform_core.writer_unused_successor import UnusedPreparationSuccessor


class StartupPreparationSuccessor(UnusedPreparationSuccessor):
    """Derive one canonical location from the original binding and failed claim."""

    def __init__(
        self,
        resources,
        parent_hashes,
        child_hashes,
        child_claim_hash,
        partial_hashes,
        partial_claim_hash,
        *,
        create=True,
        mount_review=None,
    ):
        require(
            type(partial_hashes) is dict
            and set(partial_hashes) == FILES
            and all(_hash(v) for v in [*partial_hashes.values(), partial_claim_hash]),
            "writer_startup_successor_expected_hashes",
        )
        self._original_retained_preparation = None
        self.partial_hashes = deepcopy(partial_hashes)
        self.partial_claim_hash = partial_claim_hash
        super().__init__(
            resources,
            parent_hashes,
            child_hashes,
            child_claim_hash,
            create=create,
            mount_review=mount_review,
        )
        key = checksum({"binding": self.binding, "partial_claim_sha256": self.partial_claim_hash})
        self.directory = self.selection.root / ".local/cloud/writer-startup-recoveries" / key
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def __repr__(self):
        return "StartupPreparationSuccessor(all_history_retained=True, automatic_retry=False)"

    def _scope(self):
        return {
            **super()._scope(),
            "partial_successor_hashes": self.partial_hashes,
            "partial_successor_claim_sha256": self.partial_claim_hash,
        }

    def current(self):
        require(
            self._retained_preparation is self._original_retained_preparation,
            "writer_startup_successor_ancestor_changed",
        )
        super().current()

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            historical, _ = self._stack.enter_context(
                _locked_partial_successor(
                    self.resources,
                    self.hashes,
                    self.child_hashes,
                    self.parent_claim_hash,
                    self.partial_hashes,
                    self.partial_claim_hash,
                    mount_review=self.parent_mount_review,
                )
            )
            self._retained_preparation = self._original_retained_preparation = historical
            self._view = historical._view
            self._custody_check = self._original_custody_check = historical.current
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
