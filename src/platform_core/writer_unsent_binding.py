"""Trusted composition after a consumed, unsent binding attempt; no live CLI."""

import json
import threading
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
from platform_core.writer_binding_delivery import BindingPublisherDelivery
from platform_core.writer_binding_successor import BindingPreparationSuccessor
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID
from platform_core.writer_delivery_recovery import _RetainedParent
from platform_core.writer_exchange import _canonical
from platform_core.writer_profile_fetch import FetchGrant
from platform_core.writer_unsent_recovery import UnsentBindingRecoveryReview


class UnsentBindingRecovery:
    def __init__(self, review, preparation, custody):
        require(
            type(review) is UnsentBindingRecoveryReview
            and type(preparation) is BindingPreparationSuccessor
            and type(custody) is UnstartedPodCustody
            and review.preparation is preparation,
            "unsent_binding_original_components",
        )
        self.review, self.preparation, self.custody = review, preparation, custody
        self._original = review, preparation, custody
        self.plan = review.plan()
        self.scope = self._scope = checksum({"manifest_sha256": review.digest, "plan": self.plan})
        self._handoff = self._original_handoff = None
        self._delivery = self._original_delivery = None
        self.current()
        custody.observe()

    def current(self):
        require(
            (self.review, self.preparation, self.custody) == self._original
            and self._handoff is self._original_handoff
            and self._delivery is self._original_delivery
            and self.scope
            == self._scope
            == checksum({"manifest_sha256": self.review.digest, "plan": self.plan}),
            "unsent_binding_components_changed",
        )
        preparation, custody = self.preparation, self.custody
        if self._delivery is not None:
            delivery = self._delivery
            require(
                delivery.recovery is self
                and delivery.create is True
                and delivery.used
                and not delivery.closed
                and delivery.fd is not None
                and delivery.parent_fd is not None
                and delivery.failed_binding.fd is not None
                and delivery.directory == Path(self.plan["paths"]["delivery_successor_directory"]),
                "unsent_binding_delivery_lease_closed",
            )
        preparation.match_creation(custody.creation)
        custody.current()
        require(
            custody.creation.selection.root == self.review.runtime
            and custody.creation.plan.catalog is preparation.catalog
            and custody.creation.binding == self.review.scope["binding"]
            and custody.expected_record_hash == self.review.scope["helper"]["creation_record_sha256"]
            and custody.selected == self.review.scope["helper"]["original_selected"],
            "unsent_binding_original_custody",
        )
        if preparation._claim is None:
            self.review.current()
        else:
            handoff = self._handoff
            require(
                handoff is not None
                and handoff._phase in {"assembling", "ready", "sending", "released", "failed"}
                and handoff._thread == threading.get_ident()
                and handoff._operator is not None
                and handoff._operator.continuation is preparation
                and handoff._operator.pre_release is handoff
                and handoff._operator.sources is handoff.sources,
                "unsent_binding_owned_operator",
            )
            self.review._current(owned_preparation=preparation)

    def match(self, preparation, creation):
        self.current()
        require(
            preparation is self.preparation and creation is self.custody.creation,
            "unsent_binding_original_preparation",
        )
        require(self._delivery is not None, "unsent_binding_active_delivery_required")
        self._delivery._read()

    def bind_delivery(self, delivery):
        self.current()
        require(
            type(delivery) is RecoveredBindingPublisherDelivery
            and delivery.recovery is self
            and delivery.create is True
            and delivery.used
            and not delivery.closed
            and delivery.fd is not None
            and self._delivery is None,
            "unsent_binding_original_delivery_lease",
        )
        delivery._parent_guard()
        self._delivery = self._original_delivery = delivery

    def match_sources(self, sources):
        self.match(self.preparation, self.custody.creation)
        row = self._delivery._read()
        require(
            set(row["steps"]) == {"secret", "dispatch"}
            and all(step["state"] == "checked" for step in row["steps"].values()),
            "unsent_binding_delivery_not_ready",
        )
        run_id = row["steps"]["dispatch"]["response"]["workflow_run_id"]
        require(
            sources.publisher_holder.binding == self.preparation.binding
            and sources.publisher_holder.guard == self.preparation.catalog.guard
            and sources.publisher_holder.selected["context"]
            == {"source": self._delivery.scope["source"], "run_id": str(run_id), "attempt": "1"},
            "unsent_binding_publisher_context_changed",
        )
        grant = FetchGrant(_canonical(row["grant"]), clock=self.preparation.catalog.clock)
        require(grant["nonce"] == row["nonce"], "unsent_binding_delivery_nonce_changed")
        sources.publisher_holder.collect()

    def bind_handoff(self, handoff):
        from platform_core.writer_secret_release import PreparedSecretRelease

        self.current()
        require(
            type(handoff) is PreparedSecretRelease
            and self._handoff is None
            and handoff.preparation is self.preparation
            and handoff.creation is self.custody.creation
            and type(handoff.successor) is UnsentBindingSecretReservation
            and handoff.successor.recovery is self,
            "unsent_binding_original_handoff",
        )
        self._handoff = self._original_handoff = handoff


class UnsentBindingSecretReservation(UnstartedSecretReservation):
    def __init__(self, recovery, body_sha256):
        require(type(recovery) is UnsentBindingRecovery, "unsent_binding_recovery_required")
        recovery.match(recovery.preparation, recovery.custody.creation)
        self.recovery = self._original_recovery = recovery
        super().__init__(recovery.custody, body_sha256)
        self.directory = Path(recovery.plan["paths"]["secret_successor_directory"])
        self._directory = self.directory
        self.scope = self._scope = checksum(self._selection())

    def _selection(self):
        return {
            **super()._selection(),
            "unsent_parent_sha256": self.recovery.plan["reservation_sha256"],
            "recovery_scope_sha256": self.recovery.scope,
        }

    def reserve(self):
        self.recovery.match(self.recovery.preparation, self.recovery.custody.creation)
        require(self.recovery is self._original_recovery, "unsent_binding_recovery_changed")
        return super().reserve()

    def _read(self):
        require(self.recovery is self._original_recovery, "unsent_binding_recovery_changed")
        self.recovery.current()
        return super()._read()

    def bind(self, handoff):
        super().bind(handoff)
        self.recovery.bind_handoff(handoff)


class RecoveredBindingPublisherDelivery(BindingPublisherDelivery):
    def __init__(self, *args, recovery, **kwargs):
        require(type(recovery) is UnsentBindingRecovery, "unsent_binding_recovery_required")
        recovery.current()
        require(
            kwargs.get("writer_preparation") is recovery.preparation
            and kwargs.get("original_creation") is recovery.custody.creation
            and kwargs.get("unstarted_custody") is recovery.custody,
            "unsent_binding_delivery_components",
        )
        self.recovery = self._original_recovery = recovery
        self.failed_binding = None
        super().__init__(*args, **kwargs)
        self.failed_binding = _RetainedParent(
            Path(recovery.review.scope["delivery_directory"]), recovery.plan["failed_delivery_sha256"]
        )
        self._original_failed_binding = self.failed_binding
        self.scope.update(
            failed_binding_parent_sha256=recovery.plan["failed_delivery_sha256"],
            unsent_binding_recovery_scope=recovery.scope,
        )
        self.scope_hash = checksum(self.scope)

    def _parent_guard(self):
        super()._parent_guard()
        require(
            self.recovery is self._original_recovery
            and self.failed_binding is self._original_failed_binding
            and self.scope["unsent_binding_recovery_scope"] == self.recovery.scope
            and self.scope["failed_binding_parent_sha256"] == self.failed_binding.pinned.digest,
            "unsent_binding_delivery_changed",
        )
        self.recovery.current()
        self.failed_binding.guard(self.creation)

    def _prepare_parents(self):
        self.failed_binding.open()
        super()._prepare_parents()

    def __enter__(self):
        value = super().__enter__()
        try:
            if self.create:
                self.recovery.bind_delivery(self)
            return value
        except BaseException:
            self.close()
            raise

    def _source(self):
        super()._source()
        self._parent_guard()
        row = self.failed_binding.record
        run_id = row["steps"]["dispatch"]["response"]["workflow_run_id"]
        run = json.loads(
            self.github._run(
                [
                    "api",
                    "--method",
                    "GET",
                    f"repos/{REPOSITORY}/actions/runs/{run_id}",
                    "--hostname",
                    "github.com",
                ]
            )
        )
        require(
            run.get("id") == run_id
            and type(run.get("run_attempt")) is int
            and run["run_attempt"] == 1
            and run.get("status") == "completed"
            and run.get("conclusion") == "failure"
            and run.get("head_sha") == row["scope"]["source"]
            and run.get("head_branch") == "main"
            and run.get("event") == "workflow_dispatch"
            and run.get("path") == ".github/workflows/writer-probes.yml"
            and run.get("workflow_id") == self.recovery.review.scope["workflow_id"]
            and run.get("repository", {}).get("id") == REPOSITORY_ID,
            "unsent_binding_parent_run_not_failed",
        )
        self._parent_guard()

    def _directory_path(self, binding):
        self._parent_guard()
        require(binding == self.creation.binding, "unsent_binding_delivery_scope")
        return Path(self.recovery.plan["paths"]["delivery_successor_directory"])

    def _read(self):
        row = super()._read()
        require(row["nonce"] != self.failed_binding.record["nonce"], "unsent_binding_nonce_reused")
        return row

    def _validate_run_id(self, run):
        super()._validate_run_id(run)
        require(
            run != self.failed_binding.record["steps"]["dispatch"]["response"]["workflow_run_id"],
            "unsent_binding_run_reply_reused",
        )

    def _branch_report(self, report):
        report = super()._branch_report(report)
        report["unsent_binding_ancestry"] = {
            "failed_binding_sha256": self.failed_binding.pinned.digest,
            "failed_binding_run_id": self.failed_binding.record["steps"]["dispatch"]["response"][
                "workflow_run_id"
            ],
            "recovery_scope_sha256": self.recovery.scope,
        }
        return report

    def close(self):
        try:
            super().close()
        finally:
            if self.failed_binding is not None:
                self.failed_binding.close()
