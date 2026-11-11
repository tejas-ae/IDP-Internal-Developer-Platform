# ruff: noqa: F401, F811
"""Real pipes/TLS, controlled clocks, simulated native identity responses."""

import json
import os
import ssl
import threading
from contextlib import contextmanager

import pytest
from test_writer_startup_runtime import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
    runtime_case,
    setup,
)
from test_writer_stdio import pipes

from platform_core.runner_contract import Rejected
from platform_core.writer_prepared_stream import PreparedOperatorStream
from platform_core.writer_runtime import HolderRuntime
from platform_core.writer_startup_connection import StartupHolderConnection
from platform_core.writer_stdio import MAGIC, StdioSocket


@pytest.mark.parametrize("deferred", [False, True])
def test_slow_preflight_cannot_spend_the_peers_handshake_budget_before_release(setup, certificates, deferred):
    s = setup
    budget = s["startup"].start()
    transport_started = threading.Event()
    errors, results = [], []
    with pipes() as (op_input, holder_output, holder_input, op_output):

        @contextmanager
        def holder():
            with StdioSocket(holder_input, holder_output, side="holder") as stream:
                client = HolderRuntime(
                    s["holders"]["runner"],
                    {
                        "address": "127.0.0.1",
                        "port": 12345,
                        "server_name": "operator.test",
                        "certificate_sha256": certificates["pin"],
                    },
                    certificates["ca"],
                    lambda audience: s["sign"]("runner"),
                    connected_socket=stream.connection,
                    monotonic=lambda: s["ticks"]["holder"],
                )
                original = client._transport

                @contextmanager
                def signaled(operation):
                    with original(operation) as connection:
                        transport_started.set()
                        yield connection

                client._transport = signaled
                yield client

        def run():
            try:
                with holder() as client:
                    results.append(client.run())
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        stream = (
            PreparedOperatorStream(op_input, op_output, startup=budget)
            if deferred
            else StdioSocket(op_input, op_output, side="operator", startup=budget)
        )
        with stream:
            if not deferred:
                assert transport_started.wait(2)
            op = StartupHolderConnection(
                s["remote_acquisition"],
                s["journal"],
                "runner",
                stream.connection,
                certificates["server"](),
                startup=budget,
                monotonic=lambda: s["ticks"]["operator"],
                stream=stream if deferred else None,
            )
            original = op._components
            calls = []

            def slow_once():
                original()
                if not calls:
                    assert not deferred or not transport_started.is_set()
                    calls.append(True)
                    s["ticks"]["operator"] += 31
                    s["ticks"]["holder"] += 31
                    s["ticks"]["startup"] += 31

            op._components = slow_once
            try:
                if deferred:
                    assert op.open() is op and budget.state == "completed"
                    assert op.open_diagnostic["outcome"] == "complete"
                    assert op.open_diagnostic["checkpoints"][1]["elapsed_seconds"] == 31
                    op.finish()
                else:
                    with pytest.raises(Rejected, match="open_unresolved_no_retry"):
                        op.open()
                    assert op.open_diagnostic["outcome"] == "failed" and budget.state == "failed"
                    assert not results
            finally:
                op.close()
            thread.join(3)
            assert not thread.is_alive()
        assert bool(errors) is not deferred
        if deferred:
            assert results == [{"commands_completed": 0, "permission_denial_verified": False}]
    assert not s["driver"].held and not s["issuer"].requests


@pytest.mark.parametrize(
    "fault", ["timeout", "tls", "transport", "private_guard", "private_error", "interrupt"]
)
def test_diagnostics_expose_only_stage_and_fixed_categories(setup, fault, monkeypatch):
    s = setup
    budget = s["startup"].start()
    private = "private-token-and-endpoint-must-never-be-exported"
    errors = {
        "timeout": TimeoutError(private),
        "tls": ssl.SSLError(private),
        "transport": OSError(private),
        "private_guard": Rejected(private),
        "private_error": ValueError(private),
        "interrupt": KeyboardInterrupt(private),
    }
    with s["connection"]("runner", startup=budget) as (old, record):
        op = StartupHolderConnection(
            old.remote,
            old.journal,
            "runner",
            old.socket,
            old.context,
            startup=budget,
            monotonic=old.monotonic,
        )

        def fail():
            raise errors[fault]

        monkeypatch.setattr(op, "_components", fail)
        with pytest.raises(KeyboardInterrupt if fault == "interrupt" else Rejected):
            op.open()
        report = op.open_diagnostic
        assert report["stage"] == "preflight" and report["outcome"] == "failed"
        assert private not in json.dumps(report) and op.poisoned and op.closed and budget.state == "failed"
        report["stage"] = private
        assert private not in json.dumps(op.open_diagnostic)
        with pytest.raises(Rejected):
            op.open()
    assert not s["driver"].held


def test_prepared_stream_emits_no_marker_and_expiry_never_gets_new_budget(setup):
    s = setup
    budget = s["startup"].start()
    with pipes() as (source, _, output_read, output):
        with PreparedOperatorStream(source, output, startup=budget) as stream:
            os.set_blocking(output_read, False)
            with pytest.raises(BlockingIOError):
                os.read(output_read, len(MAGIC))
            assert stream.thread is None
            s["ticks"]["startup"] += 60
            with pytest.raises(Rejected, match="startup_deadline"):
                stream.start()
            assert stream.started and budget.state == "failed"
            with pytest.raises(Rejected):
                stream.start()
            with pytest.raises(BlockingIOError):
                os.read(output_read, len(MAGIC))


def test_socket_use_before_marker_is_refused_without_sending_bytes(setup):
    budget = setup["startup"].start()
    with pipes() as (source, _, output_read, output):
        with PreparedOperatorStream(source, output, startup=budget) as stream:
            stream.connection.sendall(b"early")
            with pytest.raises(Rejected, match="early_socket_use"):
                stream.start()
            os.set_blocking(output_read, False)
            with pytest.raises(BlockingIOError):
                os.read(output_read, len(MAGIC))
            assert stream.started and budget.state == "failed"


def test_diagnostic_identifies_native_deadline_during_token_review_without_reset(setup):
    s = setup
    budget = s["startup"].start()

    def expire():
        s["ticks"]["startup"] += 60

    s["after_review"] = expire
    with s["connection"]("runner", startup=budget) as (old, record):
        op = StartupHolderConnection(
            old.remote,
            old.journal,
            "runner",
            old.socket,
            old.context,
            startup=budget,
            monotonic=old.monotonic,
        )
        with pytest.raises(Rejected, match="open_unresolved_no_retry"):
            op.open()
        assert op.open_diagnostic["stage"] == "token_verify"
        assert op.open_diagnostic["outcome"] == "failed" and budget.state == "failed"
        assert not record["results"] and not s["driver"].held


def test_expired_preflight_sends_no_marker_and_cannot_be_reopened(setup, certificates, monkeypatch):
    s = setup
    budget = s["startup"].start()
    with pipes() as (source, _, output_read, output):
        with PreparedOperatorStream(source, output, startup=budget) as stream:
            op = StartupHolderConnection(
                s["remote_acquisition"],
                s["journal"],
                "runner",
                stream.connection,
                certificates["server"](),
                startup=budget,
                stream=stream,
                monotonic=lambda: s["ticks"]["operator"],
            )
            original = op._components

            def expire():
                original()
                s["ticks"]["startup"] += 60

            monkeypatch.setattr(op, "_components", expire)
            with pytest.raises(Rejected):
                op.open()
            assert op.open_diagnostic["stage"] == "stream_release" and not stream.thread
            assert budget.state == "failed"
            os.set_blocking(output_read, False)
            with pytest.raises(BlockingIOError):
                os.read(output_read, len(MAGIC))
            with pytest.raises(Rejected):
                op.open()
