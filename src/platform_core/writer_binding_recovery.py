"""Concrete read-only integration for the acknowledged binding child.

No sender, startup budget, operator reopen or replacement permission is exposed.
"""

from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
from platform_core.writer_acknowledged_recovery import AcknowledgedBindingRecoveryReview
from platform_core.writer_custody_walk import custody_check
from platform_core.writer_successor_secret_review import (
    SuccessorSecretAcknowledgment,
    review_failed_successor_holder,
)


class BindingSecretAcknowledgment(SuccessorSecretAcknowledgment):
    def __init__(self, review, creation):
        require(
            type(review) is AcknowledgedBindingRecoveryReview and review._protocol[1] is creation,
            "binding_ack_concrete_review",
        )
        review.current()
        self.review = self._original_review = review
        self._review_scope = checksum({"manifest": review.digest, "scope": review.scope})
        scope = review.scope
        reservation = Path(scope["secret_reservation_directory"]) / "reservation.json"
        self._reservation = reservation
        row = review._json(reservation)
        super().__init__(
            creation,
            parent_record_sha256=scope["helper"]["creation_record_sha256"],
            reservation_sha256=review._pins[reservation]["sha256"],
            body_sha256=row["slots"]["secret"]["body_sha256"],
        )

    def _reservation_directory(self, binding):
        require(binding == self.review.scope["binding"], "binding_ack_original_binding")
        return self._reservation.parent

    def _selection_additions(self):
        return {
            "unsent_parent_sha256": self.review.scope["unsent_binding_plan"]["reservation_sha256"],
            "recovery_scope_sha256": self.review.scope["unsent_binding_recovery_scope"],
        }

    def _extra_current(self):
        require(
            self.review is self._original_review
            and self._review_scope == checksum({"manifest": self.review.digest, "scope": self.review.scope})
            and self.review._protocol[1] is self.creation,
            "binding_ack_context_changed",
        )
        self.review.current()


class BindingRecoveryContext:
    def __init__(self, review, preparation, creation):
        require(
            type(review) is AcknowledgedBindingRecoveryReview and review._protocol == (preparation, creation),
            "binding_recovery_original_protocol",
        )
        self.review, self.preparation, self.creation = review, preparation, creation
        self._original = review, preparation, creation
        self.acknowledgment = self._original_acknowledgment = BindingSecretAcknowledgment(review, creation)
        self.current()

    @custody_check
    def current(self):
        require(
            (self.review, self.preparation, self.creation) == self._original
            and type(self.acknowledgment) is BindingSecretAcknowledgment
            and self.acknowledgment is self._original_acknowledgment
            and self.acknowledgment.creation is self.creation,
            "binding_recovery_context_changed",
        )
        # The concrete acknowledgment revalidates this exact review first, then
        # the original creation and response. Do not traverse the same complete
        # custody twice; a new call still performs the full check again.
        self.acknowledgment.current()

    def inspect_helper(self, pod, secret):
        """Check supplied full snapshots; the caller owns fresh native provenance."""
        self.current()
        report = review_failed_successor_holder(self.acknowledgment, pod, secret)
        retained = AcknowledgedSuccessorReplacement(
            self.acknowledgment, pod, secret, writer_preparation=self.preparation, existing_only=True
        )
        retained.current()
        self.current()
        return {
            **report,
            "complete_coordinator_checked": True,
            "existing_only_review": True,
            "retained_helper_scope_sha256": retained.scope,
            "retained_helper_review": deepcopy(retained.review),
            "execution_ready": False,
            "startup_deadline_restored": False,
        }


@contextmanager
def review_binding_recovery(runtime, ledger, manifest_sha256, *, preparation, creation):
    """Borrow original protocol owners and lock the child/remaining history."""
    from platform_core.holder_creation import HolderCreationJournal
    from platform_core.writer_binding_successor import BindingPreparationSuccessor

    require(
        type(preparation) is BindingPreparationSuccessor and isinstance(creation, HolderCreationJournal),
        "binding_recovery_original_protocol",
    )
    with AcknowledgedBindingRecoveryReview(
        runtime,
        ledger,
        manifest_sha256,
        preparation=preparation,
        creation=creation,
        clock=preparation.catalog.clock,
    ) as review:
        context = BindingRecoveryContext(review, preparation, creation)
        try:
            yield context
        finally:
            context.current()
