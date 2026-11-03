# ruff: noqa: F401, F811
"""Original-action snapshots and controlled clocks; no holder is installed."""

from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from test_delete_guard import case

from platform_core.runner_contract import Rejected
from platform_core.writer_startup import HolderStartupBudget


def selection_for(binding):
    namespace = "idp-run-" + binding["service_id"].replace("-", "")
    name = "writer-holder-" + binding["action_id"]

    def pin(kind, name, ns):
        return {
            "kind": kind,
            "name": name,
            "namespace": ns,
            "uid": str(uuid4()),
            "definition_sha256": "c" * 64,
        }

    selected = {
        "namespace": pin("Namespace", namespace, None),
        "service_account": pin("ServiceAccount", "terraform", namespace),
        "pod": pin("Pod", name, namespace),
    }
    selected["context"] = {
        "issuer": "https://oidc.eks.us-east-1.amazonaws.com/id/" + "a" * 32,
        "namespace": namespace,
        "service_account_uid": selected["service_account"]["uid"],
        "pod_name": name,
        "pod_uid": selected["pod"]["uid"],
    }
    return selected


@pytest.fixture
def setup(case):
    binding, snapshot, _, _, now = deepcopy(case)
    binding["evidence_mode"] = snapshot["binding"]["evidence_mode"] = "aws"
    snapshot["execution"]["plan"]["evidence_mode"] = "aws"
    s = {"binding": binding, "snapshot": snapshot, "wall": now, "tick": 100.0, "calls": []}
    s["selected"] = selection_for(binding)

    def guard(current):
        s["calls"].append(deepcopy(current))
        result = deepcopy(s["snapshot"])
        result["observed_at"] = s["wall"].isoformat()
        return result

    s["guard"] = guard
    s["make"] = lambda **kw: HolderStartupBudget(
        s["binding"],
        s["selected"],
        kw.pop("guard", guard),
        clock=lambda: s["wall"],
        monotonic=lambda: s["tick"],
        **kw,
    )
    return s


def advance(s, seconds, *, wall=True, monotonic=True):
    if wall:
        s["wall"] += timedelta(seconds=seconds)
    if monotonic:
        s["tick"] += seconds


def test_preparation_copies_only_identity_and_does_not_activate_anything(setup):
    s = setup
    before = deepcopy(s["snapshot"])
    budget = s["make"]()
    assert budget.state == "prepared" and budget.seconds == 60
    assert budget.limit(900) == 900 and not s["calls"]
    assert budget.match(s["binding"], s["selected"]) is budget
    assert budget.binding is not s["binding"] and budget.selected is not s["selected"]
    assert s["snapshot"] == before
    assert s["binding"]["action_id"] not in repr(budget)
    assert s["selected"]["pod"]["uid"] not in repr(budget)


def test_cumulative_steps_share_one_window_instead_of_restarting_it(setup):
    s = setup
    budget = s["make"]().start()
    assert s["calls"] == [s["binding"]]
    assert budget.remaining() == 60 and budget.limit(5) == 5
    advance(s, 21)
    assert budget.limit(60) == 39
    advance(s, 24)
    assert budget.remaining() == 15
    advance(s, 14.5)
    assert budget.limit(10) == 0.5
    assert budget.complete() is budget
    assert budget.state == "completed"
    advance(s, 1000)
    assert budget.limit(900) == 900


@pytest.mark.parametrize("wall,monotonic", [(True, False), (False, True), (True, True)])
def test_either_clock_can_exhaust_the_whole_window(setup, wall, monotonic):
    s = setup
    budget = s["make"]().start()
    advance(s, 60, wall=wall, monotonic=monotonic)
    with pytest.raises(Rejected, match="holder_startup_deadline"):
        budget.remaining()
    assert budget.state == "failed"
    with pytest.raises(Rejected, match="failed_no_retry"):
        budget.limit(900)


def test_shortest_elapsed_clock_budget_wins_without_requiring_clock_agreement(setup):
    s = setup
    budget = s["make"]().start()
    advance(s, 10, wall=False)
    advance(s, 18, monotonic=False)
    assert budget.remaining() == 42


def test_action_guard_read_time_is_part_of_the_startup_budget(setup):
    s = setup

    def slow_guard(binding):
        advance(s, 12)
        return s["guard"](binding)

    budget = s["make"](guard=slow_guard).start()
    assert budget.remaining() == 48


def test_native_process_start_time_charges_already_elapsed_authentication_time(setup):
    s = setup
    started = s["wall"] - timedelta(seconds=17)
    budget = s["make"]().start(started_at=started)
    assert budget.remaining() == 43
    advance(s, 42)
    assert budget.remaining() == 1


@pytest.mark.parametrize("age", [-1, 60, 125])
def test_future_or_expired_native_start_time_never_resets_the_clock(setup, age):
    s = setup
    budget = s["make"]()
    with pytest.raises(Rejected, match="observed_start_expired_or_future"):
        budget.start(started_at=s["wall"] - timedelta(seconds=age))
    assert budget.state == "failed"


def test_a_guard_that_outlives_the_window_cannot_release_a_new_window(setup):
    s = setup

    def slow_guard(binding):
        advance(s, 60)
        return s["guard"](binding)

    budget = s["make"](guard=slow_guard)
    with pytest.raises(Rejected, match="holder_startup_deadline"):
        budget.start()
    assert budget.state == "failed"


@pytest.mark.parametrize("fault", ["present", "action", "incomplete"])
def test_missing_or_changed_original_action_refuses_without_starting_a_replacement(setup, fault):
    s = setup
    budget = s["make"]()
    if fault == "present":
        s["snapshot"]["service"]["desired_state"] = "present"
    elif fault == "action":
        s["snapshot"]["action"]["id"] = str(uuid4())
    else:
        s["snapshot"]["complete"] = False
    before = deepcopy(s["snapshot"])
    with pytest.raises(Rejected):
        budget.start()
    assert budget.state == "failed" and s["snapshot"] == before


def test_failed_guard_callback_consumes_the_attempt(setup):
    def unavailable(_):
        raise RuntimeError("simulated read unavailable")

    budget = setup["make"](guard=unavailable)
    with pytest.raises(RuntimeError, match="simulated read unavailable"):
        budget.start()
    with pytest.raises(Rejected, match="failed_no_retry"):
        budget.start()


@pytest.mark.parametrize("clock", ["wall", "tick"])
def test_reversed_clock_permanently_stops_continuation(setup, clock):
    s = setup
    budget = s["make"]().start()
    advance(s, 2)
    assert budget.remaining() == 58
    if clock == "wall":
        s["wall"] -= timedelta(seconds=1)
    else:
        s["tick"] -= 1
    with pytest.raises(Rejected, match="holder_startup_clock"):
        budget.remaining()
    assert budget.state == "failed"


@pytest.mark.parametrize("tick", [float("nan"), float("inf"), float("-inf"), True, "100", None])
@pytest.mark.parametrize("when", ["start", "active"])
def test_nonfinite_or_non_numeric_monotonic_values_cannot_extend_the_window(setup, tick, when):
    s = setup
    budget = s["make"]()
    if when == "active":
        budget.start()
    s["tick"] = tick
    with pytest.raises(Rejected, match="holder_startup_clock"):
        (budget.start if when == "start" else budget.remaining)()
    assert budget.state == "failed"


@pytest.mark.parametrize("when", ["start", "active"])
def test_naive_wall_clock_is_not_a_deadline_source(setup, when):
    s = setup
    budget = s["make"]()
    if when == "active":
        budget.start()
    s["wall"] = s["wall"].replace(tzinfo=None)
    with pytest.raises(Rejected, match="holder_startup_clock"):
        (budget.start if when == "start" else budget.remaining)()
    assert budget.state == "failed"


@pytest.mark.parametrize("cap", [0, -1, True, float("nan"), float("inf"), "60", None])
def test_invalid_wait_cap_permanently_refuses(setup, cap):
    budget = setup["make"]()
    with pytest.raises(Rejected, match="holder_startup_wait_limit"):
        budget.limit(cap)
    assert budget.state == "failed"


@pytest.mark.parametrize("field", ["binding", "selected", "scope", "guard", "clock", "monotonic"])
def test_changed_retained_scope_or_clock_source_cannot_reset_the_budget(setup, field):
    budget = setup["make"]().start()
    if field == "binding":
        budget.binding["plan_sha256"] = "d" * 64
    elif field == "selected":
        budget.selected["pod"]["uid"] = str(uuid4())
    elif field == "scope":
        budget.scope = "d" * 64
    else:
        setattr(budget, field, lambda *_: None)
    with pytest.raises(Rejected, match="holder_startup_selection_changed"):
        budget.limit(5)
    assert budget.state == "failed"


@pytest.mark.parametrize("target", ["binding", "selected"])
def test_another_action_or_pod_cannot_borrow_the_same_startup_window(setup, target):
    budget = setup["make"]().start()
    binding, selected = deepcopy(setup["binding"]), deepcopy(setup["selected"])
    if target == "binding":
        binding["action_id"] = str(uuid4())
    else:
        selected["pod"]["uid"] = str(uuid4())
    with pytest.raises(Rejected, match="holder_startup_scope_mismatch"):
        budget.match(binding, selected)
    assert budget.state == "failed"


@pytest.mark.parametrize("operation", ["remaining", "complete"])
def test_start_must_precede_any_startup_completion_or_remaining_query(setup, operation):
    budget = setup["make"]()
    with pytest.raises(Rejected, match="holder_startup_active_window_required"):
        getattr(budget, operation)()
    assert budget.state == "failed"


@pytest.mark.parametrize("completed,operation", [(False, "start"), (True, "start"), (True, "complete")])
def test_start_and_completion_cannot_be_repeated(setup, completed, operation):
    budget = setup["make"]().start()
    if completed:
        budget.complete()
    with pytest.raises(Rejected):
        getattr(budget, operation)()
    assert budget.state == "failed"


@pytest.mark.parametrize("fault", ["synthetic", "wrong_step", "other_pod", "uid", "extra_pin", "hash"])
def test_a_budget_requires_the_original_action_specific_identity(setup, fault):
    s = setup
    if fault == "synthetic":
        s["binding"]["evidence_mode"] = "synthetic"
    elif fault == "wrong_step":
        s["binding"]["step"] = "application_removed"
    elif fault == "other_pod":
        s["selected"]["pod"]["name"] = "other"
    elif fault == "uid":
        s["selected"]["context"]["pod_uid"] = str(uuid4())
    elif fault == "extra_pin":
        s["selected"]["pod"]["resource_version"] = "1"
    else:
        s["selected"]["pod"]["definition_sha256"] = "not-a-sha"
    with pytest.raises(Rejected):
        s["make"]()


def test_failure_is_terminal_even_before_the_secret_can_be_dispatched(setup):
    budget = setup["make"]()
    budget.fail()
    for call in (budget.start, lambda: budget.limit(900), budget.complete):
        with pytest.raises(Rejected, match="failed_no_retry"):
            call()


def test_state_and_fixed_window_have_no_public_setters(setup):
    budget = setup["make"]()
    with pytest.raises(AttributeError):
        budget.state = "completed"
    with pytest.raises(AttributeError):
        budget.seconds = 120


def test_concurrent_failure_cannot_be_overwritten_by_completion(setup, monkeypatch):
    import threading

    budget = setup["make"]().start()
    checked, release, attempted, failed = [threading.Event() for _ in range(4)]
    original = budget.remaining
    errors = []

    def pause():
        value = original()
        checked.set()
        assert release.wait(2)
        return value

    def complete():
        try:
            budget.complete()
        except BaseException as error:
            errors.append(error)

    def fail():
        attempted.set()
        budget.fail()
        failed.set()

    monkeypatch.setattr(budget, "remaining", pause)
    completing = threading.Thread(target=complete)
    completing.start()
    assert checked.wait(2)
    failing = threading.Thread(target=fail)
    failing.start()
    assert attempted.wait(2)
    try:
        assert not failed.wait(0.05)
    finally:
        release.set()
        completing.join(2)
        failing.join(2)
    assert not completing.is_alive() and not failing.is_alive() and not errors
    assert budget.state == "failed"


def test_delayed_startup_timer_cannot_expire_a_completed_runtime(setup):
    budget = setup["make"]().start().complete()
    assert budget.expire() is False
    assert budget.state == "completed" and budget.limit(900) == 900


def test_startup_timer_consumes_an_active_attempt(setup):
    budget = setup["make"]().start()
    assert budget.expire() is True
    assert budget.state == "failed" and budget.expire() is False
    with pytest.raises(Rejected, match="failed_no_retry"):
        budget.complete()
