"""One separate local coordinator after an acknowledged, consumed attempt.

Entering only reviews retained custody and unowned native fences. Initialization
still consumes the original one-use claim protocol; this is not live approval,
holder retirement permission or authority to reconstruct old sessions.
"""

from contextlib import ExitStack

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
from platform_core.writer_binding_recovery import BindingRecoveryContext
from platform_core.writer_bootstrap import JOURNALS, LOCKS
from platform_core.writer_preparation_continuation import RECEIPT
from platform_core.writer_unused_successor import UnusedPreparationSuccessor


class AcknowledgedPreparationSuccessor(UnusedPreparationSuccessor):
    _HELPER_FIELDS = (
        "acknowledgment",
        "_acknowledgment",
        "_ack_scope",
        "_ack_hash",
        "existing_only",
        "_original_existing_only",
        "writer_preparation",
        "_original_writer_preparation",
        "parent",
        "_parent",
        "parent_sha256",
        "depth",
        "scope",
        "_scope",
    )

    def __init__(self, context, retained_helper, *, create=True, stopped_review=None):
        from platform_core.writer_stopped_preparation import StoppedPreparationReview

        require(
            type(context) is BindingRecoveryContext
            and type(retained_helper) is AcknowledgedSuccessorReplacement
            and type(create) is bool
            and (stopped_review is None or type(stopped_review) is StoppedPreparationReview and not create),
            "acknowledged_successor_concrete_context",
        )
        context.current()
        retained_helper.current()
        require(
            retained_helper.existing_only is True
            and retained_helper.acknowledgment is context.acknowledgment
            and retained_helper.parent is context.creation
            and retained_helper.writer_preparation is context.preparation,
            "acknowledged_successor_original_helper",
        )
        self.context = self._original_context = context
        self.stopped_review = self._original_stopped_review = stopped_review
        self.retained_helper = self._original_retained_helper = retained_helper
        self._helper_selection = self._helper_components()
        self._delivery = self._original_delivery = None
        parent = context.preparation
        parent._complete_child()
        require(parent._claim is not None, "acknowledged_successor_consumed_parent")
        files = JOURNALS | LOCKS | {RECEIPT}
        child_hashes = {name: context.review._pins[parent.directory / name]["sha256"] for name in files}
        super().__init__(
            parent.resources,
            parent.hashes,
            child_hashes,
            parent._claim.digest,
            create=create,
            mount_review=parent.parent_mount_review,
        )
        self.directory = (
            self.selection.root
            / ".local/cloud/writer-acknowledged-binding-successors"
            / checksum(self.binding)
            / self.parent_claim_hash
        )
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())
        if stopped_review is not None:
            self._match_stopped_review()

    def _match_stopped_review(self):
        review = self.stopped_review
        review.current()
        require(
            not self.create
            and self.selection.root == review.runtime
            and self.binding == review.binding
            and str(self.directory) == review.manifest["directories"]["coordinator"]["path"]
            and str(self.claim_path) == review.manifest["files"]["coordinator_claim"]["path"]
            and self.scope == review._json("coordinator_receipt")["scope_sha256"],
            "acknowledged_successor_stopped_review_changed",
        )

    def _scope(self):
        return {
            **super()._scope(),
            "acknowledged_manifest_sha256": self.context.review.digest,
            "acknowledged_scope_sha256": self.context.review.review["scope_sha256"],
            "acknowledgment_scope_sha256": self.context.acknowledgment.scope,
            "retained_helper_scope_sha256": self.retained_helper.scope,
        }

    def _components(self):
        require(
            self.context is self._original_context
            and self.stopped_review is self._original_stopped_review
            and self.retained_helper is self._original_retained_helper
            and self._delivery is self._original_delivery
            and self._helper_components() == self._helper_selection,
            "acknowledged_successor_context_changed",
        )
        super()._components()

    def _retained_current(self):
        # This revalidates the original creation, acknowledgment, every pin and
        # held lock. The helper's static selection is checked in _components;
        # traversing the same acknowledgment again adds no new observation.
        self.context.current()

    def _helper_components(self):
        return (
            *(
                (type(value), value)
                for field in self._HELPER_FIELDS
                for value in (getattr(self.retained_helper, field),)
            ),
            checksum(self.retained_helper.review),
        )

    def match_creation(self, creation):
        from platform_core.holder_creation import HolderCreationJournal

        self.current()
        require(
            type(creation) is HolderCreationJournal
            and creation.fd is not None
            and self.create is True
            and type(creation.replacement) is AcknowledgedSuccessorReplacement
            and creation.replacement.existing_only is False
            and creation.replacement.writer_preparation is self
            and creation.replacement.parent is self.context.creation
            and creation.replacement.acknowledgment is self.context.acknowledgment,
            "acknowledged_successor_original_creation",
        )
        self.match(creation.selection, creation.plan.catalog, creation.binding)
        creation._read()

    def bind_delivery(self, delivery):
        from platform_core.writer_acknowledged_delivery import AcknowledgedPublisherDelivery

        self.unprogressed()
        require(
            self._delivery is None
            and type(delivery) is AcknowledgedPublisherDelivery
            and delivery.preparation is self
            and delivery.create is True,
            "acknowledged_successor_original_delivery",
        )
        delivery._current()
        self._delivery = self._original_delivery = delivery

    def match_sources(self, selection, catalog, sources):
        super().match_sources(selection, catalog, sources)
        delivery = self._delivery
        require(delivery is not None, "acknowledged_successor_active_delivery_required")
        delivery._current()
        row = delivery._read()
        require(
            row["steps"].get("secret", {}).get("state") == "checked"
            and row["steps"].get("dispatch", {}).get("state") == "checked",
            "acknowledged_successor_checked_dispatch_required",
        )
        selected = sources.publisher_holder.selected
        run = row["steps"]["dispatch"]["response"]["workflow_run_id"]
        require(
            selected["context"] == {"source": delivery.scope["source"], "run_id": str(run), "attempt": "1"}
            and selected["workflow_id"] == self.context.review.scope["workflow_id"],
            "acknowledged_successor_publisher_context_changed",
        )

    @property
    def retained_preparation(self):
        self.current()
        # The original owner may still be open after its completed initialization.
        # Its immutable consumed claim, not a changed create flag, fences replay.
        parent = self.context.preparation
        require(parent._claim is not None, "acknowledged_successor_consumed_parent")
        return parent

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._stack = ExitStack()
        try:
            self._components()
            parent = self.context.preparation
            self._retained_preparation = parent
            self._view = parent._view
            self._custody_check = self._original_custody_check = self._retained_current
            if not self.create:
                self._load_claim()
            self.current()
            if self.create:
                self.unprogressed()
                self._fresh_unowned_fences()
                self.current()
            else:
                if self.stopped_review is None:
                    self._complete_child()
                else:
                    self._match_stopped_review()
                    require(
                        self._claim.digest
                        == self.stopped_review.manifest["files"]["coordinator_claim"]["pin"]["sha256"],
                        "acknowledged_successor_stopped_claim_changed",
                    )
            return self
        except BaseException:
            self.close()
            raise
