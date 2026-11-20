"""Separate replacement review for a Secret acknowledged in a successor journal."""

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_creation import HolderReplacementReview
from platform_core.writer_preparation_continuation import OriginalPreparationContinuation
from platform_core.writer_prepared_recovery import PreparedStartupRecovery
from platform_core.writer_successor_secret_review import (
    SuccessorSecretAcknowledgment,
    review_failed_successor_holder,
)


class AcknowledgedSuccessorReplacement(HolderReplacementReview):
    def __init__(self, acknowledgment, pod, secret, *, writer_preparation, existing_only=False):
        from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
        from platform_core.writer_binding_recovery import BindingSecretAcknowledgment

        binding_successor = (
            type(acknowledgment) is BindingSecretAcknowledgment
            and type(writer_preparation) is AcknowledgedPreparationSuccessor
            and writer_preparation.create is True
            and writer_preparation.context.acknowledgment is acknowledgment
        )
        require(
            type(acknowledgment) in {SuccessorSecretAcknowledgment, BindingSecretAcknowledgment}
            and (
                type(acknowledgment) is SuccessorSecretAcknowledgment
                or existing_only is True
                or binding_successor
            )
            and type(existing_only) is bool
            and isinstance(writer_preparation, OriginalPreparationContinuation)
            and (
                existing_only
                or type(writer_preparation) is PreparedStartupRecovery
                and writer_preparation.create is True
                or binding_successor
            ),
            "acknowledged_replacement_original_components",
        )
        review_failed_successor_holder(acknowledgment, pod, secret)
        parent = acknowledgment.creation
        writer_preparation.match(parent.selection, parent.plan.catalog, parent.binding)
        if not existing_only and parent.replacement is not None:
            require(
                writer_preparation.retained_preparation.retained_preparation
                is parent.replacement.writer_preparation,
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
            "pod": object_pin(pod, "Pod", parent.plan.name, parent.plan.namespace),
            "secret": acknowledgment.current(),
            "depth": self.depth,
            "termination": {
                k: pod["status"]["containerStatuses"][0]["state"]["terminated"].get(k)
                for k in ("exitCode", "reason", "startedAt", "finishedAt")
            },
            "writer_preparation_scope": writer_preparation.scope,
            "successor_ack_scope_sha256": self._ack_scope,
            "successor_ack_record_sha256": self._ack_hash,
        }
        self.scope = self._scope = checksum(self.review)
        self.current()
        if not existing_only:
            self.unprogressed()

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
