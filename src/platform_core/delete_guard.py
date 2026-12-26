"""Fresh catalog-action and delayed deployment-writer checks before external deletion.

These reads do not prove credential revocation, Terraform exclusion or physical absence.
Collectors are trusted operator code, not an endpoint accepting user-supplied proof.
"""

import re
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID

from platform_core.delete_execution import STEPS
from platform_core.deletion_inventory import object_pin, require
from platform_core.local_manifests import service_name
from platform_core.workflow_models import ActivityRef, OperationRef

BINDING_KEYS = {
    "operation_id",
    "service_id",
    "generation",
    "plan_sha256",
    "action_id",
    "step",
    "workflow_id",
    "run_id",
    "namespace",
    "evidence_mode",
}


def canonical_uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def validate_binding(binding):
    require(isinstance(binding, dict) and set(binding) == BINDING_KEYS, "delete_guard_binding_shape")
    require(
        all(canonical_uuid(binding[k]) for k in ("operation_id", "service_id", "action_id", "run_id"))
        and type(binding["generation"]) is int
        and binding["generation"] > 1
        and isinstance(binding["plan_sha256"], str)
        and re.fullmatch(r"[0-9a-f]{64}", binding["plan_sha256"])
        and binding["step"] in STEPS
        and binding["evidence_mode"] in {"aws", "synthetic"}
        and isinstance(binding["workflow_id"], str)
        and bool(binding["workflow_id"])
        and isinstance(binding["namespace"], str)
        and bool(binding["namespace"]),
        "delete_guard_binding_identity",
    )


def action_binding(execution, action, ref):
    """Select an existing reserved action; never reserve or convert one here."""
    result = {
        "operation_id": str(ref.operation.operation_id),
        "service_id": execution["service_id"],
        "generation": ref.operation.generation,
        "plan_sha256": execution["plan_sha256"],
        "action_id": action["id"],
        "step": action["step"],
        "workflow_id": ref.operation.workflow_id,
        "run_id": ref.run_id,
        "namespace": ref.namespace,
        "evidence_mode": execution["plan"]["evidence_mode"],
    }
    validate_binding(result)
    plan = execution["plan"]
    require(
        execution["operation_id"] == action["operation_id"] == result["operation_id"]
        and execution["generation"] == plan["generation"] == result["generation"]
        and type(plan["schema"]) is int
        and plan["schema"] == 1
        and plan["retention"] == "preserve-catalog-history-and-state"
        and execution["previous_operation_id"] == plan["previous_operation_id"]
        and execution["provisioning_operation_id"] == plan["provisioning_operation_id"]
        and all(canonical_uuid(execution[k]) for k in ("previous_operation_id", "provisioning_operation_id"))
        and plan["service_id"] == result["service_id"]
        and execution["workflow_namespace"] == result["namespace"]
        and execution["task_queue"] == "delete-" + UUID(result["service_id"]).hex
        and action["run_id"] == result["run_id"]
        and type(action["ordinal"]) is int
        and action["ordinal"] == STEPS.index(result["step"]) + 1
        and plan["steps"] == list(STEPS),
        "delete_guard_reserved_action_mismatch",
    )
    return result


def fresh(timestamp, now):
    try:
        observed = datetime.fromisoformat(timestamp)
        valid = (
            observed.tzinfo is not None
            and now.tzinfo is not None
            and timedelta(seconds=-5) <= now - observed <= timedelta(seconds=30)
        )
    except TypeError, ValueError:
        valid = False
    require(valid, "delete_guard_stale_observation")


def validate_snapshot(binding, snapshot, now=None):
    now = now or datetime.now(UTC)
    validate_binding(binding)
    require(
        isinstance(snapshot, dict)
        and {
            "operation",
            "service",
            "execution",
            "action",
            "predecessors",
            "git_writes",
            "application_writes",
        }.issubset(snapshot)
        and snapshot.get("complete") is True
        and snapshot.get("binding") == binding,
        "delete_guard_incomplete_or_foreign_snapshot",
    )
    fresh(snapshot.get("observed_at"), now)
    request, service = snapshot["operation"], snapshot["service"]
    require(
        request["id"] == binding["operation_id"]
        and request["service_id"] == service["id"] == binding["service_id"]
        and type(service["generation"]) is int
        and service["generation"] == request["generation"] == binding["generation"]
        and service["desired_state"] == "absent"
        and request["kind"] == "delete"
        and request["state"] == "running"
        and request["workflow_namespace"] == binding["namespace"],
        "delete_guard_current_intent_or_run_changed",
    )
    ref = ActivityRef(
        OperationRef(request["id"], request["generation"], request["workflow_id"]),
        request["workflow_run_id"],
        request["workflow_namespace"],
    )
    require(
        action_binding(snapshot["execution"], snapshot["action"], ref) == binding,
        "delete_guard_current_action_changed",
    )
    predecessors = snapshot["predecessors"]
    require(
        isinstance(predecessors, list)
        and all(
            isinstance(p, dict) and {"ordinal", "run_id", "observations"}.issubset(p) for p in predecessors
        )
        and [p["ordinal"] for p in predecessors] == list(range(1, snapshot["action"]["ordinal"]))
        and all(
            p["run_id"] == binding["run_id"] and type(p["observations"]) is int and p["observations"] > 0
            for p in predecessors
        ),
        "delete_guard_predecessor_unproven",
    )
    for rows, states, identity in (
        (snapshot["git_writes"], {"published", "conflicted"}, "operation_id"),
        (snapshot["application_writes"], {"applied", "conflicted"}, "id"),
    ):
        require(
            isinstance(rows, list)
            and all(
                isinstance(r, dict)
                and {identity, "operation_id", "service_id", "generation", "state", "resolved_at"}.issubset(r)
                for r in rows
            )
            and len({r[identity] for r in rows}) == len(rows),
            "delete_guard_duplicate_writer",
        )
        require(
            all(
                r["service_id"] == binding["service_id"]
                and type(r["generation"]) is int
                and 0 < r["generation"] < binding["generation"]
                and r["state"] in states
                and bool(r["resolved_at"])
                for r in rows
            ),
            "delete_guard_writer_unresolved_or_foreign",
        )
    return deepcopy(binding)


def deployment_writer_preconditions(binding, snapshot, selected, physical, now=None):
    """Fence old exact-parent pushes and old UID/version patches, not every cloud writer."""
    now = now or datetime.now(UTC)
    validate_snapshot(binding, snapshot, now)
    require(binding["step"] == "writers_fenced", "delete_guard_wrong_writer_step")
    fresh(physical.get("observed_at"), now)
    ownership = snapshot["execution"]["plan"]["ownership"]
    head = physical["head"]
    require(
        physical["branch"] == selected["branch"] == ownership["branch"]
        and head == selected["head"]
        and isinstance(head, str)
        and re.fullmatch(r"[0-9a-f]{40}", head)
        and head != "0" * 40,
        "delete_guard_git_selection_changed",
    )
    pin = selected["application"]
    require(
        pin["kind"] == "Application"
        and pin["namespace"] == "argocd"
        and pin["name"] == service_name(binding["service_id"])
        and pin["uid"] == ownership["application_uid"],
        "delete_guard_application_selection_changed",
    )
    current = physical["application"]
    require(
        object_pin(current, pin["kind"], pin["name"], pin["namespace"], pin["uid"]) == pin,
        "delete_guard_application_changed",
    )
    require(current.get("apiVersion") == "argoproj.io/v1alpha1", "delete_guard_application_api")
    version = current["metadata"]["resourceVersion"]
    require(isinstance(version, str) and 1 <= len(version) <= 256, "delete_guard_application_version")
    previous = snapshot["execution"]["previous_operation_id"]
    require(
        any(r["operation_id"] == previous and r["state"] == "published" for r in snapshot["git_writes"])
        and any(
            r["operation_id"] == previous and r["state"] == "applied" for r in snapshot["application_writes"]
        ),
        "delete_guard_previous_delivery_missing",
    )
    require(
        all(
            r["branch"] == selected["branch"]
            and isinstance(r["expected_commit"], str)
            and re.fullmatch(r"[0-9a-f]{40}", r["expected_commit"])
            and r["expected_commit"] != head
            for r in snapshot["git_writes"]
        ),
        "delete_guard_old_git_lease_still_usable",
    )
    require(
        all(
            isinstance(r["expected_version"], str)
            and bool(r["expected_version"])
            and r["expected_version"] != version
            for r in snapshot["application_writes"]
        ),
        "delete_guard_old_application_version_still_usable",
    )
    return {
        "binding": deepcopy(binding),
        "observed_at": now.isoformat(),
        "git_head": head,
        "application_uid": pin["uid"],
        "application_resource_version": version,
        "settled_git_writes": len(snapshot["git_writes"]),
        "settled_application_writes": len(snapshot["application_writes"]),
        "checks": {
            "catalog_writers_settled": True,
            "old_git_leases_fenced": True,
            "old_application_versions_fenced": True,
        },
    }


class DeleteGuardCatalog:
    """Owner-only transactional read using existing locks; the locks end on return.

    No action/proof is reserved or admitted. This is not a lease over cloud effects.
    """

    def __init__(self, pool):
        self.pool = pool

    def snapshot(self, binding):
        validate_binding(binding)
        with self.pool.connection() as c, c.transaction():
            execution = c.execute(
                "SELECT to_jsonb(catalog.lock_current_deletion(%s))", (binding["operation_id"],)
            ).fetchone()[0]
            operation = c.execute(
                "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (binding["operation_id"],)
            ).fetchone()[0]
            row = c.execute(
                "SELECT to_jsonb(a) FROM catalog.delete_actions a WHERE id=%s AND operation_id=%s",
                (binding["action_id"], binding["operation_id"]),
            ).fetchone()
            require(row is not None, "delete_guard_action_missing")
            action = row[0]
            service = c.execute(
                "SELECT to_jsonb(s) FROM catalog.services s WHERE id=%s", (binding["service_id"],)
            ).fetchone()
            require(service is not None, "delete_guard_service_missing")
            git = c.execute(
                "SELECT coalesce(jsonb_agg(to_jsonb(g) ORDER BY g.generation),'[]'::jsonb) FROM catalog.git_publications g WHERE service_id=%s",
                (binding["service_id"],),
            ).fetchone()[0]
            apps = c.execute(
                "SELECT coalesce(jsonb_agg(to_jsonb(w)||jsonb_build_object('generation',o.generation) ORDER BY o.generation,w.id),'[]'::jsonb) FROM catalog.application_writes w JOIN catalog.operations o ON o.id=w.operation_id WHERE w.service_id=%s",
                (binding["service_id"],),
            ).fetchone()[0]
            runners = c.execute(
                "SELECT coalesce(jsonb_agg(to_jsonb(r) ORDER BY r.generation),'[]'::jsonb) FROM catalog.runner_selections r WHERE service_id=%s",
                (binding["service_id"],),
            ).fetchone()[0]
            builds = c.execute(
                "SELECT coalesce(jsonb_agg(to_jsonb(b)||jsonb_build_object('operation_kind',o.kind,'operation_state',o.state,'version_of',o.request->>'version_of') ORDER BY b.generation),'[]'::jsonb) FROM catalog.build_requests b JOIN catalog.operations o ON o.id=b.operation_id WHERE b.service_id=%s",
                (binding["service_id"],),
            ).fetchone()[0]
            predecessors = c.execute(
                "SELECT coalesce(jsonb_agg(to_jsonb(p) ORDER BY p.ordinal),'[]'::jsonb) FROM (SELECT a.ordinal,a.run_id,count(v.id)::integer AS observations FROM catalog.delete_actions a LEFT JOIN catalog.delete_observations v ON v.action_id=a.id WHERE a.operation_id=%s AND a.ordinal<%s GROUP BY a.ordinal,a.run_id) p",
                (binding["operation_id"], action["ordinal"]),
            ).fetchone()[0]
            observed = c.execute("SELECT to_jsonb(clock_timestamp())").fetchone()[0]
            snapshot = {
                "complete": True,
                "binding": deepcopy(binding),
                "observed_at": observed,
                "execution": execution,
                "operation": operation,
                "action": action,
                "service": service[0],
                "git_writes": git,
                "application_writes": apps,
                "runner_selections": runners,
                "build_requests": builds,
                "predecessors": predecessors,
            }
            validate_snapshot(binding, snapshot)
        return snapshot
