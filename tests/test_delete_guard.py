"""Controlled observations: these tests do not establish a live cloud writer drain."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from platform_core.delete_execution import STEPS
from platform_core.delete_guard import (
    action_binding,
    deployment_writer_preconditions,
    validate_binding,
    validate_snapshot,
)
from platform_core.deletion_inventory import object_pin
from platform_core.local_manifests import service_name
from platform_core.runner_contract import Rejected
from platform_core.workflow_models import ActivityRef, OperationRef


@pytest.fixture
def case():
    sid, op, previous, run, action_id = [str(uuid4()) for _ in range(5)]
    now = datetime.now(UTC)
    ref = ActivityRef(OperationRef(op, 3, "original-workflow"), run, "original-namespace")
    provision = str(uuid4())
    app = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {
            "name": service_name(sid),
            "namespace": "argocd",
            "uid": "original-app",
            "resourceVersion": "22",
            "labels": {"owner": "original"},
        },
        "spec": {"source": {"targetRevision": "b" * 40}},
    }
    execution = {
        "operation_id": op,
        "service_id": sid,
        "generation": 3,
        "previous_operation_id": previous,
        "provisioning_operation_id": provision,
        "plan_sha256": "a" * 64,
        "workflow_namespace": ref.namespace,
        "task_queue": "delete-" + sid.replace("-", ""),
        "plan": {
            "schema": 1,
            "retention": "preserve-catalog-history-and-state",
            "previous_operation_id": previous,
            "provisioning_operation_id": provision,
            "service_id": sid,
            "generation": 3,
            "evidence_mode": "synthetic",
            "steps": list(STEPS),
            "ownership": {"application_uid": "original-app", "branch": "delivery-development"},
        },
    }
    action = {"id": action_id, "operation_id": op, "step": "writers_fenced", "ordinal": 1, "run_id": run}
    binding = action_binding(execution, action, ref)
    snapshot = {
        "complete": True,
        "binding": binding,
        "observed_at": now.isoformat(),
        "execution": execution,
        "action": action,
        "service": {"id": sid, "generation": 3, "desired_state": "absent"},
        "operation": {
            "id": op,
            "service_id": sid,
            "generation": 3,
            "kind": "delete",
            "state": "running",
            "workflow_id": ref.operation.workflow_id,
            "workflow_run_id": run,
            "workflow_namespace": ref.namespace,
        },
        "predecessors": [],
        "git_writes": [
            {
                "operation_id": previous,
                "service_id": sid,
                "generation": 2,
                "branch": "delivery-development",
                "expected_commit": "a" * 40,
                "candidate_commit": "b" * 40,
                "state": "published",
                "resolved_at": now.isoformat(),
            }
        ],
        "application_writes": [
            {
                "id": str(uuid4()),
                "operation_id": previous,
                "service_id": sid,
                "generation": 2,
                "expected_version": "21",
                "state": "applied",
                "resolved_at": now.isoformat(),
            }
        ],
    }
    selected = {
        "branch": "delivery-development",
        "head": "b" * 40,
        "application": object_pin(app, "Application", service_name(sid), "argocd"),
    }
    physical = {
        "observed_at": now.isoformat(),
        "branch": selected["branch"],
        "head": selected["head"],
        "application": app,
    }
    return binding, snapshot, selected, physical, now


def check(case):
    binding, snapshot, selected, physical, now = case
    return deployment_writer_preconditions(binding, snapshot, selected, physical, now)


def test_settled_rows_and_invalidated_old_conditions_pass_without_mutating_observations(case):
    original = deepcopy(case)
    result = check(case)
    assert case == original
    assert all(result["checks"].values()) and result["binding"]["evidence_mode"] == "synthetic"
    assert result["application_resource_version"] == "22"
    assert result["settled_git_writes"] == result["settled_application_writes"] == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("generation", True),
        ("generation", 1),
        ("action_id", "../other"),
        ("run_id", "other"),
        ("operation_id", 10),
        ("plan_sha256", "bad"),
        ("step", "destroy_project"),
        ("evidence_mode", "unknown"),
        ("namespace", ""),
        ("workflow_id", ""),
    ],
)
def test_binding_refuses_wrong_identity_or_scope(case, field, value):
    binding = deepcopy(case[0])
    binding[field] = value
    with pytest.raises(Rejected):
        validate_binding(binding)


@pytest.mark.parametrize(
    "fault",
    [
        "generation",
        "intent",
        "kind",
        "state",
        "run",
        "workflow",
        "namespace",
        "action",
        "plan",
        "mode",
        "queue",
        "ordinal",
        "incomplete",
        "foreign_snapshot",
        "previous_operation",
        "retention",
        "schema",
    ],
)
def test_changed_catalog_context_never_makes_writer_gate_ready(case, fault):
    binding, snapshot, *_ = case
    if fault == "generation":
        snapshot["service"]["generation"] += 1
    elif fault == "intent":
        snapshot["service"]["desired_state"] = "present"
    elif fault == "kind":
        snapshot["operation"]["kind"] = "release"
    elif fault == "state":
        snapshot["operation"]["state"] = "succeeded"
    elif fault == "run":
        snapshot["operation"]["workflow_run_id"] = str(uuid4())
    elif fault == "workflow":
        snapshot["operation"]["workflow_id"] = "replacement"
    elif fault == "namespace":
        snapshot["operation"]["workflow_namespace"] = "other"
    elif fault == "action":
        snapshot["action"]["id"] = str(uuid4())
    elif fault == "plan":
        snapshot["execution"]["plan_sha256"] = "f" * 64
    elif fault == "mode":
        snapshot["execution"]["plan"]["evidence_mode"] = "aws"
    elif fault == "queue":
        snapshot["execution"]["task_queue"] = "other"
    elif fault == "ordinal":
        snapshot["action"]["ordinal"] = 2
    elif fault == "incomplete":
        snapshot["complete"] = False
    elif fault == "previous_operation":
        snapshot["execution"]["plan"]["previous_operation_id"] = str(uuid4())
    elif fault == "retention":
        snapshot["execution"]["plan"]["retention"] = "drop-history"
    elif fault == "schema":
        snapshot["execution"]["plan"]["schema"] = True
    else:
        snapshot["binding"] = binding | {"action_id": str(uuid4())}
    with pytest.raises(Rejected):
        check(case)


@pytest.mark.parametrize("clock", ["catalog", "physical"])
@pytest.mark.parametrize("offset", [-31, 6, None])
def test_old_future_or_naive_observations_are_refused(case, clock, offset):
    value = case[4].replace(tzinfo=None) if offset is None else case[4] + timedelta(seconds=offset)
    case[1 if clock == "catalog" else 3]["observed_at"] = value.isoformat()
    with pytest.raises(Rejected, match="stale_observation"):
        check(case)


@pytest.mark.parametrize("rows", ["git_writes", "application_writes"])
@pytest.mark.parametrize(
    "fault",
    ["writing", "unknown", "unresolved", "foreign", "new_generation", "duplicate", "missing_previous"],
)
def test_running_foreign_or_unacknowledged_writers_are_refused(case, rows, fault):
    data = case[1][rows]
    row = data[0]
    if fault in {"writing", "unknown"}:
        row["state"] = fault
    elif fault == "unresolved":
        row["resolved_at"] = None
    elif fault == "foreign":
        row["service_id"] = str(uuid4())
    elif fault == "new_generation":
        row["generation"] = case[0]["generation"]
    elif fault == "duplicate":
        data.append(deepcopy(row))
    else:
        data.clear()
    with pytest.raises(Rejected):
        check(case)


def test_closed_git_writer_is_still_blocking_when_its_old_parent_lease_can_succeed(case):
    case[1]["git_writes"][0]["expected_commit"] = case[3]["head"]
    with pytest.raises(Rejected, match="old_git_lease"):
        check(case)


def test_closed_application_writer_is_still_blocking_when_its_old_version_can_succeed(case):
    case[1]["application_writes"][0]["expected_version"] = case[3]["application"]["metadata"][
        "resourceVersion"
    ]
    with pytest.raises(Rejected, match="old_application_version"):
        check(case)


@pytest.mark.parametrize(
    "fault",
    [
        "uid",
        "version_missing",
        "version_type",
        "terminating",
        "spec",
        "labels",
        "head",
        "branch",
        "selected_uid",
    ],
)
def test_physical_replacement_or_changed_selection_stops_the_gate(case, fault):
    if fault == "uid":
        case[3]["application"]["metadata"]["uid"] = "replacement"
    elif fault == "version_missing":
        case[3]["application"]["metadata"]["resourceVersion"] = ""
    elif fault == "version_type":
        case[3]["application"]["metadata"]["resourceVersion"] = 22
    elif fault == "terminating":
        case[3]["application"]["metadata"]["deletionTimestamp"] = case[4].isoformat()
    elif fault == "spec":
        case[3]["application"]["spec"]["source"]["targetRevision"] = "c" * 40
    elif fault == "labels":
        case[3]["application"]["metadata"]["labels"] = {"owner": "other"}
    elif fault == "head":
        case[3]["head"] = "c" * 40
    elif fault == "branch":
        case[3]["branch"] = "other"
    else:
        case[2]["application"]["uid"] = "other"
    with pytest.raises(Rejected):
        check(case)


def test_status_only_application_change_keeps_definition_and_old_patch_fenced(case):
    case[3]["application"]["status"] = {"health": {"status": "Progressing"}}
    case[3]["application"]["metadata"]["resourceVersion"] = "23"
    assert check(case)["application_resource_version"] == "23"


@pytest.mark.parametrize("fault", ["missing", "wrong_run", "no_proof", "duplicate"])
def test_later_actions_still_require_every_original_run_predecessor(case, fault):
    binding, snapshot, *_ = case
    binding["step"] = snapshot["action"]["step"] = "application_removed"
    snapshot["action"]["ordinal"] = 3
    snapshot["predecessors"] = [
        {"ordinal": i, "run_id": binding["run_id"], "observations": 1} for i in [1, 2]
    ]
    if fault == "missing":
        snapshot["predecessors"].pop()
    elif fault == "wrong_run":
        snapshot["predecessors"][0]["run_id"] = str(uuid4())
    elif fault == "no_proof":
        snapshot["predecessors"][0]["observations"] = 0
    else:
        snapshot["predecessors"].append(deepcopy(snapshot["predecessors"][0]))
    with pytest.raises(Rejected, match="predecessor"):
        validate_snapshot(binding, snapshot, case[4])


def test_completed_predecessors_allow_catalog_read_but_not_reuse_of_first_step_writer_gate(case):
    binding, snapshot, *_ = case
    binding["step"] = snapshot["action"]["step"] = "git_retired"
    snapshot["action"]["ordinal"] = 2
    snapshot["predecessors"] = [{"ordinal": 1, "run_id": binding["run_id"], "observations": 1}]
    assert validate_snapshot(binding, snapshot, case[4]) == binding
    with pytest.raises(Rejected, match="wrong_writer_step"):
        check(case)
