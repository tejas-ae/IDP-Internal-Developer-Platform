# ruff: noqa: F811
# Real PostgreSQL constraints and roles; all external ownership and absence evidence are synthetic.
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, LockNotAvailable, RaiseException
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, operation, selected_case  # noqa: F401
from test_endpoint_catalog import target, verifier, worker  # noqa: F401
from test_git_delivery import BRANCH, delivery, store  # noqa: F401
from test_publication_closure import REPOSITORY, Reader
from test_release_execution import created, request_change  # noqa: F401
from test_runner_drain import physical_for
from test_state_reservation import state_case

from platform_core.delete_execution import CHECKS, STEPS, DeleteCatalog, DeleteVerifier, deletion_plan
from platform_core.delete_guard import DeleteGuardCatalog, action_binding, deployment_writer_preconditions
from platform_core.deletion_inventory import object_pin
from platform_core.publication_action import ActionPublicationFence
from platform_core.publication_closure import PublicationRunReader, publication_work_preconditions
from platform_core.runner_contract import Rejected
from platform_core.runner_drain import RunnerDrainReader, runner_work_preconditions
from platform_core.runner_fence import RunnerFence
from platform_core.shared_state_reservation import open_shared_reservation
from platform_core.state_reservation import StateReservation
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_core.writer_barriers import WriterBarriers

pytestmark = pytest.mark.integration
ROLES = (
    "api",
    "worker",
    "cloud_worker",
    "release_worker",
    "delete_worker",
    "delete_verifier",
    "dispatcher",
    "build_verifier",
    "git_publisher",
    "app_publisher",
    "endpoint_verifier",
)


def activate(database, op, plan):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute("SELECT catalog.activate_deletion(%s,%s::jsonb)", (op, json.dumps(plan))).fetchone()[
            0
        ]


@pytest.fixture
def requested(database, created):
    return request_change(database, created["service"], kind="delete")


def ownership(database, created):
    with psycopg.connect(database.conninfo("owner")) as c:
        uid = c.execute(
            "SELECT anchor_uid FROM catalog.application_selections WHERE operation_id=%s",
            (created["operation"],),
        ).fetchone()[0]
    values = {
        k: "synthetic-" + k
        for k in [
            "application_uid",
            "binding_uid",
            "deployment_uid",
            "service_uid",
            "publisher_role_id",
            "repository_arn",
            "repository_created_at",
            "load_balancer_arn",
            "target_group_arn",
        ]
    }
    endpoint = created["original"]["result"]["endpoint"]
    return values | {"application_uid": uid, "endpoint": endpoint, "branch": BRANCH}


@pytest.fixture
def plan(database, created, requested):
    first = created["operation"]
    return deletion_plan(created["service"], 2, first, first, ownership(database, created), "synthetic")


@pytest.fixture
def activated(database, requested, plan):
    record = activate(database, requested["operation_id"], plan)
    ref = ActivityRef(
        OperationRef(
            str(requested["operation_id"]), 2, "service-" + str(requested["service_id"]) + "-generation-2"
        ),
        str(uuid4()),
        record["workflow_namespace"],
    )
    return {"record": record, "ref": ref, "op": requested["operation_id"]}


@pytest.fixture
def deleting(database, activated):
    with ConnectionPool(database.conninfo("delete_worker")) as pool:
        catalog = DeleteCatalog(pool)
        catalog.action(activated["ref"], "begin")
        yield {**activated, "worker": catalog}


@pytest.fixture
def observer(database):
    with ConnectionPool(database.conninfo("delete_verifier")) as pool:
        yield DeleteVerifier(pool)


def reserve(database, deleting, step):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute(
            "SELECT catalog.reserve_delete_step(%s,%s,%s)",
            (deleting["op"], step, deleting["record"]["plan_sha256"]),
        ).fetchone()[0]


def proof(step, **changes):
    result = {
        "evidence_mode": "synthetic",
        "observed_at": datetime.now(UTC).isoformat(),
        "snapshot_sha256": "a" * 64,
        "checks": dict.fromkeys(CHECKS[step], True),
    }
    result.update(changes)
    return result


def admit_all(database, deleting, observer):
    records = []
    for step in STEPS:
        action = reserve(database, deleting, step)
        p = proof(step)
        observation = observer.admit(deleting["op"], action["id"], deleting["record"]["plan_sha256"], p)
        records.append((action, p, observation))
    return records


@pytest.mark.parametrize("autocommit", [False, True])
def test_delete_guard_snapshot_is_read_only_for_reserved_original_action(database, deleting, autocommit):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with psycopg.connect(database.conninfo("owner")) as c:
        before = c.execute(
            "SELECT (SELECT count(*) FROM catalog.delete_actions),(SELECT count(*) FROM catalog.delete_observations),(SELECT count(*) FROM catalog.git_publications),(SELECT count(*) FROM catalog.application_writes)"
        ).fetchone()
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        snapshot = DeleteGuardCatalog(pool).snapshot(binding)
    assert snapshot["binding"] == binding and snapshot["complete"] is True
    assert snapshot["operation"]["state"] == "running"
    assert snapshot["service"]["desired_state"] == "absent"
    assert snapshot["execution"]["plan"]["evidence_mode"] == "synthetic"
    assert snapshot["predecessors"] == []
    assert snapshot["git_writes"][0]["state"] == "published"
    assert snapshot["application_writes"][0]["state"] == "applied"
    assert snapshot["runner_selections"][0]["state"] == "provisioned"
    with psycopg.connect(database.conninfo("owner")) as c:
        after = c.execute(
            "SELECT (SELECT count(*) FROM catalog.delete_actions),(SELECT count(*) FROM catalog.delete_observations),(SELECT count(*) FROM catalog.git_publications),(SELECT count(*) FROM catalog.application_writes)"
        ).fetchone()
    assert after == before


@pytest.mark.parametrize("autocommit", [False, True])
def test_runner_drain_catalog_and_simulated_api_cannot_substitute_for_full_fencing(
    database, deleting, observer, created, autocommit
):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        snapshot = DeleteGuardCatalog(pool).snapshot(binding)
    assert snapshot["runner_selections"] == [created["runner"]]
    physical = physical_for(snapshot["runner_selections"][0], datetime.now(UTC))
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(
            200, json=physical["pods" if request.url.path.endswith("/pods") else "jobs_before"]
        )

    with httpx.Client(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
        physical = RunnerDrainReader(client).collect(binding["service_id"])
    result = runner_work_preconditions(binding, snapshot, physical)
    assert result["original_jobs"] == result["terminated_pods"] == 1
    assert len(calls) == 3 and all(method == "GET" for method, _ in calls)
    with pytest.raises(RaiseException, match="DELETE_POSTCONDITION_NOT_PROVEN"):
        observer.admit(
            binding["operation_id"],
            binding["action_id"],
            binding["plan_sha256"],
            proof("writers_fenced", checks=result["checks"]),
        )
    with ConnectionPool(database.conninfo("owner")) as pool:
        after = DeleteGuardCatalog(pool).snapshot(binding)
    assert after["runner_selections"] == snapshot["runner_selections"]
    assert after["predecessors"] == []


@pytest.mark.parametrize(
    "role", ["api", "delete_worker", "delete_verifier", "git_publisher", "app_publisher"]
)
def test_delete_guard_refuses_runtime_credentials(database, deleting, role):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with ConnectionPool(database.conninfo(role)) as pool:
        with pytest.raises(InsufficientPrivilege):
            DeleteGuardCatalog(pool).snapshot(binding)


@pytest.mark.parametrize("field", ["action_id", "run_id", "plan_sha256", "generation"])
def test_delete_guard_refuses_wrong_reserved_context(database, deleting, field):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    if field == "plan_sha256":
        binding[field] = "0" * 64
    elif field == "generation":
        binding[field] += 1
    else:
        binding[field] = str(uuid4())
    with ConnectionPool(database.conninfo("owner")) as pool:
        with pytest.raises(Rejected):
            DeleteGuardCatalog(pool).snapshot(binding)


def test_delete_guard_reads_predecessor_for_original_run(database, deleting, observer):
    first = reserve(database, deleting, "writers_fenced")
    observer.admit(deleting["op"], first["id"], deleting["record"]["plan_sha256"], proof("writers_fenced"))
    action = reserve(database, deleting, "git_retired")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with ConnectionPool(database.conninfo("owner")) as pool:
        snapshot = DeleteGuardCatalog(pool).snapshot(binding)
    assert snapshot["predecessors"] == [{"ordinal": 1, "run_id": deleting["ref"].run_id, "observations": 1}]


def test_delete_guard_holds_both_locks_during_collection_and_releases_on_return(database, deleting):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    locked = []
    targets = [("services", binding["service_id"]), ("operations", binding["operation_id"])]

    class Connection:
        def __init__(self, c):
            self.c = c

        def transaction(self):
            return self.c.transaction()

        def execute(self, query, args=None):
            if query == "SELECT to_jsonb(clock_timestamp())":
                with psycopg.connect(database.conninfo("owner"), autocommit=True) as other:
                    for table, key in targets:
                        with pytest.raises(LockNotAvailable):
                            other.execute(
                                f"SELECT id FROM catalog.{table} WHERE id=%s FOR UPDATE NOWAIT", (key,)
                            )
                        locked.append(table)
            return self.c.execute(query, args)

    class Pool:
        @contextmanager
        def connection(self):
            with psycopg.connect(database.conninfo("owner"), autocommit=True) as c:
                yield Connection(c)

    DeleteGuardCatalog(Pool()).snapshot(binding)
    assert locked == ["services", "operations"]
    with psycopg.connect(database.conninfo("owner"), autocommit=True) as c:
        for table, key in targets:
            assert c.execute(
                f"SELECT id FROM catalog.{table} WHERE id=%s FOR UPDATE NOWAIT", (key,)
            ).fetchone()


def test_delete_guard_combined_observation_cannot_substitute_for_complete_fencing_proof(
    database, deleting, observer, api, store
):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with ConnectionPool(database.conninfo("owner")) as pool:
        snapshot = DeleteGuardCatalog(pool).snapshot(binding)
    current = api.read()
    head = store.head()
    selected = {
        "branch": store.branch,
        "head": head,
        "application": object_pin(current, "Application", current["metadata"]["name"], "argocd"),
    }
    physical = {
        "observed_at": datetime.now(UTC).isoformat(),
        "branch": store.branch,
        "head": head,
        "application": current,
    }
    ready = deployment_writer_preconditions(binding, snapshot, selected, physical)
    assert all(ready["checks"].values())
    with pytest.raises(RaiseException, match="DELETE_POSTCONDITION_NOT_PROVEN"):
        observer.admit(
            deleting["op"],
            action["id"],
            deleting["record"]["plan_sha256"],
            proof("writers_fenced", checks=ready["checks"]),
        )
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.delete_observations").fetchone()[0] == 0


def test_activation_reuses_original_namespace_provisioning_and_preserves_initial_hold(
    database, created, requested, plan
):
    assert requested["dispatch_state"] == "held"
    record = activate(database, requested["operation_id"], plan)
    assert record == activate(database, requested["operation_id"], plan)
    assert record["provisioning_operation_id"] == created["operation"] and record[
        "task_queue"
    ] == "delete-" + created["service"].replace("-", "")
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute(
            "SELECT dispatch_state,attempts FROM catalog.outbox WHERE operation_id=%s",
            (requested["operation_id"],),
        ).fetchone() == ("ready", 0)


@pytest.mark.parametrize(
    "field,value",
    [
        ("retention", "destroy-history"),
        ("service_id", str(uuid4())),
        ("generation", 3),
        ("evidence_mode", "unknown"),
        ("steps", list(reversed(STEPS))),
        ("provisioning_operation_id", str(uuid4())),
    ],
    ids=["retention", "service", "generation", "evidence", "step-order", "provisioning-operation"],
)
def test_activation_rejects_changed_scope_or_order(database, requested, plan, field, value):
    with pytest.raises(RaiseException, match="INVALID_DELETE_PLAN"):
        activate(database, requested["operation_id"], {**plan, field: value})


def test_owner_cannot_replace_the_activated_plan(database, activated, plan):
    with pytest.raises(RaiseException, match="IMMUTABLE_DELETE_PLAN"):
        activate(database, activated["op"], {**plan, "evidence_mode": "aws"})


def test_synthetic_ownership_cannot_be_presented_as_actual_aws(database, requested, plan):
    with pytest.raises(RaiseException, match="DELETE_PHYSICAL_BINDING_REQUIRED"):
        activate(database, requested["operation_id"], {**plan, "evidence_mode": "aws"})


@pytest.mark.parametrize("role", ROLES)
def test_only_owner_can_activate_or_reserve_deletion(database, requested, plan, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.activate_deletion(%s,%s::jsonb)", (requested["operation_id"], json.dumps(plan))
        )


@pytest.mark.parametrize("role", ROLES)
def test_runtime_roles_cannot_reserve_external_removal(database, deleting, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.reserve_delete_step(%s,'writers_fenced',%s)",
            (deleting["op"], deleting["record"]["plan_sha256"]),
        )


def test_held_delete_cannot_begin_or_use_release_profile(database, requested, plan):
    ref = ActivityRef(
        OperationRef(
            str(requested["operation_id"]), 2, "service-" + str(requested["service_id"]) + "-generation-2"
        ),
        str(uuid4()),
        "test-local",
    )
    with (
        ConnectionPool(database.conninfo("delete_worker")) as pool,
        pytest.raises(RaiseException, match="WRONG_DELETE_PROFILE"),
    ):
        DeleteCatalog(pool).action(ref, "begin")


def test_step_requires_bound_running_original_run(database, activated):
    with pytest.raises(RaiseException, match="DELETE_PLAN_OR_RUN_MISMATCH"):
        reserve(database, activated, "writers_fenced")


@pytest.mark.parametrize("step", STEPS[1:])
def test_steps_cannot_skip_missing_predecessors(database, deleting, step):
    with pytest.raises(RaiseException, match="DELETE_STEP_NOT_READY"):
        reserve(database, deleting, step)


def test_repeated_reservation_uses_the_same_durable_action(database, deleting):
    assert reserve(database, deleting, STEPS[0]) == reserve(database, deleting, STEPS[0])


@pytest.mark.parametrize(
    "kind",
    [
        "wrong_hash",
        "wrong_action",
        "false_check",
        "missing_check",
        "extra_check",
        "wrong_mode",
        "stale",
        "future",
        "missing_snapshot",
    ],
)
def test_invalid_absence_cannot_advance_the_journal(database, deleting, observer, kind):
    action = reserve(database, deleting, STEPS[0])
    p = proof(STEPS[0])
    token = deleting["record"]["plan_sha256"]
    aid = action["id"]
    if kind == "wrong_hash":
        token = "0" * 64
    elif kind == "wrong_action":
        aid = str(uuid4())
    elif kind == "false_check":
        p["checks"][CHECKS[STEPS[0]][0]] = False
    elif kind == "missing_check":
        p["checks"].pop(CHECKS[STEPS[0]][0])
    elif kind == "extra_check":
        p["checks"]["invented"] = True
    elif kind == "wrong_mode":
        p["evidence_mode"] = "aws"
    elif kind == "stale":
        p["observed_at"] = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    elif kind == "future":
        p["observed_at"] = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    elif kind == "missing_snapshot":
        p.pop("snapshot_sha256")
    with pytest.raises(RaiseException):
        observer.admit(deleting["op"], aid, token, p)
    with pytest.raises(RaiseException, match="DELETE_STEP_NOT_READY"):
        reserve(database, deleting, STEPS[1])


def test_proof_is_idempotent_but_conflicting_reobservation_is_refused(database, deleting, observer):
    action = reserve(database, deleting, STEPS[0])
    p = proof(STEPS[0])
    args = (deleting["op"], action["id"], deleting["record"]["plan_sha256"])
    receipt = observer.admit(*args, p)
    assert observer.admit(*args, p) == receipt
    with pytest.raises(RaiseException, match="IMMUTABLE_DELETE_PROOF"):
        observer.admit(*args, {**p, "snapshot_sha256": "b" * 64})


@pytest.mark.parametrize("role", [r for r in ROLES if r != "delete_verifier"])
def test_other_roles_cannot_admit_absence(database, deleting, role):
    action = reserve(database, deleting, STEPS[0])
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.admit_delete_step(%s,%s,%s,%s::jsonb)",
            (deleting["op"], action["id"], deleting["record"]["plan_sha256"], json.dumps(proof(STEPS[0]))),
        )


@pytest.mark.parametrize("role", [r for r in ROLES if r != "delete_worker"])
def test_only_delete_worker_can_complete(database, deleting, role):
    ref = deleting["ref"]
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.delete_worker_action(%s,%s,%s,%s,%s,'complete')",
            (deleting["op"], 2, ref.operation.workflow_id, ref.run_id, ref.namespace),
        )


def test_completion_requires_all_seven_receipts(database, deleting, observer):
    with pytest.raises(RaiseException, match="FRESH_DELETE_PROOF_REQUIRED"):
        deleting["worker"].action(deleting["ref"], "complete")
    for step in STEPS[:-1]:
        action = reserve(database, deleting, step)
        observer.admit(deleting["op"], action["id"], deleting["record"]["plan_sha256"], proof(step))
    with pytest.raises(RaiseException, match="FRESH_DELETE_PROOF_REQUIRED"):
        deleting["worker"].action(deleting["ref"], "complete")


def test_tombstone_preserves_create_runner_and_retry_result_after_newer_intent(
    database, created, deleting, observer
):
    records = admit_all(database, deleting, observer)
    result = deleting["worker"].action(deleting["ref"], "complete")
    assert (
        result["result"]["status"] == "deleted"
        and result["result"]["evidence_mode"] == "synthetic"
        and result["result"]["verified_steps"] == 7
    )
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT desired_state,observed_health FROM catalog.services").fetchone() == (
            "absent",
            "absent",
        )
        assert (
            c.execute(
                "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (created["operation"],)
            ).fetchone()[0]
            == created["original"]
        )
        assert (
            c.execute("SELECT to_jsonb(r) FROM catalog.runner_selections r").fetchone()[0]
            == created["runner"]
        )
        c.execute("UPDATE catalog.services SET generation=3")
    assert deleting["worker"].action(deleting["ref"], "complete") == result
    action, p, receipt = records[-1]
    assert observer.admit(deleting["op"], action["id"], deleting["record"]["plan_sha256"], p) == receipt


def test_concurrent_completion_returns_one_immutable_result(database, deleting, observer):
    admit_all(database, deleting, observer)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(lambda _: deleting["worker"].action(deleting["ref"], "complete"), range(2))
        )
    assert results[0] == results[1]


@pytest.mark.parametrize("change", ["generation=3", "desired_state='present'"])
def test_new_intent_fences_external_intents_proofs_and_worker(database, deleting, observer, change):
    action = reserve(database, deleting, STEPS[0])
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET " + change)
    for call in [
        lambda: reserve(database, deleting, STEPS[0]),
        lambda: observer.admit(
            deleting["op"], action["id"], deleting["record"]["plan_sha256"], proof(STEPS[0])
        ),
        lambda: deleting["worker"].action(deleting["ref"], "complete"),
    ]:
        with pytest.raises(RaiseException, match="STALE_DELETE_OPERATION"):
            call()


def test_replacement_run_cannot_rebind_or_read_an_old_terminal_result(database, deleting, observer):
    admit_all(database, deleting, observer)
    deleting["worker"].action(deleting["ref"], "complete")
    with pytest.raises(RaiseException, match="STALE_RUN"):
        deleting["worker"].action(replace(deleting["ref"], run_id=str(uuid4())), "begin")


def test_delete_history_rows_are_immutable(database, deleting, observer):
    admit_all(database, deleting, observer)
    for table in ["delete_executions", "delete_actions", "delete_observations"]:
        with (
            psycopg.connect(database.conninfo("owner")) as c,
            pytest.raises(RaiseException, match="IMMUTABLE_DELETE_HISTORY"),
        ):
            c.execute("DELETE FROM catalog." + table)


def test_no_notice_before_full_absence_and_acknowledgement_is_idempotent(database, deleting, observer):
    namespace = deleting["record"]["workflow_namespace"]
    assert observer.notices(namespace) == []
    admit_all(database, deleting, observer)
    notice = observer.notices(namespace)
    assert len(notice) == 1 and notice[0]["run_id"] == deleting["ref"].run_id
    assert observer.notices(namespace, notice[0]["observation_id"]) == {"acknowledged": True}
    assert (
        observer.notices(namespace, notice[0]["observation_id"]) == {"acknowledged": False}
        and observer.notices(namespace) == []
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("application_uid", "replacement-uid"),
        ("endpoint", "http://other.invalid/health/ready"),
        ("branch", "different-branch"),
    ],
)
def test_activation_refuses_replaced_prior_anchor_route_or_branch(database, requested, plan, field, value):
    plan = {**plan, "ownership": {**plan["ownership"], field: value}}
    with pytest.raises(RaiseException, match="INVALID_DELETE_PLAN"):
        activate(database, requested["operation_id"], plan)


@pytest.mark.parametrize("field,value", [("schema", "1"), ("generation", "2")])
def test_plan_version_and_generation_are_typed(database, requested, plan, field, value):
    with pytest.raises(RaiseException, match="INVALID_DELETE_PLAN"):
        activate(database, requested["operation_id"], {**plan, field: value})


def test_final_inventory_refresh_appends_evidence_and_fences_stale_notification_ack(
    database, deleting, observer
):
    records = admit_all(database, deleting, observer)
    namespace = deleting["record"]["workflow_namespace"]
    old_notice = observer.notices(namespace)[0]
    action = records[-1][0]
    refreshed = observer.admit(
        deleting["op"],
        action["id"],
        deleting["record"]["plan_sha256"],
        proof(STEPS[-1], snapshot_sha256="b" * 64),
    )
    assert refreshed["id"] != old_notice["observation_id"]
    assert observer.notices(namespace, old_notice["observation_id"]) == {"acknowledged": False}
    assert observer.notices(namespace)[0]["observation_id"] == refreshed["id"]
    result = deleting["worker"].action(deleting["ref"], "complete")
    assert (
        result["result"]["deletion_observation_id"] == refreshed["id"]
        and result["result"]["verified_steps"] == 7
    )
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.delete_actions").fetchone()[0] == 7
        assert c.execute("SELECT count(*) FROM catalog.delete_observations").fetchone()[0] == 8


def test_runner_fence_refuses_original_synthetic_catalog_action_before_iam(database, deleting):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    calls = []
    with ConnectionPool(database.conninfo("owner")) as pool:
        guard = DeleteGuardCatalog(pool)
        snapshot = guard.snapshot(binding)
        assert snapshot["execution"]["plan"]["evidence_mode"] == "synthetic"
        with pytest.raises(Rejected, match="runner_fence_live_action_required"):
            RunnerFence(
                binding,
                {},
                object(),
                guard.snapshot,
                lambda _: calls.append("save"),
                state_reader=lambda: calls.append("state"),
                association_reader=lambda: calls.append("associations"),
            )
        assert guard.snapshot(binding)["action"] == action
    assert calls == []
    with psycopg.connect(database.conninfo("owner")) as c:
        assert (
            c.execute(
                "SELECT count(*) FROM catalog.delete_observations WHERE action_id=%s", (action["id"],)
            ).fetchone()[0]
            == 0
        )
        assert (
            c.execute("SELECT state FROM catalog.operations WHERE id=%s", (deleting["op"],)).fetchone()[0]
            == "running"
        )


@pytest.mark.parametrize("autocommit", [False, True])
def test_publication_action_refuses_actual_synthetic_catalog_without_effects(database, deleting, autocommit):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    calls = []
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        guard = DeleteGuardCatalog(pool)
        before = guard.snapshot(binding)
        with pytest.raises(Rejected, match="publication_action_live_action_required"):
            ActionPublicationFence(binding, {}, object(), guard.snapshot, lambda _: calls.append("save"))
        after = guard.snapshot(binding)
        assert {k: v for k, v in after.items() if k != "observed_at"} == {
            k: v for k, v in before.items() if k != "observed_at"
        }
    assert not calls
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.delete_actions").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM catalog.delete_observations").fetchone()[0] == 0
        assert (
            c.execute("SELECT state FROM catalog.operations WHERE id=%s", (deleting["op"],)).fetchone()[0]
            == "running"
        )


@pytest.mark.parametrize("autocommit", [False, True])
def test_writer_barriers_refuse_original_synthetic_action_before_component_use(
    database, deleting, autocommit
):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        guard = DeleteGuardCatalog(pool)
        before = guard.snapshot(binding)
        with pytest.raises(Rejected, match="writer_barriers_live_action_required"):
            WriterBarriers(binding, object(), object(), object(), object(), {}, object())
        after = guard.snapshot(binding)
    assert {k: v for k, v in after.items() if k != "observed_at"} == {
        k: v for k, v in before.items() if k != "observed_at"
    }
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.delete_actions").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM catalog.delete_observations").fetchone()[0] == 0


@pytest.mark.parametrize("autocommit", [False, True])
def test_publication_closure_uses_original_catalog_build_and_cannot_admit_full_fencing(
    database, deleting, observer, autocommit
):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        guard = DeleteGuardCatalog(pool)
        snapshot = guard.snapshot(binding)
        rows = snapshot["build_requests"]
        assert (
            len(rows) == 1 and rows[0]["operation_id"] == snapshot["execution"]["provisioning_operation_id"]
        )
        assert rows[0]["operation_kind"] == "create" and rows[0]["operation_state"] == "succeeded"
        reader = Reader(rows)
        physical = PublicationRunReader(reader, REPOSITORY).collect(binding, snapshot)
        result = publication_work_preconditions(binding, snapshot, physical, REPOSITORY)
        assert result["selected_builds"] == result["terminal_attempts"] == 1
        with pytest.raises(RaiseException, match="DELETE_POSTCONDITION_NOT_PROVEN"):
            observer.admit(
                binding["operation_id"],
                binding["action_id"],
                binding["plan_sha256"],
                proof("writers_fenced", checks=result["checks"]),
            )
        after = guard.snapshot(binding)
        assert after["build_requests"] == rows and after["action"] == action and after["predecessors"] == []


@pytest.mark.parametrize("autocommit", [False, True])
def test_state_reservation_refuses_actual_synthetic_action_before_s3_or_save(database, deleting, autocommit):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    calls = []
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        guard = DeleteGuardCatalog(pool)
        before = guard.snapshot(binding)
        assert before["execution"]["plan"]["evidence_mode"] == "synthetic"
        with pytest.raises(Rejected, match="state_reservation_live_action_required"):
            StateReservation(binding, {}, object(), guard.snapshot, lambda _: calls.append("save"))
        after = guard.snapshot(binding)
        assert after["action"] == before["action"] == action
        assert after["execution"] == before["execution"]
        assert after["service"] == before["service"]
    assert calls == []
    with psycopg.connect(database.conninfo("owner")) as c:
        assert (
            c.execute(
                "SELECT count(*) FROM catalog.delete_observations WHERE action_id=%s", (action["id"],)
            ).fetchone()[0]
            == 0
        )
        assert (
            c.execute("SELECT state FROM catalog.operations WHERE id=%s", (deleting["op"],)).fetchone()[0]
            == "running"
        )


MOCK_PUBLISHER_ROLE = "AROA" + "R" * 17


@pytest.fixture
def selected(database, operation, request):
    if "shared_reservation_case" in request.fixturenames:
        fingerprint = hashlib.sha256(MOCK_PUBLISHER_ROLE.encode()).hexdigest()
        return selected_case(database, operation, fingerprint)
    return selected_case(database, operation)


@pytest.fixture
def shared_reservation_case(database, created, requested, plan):
    # This is a fresh isolated SQL contract fixture, not an activated-plan conversion.
    # External resource data is synthetic even though the new plan uses the AWS-mode contract.
    fresh_plan = {
        **plan,
        "evidence_mode": "aws",
        "ownership": {
            **plan["ownership"],
            "publisher_role_id": MOCK_PUBLISHER_ROLE,
            "repository_arn": "arn:aws:ecr:us-east-1:111122223333:repository/idp/services/"
            + created["service"],
        },
    }
    record = activate(database, requested["operation_id"], fresh_plan)
    ref = ActivityRef(
        OperationRef(
            str(requested["operation_id"]), 2, "service-" + str(requested["service_id"]) + "-generation-2"
        ),
        str(uuid4()),
        record["workflow_namespace"],
    )
    with ConnectionPool(database.conninfo("delete_worker")) as worker_pool:
        DeleteCatalog(worker_pool).action(ref, "begin")
    deleting = {"record": record, "ref": ref, "op": requested["operation_id"]}
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(record, action, ref)
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=4) as pool:
        guard = DeleteGuardCatalog(pool)
        fixture = state_case(binding, guard.snapshot(binding))
        _, _, selected, api, *_ = fixture
        yield {
            "binding": binding,
            "selected": selected,
            "backend": selected["backend"],
            "api": api,
            "pool": pool,
            "guard": guard.snapshot,
            "deleting": deleting,
        }


def shared_controller(case, *, selected=True, pool=None):
    return open_shared_reservation(
        pool or case["pool"],
        case["binding"],
        case["backend"],
        case["api"],
        case["guard"],
        selected=case["selected"] if selected else None,
    )


def shared_history(database):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute(
            "SELECT revision,journal FROM catalog.state_reservation_journals ORDER BY revision"
        ).fetchall()


@pytest.mark.parametrize("autocommit", [False, True])
def test_shared_reservation_committed_history_and_restart(database, shared_reservation_case, autocommit):
    case = shared_reservation_case
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        c = shared_controller(case, pool=pool)
        assert c.acquire() is True
        rows = shared_history(database)
        assert [r[0] for r in rows] == [1, 2, 3, 4]
        assert [r[1]["status"] for r in rows] == ["prepared", "intent", "dispatched", "held"]
        assert shared_controller(case, selected=False, pool=pool).acquire() is True
        assert shared_history(database)[:4] == rows and len(case["api"].puts) == 1
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.delete_observations").fetchone()[0] == 0


def test_shared_reservation_two_connections_consume_one_dispatch(database, shared_reservation_case):
    from threading import Barrier, Lock

    case = shared_reservation_case
    first = shared_controller(case)
    second = shared_controller(case, selected=False)
    assert first.journal == second.journal
    barrier, mutex = Barrier(2), Lock()
    arrived = 0

    def before_read():
        nonlocal arrived
        with mutex:
            arrived += 1
            pause = arrived <= 2
        if pause:
            barrier.wait(timeout=10)

    case["api"].before_read = before_read

    def acquire(controller):
        try:
            return controller.acquire()
        except RaiseException as error:
            assert "STATE_RESERVATION_REVISION_CONFLICT" in str(error)
            return False

    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(acquire, [first, second]))
    assert sum(results) == 1 and len(case["api"].puts) == 1
    assert [r[1]["status"] for r in shared_history(database)] == ["prepared", "intent", "dispatched", "held"]


@pytest.mark.parametrize("accepted", [False, True])
def test_shared_reservation_native_reply_loss_never_sends_again(database, shared_reservation_case, accepted):
    case = shared_reservation_case
    original = case["api"].create

    def lost(lock):
        if accepted:
            original(lock)
        else:
            case["api"].puts.append(deepcopy(lock))
        raise TimeoutError("injected native response loss")

    case["api"].create = lost
    with pytest.raises(TimeoutError):
        shared_controller(case).acquire()
    assert shared_history(database)[-1][1]["status"] == "dispatched"
    assert shared_controller(case, selected=False).acquire() is accepted
    assert len(case["api"].puts) == 1


@pytest.mark.parametrize("stage", [2, 3, 4, 5])
@pytest.mark.parametrize("after_commit", [False, True])
def test_shared_reservation_commit_uncertainty_reloads_original_only(
    database, shared_reservation_case, stage, after_commit
):
    case = shared_reservation_case
    calls = 0

    class InterruptedPool:
        @contextmanager
        def connection(self):
            nonlocal calls
            calls += 1
            fail = calls == stage
            if fail and not after_commit:
                raise OSError("injected before transaction")
            with case["pool"].connection() as c:
                yield c
            if fail:
                raise OSError("injected lost committed acknowledgement")

    controller = None
    with pytest.raises(OSError):
        controller = shared_controller(case, pool=InterruptedPool())
        controller.acquire()
    if controller is not None:
        with pytest.raises(Rejected, match="restart_required"):
            controller.acquire()
    rows = shared_history(database)
    if not rows:
        assert shared_controller(case).acquire() is True
    else:
        unresolved = stage == 4 and after_commit
        assert shared_controller(case, selected=False).acquire() is (not unresolved)
        assert len(case["api"].puts) == (0 if unresolved else 1)


def test_shared_reservation_dispatched_commit_survives_actual_client_exit(database, shared_reservation_case):
    case = shared_reservation_case
    shared_controller(case)
    script = """
import json,os,sys
from psycopg_pool import ConnectionPool
from platform_core.shared_state_reservation import SharedReservationJournal
values=json.load(sys.stdin)
with ConnectionPool(values['conninfo'],min_size=1,max_size=2) as pool:
    store=SharedReservationJournal(pool,values['binding'],values['backend'])
    journal=store.load()
    for status in ('intent','dispatched'):
        journal={**journal,'status':status}
        store.save(journal)
    os._exit(47)
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        input=json.dumps(
            {"conninfo": database.conninfo("owner"), "binding": case["binding"], "backend": case["backend"]}
        ),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 47 and not result.stdout and not result.stderr
    assert [r[1]["status"] for r in shared_history(database)] == ["prepared", "intent", "dispatched"]
    assert shared_controller(case, selected=False).acquire() is False
    assert case["api"].puts == []


@pytest.mark.parametrize("role", ROLES)
def test_shared_reservation_runtime_roles_have_no_read_write_or_function_access(
    database, shared_reservation_case, role
):
    case = shared_reservation_case
    journal = shared_controller(case).journal
    statements = [
        ("SELECT * FROM catalog.state_reservation_journals", ()),
        ("DELETE FROM catalog.state_reservation_journals", ()),
        ("UPDATE catalog.state_reservation_journals SET revision=9", ()),
        ("TRUNCATE catalog.state_reservation_journals", ()),
        (
            "SELECT catalog.lock_state_reservation_context(%s::jsonb,%s::jsonb)",
            (json.dumps(case["binding"]), json.dumps(case["backend"])),
        ),
        (
            "SELECT catalog.read_state_reservation(%s::jsonb,%s::jsonb)",
            (json.dumps(case["binding"]), json.dumps(case["backend"])),
        ),
        (
            "SELECT catalog.save_state_reservation(%s::jsonb,%s::jsonb,1,%s::jsonb)",
            (json.dumps(case["binding"]), json.dumps(case["backend"]), json.dumps(journal)),
        ),
    ]
    for statement, args in statements:
        with psycopg.connect(database.conninfo(role)) as c:
            with pytest.raises(InsufficientPrivilege):
                c.execute(statement, args)
    assert len(shared_history(database)) == 1 and not case["api"].puts


@pytest.mark.parametrize("status", ["prepared", "dispatched", "held"])
def test_shared_reservation_cannot_skip_or_reverse_status(database, shared_reservation_case, status):
    case = shared_reservation_case
    journal = shared_controller(case).journal
    candidate = {**journal, "status": status}
    if status == "held":
        candidate["lock_receipt"] = {"synthetic": "not-a-native-observation"}
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="TRANSITION_REFUSED"):
            c.execute(
                "SELECT catalog.save_state_reservation(%s::jsonb,%s::jsonb,1,%s::jsonb)",
                (json.dumps(case["binding"]), json.dumps(case["backend"]), json.dumps(candidate)),
            )
    assert len(shared_history(database)) == 1


@pytest.mark.parametrize("change", ["lock", "selected", "binding"])
def test_shared_reservation_original_identity_cannot_change(database, shared_reservation_case, change):
    case = shared_reservation_case
    journal = shared_controller(case).journal
    candidate = deepcopy(journal)
    candidate["status"] = "intent"
    if change == "lock":
        candidate["lock"]["ID"] = str(uuid4())
    elif change == "selected":
        candidate["selected"]["state"]["version_id"] = "replacement-version"
    else:
        candidate["binding"]["run_id"] = str(uuid4())
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="IDENTITY|INVALID_STATE_RESERVATION"):
            c.execute(
                "SELECT catalog.save_state_reservation(%s::jsonb,%s::jsonb,1,%s::jsonb)",
                (json.dumps(case["binding"]), json.dumps(case["backend"]), json.dumps(candidate)),
            )
    assert len(shared_history(database)) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM catalog.state_reservation_journals",
        "UPDATE catalog.state_reservation_journals SET revision=9",
        "TRUNCATE catalog.state_reservation_journals",
    ],
)
def test_shared_reservation_owner_cannot_rewrite_saved_history(database, shared_reservation_case, statement):
    shared_controller(shared_reservation_case)
    before = shared_history(database)
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="IMMUTABLE_DELETE_HISTORY"):
            c.execute(statement)
    assert shared_history(database) == before


def test_shared_reservation_real_synthetic_action_refuses_without_journal(database, deleting):
    action = reserve(database, deleting, "writers_fenced")
    binding = action_binding(deleting["record"], action, deleting["ref"])
    backend = {
        "bucket": "idp-state-" + "a" * 20,
        "key": f"services/{binding['service_id']}/terraform.tfstate",
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": f"workspace-discovery/services/{binding['service_id']}",
        "allowed_account_ids": ["111122223333"],
    }
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="LIVE_ACTION_REQUIRED"):
            c.execute(
                "SELECT catalog.read_state_reservation(%s::jsonb,%s::jsonb)",
                (json.dumps(binding), json.dumps(backend)),
            )
    assert shared_history(database) == []


@pytest.mark.parametrize("field", ["generation", "workflow_run_id", "state"])
def test_shared_reservation_rechecks_current_request_inside_sql(database, shared_reservation_case, field):
    case = shared_reservation_case
    controller = shared_controller(case)
    with psycopg.connect(database.conninfo("owner")) as c:
        if field == "generation":
            c.execute(
                "UPDATE catalog.services SET generation=generation+1 WHERE id=%s",
                (case["binding"]["service_id"],),
            )
        elif field == "workflow_run_id":
            with pytest.raises(RaiseException, match="STALE_RUN"):
                c.execute(
                    "UPDATE catalog.operations SET workflow_run_id=%s WHERE id=%s",
                    (str(uuid4()), case["binding"]["operation_id"]),
                )
            c.rollback()
        else:
            c.execute(
                "UPDATE catalog.operations SET state='failed',result='{}'::jsonb,finished_at=clock_timestamp() WHERE id=%s",
                (case["binding"]["operation_id"],),
            )
    before = shared_history(database)
    claimed_binding = deepcopy(case["binding"])
    if field == "workflow_run_id":
        claimed_binding["run_id"] = str(uuid4())
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="STALE_DELETE_OPERATION|ACTION_CHANGED"):
            c.execute(
                "SELECT catalog.save_state_reservation(%s::jsonb,%s::jsonb,1,%s::jsonb)",
                (
                    json.dumps(claimed_binding),
                    json.dumps(case["backend"]),
                    json.dumps({**controller.journal, "status": "intent"}),
                ),
            )
    assert shared_history(database) == before and not case["api"].puts


def test_shared_reservation_empty_store_needs_fresh_selection(database, shared_reservation_case):
    with pytest.raises(Rejected, match="selection_required"):
        shared_controller(shared_reservation_case, selected=False)
    assert shared_history(database) == [] and not shared_reservation_case["api"].puts


def test_shared_reservation_existing_selection_cannot_be_replaced(database, shared_reservation_case):
    case = shared_reservation_case
    shared_controller(case)
    before = shared_history(database)
    case["selected"]["state"]["version_id"] = "changed-selection"
    with pytest.raises(Rejected, match="selection_changed"):
        shared_controller(case)
    assert shared_history(database) == before and not case["api"].puts


def test_shared_reservation_same_physical_key_cannot_change_account(database, shared_reservation_case):
    case = shared_reservation_case
    shared_controller(case)
    backend = {**case["backend"], "allowed_account_ids": ["111122223334"]}
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="ALREADY_OWNED"):
            c.execute(
                "SELECT catalog.read_state_reservation(%s::jsonb,%s::jsonb)",
                (json.dumps(case["binding"]), json.dumps(backend)),
            )
    assert len(shared_history(database)) == 1 and not case["api"].puts


def test_shared_reservation_two_initial_creators_cannot_replace_each_other(database, shared_reservation_case):
    from threading import Barrier

    case = shared_reservation_case
    barrier = Barrier(2)

    class RacingPool:
        def __init__(self):
            self.first = True

        @contextmanager
        def connection(self):
            pause = self.first
            self.first = False
            with case["pool"].connection() as c:
                yield c
            if pause:
                barrier.wait(timeout=10)

    def open_one(_):
        try:
            return shared_controller(case, pool=RacingPool())
        except RaiseException as error:
            assert "REVISION_CONFLICT" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as threads:
        controllers = list(threads.map(open_one, range(2)))
    winners = [c for c in controllers if c is not None]
    assert len(winners) == 1 and shared_history(database) == [(1, winners[0].journal)]
    assert not case["api"].puts


@pytest.mark.parametrize(
    "field,value",
    [
        ("generation", "2"),
        ("generation", True),
        ("namespace", "different"),
        ("extra", "unsupported"),
    ],
)
def test_shared_reservation_sql_rejects_foreign_or_untyped_binding(
    database, shared_reservation_case, field, value
):
    case = shared_reservation_case
    shared_controller(case)
    before = shared_history(database)
    binding = {**case["binding"], field: value}
    with psycopg.connect(database.conninfo("owner")) as c:
        with pytest.raises(RaiseException, match="ACTION_CHANGED"):
            c.execute(
                "SELECT catalog.read_state_reservation(%s::jsonb,%s::jsonb)",
                (json.dumps(binding), json.dumps(case["backend"])),
            )
    assert shared_history(database) == before and not case["api"].puts


def test_shared_reservation_append_failure_rolls_back_without_native_effect(
    database, shared_reservation_case
):
    from psycopg.errors import CheckViolation

    case = shared_reservation_case
    controller = shared_controller(case)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "ALTER TABLE catalog.state_reservation_journals ADD CONSTRAINT injected_append_failure "
            "CHECK(journal->>'status'<>'intent') NOT VALID"
        )
    before = shared_history(database)
    with pytest.raises(CheckViolation):
        controller.acquire()
    assert shared_history(database) == before and not case["api"].puts
    with pytest.raises(Rejected, match="restart_required"):
        controller.acquire()
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("ALTER TABLE catalog.state_reservation_journals DROP CONSTRAINT injected_append_failure")
    assert shared_controller(case, selected=False).acquire() is True
    assert len(case["api"].puts) == 1 and shared_history(database)[:1] == before


@pytest.mark.parametrize("status", ["starting", "running", "failed"])
def test_operator_intent_blocks_native_reservation_before_any_mock_s3_write(
    database, shared_reservation_case, status
):
    from test_operator_admission import BINDING, start

    case = shared_reservation_case
    binding = {**BINDING, "service_id": case["binding"]["service_id"]}
    launch = start(case["pool"], binding)
    if status != "starting":
        launch.running(100)
    if status == "failed":
        launch.finish(47)
    with pytest.raises(RaiseException, match="OPERATOR_LAUNCH_RECONCILIATION_REQUIRED"):
        shared_controller(case)
    assert shared_history(database) == [] and case["api"].puts == []


@pytest.mark.parametrize("status", ["prepared", "intent", "dispatched", "held"])
@pytest.mark.parametrize("profile", ["service", "identity", "publisher", "routing", "recovery"])
def test_native_journal_blocks_all_operator_profiles_from_first_committed_record(
    database, shared_reservation_case, status, profile
):
    from test_operator_admission import BINDING, start

    case = shared_reservation_case
    controller = shared_controller(case)
    if status == "held":
        assert controller.acquire() is True
    elif status != "prepared":
        journal = {**controller.journal, "status": "intent"}
        controller._persist(journal)
    if status == "dispatched":
        controller._persist({**controller.journal, "status": "dispatched"})
    before = shared_history(database)
    with pytest.raises(RaiseException, match="OPERATOR_STATE_RESERVED"):
        start(case["pool"], {**BINDING, "profile": profile, "service_id": case["binding"]["service_id"]})
    assert shared_history(database) == before
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.operator_launch_journals").fetchone()[0] == 0


def test_successful_operator_exit_allows_reservation_but_never_unlocks_it(database, shared_reservation_case):
    from test_operator_admission import BINDING, start

    case = shared_reservation_case
    binding = {**BINDING, "service_id": case["binding"]["service_id"]}
    launch = start(case["pool"], binding)
    launch.running(100)
    launch.finish(0)
    assert shared_controller(case).acquire() is True
    with pytest.raises(RaiseException, match="OPERATOR_STATE_RESERVED"):
        start(case["pool"], binding)
    assert len(case["api"].puts) == 1


def test_simultaneous_operator_and_reservation_admit_only_one(database, shared_reservation_case):
    from threading import Barrier

    from test_operator_admission import BINDING, start

    case = shared_reservation_case
    ready = Barrier(2)

    def launch():
        ready.wait(timeout=5)
        try:
            start(case["pool"], {**BINDING, "service_id": case["binding"]["service_id"]})
            return "operator"
        except RaiseException as error:
            assert "OPERATOR_STATE_RESERVED" in str(error)
            return None

    def reserve_native():
        ready.wait(timeout=5)
        try:
            shared_controller(case)
            return "reservation"
        except RaiseException as error:
            assert "OPERATOR_LAUNCH_RECONCILIATION_REQUIRED" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as threads:
        futures = [threads.submit(launch), threads.submit(reserve_native)]
        result = [f.result(timeout=10) for f in futures]
    assert sum(r is not None for r in result) == 1 and case["api"].puts == []


def test_a_deletion_after_a_closed_release_starts_from_the_version_that_runs(database, created):
    release = request_change(database, created["service"])["operation_id"]
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("SELECT catalog.close_release(%s,'The build on GitHub failed.')", (release,))
    op = request_change(database, created["service"], kind="delete", generation=2)["operation_id"]
    first, owned = created["operation"], ownership(database, created)
    # The closed release never put anything online, so it cannot be the version that is removed.
    with pytest.raises(RaiseException):
        activate(database, op, deletion_plan(created["service"], 3, release, first, owned, "synthetic"))
    record = activate(database, op, deletion_plan(created["service"], 3, first, first, owned, "synthetic"))
    assert (record["generation"], record["previous_operation_id"]) == (3, first)
    assert record["provisioning_operation_id"] == first
