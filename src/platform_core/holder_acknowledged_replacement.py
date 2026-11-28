"""Separate replacement review for a Secret acknowledged in a successor journal."""

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_creation import HolderReplacementReview
from platform_core.writer_preparation_continuation import OriginalPreparationContinuation
from platform_core.writer_prepared_recovery import PreparedStartupRecovery
from platform_core.writer_successor_secret_review import (
    RetainedSecretAcknowledgment,
    SuccessorSecretAcknowledgment,
    failed_holder_termination,
    review_failed_successor_holder,
)


class AcknowledgedSuccessorReplacement(HolderReplacementReview):
    def __init__(
        self,
        acknowledgment,
        pod,
        secret,
        *,
        writer_preparation,
        existing_only=False,
        preserve_predecessor=False,
    ):
        from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
        from platform_core.writer_binding_recovery import BindingSecretAcknowledgment
        from platform_core.writer_preserved_launch import PreservedLaunchPreparation

        binding_successor = (
            type(acknowledgment) is BindingSecretAcknowledgment
            and type(writer_preparation) is AcknowledgedPreparationSuccessor
            and writer_preparation.create is True
            and writer_preparation.context.acknowledgment is acknowledgment
        )
        retained_successor = (
            type(acknowledgment) is RetainedSecretAcknowledgment
            and type(writer_preparation) is PreservedLaunchPreparation
            and writer_preparation.acknowledgment is acknowledgment
            and preserve_predecessor is True
        )
        require(
            type(acknowledgment)
            in {
                SuccessorSecretAcknowledgment,
                BindingSecretAcknowledgment,
                RetainedSecretAcknowledgment,
            }
            and (
                type(acknowledgment) is SuccessorSecretAcknowledgment
                or type(acknowledgment) is RetainedSecretAcknowledgment
                and preserve_predecessor is True
                or existing_only is True
                or binding_successor
            )
            and type(existing_only) is type(preserve_predecessor) is bool
            and (not preserve_predecessor or acknowledgment.creation.plan.preserved_replacement is None)
            and isinstance(writer_preparation, OriginalPreparationContinuation)
            and (
                existing_only
                or type(writer_preparation) is PreparedStartupRecovery
                and writer_preparation.create is True
                or binding_successor
                or retained_successor
            ),
            "acknowledged_replacement_original_components",
        )
        review_failed_successor_holder(acknowledgment, pod, secret)
        parent = acknowledgment.creation
        self._initialize(
            acknowledgment,
            object_pin(pod, "Pod", parent.plan.name, parent.plan.namespace),
            failed_holder_termination(pod, parent.plan.catalog.clock()),
            writer_preparation,
            existing_only,
            preserve_predecessor=preserve_predecessor,
        )

    @classmethod
    def from_stopped_review(cls, review, context, terminal_pod, writer_preparation):
        """Reopen the reviewed predecessor of the retained Pod after its Secret was retired."""
        from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
        from platform_core.writer_binding_recovery import BindingRecoveryContext
        from platform_core.writer_stopped_preparation import StoppedPreparationReview

        require(
            cls is AcknowledgedSuccessorReplacement
            and type(review) is StoppedPreparationReview
            and type(context) is BindingRecoveryContext
            and (
                writer_preparation is context.preparation
                or type(writer_preparation) is AcknowledgedPreparationSuccessor
                and writer_preparation.stopped_review is review
                and writer_preparation.context is context
                and writer_preparation.create is False
            ),
            "acknowledged_replacement_stopped_context_required",
        )
        review.current()
        context.current()
        parent = context.creation
        acknowledgment = context.acknowledgment
        frozen = review._json("review")["scope"]["native"]["helper"]["predecessor_review"]
        require(
            parent.binding == review.binding
            and parent.selection.root == review.runtime
            and frozen["writer_preparation_scope"] == review._json("coordinator_receipt")["scope_sha256"],
            "acknowledged_replacement_stopped_predecessor_mismatch",
        )
        retained = cls.__new__(cls)
        retained._initialize(
            acknowledgment,
            object_pin(terminal_pod, "Pod", parent.plan.name, parent.plan.namespace),
            failed_holder_termination(terminal_pod, parent.plan.catalog.clock()),
            writer_preparation,
            True,
        )
        # The parent coordinator records the same predecessor before it was wrapped
        # in the coordinator used by the stopped replacement.
        require(
            retained.review["pod"] == acknowledgment.selected["pod"]
            and retained.review == {**frozen, "writer_preparation_scope": writer_preparation.scope},
            "acknowledged_replacement_stopped_predecessor_mismatch",
        )
        review.current()
        return retained

    def _initialize(
        self,
        acknowledgment,
        pod_pin,
        termination,
        writer_preparation,
        existing_only,
        *,
        preserve_predecessor=False,
    ):
        parent = acknowledgment.creation
        writer_preparation.match(parent.selection, parent.plan.catalog, parent.binding)
        if not existing_only and parent.replacement is not None:
            from platform_core.writer_preserved_launch import PreservedLaunchPreparation

            # A stopped-delivery child borrows the original root locks directly
            # from the exact predecessor coordinator that owns its Pod journal.
            retained = writer_preparation.retained_preparation
            if type(writer_preparation) is not PreservedLaunchPreparation:
                retained = retained.retained_preparation
            require(
                retained is parent.replacement.writer_preparation,
                "acknowledged_replacement_preparation_lineage",
            )
        self.acknowledgment = self._acknowledgment = acknowledgment
        self._ack_scope, self._ack_hash = acknowledgment.scope, acknowledgment.pinned.digest
        self.existing_only = self._original_existing_only = existing_only
        self.writer_preparation = self._original_writer_preparation = writer_preparation
        self.parent = self._parent = parent
        self.parent_sha256 = parent.pinned.digest
        self.depth = 1 if parent.replacement is None else parent.replacement.depth + 1
        require(self.depth <= 8, "holder_replacement_chain_bound")
        self.review = {
            "parent_scope": parent.scope,
            "parent_record_sha256": self.parent_sha256,
            "pod": pod_pin,
            "secret": acknowledgment.current(),
            "depth": self.depth,
            "termination": termination,
            "writer_preparation_scope": writer_preparation.scope,
            "successor_ack_scope_sha256": self._ack_scope,
            "successor_ack_record_sha256": self._ack_hash,
        }
        if preserve_predecessor:
            self.review["preserve_predecessor"] = True
        self.scope = self._scope = checksum(self.review)
        self.current()
        if not existing_only:
            self.unprogressed()

    def distinct_names(self):
        self.current()
        require(self.review.get("preserve_predecessor") is True, "holder_distinct_recovery_required")
        suffix = checksum([self.parent.scope, self._ack_hash, self.review["pod"]["uid"]])[:10]
        return self.parent.plan.name + "-" + suffix, self.parent.plan.secret_name + "-" + suffix

    def _parent_current(self):
        # The acknowledgment checks the original creation and selected plan,
        # then its separate immutable response. It owns this parent traversal.
        require(
            self.acknowledgment is self._acknowledgment
            and self.acknowledgment.creation is self.parent
            and self.acknowledgment.scope == self._ack_scope == self.review["successor_ack_scope_sha256"]
            and self.acknowledgment.pinned.digest
            == self._ack_hash
            == self.review["successor_ack_record_sha256"]
            and self.acknowledgment.current() == self.review["secret"],
            "acknowledged_replacement_custody_changed",
        )


def prepare_preserved_helper(
    acknowledgment, pod, secret, *, writer_preparation, policy, binding, creator, reviewed_pins
):
    """Compose an unapplied admission revision and an unopened successor journal."""
    from platform_core.holder_admission import holder_admission_revision
    from platform_core.holder_creation import HolderCreationJournal
    from platform_core.writer_pod import RunnerHolderPod

    replacement = AcknowledgedSuccessorReplacement(
        acknowledgment, pod, secret, writer_preparation=writer_preparation, preserve_predecessor=True
    )
    parent = replacement.parent
    plan = RunnerHolderPod(parent.plan.catalog, parent.plan.image, preserved_replacement=replacement)
    admission = holder_admission_revision(plan, policy, binding, creator=creator, reviewed_pins=reviewed_pins)
    journal = HolderCreationJournal(parent.selection, plan, replacement=replacement, create=True)
    return journal, admission
