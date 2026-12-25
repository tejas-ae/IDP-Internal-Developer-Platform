# ruff: noqa: F811
"""Handing a held Terraform lock to one removal run. Real PostgreSQL and processes, simulated AWS."""

import json
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.types.json import Jsonb
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, operation  # noqa: F401
from test_delete_execution import (  # noqa: F401
    ROLES,
    observer,
    plan,
    proof,
    requested,
    reserve,
    selected,
    shared_controller,
    shared_history,
    shared_reservation_case,
)
from test_endpoint_catalog import target, verifier, worker  # noqa: F401
from test_git_delivery import delivery, store  # noqa: F401
from test_operator_admission import BINDING, COMMAND, LostAcknowledgement, backend, history
from test_release_execution import created  # noqa: F401

import platform_core.cloud_foundation as foundation
import platform_core.operator_process as process
import platform_core.operator_terraform as operator
from platform_core.delete_execution import STEPS
from platform_core.operator_admission import OperatorAdmission
from platform_core.runner_contract import Rejected
from platform_core.state_handoff import claim, settle

pytestmark = pytest.mark.integration
REMOVAL = str(uuid4())
DUE = {
    "route_removed": {"routing"},
    "registry_removed": {"service"},
    "identities_removed": {"publisher", "identity"},
}


class Case:
    def __init__(self, database, reserved, observer):
        self.database, self.observer = database, observer
        self.pool, self.binding, self.backend = (reserved[k] for k in ("pool", "binding", "backend"))
        self.reserved = reserved

    def prove(self, step):
        action = reserve(self.database, self.reserved["deleting"], step)
        self.observer.admit(
            self.binding["operation_id"],
            action["id"],
            self.binding["plan_sha256"],
            proof(step, evidence_mode="aws"),
        )

    def claim(self, removal=REMOVAL, pool=None):
        return claim(pool or self.pool, self.binding, self.backend, removal)

    def due(self, step):
        """Prove everything before this step and reserve the step itself."""
        for earlier in STEPS[1 : STEPS.index(step)]:
            self.prove(earlier)
        reserve(self.database, self.reserved["deleting"], step)

    def launch(self, profile, removal=REMOVAL, **changes):
        binding = {**BINDING, "service_id": self.binding["service_id"], "profile": profile, **changes}
        return OperatorAdmission(self.pool, backend(binding), binding, uuid4().hex, COMMAND, removal=removal)

    def statuses(self):
        return [journal["status"] for _, journal in history(self.database)]


@pytest.fixture
def reserved(database, shared_reservation_case, observer):
    """The lock is held, and the writers are not proven blocked yet."""
    assert shared_controller(shared_reservation_case).acquire() is True
    return Case(database, shared_reservation_case, observer)


@pytest.fixture
def claimed(reserved):
    reserved.prove("writers_fenced")
    reserved.claim()
    return reserved


def test_no_claim_before_the_lock_is_held(database, shared_reservation_case, observer):
    case = Case(database, shared_reservation_case, observer)
    case.prove("writers_fenced")
    with pytest.raises(RaiseException, match="STATE_HANDOFF_LOCK_NOT_HELD"):
        case.claim()
    held = shared_controller(shared_reservation_case)
    for status in ("intent", "dispatched"):
        held._persist({**held.journal, "status": status})
        with pytest.raises(RaiseException, match="STATE_HANDOFF_LOCK_NOT_HELD"):
            case.claim()
    assert [row[1]["status"] for row in shared_history(database)] == ["prepared", "intent", "dispatched"]


def test_no_claim_before_the_writers_are_proven_blocked(database, reserved):
    with pytest.raises(RaiseException, match="STATE_HANDOFF_WRITERS_NOT_BLOCKED"):
        reserved.claim()
    assert shared_history(database)[-1][1]["status"] == "held"


def test_only_the_first_removal_owns_the_lock(database, claimed):
    before = shared_history(database)
    assert before[-1][1]["status"] == "claimed" and before[-1][1]["removal_id"] == REMOVAL
    # Everything the reservation recorded is still there, including the exact lock object.
    assert {k: v for k, v in before[-1][1].items() if k not in {"status", "removal_id"}} == {
        k: v for k, v in before[-2][1].items() if k != "status"
    }
    assert claimed.claim() == before[-1][1]
    with pytest.raises(RaiseException, match="STATE_HANDOFF_ALREADY_CLAIMED"):
        claimed.claim(str(uuid4()))
    with pytest.raises(Rejected, match="shared_reservation_already_handed_over"):
        shared_controller(claimed.reserved, selected=False)
    assert shared_history(database) == before


def test_two_competing_removals_cannot_both_claim(database, reserved):
    reserved.prove("writers_fenced")
    ready = Barrier(2)

    def compete(removal):
        ready.wait(timeout=5)
        try:
            return reserved.claim(removal)["removal_id"]
        except RaiseException as error:
            assert "STATE_HANDOFF_ALREADY_CLAIMED" in str(error)

    removals = [str(uuid4()), str(uuid4())]
    with ThreadPoolExecutor(max_workers=2) as threads:
        winners = [w for w in threads.map(compete, removals) if w]
    assert len(winners) == 1 and shared_history(database)[-1][1]["removal_id"] == winners[0]
    assert [row[1]["status"] for row in shared_history(database)].count("claimed") == 1


@pytest.mark.parametrize("after_commit", [False, True])
def test_a_lost_claim_reply_is_settled_by_asking_again(database, reserved, after_commit):
    reserved.prove("writers_fenced")
    with pytest.raises(OSError):
        reserved.claim(pool=LostAcknowledgement(reserved.pool, after_commit))
    assert reserved.claim()["removal_id"] == REMOVAL
    assert [row[1]["status"] for row in shared_history(database)].count("claimed") == 1


def test_the_claim_covers_only_the_current_request(database, claimed):
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "UPDATE catalog.services SET generation=generation+1 WHERE id=%s",
            (claimed.binding["service_id"],),
        )
    with pytest.raises(RaiseException, match="STALE_DELETE_OPERATION"):
        claimed.claim()


@pytest.mark.parametrize("role", ROLES)
def test_runtime_roles_cannot_claim_the_lock(database, reserved, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.claim_state_handoff(%s,%s,%s)",
            (Jsonb(reserved.binding), Jsonb(reserved.backend), REMOVAL),
        )


def test_ordinary_launches_stay_refused_after_the_claim(claimed):
    claimed.due("route_removed")
    with pytest.raises(RaiseException, match="OPERATOR_STATE_RESERVED"):
        claimed.launch("routing", removal=None)
    with pytest.raises(RaiseException, match="OPERATOR_REMOVAL_NOT_CLAIMED"):
        claimed.launch("routing", removal=str(uuid4()))
    assert claimed.statuses() == []


def test_a_removal_id_is_worthless_before_its_claim(reserved):
    with pytest.raises(RaiseException, match="OPERATOR_REMOVAL_NOT_CLAIMED"):
        reserved.launch("routing")
    assert reserved.statuses() == []


@pytest.mark.parametrize("step", STEPS[1:])
def test_each_step_accepts_only_its_own_terraform_root(claimed, step):
    claimed.due(step)
    for profile in ("routing", "service", "publisher", "identity", "recovery"):
        if profile in DUE.get(step, ()):
            with pytest.raises(RaiseException, match="OPERATOR_REMOVAL_STEP_MISMATCH"):
                claimed.launch(profile, mode="create")
            launch = claimed.launch(profile)
            launch.running(100)
            launch.finish(0)
        else:
            with pytest.raises(RaiseException, match="OPERATOR_REMOVAL_STEP_MISMATCH"):
                claimed.launch(profile)
    assert claimed.statuses() == ["starting", "running", "completed"] * len(DUE.get(step, ()))


def test_nothing_starts_between_two_steps(claimed):
    claimed.due("route_removed")
    claimed.prove("route_removed")
    for profile in ("routing", "service"):
        with pytest.raises(RaiseException, match="OPERATOR_REMOVAL_STEP_MISMATCH"):
            claimed.launch(profile)


@pytest.mark.parametrize("ending", ["failed", "abandoned"])
def test_only_the_same_removal_plans_a_broken_destroy_again(claimed, ending):
    claimed.due("route_removed")
    first = claimed.launch("routing")
    with pytest.raises(RaiseException, match="OPERATOR_LAUNCH_RECONCILIATION_REQUIRED"):
        claimed.launch("routing")
    first.running(100)
    if ending == "failed":
        first.finish(1)
    else:
        first.abandon()
    with pytest.raises(RaiseException, match="OPERATOR_STATE_RESERVED"):
        claimed.launch("routing", removal=None)
    second = claimed.launch("routing")
    second.running(101)
    second.finish(0)
    assert claimed.statuses() == ["starting", "running", ending, "starting", "running", "completed"]


def test_a_result_is_still_recorded_after_the_request_changes(database, claimed):
    claimed.due("route_removed")
    launch = claimed.launch("routing")
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "UPDATE catalog.operations SET state='failed',result='{}'::jsonb,finished_at=clock_timestamp() "
            "WHERE id=%s",
            (claimed.binding["operation_id"],),
        )
    launch.running(100)
    launch.finish(0)
    assert claimed.statuses()[-1] == "completed"
    with pytest.raises(RaiseException, match="STALE_DELETE_OPERATION"):
        claimed.launch("routing")


def test_ordinary_launches_cannot_be_abandoned(database, shared_reservation_case):
    binding = {**BINDING, "service_id": shared_reservation_case["binding"]["service_id"]}
    launch = OperatorAdmission(
        shared_reservation_case["pool"], backend(binding), binding, uuid4().hex, COMMAND
    )
    with pytest.raises(RaiseException, match="INVALID_OPERATOR_LAUNCH"):
        launch.abandon()
    with pytest.raises(Rejected, match="operator_admission_reconciliation_required"):
        OperatorAdmission.reopen(shared_reservation_case["pool"], backend(binding), REMOVAL)


class Interrupted(Exception):
    pass


@pytest.fixture
def terraform(claimed, tmp_path, monkeypatch):
    """Run the real launcher with a waiting Python program in place of Terraform."""
    claimed.due("route_removed")
    directory = tmp_path / "routing"
    directory.mkdir()
    started = []
    real = subprocess.Popen

    def spawn(command, **kwargs):
        assert command[0] == "terraform"
        started.append(
            real([sys.executable, "-c", "import sys;sys.exit(int(input()))"], stdin=subprocess.PIPE, **kwargs)
        )
        return started[-1]

    monkeypatch.setattr(process.subprocess, "Popen", spawn)
    monkeypatch.setattr(foundation, "PRIVATE", tmp_path / "private")
    monkeypatch.setattr(
        operator, "state_snapshot", lambda *_: {"state_present": False, "backup_verified": False}
    )
    binding = {**BINDING, "service_id": claimed.binding["service_id"], "profile": "routing"}

    def apply():
        return operator.admitted_apply(
            "routing",
            binding["service_id"],
            directory,
            tmp_path / "backup",
            binding,
            backend(binding),
            claimed.pool,
            REMOVAL,
        )

    def recover():
        return settle(claimed.pool, claimed.backend, REMOVAL, lambda profile: tmp_path / profile)

    yield claimed, directory, started, apply, recover
    for child in started:
        if child.poll() is None:
            child.kill()
            child.wait()


def finish(child, code):
    child.stdin.write(str(code).encode() + b"\n")
    child.stdin.close()
    child.wait(timeout=20)


@pytest.mark.parametrize("ending", ["finishes unseen", "is killed"])
def test_a_removal_continues_after_its_observer_stops(terraform, monkeypatch, ending):
    case, directory, started, apply, recover = terraform

    def stop(self):
        raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(process.OperatorWriter, "wait", stop)
        with pytest.raises(Interrupted):
            apply()
    # Terraform is still working, so nothing may continue.
    for _ in range(2):
        with pytest.raises(Rejected, match="original_operator_writer_is_still_running"):
            recover()
    with pytest.raises(Rejected, match="still_running"):
        apply()
    assert case.statuses() == ["starting", "running"]
    if ending == "is killed":
        started[0].send_signal(signal.SIGKILL)
        started[0].wait(timeout=20)
    else:
        finish(started[0], 0)
    assert recover() == "abandoned" and recover() is None
    assert json.loads((directory / "process.json").read_text())["status"] == "lost"
    # The next plan starts from whatever Terraform left behind.
    with monkeypatch.context() as patch:
        patch.setattr(process.OperatorWriter, "start", start_and_finish(process.OperatorWriter.start, 0))
        assert apply()["success"] is True
    assert case.statuses() == ["starting", "running", "abandoned", "starting", "running", "completed"]


def start_and_finish(start, code):
    def run(self, command, **kwargs):
        child = start(self, command, **kwargs)
        child.stdin.write(str(code).encode() + b"\n")
        child.stdin.close()
        return child

    return run


@pytest.mark.parametrize("code", [0, 1])
def test_a_result_that_reached_only_the_process_record_is_kept(terraform, monkeypatch, code):
    case, _, _, apply, recover = terraform

    def stop(self, returncode):
        raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(process.OperatorWriter, "start", start_and_finish(process.OperatorWriter.start, code))
        patch.setattr(OperatorAdmission, "finish", stop)
        with pytest.raises(Interrupted):
            apply()
    assert recover() == ("completed" if code == 0 else "failed")
    assert history(case.database)[-1][1]["returncode"] == code


def test_a_launch_that_never_began_is_closed(terraform, monkeypatch):
    case, directory, started, apply, recover = terraform

    def stop(*_):
        raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(operator, "state_snapshot", stop)
        with pytest.raises(Interrupted):
            apply()
    assert started == [] and not (directory / "process.json").exists()
    assert recover() == "abandoned" and case.statuses() == ["starting", "abandoned"]


@pytest.mark.parametrize("saved", [1, 2])
def test_an_observer_that_stops_around_the_start_is_recovered(terraform, monkeypatch, saved):
    case, directory, started, apply, recover = terraform
    real, count = process.durable_save, 0

    def save(path, record):
        nonlocal count
        count += 1
        real(path, record)
        if count == saved:
            raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(process, "durable_save", save)
        with pytest.raises(Interrupted):
            apply()
    assert len(started) == saved - 1 and case.statuses() == ["starting"]
    if started:
        with pytest.raises(Rejected, match="still_running"):
            recover()
        finish(started[0], 0)
    assert recover() == "abandoned"
    assert json.loads((directory / "process.json").read_text())["status"] == "lost"
