"""Requests for Terraform templates, from the API to the recorded result, with a real catalog."""

from uuid import uuid4

import psycopg
import pytest
from conftest import OUTSIDER, READER
from psycopg.errors import CheckViolation, InsufficientPrivilege, RaiseException
from psycopg.types.json import Jsonb

pytestmark = pytest.mark.integration
PLAN, OTHER_PLAN, TEMPLATE, SOURCE = "a" * 64, "b" * 64, "c" * 64, "d" * 40
VERIFIED = {
    "status": "verified",
    "resources": 5,
    "outputs": [{"name": "instance_id", "label": "Machine ID", "value": "i-0123456789abcdef0"}],
}
ABSENT = {"status": "absent", "resources": 0, "outputs": []}


def ask(client, headers, template="virtual-machine", inputs=None, **changes):
    body = {"team": "demo-team", "name": "machine-" + uuid4().hex[:12], "template": template}
    if inputs is not None:
        body["inputs"] = inputs
    return client.post(
        "/v1/services", json=body | changes, headers=headers | {"Idempotency-Key": uuid4().hex}
    )


@pytest.fixture
def owner(catalog_settings):
    with psycopg.connect(catalog_settings.conninfo("owner"), autocommit=True) as connection:
        yield connection


def call(connection, name, *values):
    marks = ",".join(["%s"] * len(values))
    return connection.execute(f"SELECT catalog.{name}({marks})", values).fetchone()[0]


def refused(connection, message, name, *values):
    with pytest.raises(RaiseException) as failure:
        call(connection, name, *values)
    assert failure.value.diag.message_primary == message


def test_every_team_sees_the_same_templates(client, headers, token):
    listed = client.get("/v1/templates", headers=headers).json()
    assert [t["name"] for t in listed][0] == "python-http"
    machine = next(t for t in listed if t["name"] == "virtual-machine")
    assert machine["delivery"] == "terraform" and machine["creates"] == 5
    assert [field["name"] for field in machine["inputs"]] == ["size", "disk_gb"]
    assert "folder" not in machine and "outputs" not in machine
    outsider = {"Authorization": f"Bearer {token(sub=OUTSIDER)}"}
    assert client.get("/v1/templates", headers=outsider).json() == listed
    assert client.get("/v1/templates").status_code == 401


def test_a_request_waits_for_an_operator_and_keeps_its_settings(client, headers, owner):
    accepted = ask(client, headers, inputs={"disk_gb": 50}).json()
    operation = client.get(f"/v1/operations/{accepted['operation_id']}", headers=headers).json()
    assert operation["state"] == "accepted" and operation["delivery_status"] == "held"
    saved = owner.execute(
        "SELECT o.request->'inputs',b.workflow_type,b.dispatch_state FROM catalog.operations o "
        "JOIN catalog.outbox b ON b.operation_id=o.id WHERE o.id=%s",
        (accepted["operation_id"],),
    ).fetchone()
    assert saved == ({"size": "t4g.small", "disk_gb": 50}, "TerraformServiceV1", "held")


def test_a_web_service_is_accepted_as_before(client, headers, owner):
    accepted = ask(client, headers, template="python-http").json()
    saved = owner.execute(
        "SELECT o.request,b.workflow_type,b.dispatch_state FROM catalog.operations o "
        "JOIN catalog.outbox b ON b.operation_id=o.id WHERE o.id=%s",
        (accepted["operation_id"],),
    ).fetchone()
    assert set(saved[0]) == {"team", "name", "template", "environment"}
    assert saved[1:] == ("ServiceRequestWorkflowV1", "ready")


@pytest.mark.parametrize(
    "template,inputs",
    [
        ("mainframe", None),
        ("virtual-machine", {"size": "p5.48xlarge"}),
        ("virtual-machine", {"disk_gb": 100000}),
        ("virtual-machine", {"account_id": "111122223333"}),
        ("python-http", {"size": "large"}),
        ("virtual-machine", {"disk_gb": [20]}),
    ],
)
def test_a_wrong_request_changes_nothing(client, headers, owner, template, inputs):
    count = "SELECT (SELECT count(*) FROM catalog.services),(SELECT count(*) FROM catalog.operations)"
    before = owner.execute(count).fetchone()
    assert ask(client, headers, template=template, inputs=inputs).status_code == 422
    assert owner.execute(count).fetchone() == before


def test_a_reader_and_another_team_cannot_ask(client, headers, token):
    for subject in (READER, OUTSIDER):
        other = headers | {"Authorization": f"Bearer {token(sub=subject)}"}
        assert ask(client, other).status_code == 403


def test_a_request_is_done_only_after_the_check(client, headers, owner):
    accepted = ask(client, headers).json()
    operation = accepted["operation_id"]
    refused(owner, "ANOTHER_PLAN_WAS_APPROVED", "finish_terraform", operation, PLAN, Jsonb(VERIFIED))
    call(owner, "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)
    running = client.get(f"/v1/operations/{operation}", headers=headers).json()
    assert running["state"] == "running" and running["execution_step"] == "provisioning"
    assert running["delivery_status"] == "delivered"

    refused(owner, "ANOTHER_PLAN_WAS_APPROVED", "finish_terraform", operation, OTHER_PLAN, Jsonb(VERIFIED))
    for wrong in (
        ABSENT,
        VERIFIED | {"resources": 0},
        VERIFIED | {"status": "probably"},
        VERIFIED | {"x": 1},
    ):
        refused(owner, "INVALID_OBSERVATION", "finish_terraform", operation, PLAN, Jsonb(wrong))

    first = call(owner, "finish_terraform", operation, PLAN, Jsonb(VERIFIED))
    assert call(owner, "finish_terraform", operation, PLAN, Jsonb(VERIFIED)) == first
    refused(
        owner, "IMMUTABLE_RESULT", "finish_terraform", operation, PLAN, Jsonb(VERIFIED | {"resources": 4})
    )
    refused(owner, "REQUEST_ALREADY_FINISHED", "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)

    service = client.get(f"/v1/services/{accepted['service_id']}", headers=headers).json()
    assert service["observed_health"] == "healthy" and service["operation_state"] == "succeeded"
    records = client.get(f"/v1/operations/{operation}/evidence", headers=headers).json()["records"]
    machine = next(r for r in records if r["id"] == f"{operation}:output_instance_id")
    assert (machine["label"], machine["value"], machine["node"]) == ("Machine ID", "i-0123456789abcdef0", 5)


def test_a_stopped_apply_continues_with_a_new_plan(client, headers, owner):
    operation = ask(client, headers).json()["operation_id"]
    call(owner, "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)
    call(owner, "begin_terraform", operation, TEMPLATE, OTHER_PLAN, SOURCE)
    refused(owner, "ANOTHER_PLAN_WAS_APPROVED", "finish_terraform", operation, PLAN, Jsonb(VERIFIED))
    assert call(owner, "finish_terraform", operation, OTHER_PLAN, Jsonb(VERIFIED))["status"] == "verified"


def test_the_removal_takes_the_same_way(client, headers, owner):
    accepted = ask(client, headers).json()
    service = accepted["service_id"]
    call(owner, "begin_terraform", accepted["operation_id"], TEMPLATE, PLAN, SOURCE)
    call(owner, "finish_terraform", accepted["operation_id"], PLAN, Jsonb(VERIFIED))
    release = client.post(
        f"/v1/services/{service}/releases",
        json={"expected_generation": 1, "source_commit": SOURCE},
        headers=headers | {"Idempotency-Key": uuid4().hex},
    )
    assert release.status_code == 409

    removal = client.delete(
        f"/v1/services/{service}?expected_generation=1", headers=headers | {"Idempotency-Key": uuid4().hex}
    )
    assert removal.status_code == 202
    operation = removal.json()["operation_id"]
    kind = owner.execute("SELECT workflow_type FROM catalog.outbox WHERE operation_id=%s", (operation,))
    assert kind.fetchone() == ("TerraformServiceV1",)
    call(owner, "begin_terraform", operation, TEMPLATE, OTHER_PLAN, SOURCE)
    refused(owner, "INVALID_OBSERVATION", "finish_terraform", operation, OTHER_PLAN, Jsonb(VERIFIED))
    assert call(owner, "finish_terraform", operation, OTHER_PLAN, Jsonb(ABSENT))["generation"] == 2
    assert client.get(f"/v1/services/{service}", headers=headers).json()["observed_health"] == "absent"


def test_an_operator_can_say_no_while_nothing_was_started(client, headers, owner):
    accepted = ask(client, headers).json()
    refused(owner, "REASON_REQUIRED", "refuse_terraform", accepted["operation_id"], " ")
    answer = call(owner, "refuse_terraform", accepted["operation_id"], "Use the shared machine instead")
    assert answer == {"status": "refused", "reason": "Use the shared machine instead"}
    assert (
        client.get(f"/v1/operations/{accepted['operation_id']}", headers=headers).json()["state"]
        == "cancelled"
    )
    refused(owner, "STALE_OPERATION", "begin_terraform", accepted["operation_id"], TEMPLATE, PLAN, SOURCE)
    started = ask(client, headers).json()["operation_id"]
    call(owner, "begin_terraform", started, TEMPLATE, PLAN, SOURCE)
    refused(owner, "REQUEST_ALREADY_STARTED", "refuse_terraform", started, "too late")


def test_web_services_cannot_take_this_shortcut(client, headers, owner):
    web = ask(client, headers, template="python-http").json()["operation_id"]
    refused(owner, "NOT_A_TERRAFORM_REQUEST", "begin_terraform", web, TEMPLATE, PLAN, SOURCE)


def test_the_api_cannot_approve_its_own_requests(client, headers, catalog_settings):
    operation = ask(client, headers).json()["operation_id"]
    with psycopg.connect(catalog_settings.conninfo("api"), autocommit=True) as api:
        for statement in (
            "SELECT catalog.begin_terraform('{0}','" + TEMPLATE + "','" + PLAN + "','" + SOURCE + "')",
            "SELECT catalog.finish_terraform('{0}','" + PLAN + "','{{}}'::jsonb)",
            "SELECT * FROM catalog.terraform_executions",
            "UPDATE catalog.outbox SET dispatch_state='ready' WHERE operation_id='{0}'",
        ):
            with pytest.raises(InsufficientPrivilege):
                api.execute(statement.format(operation))


def test_the_catalog_refuses_odd_template_names(owner):
    team = owner.execute("SELECT id FROM catalog.teams LIMIT 1").fetchone()[0]
    with pytest.raises(CheckViolation):
        owner.execute(
            "INSERT INTO catalog.services(id,team_id,name,template,environment) VALUES(%s,%s,%s,%s,'dev')",
            (uuid4(), team, "odd-name", "../secrets"),
        )
