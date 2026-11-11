"""One separate coordinator after the consumed prepared-startup attempt."""

from contextlib import ExitStack
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_completed_prepared_review import FILES, _locked_completed_prepared
from platform_core.writer_partial_successor_review import _hash
from platform_core.writer_prepared_recovery import PreparedStartupRecovery


class ObservedStartupRecovery(PreparedStartupRecovery):
    def __init__(
        self,
        *ancestry,
        prepared_hashes,
        prepared_claim_hash,
        completed_hashes,
        completed_claim_hash,
        create=True,
        mount_review=None,
    ):
        require(
            type(prepared_hashes) is dict
            and set(prepared_hashes) == FILES
            and all(_hash(v) for v in [*prepared_hashes.values(), prepared_claim_hash]),
            "prepared_recovery_expected_hashes",
        )
        self.prepared_hashes = deepcopy(prepared_hashes)
        self.prepared_claim_hash = prepared_claim_hash
        super().__init__(
            *ancestry,
            completed_hashes=completed_hashes,
            completed_claim_hash=completed_claim_hash,
            create=create,
            mount_review=mount_review,
        )
        key = checksum({"binding": self.binding, "prepared_claim_sha256": prepared_claim_hash})
        self.directory = self.selection.root / ".local/cloud/writer-observed-startup-recoveries" / key
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def _scope(self):
        return {
            **super()._scope(),
            "prepared_hashes": self.prepared_hashes,
            "prepared_claim_sha256": self.prepared_claim_hash,
        }

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            historical, _ = self._stack.enter_context(
                _locked_completed_prepared(
                    self.resources,
                    self.hashes,
                    self.child_hashes,
                    self.parent_claim_hash,
                    self.partial_hashes,
                    self.partial_claim_hash,
                    self.unstarted_hashes,
                    self.unstarted_claim_hash,
                    completed_hashes=self.completed_hashes,
                    completed_claim_hash=self.completed_claim_hash,
                    prepared_hashes=self.prepared_hashes,
                    prepared_claim_hash=self.prepared_claim_hash,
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
