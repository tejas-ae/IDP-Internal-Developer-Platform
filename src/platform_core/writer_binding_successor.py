"""Separate local preparation after a completed, unacquired binding stop.

The retained coordinator is read-only. No configuration sender, credential,
workflow or live execution permission is recovered by this class.
"""

from contextlib import ExitStack
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_completed_observed_review import FILES, _locked_completed_observed
from platform_core.writer_observed_recovery import ObservedStartupRecovery
from platform_core.writer_partial_successor_review import _hash


class BindingPreparationSuccessor(ObservedStartupRecovery):
    def __init__(self, *ancestry, observed_hashes, observed_claim_hash, create=True, **kwargs):
        require(
            type(observed_hashes) is dict
            and set(observed_hashes) == FILES
            and all(_hash(v) for v in [*observed_hashes.values(), observed_claim_hash]),
            "writer_binding_successor_expected_hashes",
        )
        self.observed_hashes = deepcopy(observed_hashes)
        self.observed_claim_hash = observed_claim_hash
        super().__init__(*ancestry, create=create, **kwargs)
        key = checksum({"binding": self.binding, "observed_claim_sha256": observed_claim_hash})
        self.directory = self.selection.root / ".local/cloud/writer-binding-successors" / key
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def _scope(self):
        return {
            **super()._scope(),
            "observed_hashes": self.observed_hashes,
            "observed_claim_sha256": self.observed_claim_hash,
        }

    def match_creation(self, creation):
        """Bind the retained helper to this exact locked predecessor."""
        from platform_core.holder_creation import HolderCreationJournal

        self.current()
        require(
            isinstance(creation, HolderCreationJournal)
            and self.create is True
            and creation.fd is not None
            and creation.replacement is not None
            and creation.replacement.writer_preparation is self.retained_preparation,
            "writer_binding_original_creation",
        )
        self.match(creation.selection, creation.plan.catalog, creation.binding)

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            historical, _ = self._stack.enter_context(
                _locked_completed_observed(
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
                    observed_hashes=self.observed_hashes,
                    observed_claim_hash=self.observed_claim_hash,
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
