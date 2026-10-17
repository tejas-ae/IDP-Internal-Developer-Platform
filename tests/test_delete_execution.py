# ruff: noqa: F811
# Real PostgreSQL constraints and roles; all external ownership and absence evidence are synthetic.
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, LockNotAvailable, RaiseException
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, operation, selected  # noqa: F401
from test_endpoint_catalog import target, verifier, worker  # noqa: F401
from test_git_delivery import BRANCH, delivery, store  # noqa: F401
from test_publication_closure import REPOSITORY, Reader
from test_release_execution import created, request_change  # noqa: F401
from test_runner_drain import physical_for

from platform_core.delete_execution import CHECKS, STEPS, DeleteCatalog, DeleteVerifier, deletion_plan
from platform_core.delete_guard import DeleteGuardCatalog, action_binding, deployment_writer_preconditions
from platform_core.deletion_inventory import object_pin
from platform_core.publication_closure import PublicationRunReader, publication_work_preconditions
from platform_core.runner_contract import Rejected
from platform_core.runner_drain import RunnerDrainReader, runner_work_preconditions
from platform_core.runner_fence import RunnerFence
from platform_core.state_reservation import StateReservation
from platform_core.workflow_models import ActivityRef, OperationRef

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


@pytest.fixture
def plan(database, created, requested):
    with psycopg.connect(database.conninfo("owner")) as c:
        uid = c.execute(
            "SELECT anchor_uid FROM catalog.application_selections WHERE operation_id=%s",
            (created["operation"],),
        ).fetchone()[0]
    ownership = {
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
    ownership.update(application_uid=uid, endpoint=created["original"]["result"]["endpoint"], branch=BRANCH)
    return deletion_plan(
        created["service"], 2, created["operation"], created["operation"], ownership, "synthetic"
    )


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
