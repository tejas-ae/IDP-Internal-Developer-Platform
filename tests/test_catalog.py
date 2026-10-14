from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from conftest import DEVELOPER, OUTSIDER, READER
from psycopg.errors import InsufficientPrivilege

from platform_core.admin import migrate
from platform_core.config import CATALOG_REVISION

pytestmark = pytest.mark.integration


def body(name=None, team="demo-team"):
    return {"team": team, "name": name or "service-" + uuid4().hex[:16]}


def test_acceptance_survives_api_restart(client, catalog_settings, headers, verifier):
    from fastapi.testclient import TestClient

    from platform_api.app import create_app

    result = client.post("/v1/services", json=body(), headers=headers)
    assert result.status_code == 202
    accepted = result.json()
    assert accepted["state"] == "accepted"
    with TestClient(create_app(catalog_settings, verifier)) as replacement:
        service = replacement.get(f"/v1/services/{accepted['service_id']}", headers=headers).json()
        assert service["operation_id"] == accepted["operation_id"]
        assert service["observed_health"] == "unknown"
        assert service["observed_at"] is None
        operation = replacement.get(f"/v1/operations/{accepted['operation_id']}", headers=headers).json()
        assert operation["state"] == "accepted"
        assert operation["finished_at"] is None


def test_simultaneous_retries_have_one_durable_handoff(client, catalog_settings, headers):
    request = body()
    with ThreadPoolExecutor(max_workers=8) as workers:
        responses = list(
            workers.map(lambda _: client.post("/v1/services", json=request, headers=headers), range(8))
        )
    assert {response.status_code for response in responses} == {202}
    operations = {response.json()["operation_id"] for response in responses}
    assert len(operations) == 1
    assert sum(not response.json()["replayed"] for response in responses) == 1
    with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
        count = connection.execute(
            "SELECT count(*) FROM catalog.outbox WHERE operation_id = %s", (next(iter(operations)),)
        ).fetchone()[0]
        assert count == 1


def test_normalized_retry_and_changed_input_conflict(client, headers):
    request = body()
    first = client.post("/v1/services", json=request, headers=headers).json()
    replay = client.post(
        "/v1/services",
        json={
            **request,
            "name": " " + request["name"].upper() + " ",
            "environment": "dev",
            "template": "python-http",
        },
        headers=headers,
    )
    assert replay.status_code == 202
    assert replay.json()["operation_id"] == first["operation_id"]
    assert replay.json()["replayed"]
    assert client.post("/v1/services", json=body(), headers=headers).status_code == 409


def test_different_keys_cannot_reserve_the_same_name(client, headers):
    request = body()

    def send(_):
        return client.post("/v1/services", json=request, headers={**headers, "Idempotency-Key": str(uuid4())})

    with ThreadPoolExecutor(max_workers=6) as workers:
        responses = list(workers.map(send, range(6)))
    assert sorted(response.status_code for response in responses) == [202, 409, 409, 409, 409, 409]


def test_team_isolation_and_spoofed_claims(client, headers, token):
    accepted = client.post("/v1/services", json=body(), headers=headers).json()
    outsider = {
        "Authorization": f"Bearer {token(sub=OUTSIDER, teams=['demo-team'], role='admin')}",
        "Idempotency-Key": str(uuid4()),
    }
    assert client.post("/v1/services", json=body(), headers=outsider).status_code == 403
    assert client.get(f"/v1/services/{accepted['service_id']}", headers=outsider).status_code == 404
    assert client.get(f"/v1/operations/{accepted['operation_id']}", headers=outsider).status_code == 404
    assert accepted["service_id"] not in {
        row["id"] for row in client.get("/v1/services", headers=outsider).json()
    }
    assert client.get("/v1/teams", headers=outsider).json() == [{"slug": "other-team", "role": "writer"}]
    assert client.post("/v1/services", json=body(team="other-team"), headers=outsider).status_code == 202


def test_readers_and_missing_scopes_cannot_write(client, token):
    for signed in (token(sub=READER), token(scope="platform:read")):
        headers = {"Authorization": f"Bearer {signed}", "Idempotency-Key": str(uuid4())}
        assert client.get("/v1/teams", headers=headers).status_code == 200
        assert client.post("/v1/services", json=body(), headers=headers).status_code == 403
    assert (
        client.get(
            "/v1/services", headers={"Authorization": f"Bearer {token(scope='platform:write')}"}
        ).status_code
        == 403
    )
    assert client.get("/v1/services").status_code == 401


@pytest.mark.parametrize(
    "changes",
    [{"name": "../escape"}, {"template": "arbitrary"}, {"environment": "prod"}, {"terraform": "untrusted"}],
)
def test_unsupported_inputs_never_create_requests(client, headers, changes):
    assert client.post("/v1/services", json={**body(), **changes}, headers=headers).status_code == 422


def test_missing_key_and_invalid_identifiers_rejected(client, headers):
    assert (
        client.post(
            "/v1/services", json=body(), headers={"Authorization": headers["Authorization"]}
        ).status_code
        == 422
    )
    assert client.get("/v1/services/not-a-uuid", headers=headers).status_code == 422
    assert client.get("/v1/services?limit=1000", headers=headers).status_code == 422


def test_outbox_failure_rolls_back_the_whole_request(client, catalog_settings, headers):
    request = body()
    with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
        connection.execute("""CREATE FUNCTION catalog.reject_test_outbox() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'controlled outbox failure'; END $$;
            CREATE TRIGGER reject_test_outbox BEFORE INSERT ON catalog.outbox
            FOR EACH ROW EXECUTE FUNCTION catalog.reject_test_outbox();""")
    try:
        assert client.post("/v1/services", json=request, headers=headers).status_code == 503
        with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
            assert (
                connection.execute(
                    "SELECT count(*) FROM catalog.services WHERE name = %s", (request["name"],)
                ).fetchone()[0]
                == 0
            )
            assert (
                connection.execute(
                    "SELECT count(*) FROM catalog.operations WHERE idempotency_key = %s",
                    (headers["Idempotency-Key"],),
                ).fetchone()[0]
                == 0
            )
    finally:
        with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
            connection.execute(
                "DROP TRIGGER reject_test_outbox ON catalog.outbox; DROP FUNCTION catalog.reject_test_outbox()"
            )
    assert client.post("/v1/services", json=request, headers=headers).status_code == 202


def test_api_identity_cannot_change_ownership_or_schema(catalog_settings):
    attempts = [
        "UPDATE catalog.memberships SET role = 'writer'",
        "DELETE FROM catalog.services",
        "DROP TABLE catalog.services",
        "CREATE TABLE catalog.unapproved (id integer)",
        "INSERT INTO catalog.outbox (operation_id, delivered_at) VALUES (gen_random_uuid(), now())",
    ]
    for statement in attempts:
        with psycopg.connect(catalog_settings.conninfo()) as connection:
            with pytest.raises(InsufficientPrivilege):
                connection.execute(statement)


def test_membership_revocation_applies_to_an_existing_token_and_retry(client, headers, catalog_settings):
    request = body()
    assert client.post("/v1/services", json=request, headers=headers).status_code == 202
    with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
        connection.execute("UPDATE catalog.memberships SET role = 'reader' WHERE subject = %s", (DEVELOPER,))
    try:
        assert client.post("/v1/services", json=request, headers=headers).status_code == 403
        assert client.post("/v1/services", json=body(), headers=headers).status_code == 403
    finally:
        with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
            connection.execute(
                "UPDATE catalog.memberships SET role = 'writer' WHERE subject = %s", (DEVELOPER,)
            )


def test_old_schema_cannot_start_accepting_requests(catalog_settings, verifier):
    from fastapi.testclient import TestClient

    from platform_api.app import create_app

    with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
        connection.execute("UPDATE catalog.alembic_version SET version_num = 'old_schema'")
    try:
        with pytest.raises(RuntimeError, match="Run catalog migrations"):
            with TestClient(create_app(catalog_settings, verifier)):
                pass
    finally:
        with psycopg.connect(catalog_settings.conninfo("owner")) as connection:
            connection.execute("UPDATE catalog.alembic_version SET version_num = %s", (CATALOG_REVISION,))


def test_migrations_can_be_repeated(catalog_settings):
    migrate(catalog_settings)
    with psycopg.connect(catalog_settings.conninfo()) as connection:
        assert (
            connection.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]
            == CATALOG_REVISION
        )
