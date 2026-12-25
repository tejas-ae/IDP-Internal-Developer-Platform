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
    # The watch leaves it to a person, and a person who names it learns that it was started.
    assert command.module.next_step(LARGE, WEB) == "Nothing is waiting."
    with pytest.raises(command.module.Stopped, match="was started before"):
        command.module.next_step(LARGE, WEB, asked["name"])
    assert command.steps == ORDER[: ORDER.index(step) + 1]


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
            (folder / "journal.json").write_text(json.dumps({"service_id": asked["service_id"]}))
        answer = client.delete(
            f"/v1/services/{asked['service_id']}?expected_generation=1",
            headers=headers | {"Idempotency-Key": uuid4().hex},
        )
        assert answer.status_code == 202
        return asked | {"operation_id": answer.json()["operation_id"]}

    def part(name, answer=None):
        def run(*args, **kwargs):
            command.steps.append(name)
            if command.fail == name:
                raise RuntimeError("simulated_" + name.replace(" ", "_"))
            return answer

        return run

    retained = SimpleNamespace(folder=command.folder.parent, account="111122223333")

    def start(service, approved):
        if approved is None:
            return {"plan_sha256": "f" * 64}
        assert approved == "f" * 64
        return part("start")()

    monkeypatch.setattr(module.preparation, "prepare", part("backup", True))
    monkeypatch.setattr(module.removal, "RetainedService", lambda records: retained)
    monkeypatch.setattr(module.removal, "operator", lambda account: None)
    monkeypatch.setattr(module.removal, "start", start)
    monkeypatch.setattr(module, "wake", lambda service: None)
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
    command.module.remove(found | {"activated": True})
    assert command.steps == PARTS[1:]


def test_the_first_service_gets_a_fresh_inventory_too(command, leave, monkeypatch):
    left, asked = leave("first", records=False), []
    command.module.release.JOURNAL.write_text(json.dumps({"service_id": left["service_id"]}))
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
