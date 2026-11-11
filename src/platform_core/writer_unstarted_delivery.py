"""A distinct publishing attempt for the acknowledged, still-unstarted Pod."""

from platform_core.deletion_inventory import require
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery
from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor


class UnstartedPublisherDelivery(RecoveredPublisherDelivery):
    def __init__(self, *args, unstarted_custody, **kwargs):
        require(type(unstarted_custody) is UnstartedPodCustody, "publisher_unstarted_concrete_custody")
        self.custody = self._original_custody = unstarted_custody
        self._custody_scope = unstarted_custody.scope
        unstarted_custody.current()
        super().__init__(*args, **kwargs)
        require(
            type(self.writer_preparation) is UnstartedPreparationSuccessor
            and self.creation is unstarted_custody.creation
            and self.creation.replacement is not None
            and self.creation.replacement.writer_preparation is self.writer_preparation.retained_preparation,
            "publisher_unstarted_original_components",
        )

    def _parent_guard(self):
        super()._parent_guard()
        require(
            self.custody is self._original_custody
            and self.custody.scope == self._custody_scope
            and self.custody.creation is self.creation,
            "publisher_unstarted_custody_changed",
        )
        self.custody.current()

    def _unstarted_original(self, record, plan):
        # Only this separate, concrete path accepts a preserved unresolved send.
        # It creates a fresh publisher grant; no configuration sender is restored.
        self.custody.observe()
        return record == self.creation._read() and plan.selected == self.custody.selected
