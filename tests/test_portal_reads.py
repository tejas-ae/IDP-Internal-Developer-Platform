"""The new read models use an isolated catalog, never a retained service."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from conftest import DEVELOPER, OUTSIDER, READER

from platform_core.operation_evidence import operation_evidence, recorded_steps

VERIFIED = {
    "status": "verified",
    "environment": "aws",
    "image_digest": "sha256:" + "d" * 64,
    "git_commit": "c" * 40,
    "application_write_id": "write",
}


def test_evidence_never_returns_raw_results_or_untrusted_links():
    operation = {
        "id": uuid4(),
        "service_id": uuid4(),
        "generation": 2,
        "accepted_at": "2026-10-20T00:00:00Z",
        "finished_at": "2026-10-20T00:01:00Z",
        "state": "succeeded",
        "requested_source_commit": "a" * 40,
        "result": {
            "source_commit": "b" * 40,
            "git_commit": "c" * 40,
            "image_digest": "sha256:" + "d" * 64,
            "token": "private-token",
            "url": "https://untrusted.invalid/secret",
        },
    }
    evidence = operation_evidence(operation)
    assert len(evidence["records"]) == 6
    links = [r["href"] for r in evidence["records"] if r["href"]]
    assert links == ["https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/" + "b" * 40]
    assert "private-token" not in str(evidence) and "untrusted.invalid" not in str(evidence)
    assert evidence["coverage"] == "catalog_summary"


@pytest.mark.parametrize("value", [None, {}, ["private"], "https://untrusted.invalid", "A" * 40])
def test_evidence_ignores_malformed_source_values(value):
    evidence = operation_evidence(
        {
            "id": uuid4(),
            "service_id": uuid4(),
            "generation": 1,
            "accepted_at": "recorded",
            "finished_at": None,
            "state": "accepted",
            "result": {"source_commit": value},
        }
    )
    assert len(evidence["records"]) == 1
    assert evidence["records"][0]["recorded_at"] == "recorded"


@pytest.mark.parametrize(
    "kind,state,run,result,steps",
    [
        ("create", "accepted", None, None, [0]),
        ("create", "running", "run", None, [0, 1]),
        ("create", "succeeded", "run", VERIFIED, [0, 1, 2, 3, 4, 5]),
        ("release", "succeeded", "run", VERIFIED, [0, 1, 3, 4, 5]),
        ("delete", "accepted", None, None, [0]),
        ("delete", "succeeded", "run", {"status": "absent"}, [0, 2, 5]),
        # A step without a record stays open, whatever happened around it.
        ("create", "succeeded", None, VERIFIED, [0, 2, 3, 4, 5]),
        ("create", "succeeded", "run", VERIFIED | {"environment": "local"}, [0, 1, 3, 4, 5]),
        ("create", "succeeded", "run", VERIFIED | {"git_commit": None}, [0, 1, 2, 4, 5]),
        ("create", "succeeded", "run", {k: v for k, v in VERIFIED.items() if k != "status"}, [0, 1, 5]),
        ("create", "failed", "run", {"error_code": "DEPLOYMENT_PROOF_REJECTED"}, [0, 1, 5]),
        ("create", "succeeded", "run", "text", [0, 1, 5]),
        (None, None, None, None, []),
    ],
)
def test_only_a_step_with_its_own_record_is_shown_as_recorded(kind, state, run, result, steps):
    assert recorded_steps(kind, state, run, result) == steps


@pytest.mark.integration
def test_every_view_names_the_recorded_steps_and_the_list_keeps_the_result_back(
    client, catalog_settings, headers
):
    accepted = client.post(
        "/v1/services", json={"name": "steps-" + uuid4().hex[:12], "team": "demo-team"}, headers=headers
    ).json()
    service, operation = accepted["service_id"], accepted["operation_id"]

    def views():
        # Other tests leave services behind, and the oldest ones come first.
        pages = (
            client.get("/v1/services", params={"limit": 100, "offset": offset}, headers=headers).json()
            for offset in range(0, 5000, 100)
        )
        row = next(r for page in pages for r in page if r["id"] == service)
        assert not {"operation_run", "operation_result", "result"} & row.keys()
        history = client.get(f"/v1/services/{service}/operations", headers=headers).json()["items"][0]
        assert "result" not in history
        single = client.get(f"/v1/operations/{operation}", headers=headers).json()
        return [row["operation_recorded_steps"], history["recorded_steps"], single["recorded_steps"]]

    assert views() == [[0]] * 3
    with psycopg.connect(catalog_settings.conninfo("owner")) as c:
        # A synthetic result. No workflow or external execution is claimed.
        c.execute(
            "UPDATE catalog.operations SET state='running',workflow_run_id='run',workflow_namespace='test' WHERE id=%s",
            (operation,),
        )
    assert views() == [[0, 1]] * 3
    with psycopg.connect(catalog_settings.conninfo("owner")) as c:
        c.execute(
            "UPDATE catalog.operations SET state='succeeded',execution_step='complete',"
            "finished_at=clock_timestamp(),result=%s::jsonb WHERE id=%s",
            (json.dumps(VERIFIED), operation),
        )
    assert views() == [[0, 1, 2, 3, 4, 5]] * 3


@pytest.mark.integration
def test_history_is_bounded_ordered_and_safe_across_new_generations(client, catalog_settings, headers):
    accepted = client.post(
        "/v1/services", json={"name": "history-" + uuid4().hex[:12], "team": "demo-team"}, headers=headers
    ).json()
    service_id = accepted["service_id"]

    def append_generation(generation):
        with psycopg.connect(catalog_settings.conninfo("owner")) as c:
            # Synthetic history fixtures: no workflow or external execution is claimed.
            c.execute(
                "UPDATE catalog.operations SET state='running' WHERE service_id=%s AND state='accepted'",
                (service_id,),
            )
            c.execute(
                "UPDATE catalog.operations SET state='succeeded', finished_at=clock_timestamp() WHERE service_id=%s AND state='running'",
                (service_id,),
            )
            operation_id = uuid4()
            c.execute(
                """INSERT INTO catalog.operations
                (id,service_id,team_id,issuer,subject,idempotency_key,request_hash,request,workflow_id,kind,generation)
                SELECT %s,s.id,s.team_id,%s,%s,%s,%s,'{}',%s,'release',%s
                FROM catalog.services s WHERE s.id=%s""",
                (
                    operation_id,
                    catalog_settings.issuer,
                    DEVELOPER,
                    str(uuid4()),
                    "a" * 64,
                    "test-history-" + uuid4().hex,
                    generation,
                    service_id,
                ),
            )
            c.execute("INSERT INTO catalog.outbox(operation_id) VALUES (%s)", (operation_id,))
            c.execute("UPDATE catalog.services SET generation=%s WHERE id=%s", (generation, service_id))

    append_generation(2)
    append_generation(3)
    path = f"/v1/services/{service_id}/operations"
    first = client.get(path, params={"limit": 2}, headers=headers).json()
    assert [o["generation"] for o in first["items"]] == [3, 2]
    assert first["next_before_generation"] == 2
    assert all(
        not {"result", "request", "issuer", "subject", "idempotency_key"} & row.keys()
        for row in first["items"]
    )
    append_generation(4)
    older = client.get(path, params={"limit": 2, "before_generation": 2}, headers=headers).json()
    assert [o["generation"] for o in older["items"]] == [1]
    assert older["next_before_generation"] is None
    empty = client.get(path, params={"before_generation": 1}, headers=headers)
    assert empty.status_code == 200 and empty.json()["items"] == []


@pytest.mark.integration
def test_read_models_enforce_membership_scopes_and_revocation(client, catalog_settings, headers, token):
    accepted = client.post(
        "/v1/services", json={"name": "reads-" + uuid4().hex[:12], "team": "demo-team"}, headers=headers
    ).json()
    paths = [
        f"/v1/services/{accepted['service_id']}/operations",
        f"/v1/operations/{accepted['operation_id']}/evidence",
    ]
    for path in paths:
        assert client.get(path, headers={"Authorization": f"Bearer {token(sub=READER)}"}).status_code == 200
        assert (
            client.get(
                path, headers={"Authorization": f"Bearer {token(sub=OUTSIDER, teams=['demo-team'])}"}
            ).status_code
            == 404
        )
        assert client.get(path).status_code == 401
        assert (
            client.get(path, headers={"Authorization": f"Bearer {token(scope='platform:write')}"}).status_code
            == 403
        )
    with psycopg.connect(catalog_settings.conninfo("owner")) as c:
        c.execute("DELETE FROM catalog.memberships WHERE subject=%s", (READER,))
    try:
        for path in paths:
            assert (
                client.get(path, headers={"Authorization": f"Bearer {token(sub=READER)}"}).status_code == 404
            )
    finally:
        with psycopg.connect(catalog_settings.conninfo("owner")) as c:
            c.execute(
                "INSERT INTO catalog.memberships(team_id,issuer,subject,role) SELECT id,%s,%s,'reader' FROM catalog.teams WHERE slug='demo-team'",
                (catalog_settings.issuer, READER),
            )


@pytest.mark.integration
def test_evidence_route_projects_only_recorded_safe_fields(client, catalog_settings, headers):
    accepted = client.post(
        "/v1/services", json={"name": "proof-" + uuid4().hex[:12], "team": "demo-team"}, headers=headers
    ).json()
    with psycopg.connect(catalog_settings.conninfo("owner")) as c:
        c.execute(
            "UPDATE catalog.operations SET result=%s::jsonb WHERE id=%s",
            (json.dumps({"source_commit": "b" * 40, "token": "private-token"}), accepted["operation_id"]),
        )
    response = client.get(f"/v1/operations/{accepted['operation_id']}/evidence", headers=headers)
    assert response.status_code == 200 and "private-token" not in response.text
    assert [r["label"] for r in response.json()["records"]] == [
        "Request acceptance",
        "Recorded executor source",
    ]
    assert not any(r["label"] == "Recorded outcome" for r in response.json()["records"])


@pytest.mark.integration
@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "before_generation=0",
        "before_generation=no",
        "before_generation=9223372036854775808",
    ],
)
def test_history_rejects_unbounded_or_invalid_pages(client, headers, query):
    assert client.get(f"/v1/services/{uuid4()}/operations?{query}", headers=headers).status_code == 422


@pytest.mark.parametrize(
    "state,endpoint,shown",
    [
        (
            "succeeded",
            "http://idp-1.us-east-1.elb.amazonaws.com/health/ready",
            "http://idp-1.us-east-1.elb.amazonaws.com",
        ),
        ("succeeded", "http://127.0.0.1:8080/health/ready", "http://127.0.0.1:8080"),
        ("running", "http://idp-1.us-east-1.elb.amazonaws.com/health/ready", None),
        ("succeeded", "http://user:secret@idp.example/health/ready", None),
        ("succeeded", "javascript:alert(1)//health/ready", None),
        ("succeeded", "http://idp.example/health/ready?token=secret", None),
        ("succeeded", None, None),
    ],
)
def test_the_team_sees_where_its_finished_service_answers(state, endpoint, shown):
    now = datetime(2026, 12, 25, tzinfo=UTC)
    operation = {
        "id": "o",
        "service_id": "s",
        "generation": 1,
        "state": state,
        "accepted_at": now,
        "finished_at": now if state == "succeeded" else None,
        "requested_source_commit": None,
        "result": {"endpoint": endpoint},
    }
    found = [r for r in operation_evidence(operation)["records"] if r["kind"] == "output"]
    assert [r["value"] for r in found] == ([shown] if shown else [])
