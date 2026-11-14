"""Distinct delivery after the failed branch of an unused journal.

Both branch ancestors stay locked and unchanged. Their grants, nonces and
workflow replies are never reused. No uploaded path or live CLI is accepted.
"""

import hashlib
import json
import re

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.writer_binding_successor import BindingPreparationSuccessor
from platform_core.writer_context import REPOSITORY
from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery, _RetainedParent
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import _stamp
from platform_core.writer_partial_successor_review import _hash
from platform_core.writer_profile_fetch import FetchGrant


class BindingPublisherDelivery(RecoveredPublisherDelivery):
    def __init__(self, *args, unstarted_custody, unissued_sha256, failed_branch_sha256, **kwargs):
        require(
            type(unstarted_custody) is UnstartedPodCustody
            and _hash(unissued_sha256)
            and _hash(failed_branch_sha256),
            "publisher_binding_original_custody",
        )
        self.custody = self._original_custody = unstarted_custody
        self._custody_scope = unstarted_custody.scope
        unstarted_custody.current()
        super().__init__(*args, **kwargs)
        require(
            type(self.writer_preparation) is BindingPreparationSuccessor
            and self.creation is unstarted_custody.creation,
            "publisher_binding_original_preparation",
        )
        self.writer_preparation.match_creation(self.creation)
        root = self.selection.root / ".local/cloud"
        key = checksum(self.creation.binding)
        unused_directory = (
            root / "writer-delivery-continuations" / key / self.recovery_chain[-1]
            if self.recovery_chain
            else root / "writer-delivery-recovery" / key
        )
        self.unissued = _RetainedParent(unused_directory, unissued_sha256)
        self.failed_branch = _RetainedParent(
            root / "writer-delivery-unissued-successors" / key / unissued_sha256,
            failed_branch_sha256,
        )
        self._branch_components = self.unissued, self.failed_branch, unissued_sha256, failed_branch_sha256
        self.scope.update(
            unissued_parent_sha256=unissued_sha256, failed_unissued_branch_sha256=failed_branch_sha256
        )
        self.scope_hash = checksum(self.scope)

    def _parent_guard(self):
        super()._parent_guard()
        unused, failed, unused_digest, failed_digest = self._branch_components
        require(
            self.custody is self._original_custody
            and self.custody.scope == self._custody_scope
            and self.custody.creation is self.creation
            and self.unissued is unused
            and self.failed_branch is failed
            and unused.pinned.digest == self.scope["unissued_parent_sha256"] == unused_digest
            and failed.pinned.digest == self.scope["failed_unissued_branch_sha256"] == failed_digest,
            "publisher_binding_branch_changed",
        )
        self.custody.current()
        self.writer_preparation.match_creation(self.creation)
        unused.guard(self.creation)
        failed.guard(self.creation)
        base_scope = {
            "bucket",
            "owner",
            "source",
            "endpoint",
            "ca_pem",
            "recovery_parent_sha256",
            "writer_preparation_scope",
        }
        for row, keys in (
            (unused.record, base_scope),
            (failed.record, base_scope | {"unissued_parent_sha256"}),
        ):
            require(
                type(row) is dict
                and set(row) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
                and type(row["schema"]) is int
                and row["schema"] == 1
                and row["binding"] == self.creation.binding
                and canonical_uuid(row["nonce"])
                and type(row["scope"]) is dict
                and set(row["scope"]) == keys
                and row["scope"]["bucket"] == self.scope["bucket"]
                and row["scope"]["owner"] == self.scope["owner"]
                and row["scope"]["recovery_parent_sha256"] == self.scope["recovery_parent_sha256"]
                and row["scope"]["writer_preparation_scope"]
                == self.writer_preparation.retained_preparation.scope,
                "publisher_binding_branch_scope",
            )
        require(
            unused.record["grant"] is None and unused.record["steps"] == {},
            "publisher_binding_unused_progress",
        )
        require(
            failed.record["scope"]["unissued_parent_sha256"] == unused_digest,
            "publisher_binding_branch_parent",
        )
        self._failed_grant()

    def _failed_grant(self):
        row = self.failed_branch.record
        require(
            type(row["steps"]) is dict and set(row["steps"]) == {"secret", "dispatch"},
            "publisher_binding_failed_steps",
        )
        for step in row["steps"].values():
            require(
                type(step) is dict
                and set(step) == {"state", "request_sha256", "response"}
                and step["state"] == "checked"
                and _hash(step["request_sha256"]),
                "publisher_binding_failed_dispatch",
            )
        response = row["steps"]["dispatch"]["response"]
        require(
            type(response) is dict and set(response) == {"workflow_run_id", "run_url", "html_url"},
            "publisher_binding_failed_reply",
        )
        run = response["workflow_run_id"]
        require(
            type(run) is int
            and run > 0
            and row["steps"]["secret"]["response"] == {"acknowledged": True}
            and response["run_url"] == f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{run}"
            and response["html_url"] == f"https://github.com/{REPOSITORY}/actions/runs/{run}",
            "publisher_binding_failed_reply",
        )
        try:
            grant = FetchGrant(_canonical(row["grant"]), clock=lambda: _stamp(row["grant"]["created_at"]))
        except KeyError, TypeError, ValueError:
            raise Rejected("publisher_binding_failed_grant") from None
        require(
            grant.expires < self.catalog.clock()
            and grant["binding_sha256"] == checksum(self.creation.binding)
            and grant["nonce"] == row["nonce"]
            and grant["bucket"] == self.scope["bucket"]
            and grant["owner"] == self.scope["owner"],
            "publisher_binding_failed_grant",
        )
        scope = row["scope"]
        require(
            type(scope["source"]) is str
            and re.fullmatch("[a-f0-9]{40}", scope["source"])
            and type(scope["endpoint"]) is dict
            and type(scope["ca_pem"]) is str
            and grant["certificate_sha256"] == scope["endpoint"].get("certificate_sha256")
            and grant["ca_sha256"] == hashlib.sha256(scope["ca_pem"].encode()).hexdigest(),
            "publisher_binding_failed_profile_scope",
        )
        rows = (self.parent_record, *(p.record for p in self.extra))
        require(
            run not in {v["steps"]["dispatch"]["response"]["workflow_run_id"] for v in rows}
            and row["nonce"] not in {v["nonce"] for v in (*rows, self.unissued.record)},
            "publisher_binding_duplicate_history",
        )
        return run

    def _prepare_parents(self):
        self.unissued.open()
        self.failed_branch.open()
        super()._prepare_parents()

    def _source(self):
        super()._source()
        self._parent_guard()
        run = self._failed_grant()
        observed = json.loads(
            self.github._run(
                [
                    "api",
                    "--method",
                    "GET",
                    f"repos/{REPOSITORY}/actions/runs/{run}",
                    "--hostname",
                    "github.com",
                ]
            )
        )
        require(
            observed.get("id") == run
            and type(observed.get("run_attempt")) is int
            and observed.get("run_attempt") == 1
            and observed.get("status") == "completed"
            and observed.get("conclusion") == "failure"
            and observed.get("head_sha") == self.failed_branch.record["scope"]["source"]
            and observed.get("head_branch") == "main"
            and observed.get("event") == "workflow_dispatch"
            and observed.get("path") == ".github/workflows/writer-probes.yml",
            "publisher_binding_run_not_failed",
        )
        self._parent_guard()

    def _directory_path(self, binding):
        self._parent_guard()
        require(binding == self.creation.binding, "publisher_binding_original_binding")
        return (
            self.selection.root
            / ".local/cloud/writer-binding-deliveries"
            / checksum(binding)
            / self.failed_branch.pinned.digest
        )

    def _unstarted_original(self, record, plan):
        self.custody.observe()
        return record == self.creation._read() and plan.selected == self.custody.selected

    def _read(self):
        row = super()._read()
        ancestors = (
            self.parent_record,
            *(p.record for p in self.extra),
            self.unissued.record,
            self.failed_branch.record,
        )
        require(
            row["nonce"] not in {ancestor["nonce"] for ancestor in ancestors},
            "publisher_binding_nonce_reused",
        )
        return row

    def _branch_report(self, report):
        report["branch_ancestry"] = {
            "unissued_sha256": self.unissued.pinned.digest,
            "failed_branch_sha256": self.failed_branch.pinned.digest,
            "failed_run_id": self.failed_branch.record["steps"]["dispatch"]["response"]["workflow_run_id"],
        }
        return report

    def inspect_parents(self):
        return self._branch_report(super().inspect_parents())

    def inspect_retained_parents(self):
        return self._branch_report(super().inspect_retained_parents())

    def _validate_run_id(self, run):
        super()._validate_run_id(run)
        require(run != self._failed_grant(), "publisher_binding_run_reply_reused")

    def close(self):
        try:
            super().close()
        finally:
            self.failed_branch.close()
            self.unissued.close()
