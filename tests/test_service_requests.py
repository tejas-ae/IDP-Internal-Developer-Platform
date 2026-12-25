"""Requests from the portal: how they are reserved, carried out one by one, and what stops them."""

import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_core import portal_requests as requests
from platform_core.workflow_catalog import WorkflowCatalog

pytestmark = pytest.mark.integration
SOURCE = "d" * 40


@pytest.fixture
def owner(catalog_settings):
    with ConnectionPool(catalog_settings.conninfo("owner"), min_size=1, max_size=2) as pool:
        with pool.connection() as c:
            # Other tests leave requests behind. Only the ones of this test may be waiting.
            c.execute("UPDATE catalog.outbox SET quarantined_at=now() WHERE delivered_at IS NULL")
        yield pool


@pytest.fixture
def ask(client, headers, owner):
    def request(name=None):
        # The catalog of all tests is the same one, and a name can be used only once.
        body = {"team": "demo-team", "name": f"{name or 'asked'}-{uuid4().hex[:8]}"}
        keyed = headers | {"Idempotency-Key": uuid4().hex}
        accepted = client.post("/v1/services", json=body, headers=keyed)
        assert accepted.status_code == 202
        return accepted.json() | {"name": body["name"]}

    return request


@pytest.fixture
def operation(client, headers):
    return lambda asked: client.get(f"/v1/operations/{asked['operation_id']}", headers=headers).json()


def claim(settings, namespace):
    """What the dispatcher of this namespace would take."""
    with ConnectionPool(settings.conninfo("dispatcher"), min_size=1, max_size=1) as pool:
        return WorkflowCatalog(pool).claim(str(uuid4()), namespace, namespace, 15)


def test_without_a_reservation_another_dispatcher_takes_the_request(ask, catalog_settings):
    asked = ask()
    assert claim(catalog_settings, "complete-somebodyelse")["operation_id"] == asked["operation_id"]


def test_a_reserved_request_goes_only_to_its_own_dispatcher(ask, owner, catalog_settings):
    first, second = ask(), ask()
    assert [r["operation_id"] for r in requests.reserve(owner)] == [
        first["operation_id"],
        second["operation_id"],
    ]
    assert claim(catalog_settings, "complete-somebodyelse") is None
    own = claim(catalog_settings, requests.namespace(second["service_id"]))
    assert own["operation_id"] == second["operation_id"]
    assert own["workflow_type"] == "AwsServiceRequestWorkflowV1"


def test_reserving_again_changes_nothing_and_started_requests_leave_the_list(ask, owner, catalog_settings):
    asked, before = ask(), requests.on_aws(owner)
    assert asked["service_id"] not in before
    assert requests.reserve(owner) == requests.reserve(owner)
    claim(catalog_settings, requests.namespace(asked["service_id"]))
    assert requests.waiting(owner) == [] and sorted(requests.on_aws(owner)) == sorted(
        [*before, asked["service_id"]]
    )


def test_the_portal_sees_when_work_starts_and_when_it_stops(ask, owner, operation):
    asked = ask()
    requests.begin(owner, asked["operation_id"])
    assert operation(asked)["execution_step"] == "preparing"
    requests.needs_a_look(owner, asked["operation_id"])
    assert operation(asked)["execution_step"] == "reconciliation_required"
    assert operation(asked)["state"] == "accepted"


def test_the_address_has_no_path():
    assert requests.address({"endpoint": "http://a.example/health/ready"}) == "http://a.example"
    assert requests.address('{"endpoint": null}') is None and requests.address(None) is None


@pytest.fixture
def command(monkeypatch, tmp_path, catalog_settings, owner):
    """The real command and catalog. Every step that would reach AWS, the cluster or GitHub is a note."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("service_requests")
    world = SimpleNamespace(
        module=module,
        steps=[],
        fail=None,
        secrets=list(module.publisher.SECRETS),
        folder=tmp_path / "services",
        digest="sha256:" + "a" * 64,
    )
    (tmp_path / "context.json").write_text(json.dumps({"account_id": "111122223333"}))
    (tmp_path / "foundation.tfvars.json").write_text(
        json.dumps({"state_bucket_name": "idp-state-" + "a" * 20})
    )

    def step(name, answer=None):
        def run(*args, **kwargs):
            world.steps.append(name)
            if world.fail == name:
                raise RuntimeError("simulated_" + name)
            return answer(*args) if callable(answer) else answer

        return run

    session = module.PortalSession
    snapshot = {"publication": {"candidate_commit": "c" * 40}, "image_digest": world.digest}
    monkeypatch.setattr(session, "start", step("start"))
    monkeypatch.setattr(session, "publish", step("publish", (snapshot, {"run_id": 1})))
    monkeypatch.setattr(session, "submit", step("submit"))
    monkeypatch.setattr(session, "route", step("route", ({"target_group_arn": "tg", "hostname": "h"}, {})))
    monkeypatch.setattr(session, "endpoint_proof", step("proof", "seen"))
    monkeypatch.setattr(session, "ownership", lambda self: {"kept": True})
    monkeypatch.setattr(session, "query", lambda self, statement, args: {"value": {"of": args[0]}})

    async def finish(self):
        world.steps.append("finish")
        endpoint = "http://idp-public-1.us-east-1.elb.amazonaws.com/health/ready"
        return {"deployment_observation_id": "seen", "generation": 1, "endpoint": endpoint}, 20

    monkeypatch.setattr(session, "finish_create", finish)
    pod = {"status": {"containerStatuses": [{"imageID": "registry@" + world.digest}]}}
    monkeypatch.setattr(module, "wait_ready", step("deployed"))
    monkeypatch.setattr(module.routing, "wait_public", step("public", pod))
    monkeypatch.setattr(module.routing, "public_url", lambda host: "http://" + host)
    monkeypatch.setattr(module.publisher, "execute", step("publisher role"))

    def github(path, *_):
        if path.startswith("actions/secrets?"):
            return {"secrets": [{"name": name} for name in world.secrets]}
        return {"updated_at": "2026-12-25T00:00:00Z"}

    monkeypatch.setattr(module.publisher, "api", github)
    monkeypatch.setattr(module, "set_secret", lambda name, value: world.secrets.append(name))
    monkeypatch.setattr(module, "aws", lambda *_, **__: {"Role": {"Arn": "arn"}})
    monkeypatch.setattr(
        module, "catalog", lambda: (catalog_settings, {"database": catalog_settings.database})
    )
    monkeypatch.setattr(module, "ready", lambda: SOURCE)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "PRIVATE", tmp_path)
    monkeypatch.setattr(module, "FOLDER", world.folder)
    return world


ORDER = ["start", "publisher role", "publish", "submit", "deployed", "route", "public", "proof", "finish"]


def test_one_request_goes_through_every_step_in_order(command, ask, operation):
    asked = ask("orders")
    ask("later")
    news = command.module.next_step(99)
    assert command.steps == ORDER and f"demo-team/{asked['name']}: finished" in news
    assert "http://idp-public-1.us-east-1.elb.amazonaws.com" in news and "/health" not in news
    journal = json.loads((command.folder / asked["service_id"] / "journal.json").read_text())
    assert journal["create_verified"] and journal["git_branch"] == "delivery-check-" + requests.key(
        asked["service_id"]
    )
    assert journal["source_commit"] == SOURCE and journal["secrets"] == {}
    assert operation(asked)["execution_step"] == "preparing"


@pytest.mark.parametrize("step", [name for name in ORDER if name != "finish"])
def test_a_step_that_fails_ends_the_work_and_is_never_repeated(command, ask, operation, step):
    asked, command.fail = ask("orders"), step
    with pytest.raises(command.module.Stopped, match="stopped: simulated"):
        command.module.next_step(99)
    assert command.steps == ORDER[: ORDER.index(step) + 1]
    assert operation(asked)["execution_step"] == "reconciliation_required"
    folder = command.folder / asked["service_id"]
    assert json.loads((folder / "journal.json").read_text())["stopped"]["reason"] == "simulated_" + step
    assert "simulated_" in (folder / "failure.log").read_text()
    command.fail = None
    with pytest.raises(command.module.Stopped, match="was started before"):
        command.module.next_step(99)
    assert command.steps == ORDER[: ORDER.index(step) + 1]


def test_another_image_than_the_built_one_is_not_accepted(command, ask, monkeypatch):
    ask("orders")
    pod = {"status": {"containerStatuses": [{"imageID": "registry@sha256:" + "b" * 64}]}}
    monkeypatch.setattr(command.module.routing, "wait_public", lambda *_: pod)
    with pytest.raises(command.module.Stopped, match="another image is running"):
        command.module.next_step(99)


def test_the_limit_and_a_missing_login_leave_the_request_waiting(command, ask, operation, monkeypatch):
    asked = ask("orders")
    with pytest.raises(command.module.NotYet, match="web services exist, and --limit allows 0"):
        command.module.next_step(0)

    def expired():
        raise command.module.NotYet("There is no valid AWS login.")

    monkeypatch.setattr(command.module, "ready", expired)
    with pytest.raises(command.module.NotYet, match="no valid AWS login"):
        command.module.next_step(99)
    assert command.steps == [] and operation(asked)["execution_step"] == "accepted"
    assert not command.folder.exists()


def test_one_request_can_be_chosen_by_name(command, ask):
    ask("first")
    second = ask("second")
    assert f"{second['name']}: finished" in command.module.next_step(99, second["name"])
    assert [p.name for p in command.folder.iterdir()] == [second["service_id"]]
    with pytest.raises(command.module.NotYet, match="No request with the name"):
        command.module.next_step(99, "unknown")


def test_nothing_waiting_is_no_problem(command):
    assert command.module.next_step(99) == "Nothing is waiting."


def test_the_account_is_told_to_github_only_once(command, ask):
    command.secrets.clear()
    asked = ask("orders")
    command.module.next_step(99)
    assert command.secrets == command.module.publisher.SECRETS
    journal = json.loads((command.folder / asked["service_id"] / "journal.json").read_text())
    assert set(journal["secrets"]) == set(command.module.publisher.SECRETS)


def test_half_a_configuration_is_not_completed_by_guessing(command, ask):
    command.secrets.pop()
    ask("orders")
    with pytest.raises(command.module.Stopped, match="only some publishing secrets exist"):
        command.module.next_step(99)


def test_a_catalog_that_does_not_answer_is_waited_for(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("service_requests")

    def unreachable(*_):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(module.release, "select_existing_catalog", unreachable)
    monkeypatch.setenv("OPERATOR_CATALOG_DB", "a_catalog")
    with pytest.raises(module.NotYet, match="does not answer"):
        module.next_step(3)


def test_the_watch_says_each_reason_once_and_ends_with_a_stopped_request(command, ask, capsys):
    pauses = []

    def pause(seconds):
        pauses.append(seconds)
        if len(pauses) == 3:
            ask("orders")
            command.fail = "publish"

    with pytest.raises(command.module.Stopped, match="stopped: simulated publish"):
        command.module.watch(99, 10, pause)
    assert capsys.readouterr().out.count("Nothing is waiting.") == 1 and pauses == [10, 10, 10]


def test_the_owner_of_a_role_is_the_service_and_not_the_secret(command):
    module = importlib.import_module("publish_service_image")
    configured = "arn:aws:iam::111122223333:role/idp-publish-" + "a" * 32
    service = "ec9a8e02-eaf3-4686-be5f-b179aa688679"
    assert module.publisher_role(configured, service) == (
        "111122223333",
        "arn:aws:iam::111122223333:role/idp-publish-ec9a8e02eaf34686be5fb179aa688679",
    )
    for wrong in ("arn:aws:iam::111122223333:role/admin", configured + "/x", ""):
        with pytest.raises(RuntimeError, match="publisher_account_not_configured"):
            module.publisher_role(wrong, service)
    with pytest.raises(RuntimeError):
        module.publisher_role(configured, "../" + service)


def test_the_row_of_the_service_stays_as_the_developer_asked(command, ask, catalog_settings):
    asked = ask("orders")
    command.module.next_step(99)
    with psycopg.connect(catalog_settings.conninfo("owner"), row_factory=dict_row) as c:
        row = c.execute("SELECT * FROM catalog.services WHERE id=%s", (asked["service_id"],)).fetchone()
    assert (row["name"], row["template"], row["desired_state"], row["generation"]) == (
        asked["name"],
        "python-http",
        "present",
        1,
    )
