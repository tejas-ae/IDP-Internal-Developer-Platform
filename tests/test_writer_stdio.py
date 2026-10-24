# ruff: noqa: F401, F811
"""Actual pipes, socket pairs and pinned TLS; issuer/cloud responses simulated."""

import os
import socket
import threading
from contextlib import contextmanager

import pytest
from test_writer_runtime import (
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
)
from test_writer_runtime import setup as runtime_case

from platform_core.runner_contract import Rejected
from platform_core.writer_runtime import HolderRuntime, OperatorHolderConnection
from platform_core.writer_stdio import MAGIC, StdioSocket


@contextmanager
def pipes():
    source, send_source = os.pipe()
    read_output, output = os.pipe()
    try:
        yield source, send_source, read_output, output
    finally:
        for descriptor in (source, send_source, read_output, output):
            os.close(descriptor)


@contextmanager
def pair():
    with pipes() as (op_input, holder_output, holder_input, op_output):
        with StdioSocket(op_input, op_output, side="operator") as operator:
            with StdioSocket(holder_input, holder_output, side="holder") as holder:
                yield operator, holder


def exact(connection, size):
    result = bytearray()
    while len(result) < size:
        raw = connection.recv(min(65536, size - len(result)))
        assert raw
        result.extend(raw)
    return bytes(result)


def test_binary_partial_writes_both_directions_and_owned_descriptor_flags():
    with pair() as (operator, holder):
        for source, destination in [(operator, holder), (holder, operator)]:
            payload = bytes(range(256)) * 8192
            errors = []

            def send():
                try:
                    source.connection.settimeout(3)
                    source.connection.sendall(payload)
                except Exception as error:
                    errors.append(error)

            thread = threading.Thread(target=send, daemon=True)
            thread.start()
            destination.connection.settimeout(3)
            assert exact(destination.connection, len(payload)) == payload
            thread.join(3)
            assert not thread.is_alive() and not errors
        assert operator.counts == holder.counts == {"to_socket": 2097152, "to_stream": 2097152}
    assert not operator.error and not holder.error


@pytest.mark.parametrize("blocking", [True, False])
def test_close_restores_stream_flags_and_keeps_caller_descriptors_open(blocking):
    with pipes() as (source, send_source, read_output, output):
        os.set_blocking(source, blocking)
        os.set_blocking(output, blocking)
        stream = StdioSocket(source, output, side="operator")
        with stream:
            assert os.read(read_output, len(MAGIC)) == MAGIC
            assert not os.get_blocking(source) and not os.get_blocking(output)
        assert os.get_blocking(source) is blocking and os.get_blocking(output) is blocking
        os.fstat(source)
        os.fstat(output)
        with pytest.raises(Rejected, match="already_used"):
            stream.__enter__()


def test_holder_waits_for_full_marker_before_any_tls_bytes():
    with pipes() as (source, send_source, read_output, output):
        errors, entered = [], threading.Event()
        release = threading.Event()

        def run():
            try:
                with StdioSocket(source, output, side="holder", ready_seconds=2):
                    entered.set()
                    assert release.wait(2)
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        os.write(send_source, MAGIC[:-1])
        assert not entered.wait(0.05)
        os.write(send_source, MAGIC[-1:])
        assert entered.wait(2)
        release.set()
        thread.join(3)
        assert not thread.is_alive() and not errors


@pytest.mark.parametrize("marker", [b"wrong\n", b"idp-holder-stream/2\n", b"\xff"])
def test_wrong_marker_refuses_without_creating_runtime_socket(marker):
    with pipes() as (source, send_source, read_output, output):
        os.write(send_source, marker)
        stream = StdioSocket(source, output, side="holder", ready_seconds=1)
        with pytest.raises(Rejected, match="start_marker"):
            stream.__enter__()
        assert stream.connection is None and stream.thread is None
        assert os.get_blocking(source) and os.get_blocking(output)


def test_missing_marker_has_bounded_wait_and_restores_descriptors():
    with pipes() as (source, send_source, read_output, output):
        stream = StdioSocket(source, output, side="holder", ready_seconds=1)
        with pytest.raises(Rejected, match="ready_deadline"):
            stream.__enter__()
        assert stream.connection is None and os.get_blocking(source) and os.get_blocking(output)


@pytest.mark.parametrize("direction", ["to_socket", "to_stream"])
def test_transfer_limit_closes_socket_and_refuses_success(direction):
    with pipes() as (source, send_source, read_output, output):
        stream = StdioSocket(source, output, side="operator", max_bytes=16)
        with pytest.raises(Rejected, match="unresolved_no_retry"):
            with stream:
                assert os.read(read_output, len(MAGIC)) == MAGIC
                if direction == "to_socket":
                    os.write(send_source, b"x" * 17)
                else:
                    stream.connection.sendall(b"x" * 17)
                stream.connection.settimeout(2)
                assert stream.connection.recv(1) == b""
        assert not stream.thread.is_alive() and stream.counts[direction] == 17


def test_transport_lifetime_closes_waiting_socket():
    with pipes() as (source, send_source, read_output, output):
        stream = StdioSocket(source, output, side="operator", seconds=1)
        with pytest.raises(Rejected, match="unresolved_no_retry"):
            with stream:
                os.read(read_output, len(MAGIC))
                stream.connection.settimeout(2)
                assert stream.connection.recv(1) == b""
        assert not stream.thread.is_alive()


def test_regular_files_are_not_transport_streams(tmp_path):
    with (tmp_path / "regular").open("wb") as regular, pipes() as (source, _, _, output):
        with pytest.raises(Rejected, match="binary_pipe"):
            StdioSocket(source, regular.fileno(), side="holder")


def test_terminal_is_not_a_binary_transport(monkeypatch):
    with pipes() as (source, _, _, output):
        monkeypatch.setattr(os, "isatty", lambda descriptor: True)
        with pytest.raises(Rejected, match="binary_pipe"):
            StdioSocket(source, output, side="holder")


def test_socket_descriptor_cannot_replace_the_dedicated_pipe_contract():
    connection, other = socket.socketpair()
    with connection, other, pipes() as (source, _, _, output):
        with pytest.raises(Rejected, match="binary_pipe"):
            StdioSocket(source, connection.fileno(), side="holder")


def test_replaced_descriptor_refuses_before_marker_or_file_write(tmp_path):
    with pipes() as (source, _, _, output):
        stream = StdioSocket(source, output, side="operator")
        target = tmp_path / "untouched"
        target.write_bytes(b"original")
        with target.open("r+b") as replacement:
            os.dup2(replacement.fileno(), output)
            with pytest.raises(Rejected, match="descriptor_changed"):
                stream.__enter__()
        assert target.read_bytes() == b"original"


def test_failed_second_duplicate_closes_only_owned_first_duplicate(monkeypatch):
    original_dup, duplicated = os.dup, []

    def fail_second(descriptor):
        if duplicated:
            raise OSError("simulated duplicate refusal")
        duplicate = original_dup(descriptor)
        duplicated.append(duplicate)
        return duplicate

    with pipes() as (source, _, _, output):
        stream = StdioSocket(source, output, side="operator")
        monkeypatch.setattr(os, "dup", fail_second)
        with pytest.raises(OSError):
            stream.__enter__()
        with pytest.raises(OSError):
            os.fstat(duplicated[0])
        os.fstat(source)
        os.fstat(output)


@pytest.mark.parametrize("address", ["10.0.0.1", "100.81.0.2"])
def test_connected_local_stream_cannot_substitute_for_a_network_route(runtime_case, certificates, address):
    s = runtime_case
    endpoint = {
        "address": address,
        "port": 5443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }
    connection, other = socket.socketpair()
    with connection, other:
        with pytest.raises(Rejected, match="local_stream_required"):
            HolderRuntime(
                s["holders"]["publisher"],
                endpoint,
                certificates["ca"],
                lambda _: None,
                connected_socket=connection,
            )
    assert not s["issuer"].requests


@pytest.mark.parametrize(
    "options",
    [
        {"seconds": True},
        {"seconds": 1801},
        {"ready_seconds": 121},
        {"max_bytes": 0},
        {"max_bytes": 16777217},
        {"side": "shell"},
    ],
)
def test_invalid_transport_bounds_refuse_without_io(options):
    with pipes() as (source, _, _, output):
        with pytest.raises(Rejected):
            StdioSocket(source, output, **({"side": "holder"} | options))


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("wrong_pin", [False, True])
def test_existing_pinned_tls_protocol_and_original_sessions_work_over_real_pipes(
    runtime_case, certificates, kind, wrong_pin
):
    s = runtime_case
    results, errors, tokens = [], [], []
    with pair() as (operator_stream, holder_stream):
        endpoint = {
            "address": "127.0.0.1",
            "port": 5443,
            "server_name": "operator.test",
            "certificate_sha256": "0" * 64 if wrong_pin else certificates["pin"],
        }

        def purpose(audience):
            tokens.append(audience)
            return s["sign"](kind)

        runtime = HolderRuntime(
            s["holders"][kind],
            endpoint,
            certificates["ca"],
            purpose,
            connected_socket=holder_stream.connection,
            seconds=2 if wrong_pin else 900,
        )

        def run():
            try:
                results.append(runtime.run())
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        operator = OperatorHolderConnection(
            s["remote_acquisition"],
            s["journal"],
            kind,
            operator_stream.connection,
            certificates["server"](),
            seconds=2 if wrong_pin else 900,
        )
        try:
            if wrong_pin:
                with pytest.raises(Rejected, match="open_unresolved"):
                    operator.open()
            else:
                operator.open()
                operator.acquire("old")
                observed = operator.observe("old")
                original = runtime.holder.held["old"]
                assert observed["session"]["session_sha256"] == original.verify()["session_sha256"]
                assert runtime.holder.executors["old"].session is original
                operator.finish()
        finally:
            operator.close()
            thread.join(3)
            assert not thread.is_alive()
    if wrong_pin:
        assert errors and not tokens and not s["issuer"].requests
    else:
        assert not errors
        assert results == [{"commands_completed": 2, "permission_denial_verified": False}]
        assert not s["driver"].held
