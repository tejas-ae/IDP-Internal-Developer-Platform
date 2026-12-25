# ruff: noqa: F811
"""Releasing the reserved lock and noticing that a launch has ended. No AWS and no Terraform."""

import json
import subprocess
import sys
import time
from copy import deepcopy
from subprocess import CompletedProcess, TimeoutExpired

import pytest
from test_delete_guard import case  # noqa: F401
from test_state_reservation import controller, obj, state_case

import platform_core.state_reservation as reservation
from platform_core.operator_process import launch_lock, no_unresolved_writer
from platform_core.runner_contract import Rejected
from platform_core.state_handoff import AwsStateHandoffApi, release_lock


@pytest.fixture
def held(case):
    """A reserved lock in simulated S3, the claim that covers it, and every delete that was sent."""
    setup = state_case(case[0], case[1])
    api, records = setup[3], setup[4]
    assert controller(setup).acquire() is True
    api.deletes = []

    def delete(etag):
        api.deletes.append(etag)
        if api.lock is None or api.lock["etag"] != etag:
            raise Rejected("simulated_s3_precondition_failed")
        api.lock = None

    api.delete = delete
    return api, {**records[-1], "status": "claimed", "removal_id": "synthetic"}


def test_release_deletes_the_reserved_lock_once(held):
    api, journal = held
    release_lock(api, journal)
    release_lock(api, journal)
    assert api.lock is None and api.deletes == [journal["lock_receipt"]["etag"]]


@pytest.mark.parametrize("arrived", [True, False])
def test_a_lost_reply_is_settled_by_the_next_read(held, arrived):
    api, journal = held
    original = api.delete

    def lost(etag):
        api.delete = original
        if arrived:
            original(etag)
        else:
            api.deletes.append(etag)
        raise TimeoutExpired("simulated S3 delete", 1)

    api.delete = lost
    release_lock(api, journal)
    assert api.lock is None and len(api.deletes) == (1 if arrived else 2)


def test_a_delete_that_never_works_is_reported(held):
    api, journal = held

    def refused(etag):
        api.deletes.append(etag)
        raise Rejected("simulated_access_denied")

    api.delete = refused
    with pytest.raises(Rejected, match="state_handoff_lock_still_present"):
        release_lock(api, journal)
    assert api.lock is not None and len(api.deletes) == 3


@pytest.mark.parametrize("change", ["another lock", "same contents saved again"])
def test_any_other_lock_object_is_left_alone(held, change):
    api, journal = held
    if change == "another lock":
        api.lock = obj({"ID": "a-running-terraform"}, "newer-version")
    else:
        api.lock = {**api.lock, "version_id": "newer-version"}
    before = deepcopy(api.lock)
    with pytest.raises(Rejected, match="state_handoff_lock_replaced"):
        release_lock(api, journal)
    assert api.lock == before and api.deletes == []


def test_release_needs_the_claim_first(held):
    api, journal = held
    with pytest.raises(Rejected, match="state_handoff_claim_required"):
        release_lock(api, {**journal, "status": "held"})
    assert api.lock is not None and api.deletes == []


def test_the_delete_names_the_exact_lock_and_owner(held, monkeypatch):
    _, journal = held
    backend, calls = journal["selected"]["backend"], []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return CompletedProcess(command, 0, json.dumps({"DeleteMarker": True, "VersionId": "marker"}), "")

    monkeypatch.setattr(reservation.subprocess, "run", run)
    etag = journal["lock_receipt"]["etag"]
    AwsStateHandoffApi(backend, journal["binding"]["service_id"]).delete(etag)
    ((command, kwargs),) = calls
    assert command[command.index("s3api") + 1 :] == [
        "delete-object",
        "--bucket",
        backend["bucket"],
        "--key",
        backend["key"] + ".tflock",
        "--if-match",
        etag,
        "--expected-bucket-owner",
        "111122223333",
    ]
    assert kwargs["env"]["AWS_MAX_ATTEMPTS"] == "1"


def test_the_launch_lock_lasts_until_the_last_started_program_ends(tmp_path):
    # The first program ends at once and leaves a second one behind, like a stopped Terraform
    # with a provider that is still working.
    script = "import subprocess,sys;subprocess.Popen([sys.executable,'-c','input()'],close_fds=False)"
    with launch_lock(tmp_path) as held:
        child = subprocess.Popen(
            [sys.executable, "-c", script],
            stdin=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            pass_fds=(held.fileno(),),
        )
    assert child.wait(timeout=20) == 0
    with pytest.raises(Rejected, match="original_operator_writer_is_still_running"):
        launch_lock(tmp_path)
    child.stdin.close()
    for _ in range(200):
        try:
            launch_lock(tmp_path).close()
            break
        except Rejected:
            time.sleep(0.05)
    else:
        pytest.fail("the lock outlived every program")


def test_a_lost_launch_no_longer_blocks_the_next_one(tmp_path):
    record = {"schema": 2, "status": "lost", "pid": None, "attempt": "first", "binding": {}}
    (tmp_path / "process.json").write_text(json.dumps(record))
    no_unresolved_writer(tmp_path)
    for broken in ({"schema": 3}, {"attempt": ""}, {"binding": None}):
        (tmp_path / "process.json").write_text(json.dumps({**record, **broken}))
        with pytest.raises(Rejected):
            no_unresolved_writer(tmp_path)
