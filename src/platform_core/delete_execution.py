"""Deletion evidence and notification clients; external removal belongs to a reviewed operator executor."""

import json
from datetime import timedelta

from temporalio.client import WorkflowExecutionStatus

from platform_core.workflow_catalog import WorkflowCatalog

STEPS = (
    "writers_fenced",
    "git_retired",
    "application_removed",
    "route_removed",
    "registry_removed",
    "identities_removed",
    "absence_verified",
)
CHECKS = {
    "writers_fenced": ("publication_runs_closed", "publisher_access_fenced", "no_unresolved_catalog_writers"),
    "git_retired": ("expected_ref_retired", "git_history_retained"),
    "application_removed": ("application_absent", "workload_absent", "service_absent", "binding_absent"),
    "route_removed": ("load_balancer_absent", "target_group_absent", "route_state_empty"),
    "registry_removed": ("repository_absent", "service_state_empty", "images_reconciled"),
    "identities_removed": (
        "publisher_absent",
        "runner_absent",
        "association_absent",
        "runner_jobs_absent",
        "admission_absent",
        "identity_states_empty",
    ),
    "absence_verified": (
        "fresh_full_inventory_matches",
        "history_and_backups_retained",
        "shared_environment_retained",
    ),
}


def deletion_plan(service, generation, previous, provision, ownership, evidence_mode="aws"):
    if evidence_mode not in {"aws", "synthetic"}:
        raise ValueError("Unsupported deletion evidence mode")
    return {
        "schema": 1,
        "service_id": str(service),
        "generation": generation,
        "previous_operation_id": str(previous),
        "provisioning_operation_id": str(provision),
        "ownership": ownership,
        "retention": "preserve-catalog-history-and-state",
        "evidence_mode": evidence_mode,
        "steps": list(STEPS),
    }


class DeleteCatalog(WorkflowCatalog):
    def action(self, ref, action):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.delete_worker_action(%s,%s,%s,%s,%s,%s)",
                (
                    ref.operation.operation_id,
                    ref.operation.generation,
                    ref.operation.workflow_id,
                    ref.run_id,
                    ref.namespace,
                    action,
                ),
            ).fetchone()[0]


class DeleteVerifier(WorkflowCatalog):
    def admit(self, operation, action, plan_hash, proof):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.admit_delete_step(%s,%s,%s,%s::jsonb)",
                (operation, action, plan_hash, json.dumps(proof)),
            ).fetchone()[0]

    def notices(self, namespace, observation=None):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.delete_notice_action(%s,%s,%s)",
                ("pending" if observation is None else "ack", namespace, observation),
            ).fetchone()[0]


async def notify_deletions(catalog, client, database, namespace, after_signal=None):
    count = 0
    for row in catalog.notices(namespace):
        if row["namespace"] != namespace:
            raise RuntimeError("deletion_notification_namespace_mismatch")
        handle = client.get_workflow_handle(row["workflow_id"], run_id=row["run_id"])
        description = await handle.describe(rpc_timeout=timedelta(seconds=3))
        memo = {
            "operation_id": row["operation_id"],
            "generation": row["generation"],
            "catalog": database,
            "protocol": "service-delete-aws-v1",
        }
        if (
            description.workflow_type != "AwsServiceDeleteWorkflowV1"
            or description.run_id != row["run_id"]
            or await description.memo() != memo
        ):
            raise RuntimeError("deletion_notification_binding_mismatch")
        if description.status == WorkflowExecutionStatus.RUNNING:
            await handle.signal("deletion_verified", rpc_timeout=timedelta(seconds=3))
            if after_signal is not None:
                await after_signal(row)
        elif description.status != WorkflowExecutionStatus.COMPLETED or row["operation_state"] != "succeeded":
            raise RuntimeError("deletion_workflow_closed_before_catalog_result")
        catalog.notices(namespace, row["observation_id"])
        count += 1
    return count
