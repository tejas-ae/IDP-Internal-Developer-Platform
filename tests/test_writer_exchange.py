# ruff: noqa: F401, F811
"""Real loopback TLS and held objects; issuer/context/cloud responses are simulated."""

import hashlib
import json
import socket
import ssl
import threading
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from test_writer_messages import (
    acquisition_case,
    auth_case,
    barriers_case,
    case,
    context_case,
    issuer_case,
    policy_case,
    populated,
    publication_case,
)
from test_writer_messages import setup as message_case

from platform_core import writer_exchange as wire
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import HolderSessionExecutor, HolderTlsClient, TlsObservationSender


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    directory = tmp_path_factory.mktemp("holder-tls")
    now = datetime.now(UTC)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Local holder test CA")])

    def base(subject, issuer, public):
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(public)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
            )
        )

    ca = (
        base(name, name, ca_key.public_key())
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True
        )
        .sign(ca_key, hashes.SHA256())
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (
        base(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "operator.test")]), name, key.public_key())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("operator.test")]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    certfile, keyfile = directory / "server.pem", directory / "server.key"
    certfile.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    keyfile.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    keyfile.chmod(0o600)

    def server():
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.load_cert_chain(certfile, keyfile)
        return context

    return {
        "ca": ca.public_bytes(serialization.Encoding.PEM).decode(),
        "pin": hashlib.sha256(leaf.public_bytes(serialization.Encoding.DER)).hexdigest(),
        "server": server,
    }


@pytest.fixture
def setup(message_case, certificates):
    s = message_case
    s.update(token_requests=[], identity_reads=[], client_result=[], client_errors=[], server_error=None)

    def executor(kind="publisher"):
        session = s["acquisition"]["sessions"][kind]
        reader = session._reader

        def identity(environment):
            s["identity_reads"].append(environment["AWS_ACCESS_KEY_ID"])
            return reader(environment)

        session._reader = identity
        row = s["driver"]._load()["slots"][kind + ":old"]
        return HolderSessionExecutor(
            s["driver"].binding, s["verifier"].scope, kind, "old", row, session, clock=s["issuer"].clock
        )

    s["executor"] = executor

    def run(
        kind="publisher",
        *,
        endpoint_change=None,
        executor_change=None,
        token_change=None,
        context_change=None,
        client_change=None,
    ):
        e = s["messages"].prepare(kind, "old")
        held = executor(kind)
        if executor_change:
            executor_change(held)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(3)
            endpoint = {
                "address": "127.0.0.1",
                "port": listener.getsockname()[1],
                "server_name": "operator.test",
                "certificate_sha256": certificates["pin"],
            }
            if endpoint_change:
                endpoint_change(endpoint)

            def tokens(audience):
                s["token_requests"].append(audience)
                return token_change(len(s["token_requests"])) if token_change else s["sign"](kind)

            client = HolderTlsClient(held, endpoint, certificates["ca"], tokens)
            if client_change:
                client_change(client)

            def client_run():
                try:
                    s["client_result"].append(client.run())
                except Exception as error:
                    s["client_errors"].append(error)

            thread = threading.Thread(target=client_run, daemon=True)
            thread.start()
            accepted, _ = listener.accept()
            context = certificates["server"]()
            if context_change:
                context_change(context)
            sender = TlsObservationSender(s["messages"], accepted, context)
            s.update(client=client, sender=sender, envelope=e, held=held)
            try:
                s["receipt"] = s["messages"].dispatch(e, sender)
            except Exception as error:
                s["server_error"] = error
            finally:
                accepted.close()
                thread.join(3)
            assert not thread.is_alive()
        return s

    s["run"] = run
    return s


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_real_tls_connects_the_original_journal_to_the_actual_held_object(setup, kind):
    s = setup["run"](kind)
    assert s["server_error"] is None and not s["client_errors"]
    assert s["client_result"] == [{"reply_sent": True, "operator_receipt_confirmed": False}]
    assert len(s["identity_reads"]) == 1 and len(s["token_requests"]) == 2
    assert s["receipt"]["session"]["session_sha256"] == s["envelope"]["session"]["session_sha256"]
    assert (
        s["receipt"]["permission_denial_verified"] is s["receipt"]["independent_cloud_observation"] is False
    )
    assert s["receipt"]["message_transport_verified"] is False
    assert s["token_requests"] == [s["verifier"].audience] * 2
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "observed"
    private = s["messages"].path.read_text()
    assert all(
        secret not in private for secret in [s["sign"](kind), "fixture-secret", "fixture-agent-secret"]
    )
    with pytest.raises(Rejected):
        s["client"].run()
    with pytest.raises(Rejected):
        s["sender"](wire._canonical(s["envelope"]))
    assert len(s["identity_reads"]) == 1


@pytest.mark.parametrize("change", ["hostname", "pin", "ca"])
def test_wrong_operator_identity_prevents_any_holder_token_or_session_read(setup, change):
    def alter(endpoint):
        if change == "hostname":
            endpoint["server_name"] = "other.test"
        elif change == "pin":
            endpoint["certificate_sha256"] = "0" * 64
        else:
            endpoint["server_name"] = "operator.test"

    if change == "ca":
        # Remove trusted roots before connect, retaining hostname verification.
        def without_roots(client):
            client.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            client.context.minimum_version = ssl.TLSVersion.TLSv1_3
            client.context.set_alpn_protocols([wire.PROTOCOL])

        s = setup["run"](endpoint_change=alter, client_change=without_roots)
    else:
        s = setup["run"](endpoint_change=alter)
    assert isinstance(s["server_error"], Rejected) and s["client_errors"]
    assert not s["identity_reads"] and not s["token_requests"]
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"


@pytest.mark.parametrize("which", [1, 2])
def test_holder_authentication_precedes_command_and_is_repeated_for_reply(setup, which):
    s = setup
    s["run"](token_change=lambda count: "fixture-private-token" if count == which else s["sign"]("publisher"))
    assert isinstance(s["server_error"], Rejected)
    assert len(s["identity_reads"]) == (0 if which == 1 else 1)
    assert "fixture-private-token" not in str(s["server_error"])
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"
    with pytest.raises(Rejected):
        s["open_messages"]().dispatch(s["envelope"], lambda raw: pytest.fail("must not resend"))


def test_lost_reply_after_real_holder_read_remains_unresolved_without_reexecution(setup):
    def lose(executor):
        execute = executor.execute

        def lost(raw, **kwargs):
            execute(raw, **kwargs)
            raise TimeoutError("fixture-private-token")

        executor.execute = lost

    s = setup["run"](executor_change=lose)
    assert len(s["identity_reads"]) == 1 and isinstance(s["server_error"], Rejected)
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"
    with pytest.raises(Rejected):
        s["open_messages"]().dispatch(s["envelope"], lambda raw: pytest.fail("must not resend"))
    assert "fixture-private-token" not in str(s["server_error"]) + str(s["client_errors"])


@pytest.mark.parametrize(
    "field",
    [
        "command",
        "binding_sha256",
        "holder_selection_sha256",
        "acquisition_sha256",
        "kind",
        "sample",
        "session",
        "extra",
        "schema",
    ],
)
def test_holder_refuses_foreign_or_broadened_command_before_identity_io(setup, field):
    s = setup
    executor = s["executor"]()
    e = s["messages"].prepare("publisher", "old")
    if field == "command":
        e[field] = "issue_credentials"
    elif field == "session":
        e[field]["session_sha256"] = "b" * 64
    elif field == "extra":
        e["credentials"] = "fixture-private-token"
    elif field == "schema":
        e[field] = True
    elif field in {"kind", "sample"}:
        e[field] = "runner" if field == "kind" else "later"
    else:
        e[field] = "b" * 64
    with pytest.raises(Rejected, match="holder_executor_unresolved_no_retry"):
        executor.execute(wire._canonical(e))
    assert not s["identity_reads"] and not executor.used


@pytest.mark.parametrize(
    "raw", [b"", b"[]", b"{", b'{"schema":1,"schema":1}', b'{"schema":NaN}', b"x" * 16385]
)
def test_holder_rejects_unbounded_or_ambiguous_input_without_private_error_text(setup, raw):
    executor = setup["executor"]()
    with pytest.raises(Rejected, match="holder_executor_unresolved_no_retry"):
        executor.execute(raw)
    assert not setup["identity_reads"]


@pytest.mark.parametrize("change", ["new_id", "new_challenge", "failed_read", "deadline", "clock"])
def test_holder_consumes_before_io_and_refuses_logical_replay_even_with_new_identity(setup, change):
    s = setup
    executor = s["executor"]()
    e = s["messages"].prepare("publisher", "old")
    reader = executor.session._reader

    def identity(environment):
        value = reader(environment)
        if change == "failed_read":
            raise TimeoutError("fixture-secret")
        if change == "deadline":
            s["issuer"].now += timedelta(seconds=31)
        if change == "clock":
            s["issuer"].now -= timedelta(seconds=1)
        return value

    executor.session._reader = identity
    if change in {"failed_read", "deadline", "clock"}:
        with pytest.raises(Rejected):
            executor.execute(wire._canonical(e))
        s["issuer"].now = datetime.fromisoformat(e["created_at"])
    else:
        executor.execute(wire._canonical(e))
    if change == "new_id":
        e["command_id"] = str(uuid4())
    elif change == "new_challenge":
        e["challenge"] = "b" * 64
    with pytest.raises(Rejected):
        executor.execute(wire._canonical(e))
    assert len(s["identity_reads"]) == 1 and len(executor.used) == 1


def test_actual_frozen_object_must_match_original_acquisition(setup):
    s = setup
    executor = s["executor"]()
    e = s["messages"].prepare("publisher", "old")
    executor.session._credentials["AccessKeyId"] = "fixture-another-key"
    with pytest.raises(Rejected):
        executor.execute(wire._canonical(e))
    assert len(s["identity_reads"]) == 1 and len(executor.used) == 1


def test_holder_rejects_concurrent_execution_while_original_read_is_in_progress(setup):
    s = setup
    executor = s["executor"]()
    raw = wire._canonical(s["messages"].prepare("publisher", "old"))
    entered, release = threading.Event(), threading.Event()
    original = executor.session._reader
    results = []

    def read(environment):
        entered.set()
        assert release.wait(2)
        return original(environment)

    executor.session._reader = read
    thread = threading.Thread(target=lambda: results.append(executor.execute(raw)))
    thread.start()
    assert entered.wait(2)
    try:
        with pytest.raises(Rejected, match="holder_executor_busy"):
            executor.execute(raw)
    finally:
        release.set()
        thread.join(3)
    assert len(results) == len(s["identity_reads"]) == 1


@pytest.mark.parametrize("size", [0, 16385, 2**32 - 1])
def test_oversized_frame_is_refused_before_reading_body(size):
    class FakeSocket:
        def settimeout(self, timeout):
            assert 0 < timeout <= 30

        def recv(self, count):
            assert count == 4
            return size.to_bytes(4, "big")

    with pytest.raises(Rejected, match="frame_size"):
        wire._receive(FakeSocket(), 16384, wire._Budget(lambda: datetime.now(UTC), lambda: 0))


def test_partial_reads_consume_a_single_monotonic_budget_without_timeout_reset():
    tick, timeouts = [0], []

    class SlowSocket:
        def settimeout(self, timeout):
            timeouts.append(timeout)

        def recv(self, count):
            tick[0] += 11
            return b"x"

    budget = wire._Budget(lambda: datetime.now(UTC), lambda: tick[0])
    with pytest.raises(Rejected, match="deadline"):
        wire._read(SlowSocket(), 4, budget)
    assert len(timeouts) == 3 and timeouts[0] > timeouts[1] > timeouts[2]


def test_environment_cannot_enable_tls_key_logging_or_proxy_routing(
    setup, certificates, monkeypatch, tmp_path
):
    keylog = tmp_path / "must-not-exist.keys"
    monkeypatch.setenv("SSLKEYLOGFILE", str(keylog))
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    s = setup["run"]()
    assert not s["server_error"] and s["client"].context.keylog_filename is None
    assert not keylog.exists()


def test_changed_original_policy_during_initial_authentication_prevents_the_command(setup):
    s = setup
    s["after_keys"] = lambda: s["acquisition"]["s"]["publisher"].install("identity")
    s["run"]()
    assert isinstance(s["server_error"], Rejected) and not s["identity_reads"]
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"


def test_shared_http_protocol_is_not_accepted_on_the_dedicated_connection(setup):
    s = setup["run"](client_change=lambda client: client.context.set_alpn_protocols(["http/1.1"]))
    assert s["server_error"] and s["client_errors"]
    assert not s["identity_reads"] and not s["token_requests"]


@pytest.mark.parametrize("change", ["tls12", "verification", "key_logging"])
def test_mutated_client_tls_authority_refuses_before_connect_or_token(setup, certificates, change, tmp_path):
    endpoint = {
        "address": "127.0.0.1",
        "port": 1,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }
    client = HolderTlsClient(
        setup["executor"](), endpoint, certificates["ca"], lambda audience: pytest.fail("no token")
    )
    if change == "tls12":
        client.context.minimum_version = ssl.TLSVersion.TLSv1_2
    elif change == "verification":
        client.context.check_hostname = False
        client.context.verify_mode = ssl.CERT_NONE
    else:
        client.context.keylog_filename = str(tmp_path / "explicit.keys")
    with pytest.raises(Rejected, match="holder_client_unresolved_no_retry"):
        client.run()
    with pytest.raises(Rejected, match="already_used"):
        client.run()
    assert not setup["identity_reads"]


@pytest.mark.parametrize("clock", ["wall", "monotonic"])
def test_clock_cannot_reverse_partway_through_the_same_exchange(clock):
    now, tick = [datetime.now(UTC)], [0]
    budget = wire._Budget(lambda: now[0], lambda: tick[0])
    now[0] += timedelta(seconds=2)
    tick[0] += 2
    budget.remaining()
    if clock == "wall":
        now[0] -= timedelta(seconds=1)
    else:
        tick[0] -= 1
    with pytest.raises(Rejected, match="clock"):
        budget.remaining()


@pytest.mark.parametrize("reuse", ["command_id", "challenge", "capacity"])
def test_new_barrier_does_not_allow_reused_identifiers_or_unbounded_history(setup, reuse):
    s = setup
    executor = s["executor"]()
    e = s["messages"].prepare("publisher", "old")
    executor.execute(wire._canonical(e))
    original = deepcopy(e)
    count = 16 if reuse == "capacity" else 2
    for index in range(1, count):
        e.update(policy_sha256=f"{index:064x}", command_id=str(uuid4()), challenge=f"{index:064x}")
        if reuse in {"command_id", "challenge"}:
            e[reuse] = original[reuse]
            with pytest.raises(Rejected):
                executor.execute(wire._canonical(e))
        else:
            executor.execute(wire._canonical(e))
    if reuse == "capacity":
        e.update(policy_sha256="e" * 64, command_id=str(uuid4()), challenge="e" * 64)
        with pytest.raises(Rejected):
            executor.execute(wire._canonical(e))
    assert len(s["identity_reads"]) == (16 if reuse == "capacity" else 1)


@pytest.mark.parametrize(
    "field,value",
    [
        ("address", "operator.test"),
        ("address", "0.0.0.0"),
        ("address", "224.0.0.1"),
        ("port", True),
        ("port", 0),
        ("server_name", "bad\nname"),
        ("certificate_sha256", "bad"),
    ],
)
def test_endpoint_requires_a_concrete_address_and_reviewed_certificate(setup, certificates, field, value):
    endpoint = {
        "address": "127.0.0.1",
        "port": 443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }
    endpoint[field] = value
    with pytest.raises((Rejected, ValueError)):
        HolderTlsClient(
            setup["executor"](), endpoint, certificates["ca"], lambda audience: pytest.fail("no token")
        )


@pytest.mark.parametrize("change", [None, "unapproved", "route", "fingerprint", "missing_peer", "drift"])
def test_retained_delivery_checks_renewal_before_cache_update(certificates, change):
    from types import SimpleNamespace

    from platform_core.writer_retained_native import RetainedAccountRecovery

    endpoint = {
        "address": "127.0.0.1",
        "port": 46443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }
    ca = certificates["ca"]
    previous = {
        "endpoint": {**endpoint, "certificate_sha256": "1" * 64},
        "ca_pem": "retained original CA",
        "owner": "original-account",
        "bucket": "original-bucket",
    }
    selected = dict(endpoint)
    pin = {"certificate_sha256": certificates["pin"], "ca_sha256": hashlib.sha256(ca.encode()).hexdigest()}
    if change == "route":
        selected["port"] += 1
    if change == "fingerprint":
        selected["certificate_sha256"] = pin["certificate_sha256"] = "2" * 64

    recovery = object.__new__(RetainedAccountRecovery)
    recovery._endpoint, recovery._ca = selected, ca
    recovery.tls_context = certificates["server"]()
    recovery.tls_context.maximum_version = ssl.TLSVersion.TLSv1_3
    identity = SimpleNamespace(
        context={"account_id": previous["owner"]},
        foundation={"state_bucket_name": previous["bucket"]},
    )
    scope = {} if change == "unapproved" else {"delivery_tls": pin}
    recovery._account = SimpleNamespace(
        _scope=scope,
        _review=SimpleNamespace(_json=lambda name: {"scope": previous}),
        _kube=SimpleNamespace(identity=identity),
    )
    if change == "missing_peer":
        recovery.tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    if change == "drift":
        recovery._check_delivery_tls()
        recovery._ca += "\n"
    applied = []
    recovery._update_cache = lambda scope, receipts, operation: applied.append(operation)
    if change is None:
        recovery.apply_cache(scope, {})
        assert applied == ["apply"]
    else:
        with pytest.raises((Rejected, ssl.SSLError)):
            recovery.apply_cache(scope, {})
        assert applied == []
    assert previous["endpoint"]["certificate_sha256"] == "1" * 64
