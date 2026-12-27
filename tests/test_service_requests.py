"""Requests from the portal: how they are reserved, carried out one by one, and what stops them."""

import importlib
import json
import subprocess
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_api.app import create_app
from platform_core import portal_requests as requests
from platform_core.templates import load_templates
from platform_core.workflow_catalog import WorkflowCatalog

pytestmark = pytest.mark.integration
SOURCE = "d" * 40
WEB = ["python-http"]
# The other tests leave services behind, and all of them count.
LARGE = 1_000_000


@pytest.fixture
def owner(catalog_settings):
    with ConnectionPool(catalog_settings.conninfo("owner"), min_size=1, max_size=2) as pool:
        with pool.connection() as c:
            # Other tests leave requests behind. Only the ones of this test may be waiting.
            c.execute("UPDATE catalog.outbox SET quarantined_at=now() WHERE delivered_at IS NULL")
        yield pool
        with pool.connection() as c:
            # The word of a program that no longer runs would be in the answers of all later tests.
            c.execute("DELETE FROM catalog.watch")


@pytest.fixture
def ask(client, headers, owner):
    def request(name=None, **more):
        # The catalog of all tests is the same one, and a name can be used only once.
        body = {"team": "demo-team", "name": f"{name or 'asked'}-{uuid4().hex[:8]}"} | more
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
    def existing():
        return {row["service_id"] for row in requests.on_aws(owner)}

    asked, before = ask(), existing()
    assert asked["service_id"] not in before
    assert requests.reserve(owner) == requests.reserve(owner)
    claim(catalog_settings, requests.namespace(asked["service_id"]))
    assert requests.waiting(owner) == [] and existing() == before | {asked["service_id"]}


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
        state="running",
        result=None,
        docker=[],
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

    def planned(self):
        # The real step plans the role of the service first. From then on something may exist.
        review = tmp_path / "operator/identity" / self.sid / "review.json"
        review.parent.mkdir(parents=True)
        review.write_text("{}")

    monkeypatch.setattr(session, "start", step("start", planned))
    monkeypatch.setattr(session, "publish", step("publish", (snapshot, {"run_id": 1})))

    def submitted(self, *_):
        # The real step writes this down when Argo CD has the application.
        self.journal["completion_runtime"] = {
            "application_write_id": "w",
            "containers": ["server", "worker"],
            "port": 1,
        }
        self.save()

    world.real_write_version = session.write_version
    monkeypatch.setattr(session, "submit", step("submit", submitted))
    monkeypatch.setattr(session, "desired", lambda self: snapshot)
    world.real_state = session.state
    monkeypatch.setattr(session, "state", lambda self: {"state": world.state, "result": world.result})
    monkeypatch.setattr(module, "wake", lambda journal: world.steps.append("wake"))
    monkeypatch.setattr(module, "signed_in", lambda: None)
    monkeypatch.setattr(module.removal, "docker", lambda *words: world.docker.append(words))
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
        if path == "git/ref/heads/main":
            return {"object": {"sha": SOURCE}}
        return {"updated_at": "2026-12-25T00:00:00Z"}

    monkeypatch.setattr(module.publisher, "api", github)
    monkeypatch.setattr(module, "set_secret", lambda name, value: world.secrets.append(name))
    monkeypatch.setattr(module, "aws", lambda *_, **__: {"Role": {"Arn": "arn"}})
    monkeypatch.setattr(
        module, "catalog", lambda: (catalog_settings, {"database": catalog_settings.database})
    )
    monkeypatch.setattr(module, "ready", lambda: SOURCE)
    templates = load_templates(module.ROOT)
    monkeypatch.setattr(module, "load_templates", lambda root: dict(templates))
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "PRIVATE", tmp_path)
    monkeypatch.setattr(module, "FOLDER", world.folder)
    return world


ORDER = ["start", "publisher role", "publish", "submit", "deployed", "route", "public", "proof", "finish"]
BEFORE = ORDER[: ORDER.index("deployed")]


def test_a_creation_whose_result_is_recorded_only_writes_its_records(command, ask):
    """The program was stopped after the catalog had the result, and before its own files were written."""
    asked, command.fail = ask("orders"), "proof"
    with pytest.raises(command.module.Stopped):
        command.module.next_step(LARGE, WEB)
    command.fail, command.steps[:] = None, []
    command.state, command.result = "succeeded", {"endpoint": "http://h/health/ready", "generation": 1}
    assert "http://h" in command.module.next_step(LARGE, WEB, asked["name"])
    assert command.steps == ["wake"]
    folder = command.folder / asked["service_id"]
    assert json.loads((folder / "create-result.json").read_text()) == command.result


def test_a_creation_that_stops_again_can_be_continued_again(command, ask, operation):
    asked, command.fail = ask("orders"), "route"
    for _ in range(2):
        with pytest.raises(command.module.Stopped, match="stopped"):
            command.module.next_step(LARGE, WEB, asked["name"])
        assert operation(asked)["execution_step"] == "reconciliation_required"
    command.fail = None
    assert "finished after" in command.module.next_step(LARGE, WEB, asked["name"])


def test_two_programs_never_continue_the_same_creation(command, ask):
    asked, command.fail = ask("orders"), "route"
    with pytest.raises(command.module.Stopped):
        command.module.next_step(LARGE, WEB)
    with (
        command.module.launch_lock(command.folder / asked["service_id"]),
        pytest.raises(command.module.NotYet, match="Another program is working"),
    ):
        command.module.next_step(LARGE, WEB, asked["name"])


def test_one_request_goes_through_every_step_in_order(command, ask, operation):
    asked = ask("orders")
    ask("later")
    news = command.module.next_step(LARGE, WEB)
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
        command.module.next_step(LARGE, WEB)
    assert command.steps == ORDER[: ORDER.index(step) + 1]
    assert operation(asked)["execution_step"] == "reconciliation_required"
    folder = command.folder / asked["service_id"]
    assert json.loads((folder / "journal.json").read_text())["stopped"]["reason"] == "simulated_" + step
    assert "simulated_" in (folder / "failure.log").read_text()
    command.fail = None
    # The watch leaves it to a person.
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."
    assert command.steps == ORDER[: ORDER.index(step) + 1]
    if step == "start":
        return
    if step in BEFORE:
        # A second run could build or create something twice.
        with pytest.raises(command.module.Stopped, match="before its app was deployed.*Look into"):
            command.module.next_step(LARGE, WEB, asked["name"])
        assert command.steps == ORDER[: ORDER.index(step) + 1]
        return
    command.steps.clear()
    assert "finished after" in command.module.next_step(LARGE, WEB, asked["name"])
    assert command.steps == ["wake", *ORDER[ORDER.index("deployed") :]]
    assert command.docker == [("start", "server", "worker")]
    assert json.loads((folder / "journal.json").read_text())["create_verified"] is True
    with pytest.raises(command.module.NotYet, match="was created already"):
        command.module.next_step(LARGE, WEB, asked["name"])


def test_a_creation_that_stopped_before_its_first_plan_begins_again(command, ask, operation):
    """Docker was not running, or the login had ended. Nothing exists, so a person can start over."""
    asked, command.fail = ask("orders"), "start"
    with pytest.raises(command.module.Stopped):
        command.module.next_step(LARGE, WEB)
    folder, command.fail = command.folder / asked["service_id"], None
    journal = json.loads((folder / "journal.json").read_text())
    journal["completion_runtime"] = {"containers": ["server"]}
    (folder / "journal.json").write_text(json.dumps(journal))
    with command.module.launch_lock(folder), pytest.raises(command.module.NotYet, match="Another program"):
        command.module.next_step(LARGE, WEB, asked["name"])
    # On its own the watch does not try again.
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."
    command.steps.clear()
    assert "finished after" in command.module.next_step(LARGE, WEB, asked["name"])
    assert command.steps == ORDER and operation(asked)["execution_step"] == "preparing"
    [kept] = (command.module.PRIVATE / "stopped").iterdir()
    assert kept.name.startswith(asked["service_id"])
    assert "simulated_start" in (kept / "failure.log").read_text()
    assert command.docker == [("stop", "server"), ("rename", "server", "server-stopped-" + kept.name[37:])]


def test_a_creation_with_a_plan_never_begins_again(command, ask):
    asked, command.fail = ask("orders"), "start"
    with pytest.raises(command.module.Stopped):
        command.module.next_step(LARGE, WEB)
    review = command.module.PRIVATE / "operator/identity" / asked["service_id"] / "review.json"
    review.parent.mkdir(parents=True)
    review.write_text("{}")
    command.fail = None
    with pytest.raises(command.module.Stopped, match="before its app was deployed.*Look into"):
        command.module.next_step(LARGE, WEB, asked["name"])
    assert command.steps == ["start"] and command.docker == []


def test_another_image_than_the_built_one_is_not_accepted(command, ask, monkeypatch):
    ask("orders")
    pod = {"status": {"containerStatuses": [{"imageID": "registry@sha256:" + "b" * 64}]}}
    monkeypatch.setattr(command.module.routing, "wait_public", lambda *_: pod)
    with pytest.raises(command.module.Stopped, match="another image is running"):
        command.module.next_step(LARGE, WEB)


def test_the_budget_and_a_missing_login_leave_the_request_waiting(command, ask, operation, monkeypatch):
    asked = ask("orders")
    with pytest.raises(command.module.NotYet, match="waiting.*and --budget allows \\$10"):
        command.module.next_step(10, WEB)

    def expired():
        raise command.module.NotYet("There is no valid AWS login.")

    monkeypatch.setattr(command.module, "ready", expired)
    with pytest.raises(command.module.NotYet, match="no valid AWS login"):
        command.module.next_step(LARGE, WEB)
    assert command.steps == [] and operation(asked)["execution_step"] == "accepted"
    assert not command.folder.exists()


def test_one_request_can_be_chosen_by_name(command, ask):
    ask("first")
    second = ask("second")
    assert f"{second['name']}: finished" in command.module.next_step(LARGE, WEB, second["name"])
    assert [p.name for p in command.folder.iterdir()] == [second["service_id"]]
    with pytest.raises(command.module.NotYet, match="No request with the name"):
        command.module.next_step(LARGE, WEB, "unknown")


def test_nothing_waiting_is_no_problem(command):
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."


def test_the_account_is_told_to_github_only_once(command, ask):
    command.secrets.clear()
    asked = ask("orders")
    command.module.next_step(LARGE, WEB)
    assert command.secrets == command.module.publisher.SECRETS
    journal = json.loads((command.folder / asked["service_id"] / "journal.json").read_text())
    assert set(journal["secrets"]) == set(command.module.publisher.SECRETS)


def test_half_a_configuration_is_not_completed_by_guessing(command, ask):
    command.secrets.pop()
    ask("orders")
    with pytest.raises(command.module.Stopped, match="only some publishing secrets exist"):
        command.module.next_step(LARGE, WEB)


def test_a_catalog_that_does_not_answer_is_waited_for(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("service_requests")

    def unreachable(*_):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(module.release, "select_existing_catalog", unreachable)
    monkeypatch.setenv("OPERATOR_CATALOG_DB", "a_catalog")
    with pytest.raises(module.NotYet, match="does not answer"):
        module.next_step(LARGE, WEB)


def test_the_watch_says_each_reason_once_and_goes_on_after_a_stopped_request(command, ask, operation, capsys):
    pauses, asked = [], {}

    class Enough(Exception):
        pass

    def pause(seconds):
        pauses.append(seconds)
        if len(pauses) == 3:
            asked["first"], command.fail = ask("orders"), "publish"
        if len(pauses) == 5:
            asked["second"], command.fail = ask("later"), None
        if len(pauses) == 8:
            raise Enough

    with pytest.raises(Enough):
        command.module.watch(LARGE, WEB, 10, pause)
    said = capsys.readouterr().out
    # Once before the first request, once after it stopped, once after the second one was finished.
    assert said.count("Nothing is waiting.") == 3 and set(pauses) == {10}
    assert said.count("stopped: simulated publish") == 1
    assert f"{asked['second']['name']}: finished" in said
    assert operation(asked["first"])["execution_step"] == "reconciliation_required"


@pytest.fixture
def starts(client, headers):
    """What the form for a new service learns about each kind."""
    return lambda: {t["name"]: t["starts"] for t in client.get("/v1/templates", headers=headers).json()}


def test_everybody_can_read_why_a_request_waits(terraform, ask, operation, starts):
    """The first request from an agent on a real installation was for a machine. The portal had promised that it
    starts by itself, and nobody could see that it waited for a person."""
    module, kinds = terraform.module, [*WEB, "storage-bucket"]
    machine, first, second = ask("vm", template="virtual-machine"), ask("orders"), ask("later")
    # Nobody has ever looked, as in local development. Then nothing is claimed.
    assert operation(machine)["waits"] is None and set(starts().values()) == {None}

    module.tell(LARGE, kinds, 10)
    waits = operation(machine)["waits"]
    assert waits["because"].endswith(f'starts it with "service_requests.py create {machine["name"]}".')
    assert (waits["by_itself"], waits["watched"]) == (False, True)
    # The one that is free to start has no reason to wait, and the one behind it has.
    assert operation(first)["waits"] | {"looked_at": None} == {
        "by_itself": True,
        "because": None,
        "watched": True,
        "looked_at": None,
    }
    assert operation(second)["waits"]["because"] == module.ITS_TURN
    known = starts()
    assert (known["python-http"], known["storage-bucket"]) == ("by itself", "by itself")
    assert known["virtual-machine"] == "by hand" and None not in known.values()

    module.tell(1, kinds, 10)
    assert operation(first)["waits"]["because"] == operation(second)["waits"]["because"] == module.TOO_MUCH
    module.next_step(LARGE, WEB, first["name"])
    assert operation(first)["waits"] is None


def test_after_a_while_without_a_word_nobody_is_looking(terraform, ask, operation, owner, starts):
    asked = ask("orders")
    with owner.connection() as c:
        requests.write_down(owner, WEB, {}, 60)
        assert operation(asked)["waits"]["watched"] and starts()["python-http"] == "by itself"
        c.execute("UPDATE catalog.watch SET good_until=clock_timestamp()-interval '1 second'")
    waits = operation(asked)["waits"]
    assert not waits["watched"] and waits["by_itself"] and waits["looked_at"]
    assert starts()["python-http"] == "not now" and starts()["virtual-machine"] == "by hand"


def test_the_word_is_good_until_the_work_is_done(terraform, ask, owner):
    def minutes():
        with owner.connection() as c:
            left = c.execute("SELECT good_until-looked_at FROM catalog.watch").fetchone()[0]
        return left.total_seconds() / 60

    terraform.module.tell(LARGE, WEB, 60)
    assert minutes() == pytest.approx(3, abs=0.1)
    ask("orders")
    terraform.module.tell(LARGE, WEB, 60)
    assert minutes() == pytest.approx(60, abs=0.1)
    # Nothing starts without a login, so the next look comes soon.
    terraform.module.tell(LARGE, WEB, 60, "There is no valid AWS login.")
    assert minutes() == pytest.approx(3, abs=0.1)


def test_the_watch_tells_what_is_missing_and_takes_it_back(command, ask, operation, monkeypatch, capsys):
    asked, seen = ask("orders"), []

    def ready():
        raise command.module.NotReady("There is no valid AWS login.")

    class Enough(Exception):
        pass

    def pause(_):
        seen.append(operation(asked))
        monkeypatch.setattr(command.module, "ready", lambda: SOURCE)
        if len(seen) == 2:
            raise Enough

    monkeypatch.setattr(command.module, "ready", ready)
    with pytest.raises(Enough):
        command.module.watch(LARGE, WEB, 10, pause)
    assert seen[0]["waits"]["because"] == "Nothing can start right now. There is no valid AWS login."
    assert seen[1]["waits"] is None and f"{asked['name']}: finished" in capsys.readouterr().out


def test_a_deletion_that_waits_for_a_person_says_so_too(terraform, leave, operation):
    left = leave("jobs", template="message-queue")
    terraform.module.tell(LARGE, ["message-queue"], 10)
    assert operation(left)["waits"]["because"] == terraform.module.ELSEWHERE
    records = terraform.folder.parent / "operator/template" / left["service_id"]
    records.mkdir(parents=True)
    (records / "last-result.json").write_text("{}")
    terraform.module.tell(LARGE, WEB, 10)
    assert f'"service_requests.py delete {left["name"]}"' in operation(left)["waits"]["because"]
    terraform.module.tell(LARGE, ["message-queue"], 10)
    assert operation(left)["waits"]["because"] is None


def test_a_creation_that_stopped_halfway_belongs_to_a_person(command, ask, operation, owner):
    asked, command.fail = ask("orders"), "start"
    with pytest.raises(command.module.Stopped):
        command.module.next_step(LARGE, WEB)
    with owner.connection() as c:
        c.execute(
            "UPDATE catalog.operations SET execution_step='accepted',state='accepted' WHERE id=%s",
            (asked["operation_id"],),
        )
        c.execute(
            "UPDATE catalog.outbox SET delivered_at=NULL WHERE operation_id=%s", (asked["operation_id"],)
        )
    command.module.tell(LARGE, WEB, 10)
    assert operation(asked)["waits"]["because"] == command.module.HALFWAY


def test_the_watch_survives_a_lost_database_and_goes_on(command, monkeypatch, capsys):
    answers = [psycopg.OperationalError("the laptop was asleep"), "Nothing is waiting."]

    def step(*_):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    class Enough(Exception):
        pass

    def pause(seconds):
        if not answers:
            raise Enough

    monkeypatch.setattr(command.module, "next_step", step)
    monkeypatch.setattr(command.module, "tell", lambda *_: None)
    with pytest.raises(Enough):
        command.module.watch(LARGE, WEB, 10, pause)
    said = capsys.readouterr().out
    assert "unexpected happened: OperationalError" in said and "asleep" not in said
    assert "Nothing is waiting." in said
    assert "asleep" in (command.folder.parent / "watch-failure.log").read_text()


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
    command.module.next_step(LARGE, WEB)
    with psycopg.connect(catalog_settings.conninfo("owner"), row_factory=dict_row) as c:
        row = c.execute("SELECT * FROM catalog.services WHERE id=%s", (asked["service_id"],)).fetchone()
    assert (row["name"], row["template"], row["desired_state"], row["generation"]) == (
        asked["name"],
        "python-http",
        "present",
        1,
    )


@pytest.fixture
def terraform(command, monkeypatch):
    """The two halves of the template command as notes. Their own tests run them for real."""
    changes = [{"address": "aws_sqs_queue.messages"}, {"address": "aws_sqs_queue.failed"}]

    def plan(service):
        command.steps.append(("plan", service))
        if command.fail == "plan":
            raise RuntimeError("simulated_plan")
        return {"changes": changes, "plan_sha256": "e" * 64}

    def apply(service, checksum):
        command.steps.append(("apply", service, checksum))
        if command.fail == "apply":
            raise RuntimeError("simulated_apply")
        return {"outputs": [{"name": "queue_url", "label": "Queue address", "value": "https://sqs/q"}]}

    monkeypatch.setattr(command.module, "plan", plan)
    monkeypatch.setattr(command.module, "apply", apply)
    monkeypatch.setattr(command.module, "signed_in", lambda: command.steps.append("signed in"))
    return command


def test_another_kind_is_created_only_when_it_was_allowed(terraform, ask, operation):
    asked = ask("jobs", template="message-queue", inputs={"keep_days": 7})
    with pytest.raises(terraform.module.NotYet, match="waiting for a person. .* only python-http"):
        terraform.module.next_step(LARGE, WEB)
    assert terraform.steps == [] and operation(asked)["execution_step"] == "accepted"
    news = terraform.module.next_step(LARGE, [*WEB, "message-queue"])
    service = asked["service_id"]
    assert terraform.steps == ["signed in", ("plan", service), ("apply", service, "e" * 64)]
    assert f"demo-team/{asked['name']}: finished" in news and "Queue address: https://sqs/q" in news


def test_a_person_can_name_a_request_of_any_kind(terraform, ask):
    asked = ask("jobs", template="message-queue")
    assert "finished" in terraform.module.next_step(LARGE, WEB, asked["name"])


@pytest.mark.parametrize("step", ["plan", "apply"])
def test_terraform_that_stops_is_shown_and_not_repeated(terraform, ask, operation, step):
    asked, terraform.fail = ask("jobs", template="message-queue"), step
    kinds = ["message-queue"]
    with pytest.raises(terraform.module.Stopped, match=f"stopped: simulated {step}"):
        terraform.module.next_step(LARGE, kinds)
    assert operation(asked)["execution_step"] == "reconciliation_required"
    assert "simulated_" in (terraform.folder / asked["service_id"] / "failure.log").read_text()
    terraform.fail, done = None, list(terraform.steps)
    assert terraform.module.next_step(LARGE, kinds) == "Nothing is waiting."
    with pytest.raises(terraform.module.Stopped, match="was started before"):
        terraform.module.next_step(LARGE, kinds, asked["name"])
    assert terraform.steps == done


def test_a_small_request_may_pass_one_that_is_too_large(terraform, ask, operation):
    kinds = ["virtual-machine", "message-queue"]
    large = ask("machine", template="virtual-machine", inputs={"size": "t4g.large", "disk_gb": 200})
    free = ask("jobs", template="message-queue")
    settings, _ = terraform.module.catalog()
    waiting, spent, _ = terraform.module.look(settings)
    assert [r["dollars"] for r in waiting] == [65.06, 0]
    assert free["name"] in terraform.module.next_step(spent + 65, kinds)
    assert operation(large)["execution_step"] == "accepted"
    # Alone, the large one still does not fit.
    with pytest.raises(terraform.module.NotYet, match=f"{large['name']}: waiting"):
        terraform.module.next_step(spent + 65, kinds)


def test_the_cost_of_a_kind_that_left_this_version_is_not_guessed(terraform, ask, monkeypatch):
    ask("jobs", template="message-queue")
    known = terraform.module.load_templates(terraform.module.ROOT)
    known.pop("message-queue")
    monkeypatch.setattr(terraform.module, "load_templates", lambda root: known)
    with pytest.raises(terraform.module.NotYet, match="no template called message-queue"):
        terraform.module.next_step(LARGE, WEB)


def test_the_list_shows_the_cost_and_who_has_to_act(terraform, ask, capsys):
    ask("shop")
    ask("machine", template="virtual-machine")
    terraform.module.show(75, WEB)
    shop, machine, total, start = capsys.readouterr().out.splitlines()
    assert "about $24 a month" in shop and "person" not in shop
    assert "about $14 a month" in machine and machine.endswith("waits for a person")
    assert "2 waiting." in total and "of $75 a month" in total and SOURCE[:12] in start


@pytest.fixture
def head(command, monkeypatch):
    """What GitHub answers about main. Each look takes the next answer."""
    world = SimpleNamespace(heads=[SOURCE], checked=lambda commit: None, session=None)
    monkeypatch.setattr(
        command.module.publisher,
        "api",
        lambda path: {"object": {"sha": world.heads.pop(0) if len(world.heads) > 1 else world.heads[0]}},
    )
    monkeypatch.setattr(command.module.release.creation, "preflight", lambda commit: world.checked(commit))
    journal = {"source_commit": SOURCE, "create_source_commit": SOURCE}
    world.session = SimpleNamespace(journal=journal, save=lambda: None)
    return world


def test_an_unchanged_main_is_built_as_planned(command, head):
    head.checked = lambda commit: pytest.fail("Nothing has to be checked again")
    command.module.newest_source(head.session)
    assert head.session.journal["source_commit"] == SOURCE


def test_a_main_that_moved_is_built_only_after_its_checks(command, head):
    pauses, answers = [], ["wait_for_exact_source_verification_before_completion"] * 2 + [None]

    def checked(commit):
        assert commit == "e" * 40
        if answer := answers.pop(0):
            raise RuntimeError(answer)

    head.heads, head.checked = ["e" * 40], checked
    command.module.newest_source(head.session, pauses.append)
    assert head.session.journal == {"source_commit": "e" * 40, "create_source_commit": "e" * 40}
    assert pauses == [10, 10]


def test_a_main_that_never_passes_or_another_problem_ends_the_work(command, head):
    def fail(reason):
        def checked(commit):
            raise RuntimeError(reason)

        return checked

    head.heads, head.checked = ["e" * 40], fail("wait_for_exact_source_verification_before_completion")
    with pytest.raises(RuntimeError, match="did_not_pass_its_checks_in_time"):
        command.module.newest_source(head.session, lambda seconds: None)
    head.checked = fail("refresh_trusted_runner_before_completion")
    with pytest.raises(RuntimeError, match="refresh_trusted_runner"):
        command.module.newest_source(head.session, lambda seconds: None)
    assert head.session.journal["source_commit"] == SOURCE


@pytest.fixture
def leave(request, command, ask, owner, client, headers, monkeypatch):
    """A finished service whose deletion was requested in the portal, and notes instead of the removal."""
    module = command.module
    command.lock, command.first = [], None

    def service(name, records=True, **more):
        asked = ask(name, **more)
        requests.reserve(owner)
        with owner.connection() as c:
            # Synthetic result. No workflow or cloud resource is claimed.
            c.execute(
                "UPDATE catalog.operations SET state='running',workflow_run_id='run',"
                "workflow_namespace='test' WHERE id=%s",
                (asked["operation_id"],),
            )
            c.execute(
                "UPDATE catalog.operations SET state='succeeded',execution_step='complete',"
                "finished_at=clock_timestamp(),result='{}' WHERE id=%s",
                (asked["operation_id"],),
            )
            c.execute(
                "UPDATE catalog.outbox SET attempts=1,delivered_at=now() WHERE operation_id=%s",
                (asked["operation_id"],),
            )
        if records and not more:
            folder = command.folder / asked["service_id"]
            folder.mkdir(parents=True)
            (folder / "journal.json").write_text(json.dumps(asked))
        answer = client.delete(
            f"/v1/services/{asked['service_id']}?expected_generation=1",
            headers=headers | {"Idempotency-Key": uuid4().hex},
        )
        assert answer.status_code == 202
        return asked | {"operation_id": answer.json()["operation_id"], "created": asked["operation_id"]}

    def part(name, answer=None):
        def run(*args, **kwargs):
            command.steps.append(name)
            if command.fail == name:
                raise RuntimeError("simulated_" + name.replace(" ", "_"))
            return answer

        return run

    retained = SimpleNamespace(
        id="b9a05f34-a8c4-4956-a116-b9d83e319b3f",
        folder=command.folder.parent,
        account="111122223333",
        journal={"completion_runtime": {"containers": ["its workflow server", "its worker"]}},
    )
    command.docker = []
    monkeypatch.setattr(module.removal, "docker", lambda *words: command.docker.append(words))

    def start(service, approved):
        if approved is None:
            return {"plan_sha256": "f" * 64}
        assert approved == "f" * 64
        return part("start")()

    monkeypatch.setattr(module.preparation, "prepare", part("backup", True))
    monkeypatch.setattr(module.removal, "RetainedService", lambda records: retained)
    monkeypatch.setattr(module.removal, "operator", lambda account: None)
    monkeypatch.setattr(module.removal, "start", start)
    monkeypatch.setattr(module, "wake", lambda journal: None)
    for name in ("block", "remove", "verify"):
        monkeypatch.setattr(module.removal, name, part(name))
    if "terraform" not in request.fixturenames:
        monkeypatch.setattr(module, "signed_in", lambda: None)
    monkeypatch.setattr(module.release, "JOURNAL", command.folder.parent / "first-service.json")
    return service


PARTS = ["backup", "start", "block", "remove", "verify"]


def test_a_deletion_goes_first_and_through_every_part_in_order(command, leave, ask, operation):
    ask("new")
    left = leave("old")
    news = command.module.next_step(LARGE, WEB)
    assert command.steps == PARTS and f"demo-team/{left['name']}: deleted after" in news
    assert operation(left)["execution_step"] == "preparing"
    # Its helpers on this machine stop. They are not removed.
    helpers = ("its workflow server", "its worker", "idp-delete-b9a05f34a8c4")
    assert command.docker == [("stop", "-t", "5", *helpers)]


def test_a_finished_deletion_stays_finished_when_docker_does_not_answer(
    command, leave, operation, monkeypatch
):
    left = leave("old")

    def hangs(*words):
        raise subprocess.TimeoutExpired("docker", 60)

    monkeypatch.setattr(command.module.removal, "docker", hangs)
    assert "deleted after" in command.module.next_step(LARGE, WEB)
    assert operation(left)["execution_step"] == "preparing"


@pytest.mark.parametrize("part", PARTS)
def test_a_deletion_that_stops_waits_for_a_person_and_then_continues(command, leave, operation, part):
    left, command.fail = leave("old"), part
    with pytest.raises(
        command.module.Stopped, match=f"stopped: simulated {part}.*delete {left['name']} continues"
    ):
        command.module.next_step(LARGE, WEB)
    assert command.steps == PARTS[: PARTS.index(part) + 1]
    assert operation(left)["execution_step"] == "reconciliation_required"
    log = command.folder.parent / "service-removal" / left["service_id"] / "failure.log"
    assert "simulated_" + part in log.read_text()
    command.fail, command.steps[:] = None, []
    # The watch leaves it alone. Only a person who names it continues.
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting." and command.steps == []
    assert "deleted after" in command.module.delete_named(left["name"]) and command.steps == PARTS


def test_a_started_removal_keeps_its_plan_and_its_backup(command, leave, owner, monkeypatch):
    left = leave("old")
    found = requests.deletions(owner)[-1]
    assert found["operation_id"] == left["operation_id"] and found["activated"] is False
    command.module.remove(found | {"activated": True}, command.module.catalog()[0])
    assert command.steps == PARTS[1:]


def test_the_first_service_gets_a_fresh_inventory_too(command, leave, monkeypatch):
    left, asked = leave("first", records=False), []
    command.module.release.JOURNAL.write_text(json.dumps(left | {"operation_id": left["created"]}))
    monkeypatch.setattr(
        command.module.preparation,
        "prepare",
        lambda **how: asked.append(how) or command.steps.append("backup") or True,
    )
    assert "deleted after" in command.module.next_step(LARGE, WEB) and command.steps == PARTS
    assert asked == [{"service": None, "fresh": True}]


def test_nothing_is_deleted_without_records_or_without_a_request(command, leave, ask, operation, capsys):
    foreign = leave("foreign", records=False)
    # The watch leaves it alone and is not held up by it.
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."
    with pytest.raises(command.module.Stopped, match="not created by this installation"):
        command.module.delete_named(foreign["name"])
    command.module.show(LARGE, WEB)
    assert "deletion, accepted, not created here" in capsys.readouterr().out
    asked = ask("stays")
    with pytest.raises(command.module.NotYet, match="Nobody asked for the deletion"):
        command.module.delete_named(asked["name"])
    assert command.steps == [] and operation(foreign)["execution_step"] == "accepted"


def test_another_kind_is_deleted_by_its_plan(terraform, leave, owner, operation):
    """Terraform removes exactly what the plan of the deletion lists. The parts of the web service stay out."""
    left = leave("jobs", template="message-queue")
    records = terraform.folder.parent / "operator/template" / left["service_id"]
    # Without records of its creation the service belongs to somebody else.
    assert terraform.module.next_step(LARGE, ["message-queue"]) == "Nothing is waiting."
    records.mkdir(parents=True)
    (records / "last-result.json").write_text("{}")
    # A kind that was not allowed yet waits for a person here too.
    assert terraform.module.next_step(LARGE, WEB) == "Nothing is waiting."
    assert "deleted after" in terraform.module.next_step(LARGE, ["message-queue"])
    service = left["service_id"]
    assert terraform.steps == ["signed in", ("plan", service), ("apply", service, "e" * 64)]


STEPS = ["owned", "worker", "dispatch", "build", "git", "deploy", "proof", "finish"]
SECOND = "e" * 40


@pytest.fixture
def running(command, ask, owner, catalog_settings, monkeypatch):
    """A finished service with its records, whose releases run through notes instead of AWS and GitHub."""
    module, session = command.module, command.module.PortalSession
    command.head, command.stopped, command.runs = SECOND, [], iter(range(100, 200))
    command.unhealthy, command.chosen = set(), {}
    monkeypatch.setattr(module, "LOOKED", {})
    monkeypatch.setattr(module, "pods_of", lambda service: command.pods)
    monkeypatch.setattr(module, "told_about", lambda pods: ["Startup probe failed: statuscode: 500"])
    command.pods = [{"metadata": {"name": "new", "annotations": {"idp.local/generation": "2"}}}]

    def service(name="shop", **more):
        asked = ask(name, **more)
        requests.reserve(owner)
        folder = command.folder / asked["service_id"]
        folder.mkdir(parents=True)
        journal = {
            "fixture": requests.key(asked["service_id"]),
            "directory": str(folder),
            "service_id": asked["service_id"],
            "operation_id": asked["operation_id"],
            "create_operation_id": asked["operation_id"],
            "generation": 1,
            "source_commit": SOURCE,
            "git_branch": "delivery-check-" + requests.key(asked["service_id"]),
            "runs": [1],
            "image_digest": "first",
            "completion_runtime": {"port": 1, "containers": ["temporal"], "namespace": "own"},
            "create_verified": True,
            "completed": False,
        }
        (folder / "journal.json").write_text(json.dumps(journal))
        (folder / "create-ownership.json").write_text(json.dumps({"kept": True}))
        (folder / "public-route.json").write_text(json.dumps({"hostname": "h"}))
        result = {"status": "verified", "generation": 1, "endpoint": "http://h/health/ready"}
        with owner.connection() as c:
            # Synthetic result. No workflow or cloud resource is claimed.
            c.execute(
                "UPDATE catalog.operations SET state='running',workflow_run_id='run',"
                "workflow_namespace='own' WHERE id=%s",
                (asked["operation_id"],),
            )
            c.execute(
                "UPDATE catalog.operations SET state='succeeded',execution_step='complete',"
                "finished_at=clock_timestamp(),result=%s::jsonb WHERE id=%s",
                (json.dumps(result), asked["operation_id"]),
            )
            c.execute(
                "UPDATE catalog.outbox SET attempts=1,delivered_at=now() WHERE operation_id=%s",
                (asked["operation_id"],),
            )
        return asked

    def note(name, act=lambda session: None):
        def run(self, *args):
            command.steps.append(name)
            if command.fail == name:
                raise RuntimeError("simulated_" + name)
            return act(self)

        return run

    def sql(statement, *values):
        with owner.connection() as c:
            return c.execute(statement, values).fetchone()

    def later(name, act):
        async def run(self, *args):
            return note(name, act)(self)

        return run

    def dispatch(self):
        sql(
            "UPDATE catalog.operations SET state='running',execution_step='waiting_deployment',"
            "workflow_run_id='second',workflow_namespace='own' WHERE id=%s RETURNING 1",
            self.op,
        )

    def build(self):
        run = next(command.runs)
        self.journal["runs"].append(run)
        self.journal["image_digest"] = f"image-{run}"
        receipt = {"success": command.fail != "git", "image_digest": f"image-{run}"}
        (self.directory / f"{run}-receipt.json").write_text(json.dumps(receipt))
        self.save()

    def write(self):
        # Only the existence of this row matters here. What has to come before it has its own tests.
        with psycopg.connect(catalog_settings.conninfo("admin")) as c:
            c.execute("SET LOCAL session_replication_role=replica")
            c.execute(
                "INSERT INTO catalog.git_publications(operation_id,service_id,generation,branch,"
                "expected_commit,candidate_commit,bundle_sha256,state,resolved_at) "
                "VALUES(%s,%s,%s,'own',%s,%s,%s,'published',now()) ON CONFLICT DO NOTHING",
                (self.op, self.sid, self.journal["generation"], "a" * 40, "b" * 40, "c" * 64),
            )
        self.journal["git_candidate"] = "b" * 40
        self.save()
        return {"generation": self.journal["generation"]}

    def finish(self):
        # The program can be stopped, or an answer can be late, after the catalog has the result.
        generation = self.journal["generation"]
        result = {
            "status": "verified",
            "generation": generation,
            "deployment_observation_id": "seen",
            "source_commit": self.journal["source_commit"],
            "endpoint": "http://h/health/ready",
        }
        sql(
            "UPDATE catalog.operations SET state='succeeded',execution_step='complete',"
            "finished_at=clock_timestamp(),result=%s::jsonb WHERE id=%s RETURNING 1",
            json.dumps(result),
            self.op,
        )
        if command.fail == "late":
            raise RuntimeError("simulated_late")

    def deploy(self):
        # Only the version that is named here does not become healthy. Every other one does.
        if self.journal["generation"] not in command.unhealthy:
            return
        with psycopg.connect(catalog_settings.conninfo("admin")) as c:
            c.execute("SET LOCAL session_replication_role=replica")
            c.execute(
                "INSERT INTO catalog.application_writes(operation_id,service_id,expected_version,state,"
                "observation,resolved_at) VALUES(%s,%s,'1','applied','{}',now()) ON CONFLICT DO NOTHING",
                (self.op, self.sid),
            )
        raise module.NotHealthy("aws_application_not_at_expected_healthy_revision")

    def query(self, statement, args=()):
        if "activate_release" in statement:
            # The first answer stays. An earlier version brings its commit of the platform along.
            chosen = command.chosen.setdefault(args[0], args[1] or SOURCE)
            return {"value": {"source_commit": chosen, "task_queue": "release-queue"}}
        if "reuse_build" in statement:
            app = {"commit": "1" * 40, "run_id": "1"}
            return {"value": {"image_digest": "first", "image_tag": "g1", "app": app}}
        with owner.connection() as c, c.cursor(row_factory=dict_row) as rows:
            return rows.execute(statement, args).fetchone()

    async def dismiss(self):
        command.steps.append("dismiss")

    for name, value in {
        "query": query,
        "state": command.real_state,
        "ownership": note("owned", lambda self: {"kept": command.fail != "foreign"}),
        "release_worker": note("worker"),
        "dispatch_release": later("dispatch", dispatch),
        "build": note("build", build),
        "write_version": note("git", write),
        "observe": note("deploy", deploy),
        "endpoint_proof": note("proof", lambda self: "seen"),
        "finish_version": later("finish", finish),
        "dismiss": dismiss,
        "rest": lambda self: command.stopped.append(self.op),
    }.items():
        monkeypatch.setattr(session, name, value)
    monkeypatch.setattr(module, "wake", lambda journal: None)
    monkeypatch.setattr(module, "ready", lambda: command.head)
    monkeypatch.setattr(module, "signed_in", lambda: None)
    monkeypatch.setattr(module.release, "JOURNAL", command.folder.parent / "first-service.json")
    return service


@pytest.fixture
def release(client, headers):
    def ask_for(service, generation, **more):
        answer = client.post(
            f"/v1/services/{service['service_id']}/releases",
            json={"expected_generation": generation} | more,
            headers=headers | {"Idempotency-Key": uuid4().hex},
        )
        assert answer.status_code == 202, answer.text
        return service | {"operation_id": answer.json()["operation_id"]}

    return ask_for


def kept(command, service):
    return json.loads((command.folder / service["service_id"] / "journal.json").read_text())


def test_a_release_runs_through_every_step_and_the_records_follow(command, running, release, operation):
    service = running()
    asked = release(service, 1)
    before = kept(command, service)
    news = command.module.next_step(LARGE, WEB)
    assert command.steps == STEPS and f"version {SECOND[:12]} is online" in news and "http://h" in news
    assert operation(asked)["state"] == "succeeded" and command.stopped == [asked["operation_id"]]
    after = kept(command, service)
    assert after["generation"] == 2 and after["operation_id"] == asked["operation_id"]
    assert after["create_operation_id"] == before["operation_id"] and after["release_verified"] is True
    assert after["runs"] == [1, 100] and after["image_digest"] == "image-100"
    assert after["source_commit"] == SECOND and after["result_file"] == "release-2-result.json"
    saved = json.loads((command.folder / service["service_id"] / after["result_file"]).read_text())
    assert saved == operation(asked)["result"]
    # The next one starts from there.
    command.steps.clear()
    again = release(service, 2)
    assert "is online" in command.module.next_step(LARGE, WEB) and command.steps == STEPS
    after = kept(command, service)
    assert (after["generation"], after["operation_id"]) == (3, again["operation_id"])
    assert after["runs"] == [1, 100, 101]
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."


@pytest.mark.parametrize("step", ["foreign", *STEPS[: STEPS.index("deploy")]])
def test_a_release_that_fails_early_is_closed_and_changes_nothing(
    command, running, release, operation, client, headers, step
):
    service = running()
    asked, command.fail = release(service, 1), step
    before = kept(command, service)
    with pytest.raises(command.module.Stopped, match="was not released.*keeps running.*can be requested"):
        command.module.next_step(LARGE, WEB)
    seen = operation(asked)
    assert seen["state"] == "failed" and "dismiss" in command.steps
    assert seen["result"]["status"] == "unchanged" and "simulated" not in json.dumps(seen["result"])
    assert kept(command, service) == before
    evidence = client.get(f"/v1/operations/{asked['operation_id']}/evidence", headers=headers).json()
    [reason] = [r for r in evidence["records"] if r["id"].endswith(":reason")]
    assert reason["value"] == command.module.CLOSED
    # The developer can ask again, and the watch takes it.
    command.fail = None
    release(service, 2)
    assert "is online" in command.module.next_step(LARGE, WEB)
    assert kept(command, service)["generation"] == 3


@pytest.mark.parametrize("step", ["deploy", "proof", "finish"])
def test_a_release_that_is_in_git_is_continued_and_never_built_again(
    command, running, release, operation, step
):
    service = running()
    before = kept(command, service)
    asked, command.fail = release(service, 1), step
    with pytest.raises(command.module.Stopped, match=f"already in Git.*release {service['name']} continues"):
        command.module.next_step(LARGE, WEB)
    assert operation(asked)["execution_step"] == "reconciliation_required"
    assert kept(command, service) == before
    command.fail, command.steps[:] = None, []
    # The watch leaves it to a person.
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting." and command.steps == []
    assert "is online" in command.module.release_named(service["name"])
    assert command.steps == [s for s in STEPS if s not in {"dispatch", "build"}]
    assert operation(asked)["state"] == "succeeded" and kept(command, service)["runs"] == [1, 100]


def test_the_records_catch_up_when_the_program_stopped_after_the_result(command, running, release):
    service = running()
    folder = command.folder / service["service_id"]
    first = (folder / "journal.json").read_text()
    release(service, 1)
    command.fail = "late"
    assert "is online" in command.module.next_step(LARGE, WEB)
    assert kept(command, service)["generation"] == 2
    # Killed right before the records were written. The next change writes them first.
    (folder / "journal.json").write_text(first)
    release(service, 2)
    command.fail = None
    command.module.next_step(LARGE, WEB)
    assert (kept(command, service)["generation"], kept(command, service)["runs"]) == (3, [1, 100, 101])


def test_an_interrupted_release_that_changed_nothing_is_closed(command, running, release, owner, operation):
    service = running()
    asked = release(service, 1)
    # The program was killed, so nobody could say anything about it.
    requests.begin_release(owner, asked["operation_id"])
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."
    with pytest.raises(command.module.Stopped, match="interrupted before anything was changed"):
        command.module.release_named(service["name"])
    assert operation(asked)["state"] == "failed" and "build" not in command.steps


def test_only_the_newest_version_can_be_built(command, running, release, operation):
    service = running()
    asked = release(service, 1, source_commit="f" * 40)
    with pytest.raises(command.module.Stopped, match="this commit is not the newest one"):
        command.module.next_step(LARGE, WEB)
    assert operation(asked)["result"]["reason"].startswith("Only the newest version of main")
    assert command.steps == ["dismiss"]
    named = release(service, 2, source_commit=SECOND)
    assert "is online" in command.module.next_step(LARGE, WEB)
    assert operation(named)["requested_source_commit"] == SECOND


def test_a_release_waits_until_everything_is_ready(command, running, release, operation, monkeypatch):
    asked = release(running(), 1)

    def behind():
        raise command.module.NotYet("This checkout is not at the head of main. Pull main first.")

    monkeypatch.setattr(command.module, "ready", behind)
    with pytest.raises(command.module.NotYet, match="Pull main first"):
        command.module.next_step(LARGE, WEB)
    assert operation(asked)["execution_step"] == "accepted" and command.steps == []


def test_two_programs_never_work_on_the_same_release(command, running, release):
    service = running()
    release(service, 1)
    with (
        command.module.launch_lock(command.folder / service["service_id"]),
        pytest.raises(command.module.NotYet, match="Another program is working"),
    ):
        command.module.next_step(LARGE, WEB)
    assert "is online" in command.module.next_step(LARGE, WEB)


def test_a_service_from_elsewhere_is_not_released(command, running, release, capsys):
    service = running()
    release(service, 1)
    (command.folder / service["service_id"] / "journal.json").unlink()
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."
    with pytest.raises(command.module.Stopped, match="not created by this installation"):
        command.module.release_named(service["name"])
    command.module.show(LARGE, WEB)
    assert "release, accepted, not created here" in capsys.readouterr().out
    with pytest.raises(command.module.NotYet, match="Nobody asked for a release"):
        command.module.release_named("unknown")


APP = {"repository": "tejas-ae/idp-example-app", "health_path": "/healthz", "internet": True}
# The catalog of all tests is the same one, and a run on GitHub belongs to one request.
RUNS = count(700)
KINDS = ["python-http", "own-app"]


@pytest.fixture
def github(command, monkeypatch):
    """GitHub as far as an own app needs it: the head of its branch, and a build that is good or bad."""
    module = command.module.own_app
    world = SimpleNamespace(commit="1" * 40, reason=None, report=True, builds=[], runs=[], databases=[])

    def dispatch(request, inputs, commit):
        command.steps.append("test run")
        world.databases.append(request.get("database"))
        world.builds.append(commit)
        world.runs.append(str(next(RUNS)))
        return int(world.runs[-1])

    def report_of(run, wanted):
        assert wanted["repository"] == APP["repository"] and wanted["app_commit"] == world.builds[-1]
        if not world.report:
            return None
        if world.reason:
            return {"passed": False, "reason": world.reason}
        return {"passed": True, "image_config_digest": "sha256:" + "a" * 64}

    monkeypatch.setattr(command.module, "newest_commit", lambda repository, branch: world.commit)
    monkeypatch.setattr(module, "dispatch", dispatch)
    monkeypatch.setattr(module, "finished", lambda run: {"id": run, "head_sha": SOURCE})
    monkeypatch.setattr(module, "report_of", report_of)
    monkeypatch.setattr(module, "PRIVATE", command.folder.parent)
    monkeypatch.setattr(module, "STARTED", {})
    monkeypatch.setattr(command.module, "SEEN", {})
    (command.folder.parent / "app-builds").mkdir()
    return world


def test_an_own_app_is_built_and_seen_to_answer_before_anything_is_created(command, github, ask, operation):
    asked = ask("mine", template="own-app", inputs=APP)
    assert f"{asked['name']}: finished" in command.module.next_step(LARGE, KINDS)
    assert command.steps == ["test run", *ORDER]
    journal = json.loads((command.folder / asked["service_id"] / "journal.json").read_text())
    assert journal["app"] == APP | {"branch": "main", "memory": "256", "commit": github.commit}
    assert [journal["app_run"]] == github.runs and journal["source_commit"] == SOURCE
    session = command.module.PortalSession(None, journal, command.folder / "unused.json")
    assert session.expected() == {"path": "/healthz"}
    assert operation(asked)["requested_source_commit"] == github.commit


def test_a_broken_app_creates_nothing_and_waits_for_the_next_commit(command, github, ask, operation):
    asked, github.reason = ask("mine", template="own-app", inputs=APP), "GET /healthz answered 404."
    with pytest.raises(command.module.NotYet, match="was not built: GET /healthz answered 404"):
        command.module.next_step(LARGE, KINDS)
    seen = operation(asked)
    assert (seen["state"], seen["execution_step"], seen["build_error"]) == (
        "accepted",
        "accepted",
        github.reason,
    )
    assert command.steps == ["test run"] and not command.folder.exists()
    # The same commit is not built again, and others are not held up by it.
    with pytest.raises(command.module.NotYet, match="the build failed. The next commit is tried"):
        command.module.next_step(LARGE, KINDS)
    other = ask("shop")
    assert other["name"] in command.module.next_step(LARGE, KINDS)
    github.commit, github.reason = "2" * 40, None
    command.module.SEEN.clear()
    assert "finished" in command.module.next_step(LARGE, KINDS)
    assert github.builds == ["1" * 40, "2" * 40] and operation(asked)["build_error"] is None


def test_the_branch_of_a_broken_app_is_not_asked_all_the_time(command, github, ask, monkeypatch):
    ask("mine", template="own-app", inputs=APP)
    github.reason, looks = "The image was not built.", []
    monkeypatch.setattr(command.module, "newest_commit", lambda *asked: looks.append(asked) or github.commit)
    for _ in range(5):
        with pytest.raises(command.module.NotYet):
            command.module.next_step(LARGE, KINDS)
    # Before the build, for the build, and once in the minute after it.
    assert len(github.builds) == 1 and len(looks) == 3


def test_a_person_can_try_the_same_commit_again(command, github, ask):
    asked, github.reason = ask("mine", template="own-app", inputs=APP), "The image was not built."
    with pytest.raises(command.module.NotYet, match="was not built"):
        command.module.next_step(LARGE, KINDS)
    github.reason = None
    assert "finished" in command.module.next_step(LARGE, KINDS, asked["name"])
    assert github.builds == ["1" * 40] * 2


def test_a_build_without_a_result_is_not_started_again_and_again(
    command, github, ask, operation, monkeypatch
):
    asked = ask("mine", template="own-app", inputs=APP)

    def lost(run):
        raise RuntimeError("the_build_on_github_is_still_running")

    finished = command.module.own_app.finished
    monkeypatch.setattr(command.module.own_app, "finished", lost)
    with pytest.raises(command.module.NotYet, match="still running"):
        command.module.next_step(LARGE, KINDS)
    assert operation(asked)["execution_step"] == "accepted"
    monkeypatch.setattr(command.module.own_app, "finished", finished)
    with pytest.raises(command.module.NotYet, match="tried again within an hour"):
        command.module.next_step(LARGE, KINDS)
    assert len(github.builds) == 1
    assert ask("shop")["name"] in command.module.next_step(LARGE, KINDS)
    assert "finished" in command.module.next_step(LARGE, KINDS, asked["name"])


def test_a_run_that_github_ended_counts_as_a_failed_build(command, github, ask, operation):
    asked, github.report = ask("mine", template="own-app", inputs=APP), False
    with pytest.raises(command.module.NotYet, match="did not end properly"):
        command.module.next_step(LARGE, KINDS)
    assert operation(asked)["build_error"] == command.module.own_app.UNFINISHED


def test_a_tested_image_is_used_after_an_interruption(command, github, ask, monkeypatch):
    asked = ask("mine", template="own-app", inputs=APP)
    carry_out = command.module.carry_out
    monkeypatch.setattr(command.module, "carry_out", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        command.module.next_step(LARGE, KINDS)
    monkeypatch.setattr(command.module, "carry_out", carry_out)
    assert asked["name"] in command.module.next_step(LARGE, KINDS)
    assert len(github.builds) == 1


def test_a_repository_that_nobody_can_read_leaves_the_request_waiting(command, github, ask):
    ask("mine", template="own-app", inputs=APP)
    github.commit = None
    with pytest.raises(
        command.module.NotYet, match="nobody can read branch main of tejas-ae/idp-example-app"
    ):
        command.module.next_step(LARGE, KINDS)
    # Whoever asked later does not wait for it.
    later = ask("shop")
    assert later["name"] in command.module.next_step(LARGE, KINDS) and github.builds == []


@pytest.fixture
def own(command, running, github, owner, catalog_settings):
    """A running service that was created from the first commit of an own app."""

    def service():
        made = running("mine", template="own-app", inputs=APP)
        path = command.folder / made["service_id"] / "journal.json"
        app = APP | {"branch": "main", "memory": "256", "commit": "1" * 40}
        path.write_text(json.dumps(json.loads(path.read_text()) | {"app": app, "app_run": "1"}))
        github.commit = "2" * 40
        run, image = str(next(RUNS)), "sha256:" + "a" * 64
        with psycopg.connect(catalog_settings.conninfo("admin")) as c:
            c.execute("SET LOCAL session_replication_role=replica")
            c.execute(
                "INSERT INTO catalog.app_builds(operation_id,run_id,repository,app_commit,source_commit,"
                "image_config_digest) VALUES(%s,%s,%s,%s,%s,%s)",
                (made["operation_id"], run, APP["repository"], "1" * 40, SOURCE, image),
            )
            c.execute(
                "INSERT INTO catalog.build_results(operation_id,image_digest,proof) VALUES(%s,%s,'{}')",
                (made["operation_id"], image),
            )
        return made

    return service


def test_a_release_of_an_own_app_takes_its_next_commit(command, own, github, release, operation):
    service = own()
    asked = release(service, 1)
    news = command.module.next_step(LARGE, KINDS)
    assert command.steps == ["test run", *STEPS] and "is online" in news
    after = kept(command, service)
    assert (after["app"]["commit"], [after["app_run"]]) == ("2" * 40, github.runs)
    assert after["app"]["health_path"] == "/healthz" and after["generation"] == 2
    assert operation(asked)["requested_source_commit"] == "2" * 40


def test_a_broken_release_of_an_own_app_keeps_the_running_version(command, own, github, release, operation):
    service = own()
    before = kept(command, service)
    asked, github.reason = release(service, 1), "Nothing answered on port 8080 within 90 seconds."
    with pytest.raises(command.module.Stopped, match="was not released: Nothing answered.*keeps running"):
        command.module.next_step(LARGE, KINDS)
    seen = operation(asked)
    assert seen["state"] == "failed" and seen["result"]["reason"] == github.reason
    assert command.steps == ["test run", "dismiss"] and kept(command, service) == before
    github.reason, github.commit = None, "3" * 40
    release(service, 2)
    assert "is online" in command.module.next_step(LARGE, KINDS)
    assert kept(command, service)["app"]["commit"] == "3" * 40


def test_a_yes_to_one_commit_is_no_yes_to_the_next_one(command, own, github, release, operation, owner):
    service = own()
    before = kept(command, service)

    def confirmed(commit, generation):
        """The request of a confirmed proposal names its commit from the beginning."""
        asked = release(service, generation)
        guard = "ALTER TABLE catalog.operations {} TRIGGER guard_operation_history"
        with owner.connection() as connection:
            connection.execute(guard.format("DISABLE"))
            connection.execute(
                "UPDATE catalog.operations SET request=request||%s::jsonb WHERE id=%s",
                (json.dumps({"only_commit": commit}), asked["operation_id"]),
            )
            connection.execute(guard.format("ENABLE"))
        return asked

    # Somebody has pushed again since the person has read it.
    asked, github.commit = confirmed("2" * 40, 1), "3" * 40
    with pytest.raises(command.module.Stopped, match=f"was not released: Commit {'2' * 12} was confirmed"):
        command.module.next_step(LARGE, KINDS)
    seen = operation(asked)
    assert seen["state"] == "failed" and f"the branch is at {'3' * 12} by now" in seen["result"]["reason"]
    # Nothing was built for it, and the version from before still runs.
    assert github.builds[1:] == [] and kept(command, service) == before
    confirmed("3" * 40, 2)
    assert "is online" in command.module.next_step(LARGE, KINDS)
    assert kept(command, service)["app"]["commit"] == "3" * 40


# A return takes the same way as a release, without a build.
BACK = [step for step in STEPS if step != "build"]


def test_a_version_that_is_not_healthy_goes_back_by_itself(command, own, release, operation, client, headers):
    service = own()
    asked, command.unhealthy = release(service, 1), {2}
    news = command.module.next_step(LARGE, KINDS)
    assert f"version {'d' * 12} is back online" in news
    assert command.steps == ["test run", *STEPS[: STEPS.index("proof")], "dismiss", *BACK]
    failed = operation(asked)
    assert (failed["state"], failed["went_back"]) == ("failed", True)
    assert failed["result"]["reason"] == "GET /healthz answered 500 in the cluster. It has to answer 200."
    current = client.get(f"/v1/services/{service['service_id']}", headers=headers).json()
    assert (current["generation"], current["operation_trigger"]) == (3, "return")
    back = operation({"operation_id": current["operation_id"]})
    assert (back["state"], back["version_of"]) == ("succeeded", service["operation_id"])
    assert back["because"] == failed["result"]["reason"]
    # The records describe what runs. The run of the bad version is not one of them.
    after = kept(command, service)
    assert (after["generation"], after["app"]["commit"], after["image_digest"]) == (3, "1" * 40, "first")
    assert after["runs"] == [1] and after["operation_id"] == back["id"]
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."


@pytest.mark.parametrize("step", ["owned", "dispatch", "git", "deploy", "proof", "finish"])
def test_a_way_back_that_stops_is_continued(command, own, release, operation, monkeypatch, step):
    service = own()
    release(service, 1)
    command.unhealthy = {2}
    give_up = command.module.give_up

    def then_fail(*what):
        command.fail = step
        return give_up(*what)

    monkeypatch.setattr(command.module, "give_up", then_fail)
    with pytest.raises(command.module.Stopped, match="The last good version is not back yet.*continues"):
        command.module.next_step(LARGE, KINDS)
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."
    command.fail, command.steps[:] = None, []
    assert "is back online" in command.module.release_named(service["name"])
    assert "build" not in command.steps and command.steps[-1] == "finish"
    assert kept(command, service)["generation"] == 3


def test_a_way_back_that_is_not_healthy_never_starts_another_one(command, own, release):
    service = own()
    release(service, 1)
    command.unhealthy = {2, 3}
    with pytest.raises(command.module.Stopped, match="The last good version is not back yet"):
        command.module.next_step(LARGE, KINDS)
    assert command.steps.count("deploy") == 2
    command.unhealthy = set()
    assert "is back online" in command.module.release_named(service["name"])


def test_the_web_service_of_the_platform_goes_back_too(command, running, release, operation):
    service = running()
    asked, command.unhealthy = release(service, 1), {2}
    assert "is back online" in command.module.next_step(LARGE, WEB)
    assert operation(asked)["went_back"] is True and kept(command, service)["generation"] == 3


@pytest.fixture
def every_push(client, headers):
    def switch(service, enabled=True):
        answer = client.put(
            f"/v1/services/{service['service_id']}/every-push", json={"enabled": enabled}, headers=headers
        )
        assert answer.status_code == 200, answer.text
        return answer.json()["enabled"]

    return switch


def test_a_push_is_released_by_itself(command, own, github, every_push, client, headers, operation, capsys):
    service = own()
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."
    assert every_push(service) is True
    assert "is online" in command.module.next_step(LARGE, KINDS)
    assert f"commit {'2' * 12} was pushed to main" in capsys.readouterr().out
    assert command.steps == ["test run", *STEPS] and github.builds == ["2" * 40]
    current = client.get(f"/v1/services/{service['service_id']}", headers=headers).json()
    assert (current["every_push"], current["operation_trigger"]) == (True, "push")
    # The branch is looked at once a minute, and a commit that is online is no news.
    github.commit = "3" * 40
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."
    command.module.LOOKED.clear()
    assert "is online" in command.module.next_step(LARGE, KINDS)
    command.module.LOOKED.clear()
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."
    every_push(service, False)
    github.commit = "4" * 40
    command.module.LOOKED.clear()
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."
    assert github.builds == ["2" * 40, "3" * 40]


def test_two_services_can_follow_the_same_branch(command, own, github, every_push):
    services = [own(), own()]
    for service in services:
        every_push(service)
    news = [command.module.next_step(LARGE, KINDS) for _ in services]
    assert [service["name"] in line for service, line in zip(services, news, strict=True)] == [True, True]
    assert github.builds == ["2" * 40] * 2


@pytest.mark.parametrize("trouble", ["test run", "cluster"])
def test_a_push_that_does_not_work_is_tried_once(command, own, github, every_push, trouble):
    service = own()
    every_push(service)
    if trouble == "cluster":
        command.unhealthy = {2}
        assert "is back online" in command.module.next_step(LARGE, KINDS)
    else:
        github.reason = "The image was not built."
        with pytest.raises(command.module.Stopped, match="was not released: The image was not built"):
            command.module.next_step(LARGE, KINDS)
    for _ in range(3):
        command.module.LOOKED.clear()
        assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."
    # The correction goes online by itself.
    github.commit, github.reason = "3" * 40, None
    command.module.LOOKED.clear()
    assert "is online" in command.module.next_step(LARGE, KINDS)
    assert github.builds == ["2" * 40, "3" * 40] and kept(command, service)["app"]["commit"] == "3" * 40


def test_other_work_goes_on_when_github_does_not_answer(command, own, github, every_push, ask, monkeypatch):
    every_push(own())
    other = ask("shop")

    def silence(*_):
        raise subprocess.TimeoutExpired("git", 30)

    monkeypatch.setattr(command.module, "newest_commit", silence)
    # That a creation works has its own tests. Here it only has to get its turn.
    monkeypatch.setattr(command.module, "carry_out", lambda *_: "created")
    assert command.module.next_step(LARGE, KINDS) == f"demo-team/{other['name']}: created"
    assert github.builds == []


def test_a_service_from_elsewhere_keeps_its_pushes(command, own, github, every_push):
    service = own()
    every_push(service)
    (command.folder / service["service_id"] / "journal.json").unlink()
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting." and github.builds == []


def test_an_earlier_version_comes_back_without_a_build(command, own, github, release, every_push, operation):
    service = own()
    every_push(service)
    command.module.next_step(LARGE, KINDS)
    command.steps.clear()
    asked = release(service, 2, version_of=service["operation_id"])
    # GitHub and main have no part in it, so nothing there can be in the way.
    command.module.ready = lambda: pytest.fail("An earlier version needs no check of main")
    assert "is back online" in command.module.next_step(LARGE, KINDS)
    assert command.steps == BACK and operation(asked)["requested_source_commit"] == "1" * 40
    assert kept(command, service)["app"]["commit"] == "1" * 40
    # The newest push was released before. Somebody decided against it, and that counts.
    command.module.LOOKED.clear()
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."


def test_an_earlier_version_that_fails_early_changes_nothing(command, own, release, operation):
    service = own()
    assert "is online" in command.module.next_step(LARGE, KINDS) if release(service, 1) else None
    before = kept(command, service)
    asked, command.fail = release(service, 2, version_of=service["operation_id"]), "owned"
    with pytest.raises(command.module.Stopped, match="was not released.*keeps running"):
        command.module.next_step(LARGE, KINDS)
    assert operation(asked)["result"]["status"] == "unchanged" and kept(command, service) == before


def test_a_release_names_a_commit_or_an_earlier_version(client, headers):
    body = {"expected_generation": 1, "source_commit": SOURCE, "version_of": str(uuid4())}
    path = f"/v1/services/{uuid4()}"
    assert client.post(path + "/releases", json=body, headers=headers).status_code == 422
    for wrong in ({}, {"enabled": "yes"}, {"enabled": True, "more": 1}):
        assert client.put(path + "/every-push", json=wrong, headers=headers).status_code == 422
    assert client.put(path + "/every-push", json={"enabled": True}, headers=headers).status_code == 404


@pytest.mark.parametrize(
    "inputs,reason",
    [
        ({}, "GitHub repository: please fill this in"),
        ({"repository": "somebody/app"}, "builds only repositories of tejas-ae"),
        ({"repository": "tejas-ae/empty"}, "There is no Dockerfile at the top of tejas-ae/empty"),
        (APP | {"branch": "main;id"}, "Branch: use letters"),
    ],
)
def test_a_wrong_repository_is_told_right_away(client, headers, inputs, reason):
    body = {"team": "demo-team", "name": "app-" + uuid4().hex[:8], "template": "own-app", "inputs": inputs}
    answer = client.post("/v1/services", json=body, headers=headers | {"Idempotency-Key": uuid4().hex})
    assert answer.status_code == 422 and reason in answer.json()["detail"]


@pytest.mark.parametrize("template", KINDS)
def test_a_cancelled_request_is_never_started(command, github, ask, client, headers, operation, template):
    """The developer cancels in the moment between the look of the watch and the start of its work."""
    asked = ask("mine", template=template, **({"inputs": APP} if template == "own-app" else {}))
    look = command.module.look

    def then_cancel(settings):
        seen = look(settings)
        answer = client.delete(
            f"/v1/services/{asked['service_id']}?expected_generation=1",
            headers=headers | {"Idempotency-Key": uuid4().hex},
        )
        assert answer.status_code == 202 and answer.json()["state"] == "cancelled"
        return seen

    command.module.look = then_cancel
    try:
        with pytest.raises(command.module.NotYet, match="was cancelled"):
            command.module.next_step(LARGE, KINDS)
    finally:
        command.module.look = look
    assert command.steps == [] and not command.folder.exists()
    assert operation(asked)["state"] == "cancelled"
    assert command.module.next_step(LARGE, KINDS) == "Nothing is waiting."


def test_repeating_an_accepted_request_gives_the_first_answer_even_without_its_repository(
    catalog_settings, verifier, headers
):
    """The answer got lost, and the repository was renamed before the portal asked again."""
    there = [404, 200, 404]
    github = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(there.pop(0))))
    app = {"repository": "tejas-ae/renamed", "health_path": "/"}
    body = {"team": "demo-team", "name": "app-" + uuid4().hex[:8], "template": "own-app", "inputs": app}
    keyed = headers | {"Idempotency-Key": uuid4().hex}
    with TestClient(create_app(catalog_settings, verifier, github=github)) as client:
        answers = [client.post("/v1/services", json=body, headers=keyed) for _ in range(3)]
    assert [answer.status_code for answer in answers] == [422, 202, 202] and there == []
    assert answers[2].json() == answers[1].json() | {"replayed": True}


def finished_database(ask, owner, name="orders"):
    """A database that Terraform has made."""
    asked = ask(name, template="postgres-database")
    result = json.dumps({"status": "verified", "resources": 4, "outputs": []})
    with owner.connection() as c:
        c.execute(
            "SELECT catalog.begin_terraform(%s,%s,%s,%s)",
            (asked["operation_id"], "a" * 64, "b" * 64, "c" * 40),
        )
        c.execute(
            "SELECT catalog.finish_terraform(%s,%s,%s::jsonb)", (asked["operation_id"], "b" * 64, result)
        )
    return asked


@pytest.fixture
def database(command, own, ask, owner, client, headers, monkeypatch):
    """An app and a database of its team. What would reach the database or the cluster is a note."""
    module, session = command.module, command.module.PortalSession
    # The step before the write to Git is the real one here.
    monkeypatch.setattr(module.release.Session, "write_version", session.write_version)
    monkeypatch.setattr(session, "write_version", command.real_write_version)
    monkeypatch.setattr(module, "LEFT", {})
    world = SimpleNamespace(done=[], silent=False, app=own(), orders=finished_database(ask, owner))

    def reach(name):
        def run(*args):
            command.steps.append(name)
            if world.silent:
                raise module.database_access.NoAnswer("the_database_did_not_answer")
            world.done.append((name, *args))

        return run

    for name in ("connect", "lock", "remove"):
        monkeypatch.setattr(module.database_access, name, reach(name))

    def use(chosen, generation, status=202):
        answer = client.put(
            f"/v1/services/{world.app['service_id']}/database",
            json={"expected_generation": generation, "database": chosen},
            headers=headers | {"Idempotency-Key": uuid4().hex},
        )
        assert answer.status_code == status, answer.text
        return answer.json()

    world.use = use
    world.view = lambda service: client.get(f"/v1/services/{service['service_id']}", headers=headers).json()
    world.step = lambda: module.next_step(LARGE, KINDS)
    return world


def clean_up(world, operation, rule=True):
    """What is taken away after the last version that used it."""
    app, orders = world.app["service_id"], world.orders["service_id"]
    taken = [
        ("lock", app, orders),
        ("remove", "secret", "database-" + operation["operation_id"].replace("-", "")),
    ]
    return taken + ([("remove", "networkpolicy", "database-" + app.replace("-", ""))] if rule else [])


def test_an_app_gets_its_database_before_its_version_is_written(command, database, operation):
    asked = database.use(database.orders["service_id"], 1)
    # GitHub and main have no part in it, so nothing there can be in the way.
    command.module.ready = lambda: pytest.fail("The running version needs no check of main")
    assert f"version {'d' * 12} is online with its database" in database.step()
    assert command.steps == ["owned", "worker", "dispatch", "connect", "git", "deploy", "proof", "finish"]
    ids = (database.app["service_id"], asked["operation_id"], database.orders["service_id"])
    assert database.done == [("connect", *ids)]
    assert database.view(database.app)["database"]["name"] == database.orders["name"]
    assert operation(asked)["chosen_database"] == database.orders["name"]
    assert database.step() == "Nothing is waiting."


def test_a_push_of_such_an_app_is_tested_with_a_database(command, database, github, release):
    release(database.app, 1)
    database.step()
    database.use(database.orders["service_id"], 2)
    database.step()
    github.commit = "3" * 40
    release(database.app, 3)
    assert "is online" in database.step()
    assert github.databases == [None, database.orders["service_id"]]
    # Its user is still the one that it had before.
    assert [entry[0] for entry in database.done] == ["connect"]


def test_an_app_that_begins_with_a_database_is_tested_with_one_too(
    command, database, ask, github, monkeypatch
):
    command.head = SOURCE
    monkeypatch.setattr(command.module.PortalSession, "query", lambda self, *_: {"value": {}})
    ask("shop", template="own-app", inputs=APP, database=database.orders["service_id"])
    assert "finished after" in database.step() and github.databases == [database.orders["service_id"]]


def test_the_user_comes_after_the_image_and_before_the_version_in_git(command, database, monkeypatch):
    """A creation publishes in one step. The order inside of it is the one of a release."""
    module, app = command.module, database.app["service_id"]
    monkeypatch.setattr(module.PortalSession, "build", lambda self: command.steps.append("build") or {})
    monkeypatch.setattr(module.release.Session, "write_version", lambda self: command.steps.append("git"))
    monkeypatch.setattr(
        module.PortalSession, "query", lambda *_: {"value": {"service_id": app, "database_id": "d"}}
    )
    journal = {"directory": str(command.folder), "service_id": app, "operation_id": "o", "generation": 1}
    session = module.PortalSession(None, journal | {"fixture": "f", "git_candidate": "b" * 40})
    assert session.publish.__func__ is not module.release.Session.publish
    module.release.Session.publish(session)
    assert command.steps == ["build", "connect", "git"]


def test_a_database_that_does_not_answer_changes_nothing(command, database, operation, capsys):
    asked, database.silent = database.use(database.orders["service_id"], 1), True
    with pytest.raises(command.module.Stopped, match="was not released: the database did not answer"):
        database.step()
    assert operation(asked)["result"]["reason"] == command.module.NO_DATABASE
    assert "git" not in command.steps and database.view(database.app)["database"] is None
    # The user may have been made all the same. It is locked as soon as that is possible.
    assert database.step() == "Nothing is waiting." and database.done == []
    assert "could not be locked yet: the database did not answer" in capsys.readouterr().out
    database.silent, command.steps[:] = False, []
    assert database.step() == "Nothing is waiting." and command.steps == []
    command.module.LEFT.clear()
    assert database.step() == "Nothing is waiting." and database.done == clean_up(database, asked)
    assert database.step() == "Nothing is waiting." and len(database.done) == 3


def test_an_app_that_is_not_healthy_with_its_database_loses_it_again(command, database, operation):
    asked, command.unhealthy = database.use(database.orders["service_id"], 1), {2}
    assert "is back online" in database.step()
    assert operation(asked)["went_back"] is True and database.view(database.app)["database"] is None
    assert database.done[1:] == clean_up(database, asked)
    assert database.view(database.orders)["used_by"] == []


@pytest.mark.parametrize("step", ["dispatch", "connect", "git", "deploy", "proof", "finish"])
def test_a_connection_that_stops_is_continued_or_closed(command, database, operation, monkeypatch, step):
    asked, command.fail = database.use(database.orders["service_id"], 1), step
    if step == "connect":
        database.silent = True
    with pytest.raises(command.module.Stopped):
        database.step()
    command.fail, database.silent, command.steps[:] = None, False, []
    if operation(asked)["state"] == "failed":
        # Nothing was in Git. Somebody asks once more, and that is a request of its own.
        assert step in ("dispatch", "connect", "git")
        asked = database.use(database.orders["service_id"], 2)
        assert "is online with its database" in database.step()
    else:
        assert "is online with its database" in command.module.release_named(database.app["name"])
        # The password is in use by now, so nobody makes another one.
        assert "connect" not in command.steps
    assert database.view(database.app)["database"]["name"] == database.orders["name"]


def test_an_app_can_do_without_its_database_again(command, database, client, headers):
    asked = database.use(database.orders["service_id"], 1)
    database.step()
    path = f"/v1/services/{database.orders['service_id']}?expected_generation=1"
    refused = client.delete(path, headers=headers | {"Idempotency-Key": uuid4().hex})
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith(f"{database.app['name']} uses this database")
    database.done.clear()
    database.use(None, 2)
    assert "is online without a database" in database.step()
    assert database.done == clean_up(database, asked)
    assert client.delete(path, headers=headers | {"Idempotency-Key": uuid4().hex}).status_code == 202


def test_a_deleted_app_gives_its_user_back_before_the_last_look(command, database, leave, client, headers):
    asked = database.use(database.orders["service_id"], 1)
    database.step()
    database.done.clear()
    command.steps.clear()
    answer = client.delete(
        f"/v1/services/{database.app['service_id']}?expected_generation=2",
        headers=headers | {"Idempotency-Key": uuid4().hex},
    )
    assert answer.status_code == 202
    database.silent = True
    with pytest.raises(command.module.Stopped, match="the database did not answer"):
        database.step()
    # Nobody says that the app is gone while its user can still sign in.
    assert "verify" not in command.steps
    database.silent, command.steps[:] = False, []
    assert "deleted after" in command.module.delete_named(database.app["name"])
    assert command.steps == ["backup", "start", "block", "remove", "lock", "remove", "remove", "verify"]
    assert database.done == clean_up(database, asked)


def test_the_choice_of_a_database_is_never_left_out(client, headers, ask):
    path = f"/v1/services/{uuid4()}/database"
    keyed = headers | {"Idempotency-Key": uuid4().hex}
    for wrong in (
        {"expected_generation": 1},
        {"expected_generation": 1, "database": "orders"},
        {"database": None},
    ):
        assert client.put(path, json=wrong, headers=keyed).status_code == 422
    assert (
        client.put(path, json={"expected_generation": 1, "database": None}, headers=keyed).status_code == 404
    )
    body = {"team": "demo-team", "name": "plain-" + uuid4().hex[:8], "database": str(uuid4())}
    refused = client.post("/v1/services", json=body, headers=keyed)
    assert (refused.status_code, refused.json()["detail"]) == (422, "Only your own app can use a database")
