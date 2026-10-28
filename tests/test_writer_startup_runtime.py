# ruff: noqa: F401, F811
"""Actual loopback TLS and signed purpose tokens; cloud/catalog answers simulated."""

import json
import socket

import httpx
import pytest
from test_writer_runtime import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    context_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_runtime import setup as runtime_case

from platform_core import writer_runtime as wire
from platform_core.runner_contract import Rejected
from platform_core.writer_startup import HolderStartupBudget


@pytest.fixture
def issuer_case(base_issuer_case, case):
    base_issuer_case.context["pod_name"] = "writer-holder-" + case[0]["action_id"]
    base_issuer_case.raw_pod_token = base_issuer_case.pod_token()
    base_issuer_case.fixture_http_factory = httpx.Client
    return base_issuer_case


@pytest.fixture
def setup(runtime_case):
    s = runtime_case
    s["ticks"]["startup"] = 100.0
    remote = s["remote_acquisition"]
    reader = remote.verifier.contexts.runner
    s["startup"] = HolderStartupBudget(
        remote.binding,
        reader.selected,
        reader.guard,
        clock=s["issuer"].clock,
        monotonic=lambda: s["ticks"]["startup"],
    )
    reader.client.startup = s["startup"]
    return s


def test_real_tls_and_purpose_authentication_complete_the_original_window(setup):
    s = setup
    budget = s["startup"].start()
    s["ticks"]["startup"] += 59
    with s["connection"]("runner", startup=budget) as (operator, record):
        assert operator.open() is operator
        assert budget.state == "completed"
        s["ticks"]["startup"] += 61
        operator.finish()
    assert not record["errors"]
    assert record["results"] == [{"commands_completed": 0, "permission_denial_verified": False}]
    assert not s["driver"].held and not s["issuer"].requests


def test_successful_tls_does_not_reset_expired_token_authentication_window(setup, monkeypatch):
    s = setup
    budget = s["startup"].start()
    with s["connection"]("runner", startup=budget) as (operator, record):
        original = operator._token

        def late(operation):
            s["ticks"]["startup"] += 60
            return original(operation)

        monkeypatch.setattr(operator, "_token", late)
        with pytest.raises(Rejected, match="open_unresolved_no_retry"):
            operator.open()
        assert budget.state == "failed" and operator.closed and operator.poisoned
    assert not record["results"] and not s["driver"].held and not s["issuer"].requests


def test_expiry_inside_original_token_review_refuses_ready_state(setup):
    s = setup
    budget = s["startup"].start()
    reviews = []

    def late_review():
        reviews.append(True)
        s["ticks"]["startup"] += 60

    s["after_review"] = late_review
    with s["connection"]("runner", startup=budget) as (operator, record):
        with pytest.raises(Rejected, match="open_unresolved_no_retry"):
            operator.open()
        assert budget.state == "failed" and operator.closed
    assert reviews == [True] and not record["results"] and not s["driver"].held


def test_late_ready_frame_does_not_publish_success_or_allow_commands(setup, monkeypatch):
    s = setup
    budget = s["startup"].start()
    original = wire._send
    ready = []

    def late(channel, raw, limit, operation):
        result = original(channel, raw, limit, operation)
        if raw.startswith(b"{") and json.loads(raw).get("command") == "ready":
            ready.append(True)
            s["ticks"]["startup"] += 60
        return result

    monkeypatch.setattr(wire, "_send", late)
    with s["connection"]("runner", startup=budget) as (operator, record):
        with pytest.raises(Rejected, match="open_unresolved_no_retry"):
            operator.open()
        assert budget.state == "failed" and operator.closed
        with pytest.raises(Rejected):
            operator.acquire("old")
    assert ready == [True] and not record["results"] and not s["driver"].held


def test_publisher_cannot_complete_the_runner_startup_window(setup, certificates):
    s = setup
    left, right = socket.socketpair()
    with left, right:
        with pytest.raises(Rejected, match="original_startup"):
            wire.OperatorHolderConnection(
                s["remote_acquisition"],
                s["journal"],
                "publisher",
                left,
                certificates["server"](),
                startup=s["startup"],
            )
