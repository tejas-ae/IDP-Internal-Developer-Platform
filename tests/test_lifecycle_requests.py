# ruff: noqa: F811
# Reuse the isolated PostgreSQL fixture, including its cleanup.
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from conftest import DEVELOPER, OUTSIDER, READER
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg_pool import ConnectionPool
from test_workflow_catalog import database  # noqa: F401

from platform_api.app import create_app
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_models import ActivityRef, OperationRef

pytestmark = pytest.mark.integration
SOURCE = "a" * 40


@pytest.fixture
def lifecycle_client(database, verifier):
    with TestClient(create_app(database, verifier)) as client:
        yield client


@pytest.fixture
def service(database, lifecycle_client, headers):
    body = {"name": "sample", "team": "demo-team"}
    accepted = lifecycle_client.post("/v1/services", json=body, headers=headers).json()
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.route_cloud_request(%s,'test-local','cloud-test')", (accepted["operation_id"],)
        )
        c.execute(
            "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s",
            (accepted["operation_id"],),
        )
        c.execute("UPDATE catalog.operations SET state='running' WHERE id=%s", (accepted["operation_id"],))
        # This is synthetic prior success for admission tests, not an AWS deployment claim.
        c.execute(
            """UPDATE catalog.operations SET state='succeeded',finished_at=clock_timestamp(),
                     result='{"status":"synthetic-admission-fixture"}' WHERE id=%s""",
            (accepted["operation_id"],),
        )
        c.execute(
            "UPDATE catalog.services SET observed_health='healthy',observed_at=clock_timestamp() WHERE id=%s",
            (accepted["service_id"],),
        )
        before = c.execute(
            "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (accepted["operation_id"],)
        ).fetchone()[0]
    return {**accepted, "before": before, "body": body}


def change(client, service, headers, kind="release", generation=1, source=SOURCE):
    path = f"/v1/services/{service['service_id']}"
    if kind == "release":
        return client.post(
            path + "/releases",
            headers=headers,
            json={"expected_generation": generation, "source_commit": source},
        )
    return client.delete(path, headers=headers, params={"expected_generation": generation})


def new_key(headers):
    return {**headers, "Idempotency-Key": str(uuid4())}


@pytest.mark.parametrize("kind", ["release", "delete"])
def test_change_preserves_previous_result_and_waits_for_its_executor(
    database, lifecycle_client, service, headers, kind
):
    response = change(lifecycle_client, service, new_key(headers), kind)
    assert response.status_code == 202
    result = response.json()
    assert (result["kind"], result["generation"], result["dispatch_state"]) == (kind, 2, "held")
    current = lifecycle_client.get(f"/v1/services/{service['service_id']}", headers=headers).json()
    assert current["operation_kind"] == kind and current["generation"] == 2
    assert current["desired_state"] == ("absent" if kind == "delete" else "present")
    assert current["observed_health"] == "unknown" and current["observed_at"] is None
    operation = lifecycle_client.get(f"/v1/operations/{result['operation_id']}", headers=headers).json()
    assert operation["delivery_status"] == operation["dispatch_state"] == "held"
    assert operation["requested_source_commit"] == (SOURCE if kind == "release" else None)
    assert operation["workflow_run_id"] is None and operation["delivery_attempts"] == 0
    with ConnectionPool(database.conninfo("dispatcher")) as pool:
        assert WorkflowCatalog(pool).claim(str(uuid4()), "test-local", "cloud-test", 10) is None
    with psycopg.connect(database.conninfo("owner")) as c:
        assert (
            c.execute(
                "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (service["operation_id"],)
            ).fetchone()[0]
            == service["before"]
        )
        assert (
            c.execute(
                "SELECT count(*) FROM catalog.outbox WHERE operation_id=%s", (result["operation_id"],)
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize("kind", ["release", "delete"])
def test_concurrent_retries_advance_generation_once(lifecycle_client, service, headers, kind):
    h = new_key(headers)
    with ThreadPoolExecutor(max_workers=8) as threads:
        responses = list(threads.map(lambda _: change(lifecycle_client, service, h, kind), range(8)))
    assert {r.status_code for r in responses} == {202}
    assert len({r.json()["operation_id"] for r in responses}) == 1
    assert sum(not r.json()["replayed"] for r in responses) == 1


def test_competing_release_and_delete_have_one_winner(lifecycle_client, service, headers):
    with ThreadPoolExecutor(max_workers=2) as threads:
        responses = list(
            threads.map(
                lambda kind: change(lifecycle_client, service, new_key(headers), kind), ["release", "delete"]
            )
        )
    assert sorted(r.status_code for r in responses) == [202, 409]


@pytest.mark.parametrize("changed", ["source", "generation", "kind"])
def test_request_key_cannot_select_a_different_change(lifecycle_client, service, headers, changed):
    h = new_key(headers)
    first = change(lifecycle_client, service, h).json()
    response = change(
        lifecycle_client,
        service,
        h,
        kind="delete" if changed == "kind" else "release",
        generation=2 if changed == "generation" else 1,
        source="b" * 40 if changed == "source" else SOURCE,
    )
    assert response.status_code == 409
    replay = change(lifecycle_client, service, h)
    assert replay.status_code == 202 and replay.json()["operation_id"] == first["operation_id"]
    assert change(lifecycle_client, service, new_key(headers)).status_code == 409


def test_key_scope_is_shared_with_create_and_create_history_remains_retryable(
    lifecycle_client, service, headers
):
    assert change(lifecycle_client, service, headers).status_code == 409
    assert change(lifecycle_client, service, new_key(headers)).status_code == 202
    replay = lifecycle_client.post("/v1/services", json=service["body"], headers=headers)
    assert replay.status_code == 202 and replay.json()["operation_id"] == service["operation_id"]


@pytest.mark.parametrize("subject,status", [(READER, 403), (OUTSIDER, 404)])
def test_membership_is_checked_before_replaying_a_change(
    database, lifecycle_client, service, token, headers, subject, status
):
    h = new_key(headers)
    assert change(lifecycle_client, service, h).status_code == 202
    assert (
        change(lifecycle_client, service, {**h, "Authorization": f"Bearer {token(sub=subject)}"}).status_code
        == status
    )
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.memberships SET role='reader' WHERE subject=%s", (DEVELOPER,))
    assert change(lifecycle_client, service, h).status_code == 403


def test_write_scope_is_required_for_both_commands(lifecycle_client, service, token, headers):
    h = {**new_key(headers), "Authorization": f"Bearer {token(scope='platform:read')}"}
    assert change(lifecycle_client, service, h).status_code == 403
    assert change(lifecycle_client, service, h, "delete").status_code == 403


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_generation", 0),
        ("expected_generation", True),
        ("expected_generation", 9223372036854775807),
        ("source_commit", "main"),
        ("source_commit", "A" * 40),
        ("source_commit", "a" * 39),
        ("source_commit", ""),
        ("terraform", "arbitrary"),
    ],
)
def test_release_inputs_cannot_choose_an_arbitrary_execution(
    lifecycle_client, service, headers, field, value
):
    response = lifecycle_client.post(
        f"/v1/services/{service['service_id']}/releases",
        headers=new_key(headers),
        json={"expected_generation": 1, "source_commit": SOURCE, field: value},
    )
    assert response.status_code == 422


def test_a_release_may_leave_the_commit_to_the_operator(lifecycle_client, service, headers):
    accepted = lifecycle_client.post(
        f"/v1/services/{service['service_id']}/releases",
        headers=new_key(headers),
        json={"expected_generation": 1},
    )
    assert accepted.status_code == 202 and accepted.json()["dispatch_state"] == "held"
    seen = lifecycle_client.get(f"/v1/operations/{accepted.json()['operation_id']}", headers=headers).json()
    assert seen["requested_source_commit"] is None and seen["state"] == "accepted"


def test_active_or_local_service_is_not_eligible(database, lifecycle_client, service, headers):
    accepted = lifecycle_client.post(
        "/v1/services", json={"name": "pending", "team": "demo-team"}, headers=new_key(headers)
    ).json()
    assert change(lifecycle_client, accepted, new_key(headers)).status_code == 409
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "UPDATE catalog.outbox SET workflow_type='ServiceRequestWorkflowV1' WHERE operation_id=%s",
            (service["operation_id"],),
        )
    assert change(lifecycle_client, service, new_key(headers)).status_code == 409


def test_outbox_failure_rolls_back_generation_and_operation(database, lifecycle_client, service, headers):
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("""CREATE FUNCTION catalog.reject_lifecycle_handoff() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'CONTROLLED_HANDOFF_FAILURE'; END $$;
            CREATE TRIGGER reject_lifecycle_handoff BEFORE INSERT ON catalog.outbox
            FOR EACH ROW EXECUTE FUNCTION catalog.reject_lifecycle_handoff();""")
    h = new_key(headers)
    assert change(lifecycle_client, service, h).status_code == 503
    with psycopg.connect(database.conninfo("owner")) as c:
        assert (
            c.execute(
                "SELECT generation FROM catalog.services WHERE id=%s", (service["service_id"],)
            ).fetchone()[0]
            == 1
        )
        assert (
            c.execute(
                "SELECT count(*) FROM catalog.operations WHERE idempotency_key=%s", (h["Idempotency-Key"],)
            ).fetchone()[0]
            == 0
        )
        c.execute(
            "DROP TRIGGER reject_lifecycle_handoff ON catalog.outbox; "
            "DROP FUNCTION catalog.reject_lifecycle_handoff()"
        )
    assert change(lifecycle_client, service, h).status_code == 202


@pytest.mark.parametrize(
    "role",
    [
        "worker",
        "cloud_worker",
        "dispatcher",
        "build_verifier",
        "git_publisher",
        "app_publisher",
        "endpoint_verifier",
    ],
)
def test_runtime_roles_cannot_accept_developer_changes(database, service, role):
    with psycopg.connect(database.conninfo(role)) as c:
        with pytest.raises(InsufficientPrivilege):
            c.execute(
                "SELECT catalog.accept_service_change(%s,%s,%s,%s,%s,%s,%s)",
                (database.issuer, DEVELOPER, service["service_id"], str(uuid4()), "release", 1, SOURCE),
            )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE catalog.services SET generation=99",
        "UPDATE catalog.services SET desired_state='absent'",
        "UPDATE catalog.outbox SET dispatch_state='ready'",
        "UPDATE catalog.operations SET state='succeeded'",
    ],
)
def test_api_cannot_bypass_the_acceptance_function(database, statement):
    with psycopg.connect(database.conninfo("api")) as c:
        with pytest.raises(InsufficientPrivilege):
            c.execute(statement)


@pytest.mark.parametrize("role", ["worker", "cloud_worker"])
def test_existing_workers_refuse_the_held_operation(database, lifecycle_client, service, headers, role):
    result = change(lifecycle_client, service, new_key(headers), "delete").json()
    ref = ActivityRef(
        OperationRef(result["operation_id"], 2, f"service-{service['service_id']}-generation-2"),
        str(uuid4()),
        "test-local",
    )
    with ConnectionPool(database.conninfo(role)) as pool:
        with pytest.raises(RaiseException, match="WRONG_EXECUTION_PROFILE"):
            WorkflowCatalog(pool).action(ref, "begin")


def test_direct_sql_rejects_invalid_kind_without_changing_intent(database, service):
    with psycopg.connect(database.conninfo("api")) as c:
        with pytest.raises(RaiseException, match="INVALID_SERVICE_CHANGE"):
            c.execute(
                "SELECT catalog.accept_service_change(%s,%s,%s,%s,%s,%s,%s)",
                (database.issuer, DEVELOPER, service["service_id"], str(uuid4()), "create", 1, SOURCE),
            )
