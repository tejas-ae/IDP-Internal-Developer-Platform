# ruff: noqa: F811
"""The whole operator command against a real catalog. AWS, the cluster and GitHub are simulated."""

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
import test_service_removal as simulated
from psycopg.errors import RaiseException
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, operation  # noqa: F401
from test_delete_execution import (  # noqa: F401
    plan,
    request_change,
    selected,
    shared_controller,
    shared_reservation_case,
)
from test_endpoint_catalog import target, verifier, worker  # noqa: F401
from test_git_delivery import BRANCH, delivery, store  # noqa: F401
from test_release_execution import created  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import service_removal as command

from platform_core import removal_audit
from platform_core.delete_execution import STEPS, DeleteCatalog
from platform_core.deletion_inventory import catalog_boundary
from platform_core.portal_requests import forget_database
from platform_core.runner_contract import Rejected
from platform_core.service_removal import RemovalCatalog

pytestmark = pytest.mark.integration


@pytest.fixture
def before(database, created):
    """Every catalog row, saved before anybody asked for the removal."""
    with psycopg.connect(database.conninfo("owner")) as c:
        return command.preparation.catalog_rows(c)


@pytest.fixture
def requested(database, created, before):
    return request_change(database, created["service"], kind="delete")


@pytest.fixture
def asked(database, requested):
    """Every catalog row, saved after the request and before anybody started the removal."""
    with psycopg.connect(database.conninfo("owner")) as c:
        return command.preparation.catalog_rows(c)


@pytest.fixture
def service(database, created, before, shared_reservation_case, monkeypatch, tmp_path):
    case = shared_reservation_case
    monkeypatch.setattr(simulated, "SID", created["service"])
    monkeypatch.setattr(simulated, "BRANCH", BRANCH)
    world = simulated.World(tmp_path)
    world.tagged = ()
    # Only the real catalog is asked about the order of the steps.
    world.reserved = ["registry_removed"]
    (world.prepared / "catalog-before.json").write_text(json.dumps(before))
    world.selection.update(
        previous_operation_id=created["operation"],
        provisioning_operation_id=created["operation"],
        original_ownership=case["deleting"]["record"]["plan"]["ownership"],
    )

    def writers_blocked(parts):
        assert parts == "parts"
        assert shared_controller(case).acquire() is True
        names = (
            "publication_attempts_observed_terminal",
            "publisher_policy_documents_observed",
            "original_runner_jobs_and_pods_observed_terminal",
            "old_deployment_conditions_invalidated",
            "runner_policy_document_observed",
        )
        return {
            "observed_at": datetime.now(UTC).isoformat(),
            "sessions": {"runner": {}, "publisher": {}},
            "images": simulated.IMAGES,
            "state_lock": {"id": "held"},
            "observation": {"checks": dict.fromkeys(names, True)},
        }

    def release(_, held):
        assert held["status"] == "claimed" and held["binding"] == case["binding"]
        world.release_lock()

    async def finish(service, namespace):
        with ConnectionPool(database.conninfo("delete_worker"), min_size=1, max_size=1) as pool:
            DeleteCatalog(pool).action(case["deleting"]["ref"], "complete")

    async def dispatch(service, execution):
        assert execution["task_queue"] == "delete-" + simulated.hexed(created["service"])

    for name, value in {
        "start_worker": lambda service, execution: None,
        "dispatch": dispatch,
        "selected": lambda root, sid: (None, case["backend"]),
        "writer_parts": lambda *_: "parts",
        "run_check": writers_blocked,
        "Cluster": lambda: world,
        "GitStore": lambda folder, branch: world,
        "Roots": lambda pool, sid, removal, folder: world,
        "operator_call": lambda args: world.aws(args),
        "release_lock": release,
        "state_now": lambda service, root: {
            "tracked_resources": world.states[root, created["service"]],
            "versions": [root + "-1"],
            "locked": root == "service" and world.locked,
        },
        "get": lambda kind, name, namespace: world.objects.get((kind, namespace, name)),
        "finish": finish,
    }.items():
        monkeypatch.setattr(command, name, value)
    monkeypatch.setattr(command.publisher, "api", lambda *args: world.github(*args))

    def kube(args, name):
        # The secrets are listed on their own, as plain lines. This service never used a database.
        listed = "" if "secrets" in args else json.dumps({"items": list(world.objects.values())})
        return SimpleNamespace(stdout=listed)

    monkeypatch.setattr(removal_audit, "kube", kube)
    # The pauses are for real AWS delays. Their order is checked in the tests of the single steps.
    monkeypatch.setattr("platform_core.service_removal.IAM_SECONDS", 0)
    monkeypatch.setattr("platform_core.service_removal.POLL_SECONDS", 0)
    result = object.__new__(command.RetainedService)
    result.id, result.settings, result.folder = created["service"], database, world.folder
    result.prepared, result.selection, result.world = world.prepared, world.selection, world
    result.journal = {"secrets": simulated.SECRETS}
    world.folder.mkdir()
    return result


def rows(database, query):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute(query).fetchall()


def test_the_commands_remove_the_service_and_keep_its_history(database, service, before, capsys):
    world, reviewed = service.world, command.start(service, None)
    assert reviewed["started"] is False and reviewed["plan"]["steps"] == list(STEPS)
    checksum = reviewed["plan_sha256"]
    for wrong in ("0" * 64, None):
        with pytest.raises(Rejected, match="removal_was_not_started_with_this_plan"):
            command.block(service, wrong)
    with pytest.raises(Rejected, match="removal_plan_is_not_the_reviewed_one"):
        command.start(service, "0" * 64)
    assert command.start(service, checksum) == {"started": True, "plan_sha256": checksum}

    # Nothing is deleted before the writers are blocked and the lock belongs to this removal.
    with pytest.raises(Rejected, match="block_the_writers_first"):
        command.remove(service, checksum)
    with pytest.raises(RaiseException):
        command.verify(service, checksum)
    assert world.of(service.id)[1] is not None and world.applied == []

    assert command.block(service, checksum)["lock_claimed"] is True
    chosen = (service.folder / "removal.json").read_text()
    command.block(service, checksum)
    assert (service.folder / "removal.json").read_text() == chosen

    command.remove(service, checksum)
    assert world.of(service.id)[:3] == ({}, None, {}) and world.of(simulated.OTHER) == world.others
    assert world.applied == ["routing", "service", "publisher", "identity"] and world.lock_released == 1
    command.remove(service, checksum)
    assert len(world.applied) == 4

    # A leftover is saved for the operator and refused as a proof. The audit may then run again.
    world.policies.add("arn:aws:iam::111122223333:policy/idp-run-" + simulated.hexed(service.id))
    with pytest.raises(Rejected, match="removal_is_not_proven_absence_verified"):
        command.verify(service, checksum)
    assert json.loads((service.folder / "audit.json").read_text())["aws_left"]["policies"]
    assert command.show(service)["state"] == "running"
    world.policies = {p for p in world.policies if simulated.hexed(service.id) not in p}
    assert command.verify(service, checksum) == {"verified": True, "state": "succeeded"}

    report = command.show(service)
    assert report["state"] == "succeeded" and [s["step"] for s in report["steps"]] == list(STEPS)
    assert all(s["seconds"] >= 0 and s["recorded_at"] for s in report["steps"])
    assert rows(database, "SELECT desired_state,observed_health FROM catalog.services") == [
        ("absent", "absent")
    ]
    with pytest.raises(Rejected, match="removal_is_not_running"):
        command.remove(service, checksum)


def test_an_app_that_used_a_database_is_removed_to_the_end(database, service, created):
    """Its user is locked between the last step and the last look, and the catalog writes down when."""
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "INSERT INTO catalog.app_databases(operation_id,service_id,database_id) VALUES(%s,%s,%s)",
            (created["operation"], service.id, service.id),
        )
        before = command.preparation.catalog_rows(c)
    (service.prepared / "catalog-before.json").write_text(json.dumps(before))
    checksum = command.start(service, None)["plan_sha256"]
    command.start(service, checksum)
    command.block(service, checksum)
    command.remove(service, checksum)
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=1) as pool:
        forget_database(pool, created["operation"])
    assert command.verify(service, checksum) == {"verified": True, "state": "succeeded"}
    assert json.loads((service.folder / "audit.json").read_text())["catalog_rows_lost"] == []


def test_the_inventory_fits_before_and_after_the_real_request(created, before, asked):
    """The catalog changes more than the generation when it accepts a deletion, so it has to say so itself."""
    operation = created["operation"]
    journal = {
        "service_id": created["service"],
        "denied_service_id": operation,
        "operation_id": operation,
        "create_operation_id": operation,
        "generation": 1,
    }
    [result] = [r["result"] for r in before["operations"] if r["id"] == operation]
    assert catalog_boundary(before, journal, result)["state"] == "provisioned"
    assert catalog_boundary(asked, journal, result) == catalog_boundary(before, journal, result)


def test_a_deletion_from_the_portal_runs_to_its_end(database, asked, service, monkeypatch, capsys):
    """The program that watches the portal, in the same simulated account and with the real catalog.

    From the portal, the request comes first and the inventory second. The saved rows hold it already.
    """
    import service_requests as portal

    [saved] = [row for row in asked["operations"] if row["kind"] == "delete"]
    assert saved["state"] == "accepted"
    (service.prepared / "catalog-before.json").write_text(json.dumps(asked))
    service.account = "111122223333"
    for module, name, value in [
        (portal.removal, "RetainedService", lambda records: service),
        (portal.removal, "operator", lambda account: None),
        (portal.preparation, "prepare", lambda service: True),
        (portal, "wake", lambda journal: None),
        (portal, "is_ours", lambda request: request["service_id"] == service.id),
        (portal, "is_first", lambda service_id: False),
    ]:
        monkeypatch.setattr(module, name, value)
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=1) as pool:
        [request] = portal.deletions(pool)
    # This fixture has activated the removal, so the saved preparation is used and not made again.
    assert request["service_id"] == service.id and request["activated"] is True
    assert "deleted after" in portal.delete(request, database)
    assert service.world.applied == ["routing", "service", "publisher", "identity"]
    assert service.world.of(simulated.OTHER) == service.world.others
    assert rows(database, "SELECT desired_state,observed_health FROM catalog.services") == [
        ("absent", "absent")
    ]
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=1) as pool:
        assert portal.deletions(pool) == []


@pytest.mark.parametrize("kind", ["TargetGroupBinding", "Application", "Namespace"])
def test_a_killed_deletion_continues_from_the_portal(database, asked, service, monkeypatch, capsys, kind):
    """The program dies right after it sent one delete. Started again, it finishes without repeating a step."""
    import service_requests as portal

    (service.prepared / "catalog-before.json").write_text(json.dumps(asked))
    service.account = "111122223333"
    prepared = []
    for module, name, value in [
        (portal.removal, "RetainedService", lambda records: service),
        (portal.removal, "operator", lambda account: None),
        (portal.preparation, "prepare", lambda service, fresh: prepared.append(service) or True),
        (portal, "wake", lambda journal: None),
        (portal, "is_ours", lambda found: found["service_id"] == service.id),
        (portal, "is_first", lambda service_id: False),
        # A killed process has no time to tell the portal anything.
        (portal, "needs_a_look", lambda pool, operation_id: None),
    ]:
        monkeypatch.setattr(module, name, value)
    world, delete = service.world, service.world.delete

    def killed(pin, options):
        delete(pin, options)
        if pin["kind"] == kind:
            raise KeyboardInterrupt

    def request():
        with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=1) as pool:
            return portal.deletions(pool)

    monkeypatch.setattr(world, "delete", killed)
    with pytest.raises(portal.Stopped):
        portal.delete(request()[0], database)
    [open_request] = request()
    assert open_request["state"] == "running" and open_request["activated"]
    before_continuing = list(world.applied)

    monkeypatch.setattr(world, "delete", delete)
    assert "deleted after" in portal.delete(open_request, database)
    assert world.applied == ["routing", "service", "publisher", "identity"]
    assert world.applied[: len(before_continuing)] == before_continuing
    assert request() == [] and prepared == []
    assert world.of(simulated.OTHER) == world.others


def test_the_shared_secrets_go_only_with_the_last_service(service, monkeypatch):
    """They name the account and nothing else, so the other services publish with them too."""
    running = {service.id: "python-http", "another": "python-http"}
    monkeypatch.setattr(
        command, "on_aws", lambda pool: [{"service_id": k, "template": v} for k, v in running.items()]
    )
    assert command.own_secrets(service, "pool") == {}
    # A queue or a machine never publishes an image.
    running["another"] = "message-queue"
    assert command.own_secrets(service, "pool") == simulated.SECRETS


def test_another_operators_removal_stops_before_anything_is_deleted(database, service):
    checksum = command.start(service, None)["plan_sha256"]
    command.block(service, checksum)
    (service.folder / "removal.json").write_text('{"removal_id": "0a6ee7ce-07b1-4a0e-8a53-6d6cf1f41b11"}')
    with pytest.raises(RaiseException, match="STATE_HANDOFF_ALREADY_CLAIMED"):
        command.remove(service, checksum)
    assert service.world.applied == [] and service.world.refs["refs/heads/" + BRANCH]


def test_the_writer_check_is_connected_to_the_right_sources(
    service, shared_reservation_case, monkeypatch, tmp_path
):
    """Build every reader and Job client with the real constructors. Only the outside calls are missing."""
    case, private = shared_reservation_case, tmp_path / "private"
    private.mkdir()
    digest = "sha256:" + "1" * 64
    (private / "operator.json").write_text(json.dumps({"namespace": "idp-run-x", "fixture": "fixture"}))
    (private / "terraform-runner-image.json").write_text(
        json.dumps({"repository_uri": "registry/runner", "image_digest": digest, "source_commit": "a" * 40})
    )
    service.journal |= {"completion_runtime": {"request_directory": str(private)}, "image_digest": digest}
    service.account, service.bucket = "111122223333", case["backend"]["bucket"]
    monkeypatch.undo()
    guards, observed = [], []
    monkeypatch.setattr(command, "PRIVATE", private)
    monkeypatch.setattr(command.publisher, "api", lambda path: {"object": {"sha": "c" * 40}})
    application = {
        "kind": "Application",
        "metadata": {
            "name": "svc-" + simulated.hexed(service.id),
            "namespace": "argocd",
            "uid": service.selection["original_ownership"]["application_uid"],
            "resourceVersion": "1",
        },
    }
    monkeypatch.setattr(
        command.KubectlReader,
        "get",
        lambda self, path: SimpleNamespace(status_code=200, json=lambda: application),
    )
    for name in ("open_publisher_block", "open_runner_block"):
        monkeypatch.setattr(
            command, name, lambda binding, guard, *_, n=name: guards.append(guard) or SimpleNamespace(name=n)
        )
    monkeypatch.setattr(command, "open_state_lock", lambda pool, binding, backend, guard: "lock")
    monkeypatch.setattr(
        command,
        "WriterBarriers",
        lambda *args, check_jobs: SimpleNamespace(observe=lambda: observed.append((args, check_jobs))),
    )
    parts = command.writer_parts(service, case["pool"], case["binding"], case["backend"], 1)
    assert guards[0] is guards[1] and parts.lock == "lock"
    assert parts.jobs.image == "registry/runner@" + digest and parts.jobs.client.namespace == "idp-run-x"
    assert parts.run.selected["source_commit"] == "c" * 40 and parts.run.selected["service_id"] == service.id
    again = command.writer_parts(service, case["pool"], case["binding"], case["backend"], 1)
    assert again.run.selected == parts.run.selected
    parts.observe(["job"])
    assert observed[0][1] == ["job"] and len(observed[0][0]) == 7
    assert parts.published()


def test_only_the_exact_steps_are_reserved_and_recorded(database, service, shared_reservation_case):
    case = shared_reservation_case
    with ConnectionPool(database.conninfo("delete_verifier"), min_size=1, max_size=1) as pool:
        catalog = RemovalCatalog(
            case["pool"], pool, case["binding"]["operation_id"], case["binding"]["plan_sha256"]
        )
        action, recorded = catalog.reserve("writers_fenced")
        assert action["id"] == case["binding"]["action_id"] and recorded is False
        with pytest.raises(RaiseException):
            catalog.reserve("route_removed")


def test_the_last_message_goes_to_the_recorded_workflow(database, service, monkeypatch):
    asked = []

    class Client:
        @staticmethod
        async def connect(address, namespace):
            asked.append((address, namespace))

    async def notify(catalog, client, name, namespace):
        asked.append((catalog.notices(namespace), name, namespace))

    monkeypatch.undo()
    monkeypatch.setattr(command, "Client", Client)
    monkeypatch.setattr(command, "notify_deletions", notify)
    service.journal["completion_runtime"] = {"port": 7999}
    asyncio.run(command.finish(service, "idp-test"))
    assert asked == [("127.0.0.1:7999", "idp-test"), ([], database.database, "idp-test")]
