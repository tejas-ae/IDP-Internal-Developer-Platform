"""One explicitly selected successor; never reset or retarget retained history.

This is a local creation capability, not owner approval or remote absence proof.
The caller must separately reconcile failed holders/delivery and approve native
mutations. No code here starts a holder, obtains credentials or changes policies.
"""

from contextlib import ExitStack
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_action import ActionPublicationFence
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import RunnerFence
from platform_core.writer_preparation_continuation import OriginalPreparationContinuation
from platform_core.writer_unused_review import _locked_unused_child


class UnusedPreparationSuccessor(OriginalPreparationContinuation):
    """Specialized continuation with one fixed successor location per binding.

    Root locks are owned by the retained parent view. They are never reacquired.
    Both old child locks stay held throughout initialization and operator use.
    A separate exclusive claim survives partial initialization and uncertainty.
    """

    def __init__(self, resources, parent_hashes, child_hashes, claim_hash, *, create=True, mount_review=None):
        from platform_core.writer_mount_custody import ReviewedMountCustody

        require(
            mount_review is None or type(mount_review) is ReviewedMountCustody,
            "writer_successor_concrete_mount_review",
        )
        self.parent_mount_review = self._original_parent_mount_review = mount_review
        self.child_hashes = deepcopy(child_hashes)
        self.parent_claim_hash = claim_hash
        self._custody_check = self._original_custody_check = None
        self._retained_preparation = None
        super().__init__(resources, parent_hashes, create=create)
        self.directory = (
            self.selection.root / ".local/cloud/writer-unused-successors" / checksum(self.binding)
        )
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def __repr__(self):
        return "UnusedPreparationSuccessor(original_history_retained=True, automatic_retry=False)"

    def _scope(self):
        extra = (
            {}
            if self.parent_mount_review is None
            else {"parent_mount_custody_scope": self.parent_mount_review.scope}
        )
        return {
            **extra,
            **super()._scope(),
            "unused_child_hashes": self.child_hashes,
            "unused_child_claim_sha256": self.parent_claim_hash,
        }

    def current(self):
        require(
            self.parent_mount_review is self._original_parent_mount_review,
            "writer_successor_mount_review_changed",
        )
        super().current()

    def _parent_current(self):
        require(
            callable(self._custody_check) and self._custody_check is self._original_custody_check,
            "writer_successor_custody_not_open",
        )
        require(
            self._retained_preparation is not None and self._view is self._retained_preparation._view,
            "writer_successor_root_view_changed",
        )
        # Retained custody checks the shared root and every ancestor before this
        # successor's own claim is checked. No result survives this call.
        self._custody_check()

    @property
    def retained_preparation(self):
        """Existing-only ancestor for reconstructing original helper ancestry."""
        self.current()
        parent = self._retained_preparation
        require(parent is not None and parent.create is False, "writer_successor_existing_parent")
        parent.current()
        return parent

    def _fresh_unowned_fences(self):
        def no_save(value):
            raise Rejected("writer_successor_native_review_read_only")

        caller = self.resources.call(["sts", "get-caller-identity"])
        require(
            caller.get("Account") == self.resources.account
            and caller.get("Arn") == self.resources.identity.context["principal_arn"],
            "writer_successor_original_caller",
        )
        publisher = ActionPublicationFence(
            self.binding,
            self._view.publisher["component"]["target"],
            self.resources.publisher_api,
            self.catalog.guard,
            no_save,
            journal=self._view.publisher,
        )
        runner = RunnerFence(
            self.binding,
            self._view.runner["target"],
            self.resources.runner_api,
            self.catalog.guard,
            no_save,
            state_reader=self.resources.state.observation,
            association_reader=self.resources.associations.collect,
            journal=self._view.runner,
        )
        publisher.read()
        runner.read()

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            parent, guard, _ = self._stack.enter_context(
                _locked_unused_child(
                    self.resources,
                    self.hashes,
                    self.child_hashes,
                    self.parent_claim_hash,
                    mount_review=self.parent_mount_review,
                )
            )
            self._retained_preparation = parent
            self._view = parent._view
            self._custody_check = self._original_custody_check = guard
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
