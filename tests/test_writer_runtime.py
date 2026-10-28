# ruff: noqa: F401, F811
"""Real persistent loopback TLS; current cloud, issuer and catalog reads mocked."""

import json
import socket
import threading
from contextlib import contextmanager
from datetime import timedelta

import pytest
from test_writer_exchange import certificates
from test_writer_remote import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
)
from test_writer_remote import setup as remote_case

from platform_core import writer_runtime as wire
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import HolderObservationJournal
from platform_core.writer_runtime import HolderRuntime, OperatorHolderConnection, _Lifetime


@pytest.fixture
def setup(remote_case, certificates):
    s = remote_case
    s["journal"] = HolderObservationJournal(s["driver"], s["verifier"], create=True, clock=s["issuer"].clock)
    s["ticks"] = {"operator": 0, "holder": 0}
    s["connections"] = []

    @contextmanager
    def connection(
        kind="publisher",
        *,
        endpoint_change=None,
        token_change=None,
        seconds=900,
        client_factory=None,
        startup=None,
    ):
        record = {"tokens": [], "errors": [], "results": []}
        s["connections"].append(record)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(2)
            endpoint = {
                "address": "127.0.0.1",
                "port": listener.getsockname()[1],
                "server_name": "operator.test",
                "certificate_sha256": certificates["pin"],
            }
            if endpoint_change:
                endpoint_change(endpoint)

            def tokens(audience):
                assert audience == s["verifier"].audience
                record["tokens"].append(audience)
                return token_change(len(record["tokens"])) if token_change else s["sign"](kind)

            client = HolderRuntime(
                s["holders"][kind],
                endpoint,
                certificates["ca"],
                tokens,
                seconds=seconds,
                monotonic=lambda: s["ticks"]["holder"],
            )
            if client_factory:
                client = client_factory(kind, endpoint, tokens)
            record["client"] = client

            def run():
                try:
                    record["results"].append(client.run())
                except Exception as error:
                    record["errors"].append(error)

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            accepted, _ = listener.accept()
            operator = OperatorHolderConnection(
                s["remote_acquisition"],
                s["journal"],
                kind,
                accepted,
                certificates["server"](),
                seconds=seconds,
                monotonic=lambda: s["ticks"]["operator"],
                startup=startup,
            )
            record["operator"] = operator
            try:
                yield operator, record
            finally:
                operator.close()
                thread.join(3)
                assert not thread.is_alive()

    s["connection"] = connection
    return s


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_one_connection_acquires_and_observes_actual_object_without_export(setup, kind):
    s = setup
    with s["connection"](kind) as (operator, record):
        assert operator.open() is operator
        acquired = operator.acquire("old")
        original = s["holders"][kind].held["old"]
        observed = operator.observe("old")
        assert s["holders"][kind].executors["old"].session is original
        assert observed["session"]["session_sha256"] == original.verify()["session_sha256"]
        assert acquired["permission_denial_verified"] is observed["permission_denial_verified"] is False
        operator.finish()
    assert not record["errors"]
    assert record["results"] == [{"commands_completed": 2, "permission_denial_verified": False}]
    assert len(record["tokens"]) == 6
    assert not s["driver"].held
    private = (
        s["driver"].path.read_text()
        + s["remote_acquisition"].path.read_text()
        + s["journal"].path.read_text()
    )
    public = private + repr(record["results"]) + repr(record["client"].results)
    for secret in [
        "fixture-secret",
        "fixture-agent-secret",
        "fixture-access-",
        s["sign"](kind),
        s["issuer"].raw_pod_token,
    ]:
        assert secret not in public


def test_both_connections_keep_old_objects_across_all_barriers_and_later_issuance(setup):
    s = setup
    with s["connection"]() as (publisher, pub), s["connection"]("runner") as (runner, run):
        publisher.open()
        runner.open()
        publisher.acquire("old")
        runner.acquire("old")
        old = {kind: holder.held["old"] for kind, holder in s["holders"].items()}
        controls = s["acquisition"]["s"]
        controls["publisher"].install("identity")
        publisher.acquire("later")
        controls["publisher"].install("repository")
        controls["runner"].install()
        s["issuer"].agent_changes["AccessKeyId"] = "fixture-agent-new"
        runner.acquire("later")
        for kind, operator in [("publisher", publisher), ("runner", runner)]:
            holder = s["holders"][kind]
            assert holder.held["old"] is old[kind]
            assert holder.held["later"] is not old[kind]
            for sample in ["old", "later"]:
                operator.observe(sample)
                assert holder.executors[sample].session is holder.held[sample]
            operator.finish()
    assert not pub["errors"] and not run["errors"]
    assert (
        pub["results"] == run["results"] == [{"commands_completed": 4, "permission_denial_verified": False}]
    )
    assert set(s["driver"]._load()["slots"]) == {
        f"{k}:{v}" for k in ["publisher", "runner"] for v in ["old", "later"]
    }


@pytest.mark.parametrize("change", ["pin", "hostname"])
def test_wrong_server_identity_stops_before_purpose_token_or_issuer(setup, change):
    def endpoint(value):
        value["certificate_sha256" if change == "pin" else "server_name"] = (
            "0" * 64 if change == "pin" else "other.test"
        )

    s = setup
    with s["connection"](endpoint_change=endpoint) as (operator, record):
        with pytest.raises(Rejected, match="open_unresolved"):
            operator.open()
    assert record["errors"] and not record["tokens"]
    assert not s["issuer"].requests and not s["driver"]._load()["slots"]


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_each_authentication_is_required_before_accepting_acquisition(setup, position):
    s = setup

    def tokens(count):
        return "private-invalid-token" if count == position else s["sign"]("publisher")

    with s["connection"](token_change=tokens) as (operator, record):
        with pytest.raises(Rejected, match="unresolved"):
            operator.open()
            operator.acquire("old")
        assert operator.poisoned
    assert record["errors"] and not record["results"]
    assert len(s["issuer"].requests) == (2 if position == 4 else 0)
    assert "private-invalid-token" not in repr(record["errors"])


def test_finish_without_acquisition_does_not_call_aws(setup):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        operator.finish()
        with pytest.raises(Rejected):
            operator.open()
    assert not record["errors"] and not s["issuer"].requests
    assert record["results"][0]["commands_completed"] == 0
    with pytest.raises(Rejected, match="no_reconnect"):
        record["client"].run()


def test_replayed_acquisition_refuses_without_reissuing(setup):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        operator.acquire("old")
        count = len(s["issuer"].requests)
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.acquire("old")
        assert len(s["issuer"].requests) == count
    assert record["errors"] and s["holders"]["publisher"].poisoned
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"


@pytest.mark.parametrize("lost_at", ["acquisition", "observation"])
def test_lost_completion_ack_keeps_original_history_and_refuses_continuation(setup, lost_at):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        if lost_at == "observation":
            operator.acquire("old")

        def drop(*args):
            raise OSError("private simulated connection loss")

        record["client"]._complete = drop
        with pytest.raises(Rejected, match="operation_unresolved"):
            (operator.acquire if lost_at == "acquisition" else operator.observe)("old")
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.observe("old")
    assert record["errors"]
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"
    assert s["remote_acquisition"]._load()["requests"]["publisher:old"]["state"] == "observed"
    if lost_at == "observation":
        assert next(iter(s["journal"]._load()["observations"].values()))["state"] == "observed"
    assert "private simulated connection loss" not in repr(record["errors"])


@pytest.mark.parametrize(
    "field,value", [("sequence", True), ("completion_sha256", "0" * 64), ("extra", "ignored")]
)
def test_completion_ack_must_match_exact_command_and_bytes(setup, field, value):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()

        def wrong(channel, request, completion, sequence, budget):
            import hashlib

            ack = {
                "schema": 1,
                "sequence": sequence,
                "request_sha256": hashlib.sha256(request).hexdigest(),
                "completion_sha256": hashlib.sha256(completion).hexdigest(),
            }
            ack[field] = value
            wire._send(channel, _canonical(ack), wire.BODY_LIMIT, budget)

        record["client"]._complete = wrong
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.acquire("old")
    assert not record["results"]
    assert s["remote_acquisition"].poisoned and s["journal"].poisoned


@pytest.mark.parametrize(
    "field,value", [("sequence", True), ("holder_selection_sha256", "0" * 64), ("command", "execute_shell")]
)
def test_holder_refuses_changed_control_before_more_token_or_issuer_io(setup, field, value):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        prompt = wire._control("authenticate", 1, "publisher", operator.binding, operator.scope)
        prompt[field] = value
        wire._send(
            operator.channel, _canonical(prompt), wire.BODY_LIMIT, wire._Budget(s["issuer"].clock, lambda: 0)
        )
        with pytest.raises((OSError, Rejected)):
            wire._receive(operator.channel, wire.TOKEN_LIMIT, wire._Budget(s["issuer"].clock, lambda: 0))
    assert record["errors"] and len(record["tokens"]) == 1 and not s["issuer"].requests


def test_idle_lifetime_does_not_extend_per_operation_budget(setup):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        original = s["holders"]["publisher"].collector

        def late(begin, previous):
            result = original(begin, previous)
            s["ticks"]["operator"] += 31
            s["ticks"]["holder"] += 31
            return result

        s["holders"]["publisher"].collector = late
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.acquire("old")
    assert record["errors"]
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "dispatched"


def test_expired_connection_cannot_restart_command_budget(setup):
    s = setup
    with s["connection"](seconds=60) as (operator, record):
        operator.open()
        s["ticks"]["operator"] = 61
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.acquire("old")
    assert not s["issuer"].requests


def test_connection_expiry_during_operation_cannot_admit_late_acquisition(setup):
    s = setup
    with s["connection"](seconds=10) as (operator, record):
        operator.open()
        original = s["holders"]["publisher"].collector

        def late(begin, previous):
            result = original(begin, previous)
            s["ticks"]["operator"] += 11
            s["ticks"]["holder"] += 11
            return result

        s["holders"]["publisher"].collector = late
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.acquire("old")
    assert record["errors"]
    assert len(record["tokens"]) == 3
    assert len(s["issuer"].requests) == 2
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "dispatched"


@pytest.mark.parametrize("command", ["acquisition", "observation"])
def test_scope_change_after_completion_ack_is_not_reported_as_current_success(setup, command):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        if command == "observation":
            operator.acquire("old")
        complete = record["client"]._complete

        def change(*args):
            s["acquisition"]["s"]["catalog"]["service"]["generation"] += 1
            complete(*args)

        record["client"]._complete = change
        with pytest.raises(Rejected, match="operation_unresolved"):
            (operator.acquire if command == "acquisition" else operator.observe)("old")
        assert operator.poisoned
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"


def test_concurrent_command_refuses_before_network_and_does_not_close_active_connection(setup):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        operator.lock.acquire()
        try:
            with pytest.raises(Rejected, match="runtime_busy"):
                operator.acquire("old")
        finally:
            operator.lock.release()
        assert not s["issuer"].requests and not operator.closed
        operator.acquire("old")
        operator.finish()
    assert not record["errors"]


def test_connection_command_capacity_stops_before_more_authentication(setup):
    s = setup
    with s["connection"]() as (operator, record):
        operator.open()
        operator.sequence = wire.MAX_COMMANDS
        with pytest.raises(Rejected, match="operation_unresolved"):
            operator.acquire("old")
    assert not s["issuer"].requests and len(record["tokens"]) == 1


@pytest.mark.parametrize("seconds", [0, 1801, True, 1.5])
def test_lifetime_is_bounded_integer(setup, seconds):
    with pytest.raises(Rejected, match="runtime_lifetime"):
        _Lifetime(setup["issuer"].clock, lambda: 0, seconds)


@pytest.mark.parametrize("change", ["wall", "tick"])
def test_connection_lifetime_rejects_clock_reversal(setup, change):
    now, tick = setup["issuer"].clock(), 5
    life = _Lifetime(lambda: now, lambda: tick, 60)
    if change == "wall":
        now -= timedelta(seconds=1)
    else:
        tick -= 1
    with pytest.raises(Rejected, match="runtime_clock"):
        life.remaining()
