# ruff: noqa: F401, F811
"""Runnable holder wiring without actual issuer, cloud or hosted identity access."""

import json
import os
import socket
import threading
from copy import deepcopy

import pytest
import writer_holder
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

from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_runtime import HolderRuntime, OperatorHolderListener


def profile(s, kind, endpoint):
    return {
        "schema": 1,
        "binding": deepcopy(s["driver"].binding),
        "holder_selection_sha256": s["verifier"].scope,
        "kind": kind,
        "account": "111122223333",
        "role": deepcopy(s["issuer"].roles[kind]),
        "context": deepcopy(s["acquisition"]["contexts"][kind]),
        "check_run_id": "999" if kind == "publisher" else None,
        "endpoint": endpoint,
        "lifetime_seconds": 900,
    }


def endpoint(certificates, port=5443):
    return {
        "address": "127.0.0.1",
        "port": port,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_runnable_factory_uses_maintained_collectors_and_confirms_original_objects(
    runtime_case, certificates, monkeypatch, kind
):
    s = runtime_case
    selected = writer_holder.publisher_session if kind == "publisher" else writer_holder.runner_session

    def collect(*args, **options):
        return selected(*args, **options, reader=s["issuer"].actor)

    monkeypatch.setattr(writer_holder, kind + "_session", collect)

    def client(kind, target, tokens):
        runtime = writer_holder.build_holder(
            profile(s, kind, target), certificates["ca"], clock=s["issuer"].clock
        )
        runtime.tokens = tokens
        return runtime

    with s["connection"](kind, client_factory=client) as (operator, record):
        operator.open()
        operator.acquire("old")
        observed = operator.observe("old")
        held = record["client"].holder
        assert held.executors["old"].session is held.held["old"]
        assert observed["session"]["role_sha256"] == checksum(s["issuer"].roles[kind])
        operator.finish()
    assert not record["errors"] and record["results"][0]["commands_completed"] == 2


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema", True),
        ("kind", "shell"),
        ("binding", {}),
        ("holder_selection_sha256", "bad"),
        ("account", "222233334444"),
        ("role", {}),
        ("context", {}),
        ("check_run_id", None),
        ("endpoint", {}),
        ("lifetime_seconds", 1801),
        ("extra", "ignored"),
    ],
)
def test_foreign_or_changed_profile_refuses_before_external_calls(runtime_case, certificates, field, value):
    s = runtime_case
    p = profile(s, "publisher", endpoint(certificates))
    p[field] = value
    with pytest.raises(Rejected):
        writer_holder.build_holder(p, certificates["ca"], clock=s["issuer"].clock)
    assert not s["issuer"].requests


@pytest.mark.parametrize("mode", [0o644, 0o666, 0o700])
def test_private_profile_rejects_unsafe_mode(tmp_path, mode):
    path = tmp_path / "input.json"
    path.write_bytes(_canonical({"schema": 1}))
    path.chmod(mode)
    with pytest.raises(Rejected, match="private_profile"):
        writer_holder.private_profile(path)


@pytest.mark.parametrize(
    "change", ["symlink", "hardlink", "directory", "fifo", "oversize", "noncanonical", "duplicate"]
)
def test_private_profile_refuses_unsafe_or_ambiguous_input(tmp_path, change):
    path = tmp_path / "input.json"
    target = tmp_path / "original.json"
    if change == "directory":
        path.mkdir()
    elif change == "fifo":
        os.mkfifo(path, 0o600)
    elif change in {"symlink", "hardlink"}:
        target.write_bytes(_canonical({"schema": 1}))
        target.chmod(0o600)
        path.symlink_to(target) if change == "symlink" else os.link(target, path)
    else:
        path.write_bytes(
            b"x" * 16385
            if change == "oversize"
            else b'{ "schema": 1 }'
            if change == "noncanonical"
            else b'{"schema":1,"schema":1}'
        )
        path.chmod(0o600)
    with pytest.raises((Rejected, OSError)):
        writer_holder.private_profile(path)


@pytest.mark.parametrize("stdio", [False, True])
def test_check_mode_validates_without_connection_or_purpose_token(
    runtime_case, certificates, tmp_path, capsys, stdio
):
    s = runtime_case
    path, ca = tmp_path / "profile.json", tmp_path / "ca.pem"
    path.write_bytes(_canonical(profile(s, "publisher", endpoint(certificates))))
    path.chmod(0o600)
    ca.write_text(certificates["ca"])
    args = ["--profile", str(path), "--ca", str(ca), "--check"] + (["--stdio"] if stdio else [])
    assert writer_holder.main(args) == 0
    output = capsys.readouterr()
    assert json.loads(output.err if stdio else output.out) == {
        "configuration_validated": True,
        "external_calls": False,
    }
    assert not (output.out if stdio else output.err)
    assert not s["issuer"].requests


def test_stdio_profile_refuses_a_network_destination_before_reading_streams(
    runtime_case, certificates, tmp_path, capsys, monkeypatch
):
    s = runtime_case
    target = endpoint(certificates)
    target["address"] = "10.0.0.1"
    path, ca = tmp_path / "profile.json", tmp_path / "ca.pem"
    path.write_bytes(_canonical(profile(s, "publisher", target)))
    path.chmod(0o600)
    ca.write_text(certificates["ca"])
    monkeypatch.setattr(writer_holder, "StdioSocket", lambda *args, **kwargs: pytest.fail("stream opened"))
    assert writer_holder.main(["--profile", str(path), "--ca", str(ca), "--stdio"]) == 1
    output = capsys.readouterr()
    assert not output.out and "Holder stopped" in output.err
    assert not s["issuer"].requests


def test_command_failure_does_not_print_input_or_exception(tmp_path, capsys):
    path = tmp_path / "profile.json"
    path.write_text("private-sensitive-invalid-input")
    path.chmod(0o600)
    assert writer_holder.main(["--profile", str(path), "--ca", "/private-missing-ca"]) == 1
    output = capsys.readouterr()
    assert not output.out and "private-sensitive" not in output.err and "private-missing" not in output.err


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "8.8.8.8", "224.0.0.1", "169.254.170.23", "localhost"])
def test_listener_rejects_unspecified_public_multicast_linklocal_or_dns(runtime_case, certificates, address):
    s = runtime_case
    with pytest.raises(Rejected, match="listener_.*address"):
        OperatorHolderListener(s["remote_acquisition"], s["journal"], address, 5443, certificates["server"]())


def test_listener_accepts_one_kind_and_closes_owned_socket(runtime_case, certificates):
    s = runtime_case
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    runtime = HolderRuntime(
        s["holders"]["publisher"],
        endpoint(certificates, port),
        certificates["ca"],
        lambda audience: s["sign"]("publisher"),
    )
    result, errors = [], []

    def run():
        try:
            result.append(runtime.run())
        except Exception as error:
            errors.append(error)

    listener = OperatorHolderListener(
        s["remote_acquisition"], s["journal"], "127.0.0.1", port, certificates["server"](), accept_seconds=2
    )
    with listener:
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        try:
            operator = listener.accept("publisher")
            operator.acquire("old")
            operator.observe("old")
            operator.finish()
            with pytest.raises(Rejected, match="one_original_connection"):
                listener.accept("publisher")
        finally:
            listener.close()
            thread.join(3)
            assert not thread.is_alive()
    assert not errors and result == [{"commands_completed": 2, "permission_denial_verified": False}]
    assert listener.socket is None
    with pytest.raises(Rejected, match="already_used"):
        with listener:
            pass
