# ruff: noqa: F401, F811
"""Controlled clocks and pinned native observations; no real Pod or Secret."""

from copy import deepcopy
from datetime import timedelta

import pytest
from test_writer_startup import advance, case, setup

from platform_core.deletion_inventory import object_pin
from platform_core.runner_contract import Rejected
from platform_core.writer_release import HolderReleaseGate


def running_pod(s, *, age=0):
    selected = s["selected"]["pod"]
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": selected["name"],
            "namespace": selected["namespace"],
            "uid": selected["uid"],
            "resourceVersion": "1",
        },
        "spec": {
            "nodeName": "selected-node",
            "containers": [{"name": "holder", "image": "reviewed@sha256:" + "a" * 64}],
        },
        "status": {
            "phase": "Running",
            "containerStatuses": [
                {
                    "name": "holder",
                    "restartCount": 0,
                    "state": {"running": {"startedAt": (s["wall"] - timedelta(seconds=age)).isoformat()}},
                }
            ],
        },
    }
    s["selected"]["pod"] = object_pin(pod, "Pod", selected["name"], selected["namespace"])
    return pod


def test_observed_125_second_release_does_not_spend_authentication_time(setup):
    s = setup
    pod = running_pod(s)
    startup = s["make"]()
    gate = HolderReleaseGate(startup).start()
    advance(s, 125)
    assert gate.remaining() == 115 and startup.state == "prepared"
    pod["status"]["containerStatuses"][0]["state"]["running"]["startedAt"] = (
        s["wall"] - timedelta(seconds=3)
    ).isoformat()
    gate.observe_running(pod)
    assert gate.state == "authenticating" and startup.remaining() == 57
    advance(s, 56)
    assert gate.limit(10) == 1
    startup.complete()
    assert gate.state == "completed" and gate.limit(900) == 900


def test_delayed_running_observation_does_not_grant_a_fresh_authentication_minute(setup):
    s = setup
    pod = running_pod(s)
    gate = HolderReleaseGate(s["make"]()).start()
    advance(s, 50)
    gate.observe_running(pod)
    assert gate.remaining() == 10
    advance(s, 10)
    with pytest.raises(Rejected, match="startup_deadline"):
        gate.remaining()
    assert gate.state == gate.startup.state == "failed"


@pytest.mark.parametrize("wall,monotonic", [(True, False), (False, True), (True, True)])
def test_release_deadline_is_one_consumed_attempt_on_either_clock(setup, wall, monotonic):
    gate = HolderReleaseGate(setup["make"]()).start()
    advance(setup, 240, wall=wall, monotonic=monotonic)
    with pytest.raises(Rejected, match="release_deadline"):
        gate.remaining()
    with pytest.raises(Rejected, match="failed_no_retry"):
        gate.start()
    assert gate.startup.state == "failed"


def test_guard_latency_is_included_in_release_wait(setup):
    s = setup

    def guard(binding):
        advance(s, 125)
        return s["guard"](binding)

    gate = HolderReleaseGate(s["make"](guard=guard)).start()
    assert gate.remaining() == 115


@pytest.mark.parametrize(
    "fault",
    [
        "uid",
        "spec",
        "pending",
        "failed",
        "restart",
        "boolean_restart",
        "last_state",
        "extra_container",
        "init_container",
        "future",
        "expired",
        "before_release",
    ],
)
def test_wrong_or_stale_process_cannot_start_authentication(setup, fault):
    s = setup
    pod = running_pod(s)
    gate = HolderReleaseGate(s["make"]()).start()
    advance(s, 65)
    status = pod["status"]["containerStatuses"][0]
    status["state"]["running"]["startedAt"] = s["wall"].isoformat()
    if fault == "uid":
        pod["metadata"]["uid"] = "11111111-1111-4111-8111-111111111111"
    elif fault == "spec":
        pod["spec"]["nodeName"] = "other-node"
    elif fault in {"pending", "failed"}:
        pod["status"]["phase"] = fault.title()
    elif fault == "restart":
        status["restartCount"] = 1
    elif fault == "boolean_restart":
        status["restartCount"] = False
    elif fault == "last_state":
        status["lastState"] = {"terminated": {"exitCode": 1}}
    elif fault == "extra_container":
        pod["status"]["containerStatuses"].append(deepcopy(status))
    elif fault == "init_container":
        pod["status"]["initContainerStatuses"] = [{"name": "foreign"}]
    else:
        age = {"future": -1, "expired": 60, "before_release": 67}[fault]
        status["state"]["running"]["startedAt"] = (s["wall"] - timedelta(seconds=age)).isoformat()
    with pytest.raises(Rejected):
        gate.observe_running(pod)
    assert gate.state == gate.startup.state == "failed"


def test_running_observation_cannot_renew_an_active_attempt(setup):
    s = setup
    pod = running_pod(s)
    gate = HolderReleaseGate(s["make"]()).start()
    gate.observe_running(pod)
    advance(s, 10)
    with pytest.raises(Rejected, match="already_observed"):
        gate.observe_running(pod)
    assert gate.state == "failed"


@pytest.mark.parametrize("microsecond", [0, 1, 500000, 862153, 999999])
def test_second_precision_start_time_is_charged_conservatively(setup, microsecond):
    s = setup
    advance(s, 1)
    s["wall"] = s["wall"].replace(microsecond=microsecond)
    pod = running_pod(s)
    gate = HolderReleaseGate(s["make"]()).start()
    started = s["wall"].replace(microsecond=0)
    pod["status"]["containerStatuses"][0]["state"]["running"]["startedAt"] = started.isoformat()
    gate.observe_running(pod)
    expected = 60 - (s["wall"] - started).total_seconds()
    assert gate.remaining() == pytest.approx(expected, rel=0, abs=1e-12)
    assert 59 < gate.remaining() <= 60


@pytest.mark.parametrize("seconds", [True, 59, 301, float("inf")])
def test_release_wait_must_be_an_explicit_bounded_integer(setup, seconds):
    with pytest.raises(Rejected, match="release_bound"):
        HolderReleaseGate(setup["make"](), seconds=seconds)


@pytest.mark.parametrize("tick", [float("inf"), float("nan")])
def test_invalid_monotonic_clock_fails_closed(setup, tick):
    gate = HolderReleaseGate(setup["make"]())
    setup["tick"] = tick
    with pytest.raises(Rejected, match="release_clock"):
        gate.start()
    assert gate.state == gate.startup.state == "failed"


def test_missing_original_action_does_not_begin_a_release(setup):
    gate = HolderReleaseGate(setup["make"]())
    setup["snapshot"]["service"]["desired_state"] = "present"
    with pytest.raises(Rejected):
        gate.start()
    assert gate.state == "failed"
