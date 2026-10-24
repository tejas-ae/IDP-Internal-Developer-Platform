# ruff: noqa: F401, F811
"""Real AWS SDK signing with dummy credentials, sockets and TLS; S3/issuers mocked."""

import hashlib
import json
import logging
import socket
import threading
from copy import deepcopy
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import boto3
import httpx
import pytest
from botocore.config import Config
from test_writer_probe_credentials import ORIGINAL_CLIENT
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

from platform_core import writer_mailbox as mailbox
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_runtime import HolderRuntime, OperatorHolderConnection


def reply(status, raw=b"", headers=None):
    return httpx.Response(
        status, stream=httpx.ByteStream(raw), headers={"Content-Length": str(len(raw)), **(headers or {})}
    )


@pytest.fixture
def setup(runtime_case, monkeypatch):
    s = runtime_case
    binding = s["driver"].binding
    account = s["issuer"].roles["publisher"]["arn"].split(":")[4]
    sdk = boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url="https://s3.us-east-1.amazonaws.com",
        aws_access_key_id="AKIA" + "A" * 16,
        aws_secret_access_key="fixture-signing-secret",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )

    def no_aws(*args, **kwargs):
        raise AssertionError("Signing must make no AWS API call")

    monkeypatch.setattr(sdk, "_make_api_call", no_aws)

    def prepare(**options):
        return prepare_mailboxes(
            binding,
            "idp-state-abcdefghijklmnop",
            account,
            s["acquisition"]["s"]["publisher"].guard,
            sdk,
            clock=s["issuer"].clock,
            **options,
        )

    pair = prepare()
    state = {
        "sdk": sdk,
        "prepare": prepare,
        "prepared": pair,
        "seen": [],
        "objects": {},
        "versions": [],
        "options": [],
        "hook": lambda request: None,
        "lock": threading.Lock(),
        "op": mailbox.MailboxPlan(pair.operator, binding, "operator", clock=s["issuer"].clock),
        "holder": mailbox.MailboxPlan(pair.holder, binding, "holder", clock=s["issuer"].clock),
    }

    def handle(request):
        with state["lock"]:
            state["seen"].append((request.method, request.url.path))
        override = state["hook"](request)
        if override is not None:
            return override
        assert request.url.host.endswith(".s3.us-east-1.amazonaws.com")
        assert request.headers["x-amz-expected-bucket-owner"] == account
        assert request.headers["Accept-Encoding"] == "identity"
        headers = {"x-amz-server-side-encryption": "AES256"}
        with state["lock"]:
            if request.method == "PUT":
                assert request.headers["Content-Length"] == str(mailbox.FRAME_SIZE)
                assert request.headers["Content-Type"] == "application/octet-stream"
                assert request.headers["Cache-Control"] == "no-store"
                state["objects"][request.url.path] = request.content
                state["versions"].append(request.content)
                return reply(200, headers=headers)
            assert request.method == "GET"
            raw = state["objects"].get(request.url.path)
        if raw is None:
            return reply(404, b"<Error>NoSuchKey</Error>")
        return reply(200, raw, headers | {"Content-Type": "application/octet-stream"})

    def client(**options):
        state["options"].append(options)
        assert options["follow_redirects"] is options["trust_env"] is False
        assert options["verify"].keylog_filename is None and options["verify"].check_hostname
        return ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(mailbox, "Client", client)
    monkeypatch.setattr(mailbox, "POLL_SECONDS", 0.002)
    state.update(original=s, handle=handle, binding=binding, account=account)
    return state


def exact(connection, size):
    data = bytearray()
    while len(data) < size:
        block = connection.recv(size - len(data))
        assert block
        data.extend(block)
    return bytes(data)


def test_sdk_signs_only_eight_exact_method_object_capabilities_without_aws(setup):
    s = setup
    all_urls = list(s["prepared"].operator["urls"].values()) + list(s["prepared"].holder["urls"].values())
    assert len(set(all_urls)) == 8 and len({urlsplit(u).path for u in all_urls}) == 4
    for profile in [s["prepared"].operator, s["prepared"].holder]:
        for name, url in profile["urls"].items():
            q = parse_qs(urlsplit(url).query)
            assert q["X-Amz-Expires"] == ["900"]
            assert q["X-Amz-SignedHeaders"] == [
                mailbox.PUT_HEADERS if name.startswith("put") else mailbox.GET_HEADERS
            ]
    assert not s["seen"]
    assert "X-Amz-" not in repr(s["prepared"]) + repr(s["op"]) + repr(s["holder"])


def test_bidirectional_bytes_are_ordered_acknowledged_and_bounded(setup):
    op = mailbox.S3MailboxSocket(setup["op"], seconds=10)
    holder = mailbox.S3MailboxSocket(setup["holder"], seconds=10)
    with op, holder:
        op.connection.settimeout(5)
        holder.connection.settimeout(5)
        payload = bytes(range(256)) * 512
        for source, destination, data in [(op, holder, payload), (holder, op, payload[::-1])]:
            errors = []

            def send():
                try:
                    source.connection.sendall(data)
                except Exception as e:
                    errors.append(type(e).__name__)

            sender = threading.Thread(target=send, daemon=True)
            sender.start()
            assert exact(destination.connection, len(data)) == data
            sender.join(5)
            assert not sender.is_alive() and not errors
        op.connection.shutdown(socket.SHUT_WR)
        holder.connection.shutdown(socket.SHUT_WR)
        assert op.connection.recv(1) == holder.connection.recv(1) == b""
    assert not op.error and not holder.error
    assert op.counts["sent_bytes"] == op.counts["received_bytes"] == len(payload)
    assert holder.counts["sent_bytes"] == holder.counts["received_bytes"] == len(payload)
    assert len(setup["objects"]) == 4
    assert not op.thread.is_alive() and not holder.thread.is_alive()
    with pytest.raises(Rejected, match="already_used"):
        op.__enter__()


@pytest.mark.parametrize("pin_ok", [True, False])
def test_unchanged_publisher_tls_authenticates_before_issuance_and_retains_object(
    setup, certificates, pin_ok
):
    s = setup["original"]
    tokens = []
    errors = []
    results = []
    op_route = mailbox.S3MailboxSocket(setup["op"], seconds=60)
    holder_route = mailbox.S3MailboxSocket(setup["holder"], seconds=60)
    op_route.__enter__()
    holder_route.__enter__()
    endpoint = {
        "address": "127.0.0.1",
        "port": 15443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"] if pin_ok else "0" * 64,
    }

    def token(audience):
        tokens.append(audience)
        return s["sign"]("publisher")

    client = HolderRuntime(
        s["holders"]["publisher"],
        endpoint,
        certificates["ca"],
        token,
        connected_socket=holder_route.connection,
    )

    def run():
        try:
            results.append(client.run())
        except Exception as e:
            errors.append(type(e).__name__)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    operator = OperatorHolderConnection(
        s["remote_acquisition"], s["journal"], "publisher", op_route.connection, certificates["server"]()
    )
    try:
        if not pin_ok:
            with pytest.raises(Rejected):
                operator.open()
            thread.join(5)
            assert not tokens and not s["issuer"].requests and not results
        else:
            operator.open()
            operator.acquire("old")
            original = s["holders"]["publisher"].held["old"]
            observed = operator.observe("old")
            assert observed["session"]["session_sha256"] == original.verify()["session_sha256"]
            assert s["holders"]["publisher"].executors["old"].session is original
            assert not observed["permission_denial_verified"]
            operator.finish()
            thread.join(5)
            assert not errors and results == [{"commands_completed": 2, "permission_denial_verified": False}]
            op_route.__exit__(None, None, None)
            holder_route.__exit__(None, None, None)
        assert not thread.is_alive()
        stored = b"".join(setup["versions"])
        for secret in [b"fixture-secret", b"fixture-signing-secret", s["sign"]("publisher").encode()]:
            assert secret not in stored
        assert not s["driver"].held
    finally:
        operator.close()
        op_route.close()
        holder_route.close()
        thread.join(5)


@pytest.mark.parametrize(
    "fault", ["host", "path", "duplicate", "expiry", "headers", "credential", "side", "kind"]
)
def test_private_profile_cannot_expand_capabilities(setup, fault):
    value = deepcopy(setup["prepared"].holder)
    if fault == "side":
        value["side"] = "operator"
    elif fault == "kind":
        value["kind"] = "runner"
    else:
        url = value["urls"]["get_data"]
        if fault == "host":
            url = url.replace(".s3.us-east-1.amazonaws.com", ".example.com")
        elif fault == "path":
            url = url.replace("operator-data", "other-data")
        elif fault == "duplicate":
            url += "&X-Amz-Expires=900"
        elif fault == "expiry":
            url = url.replace("X-Amz-Expires=900", "X-Amz-Expires=901")
        elif fault == "headers":
            url = url.replace("host%3Bx-amz-expected-bucket-owner", "host")
        elif fault == "credential":
            url = url.replace("%2Fus-east-1%2Fs3%2F", "%2Fus-west-2%2Fs3%2F")
        value["urls"]["get_data"] = url
    with pytest.raises(Rejected):
        mailbox.MailboxPlan(value, setup["binding"], "holder", clock=setup["original"]["issuer"].clock)
    assert not setup["seen"]


def test_plan_is_immutable_and_original_input_changes_do_not_replace_urls(setup):
    with pytest.raises(Rejected, match="immutable"):
        setup["holder"].owner = "999999999999"
    before = setup["holder"].urls["get_data"]
    setup["prepared"].holder["urls"]["get_data"] = "https://elsewhere.invalid"
    assert setup["holder"].urls["get_data"] == before


@pytest.mark.parametrize("fault", ["sequence", "scope", "padding", "payload", "size"])
def test_changed_frame_or_wrong_channel_refuses_before_tls_delivery(setup, fault):
    raw = mailbox.frame(setup["op"], 0, 68, b"example")
    if fault == "scope":
        raw = mailbox.frame(setup["holder"], 0, 68, b"example")
    elif fault == "sequence":
        raw = raw[:48] + (mailbox.MAX_BLOCKS).to_bytes(4, "big") + raw[52:]
    elif fault == "padding":
        raw = raw[:-1] + b"x"
    elif fault == "payload":
        raw = raw[: mailbox.HEADER.size] + b"X" + raw[mailbox.HEADER.size + 1 :]
    elif fault == "size":
        raw = raw[:-1]
    with pytest.raises(Rejected):
        mailbox.unpack(setup["holder"], raw)


@pytest.mark.parametrize("status", [301, 403, 409, 412, 429, 500])
def test_non_absence_error_stops_instead_of_polling_or_retrying(setup, status):
    setup["hook"] = lambda request: reply(status, b"private-response")
    route = mailbox.S3MailboxSocket(setup["op"])
    route.__enter__()
    try:
        route.connection.settimeout(3)
        assert route.connection.recv(1) == b""
    finally:
        route.close()
    assert len(setup["seen"]) == 1 and route.error == "holder_mailbox_unresolved_no_retry"


def test_lost_put_response_is_not_retried_even_when_object_was_stored(setup):
    def lost(request):
        if request.method == "PUT":
            setup["objects"][request.url.path] = request.content
            raise httpx.ReadTimeout("private-response " + str(request.url), request=request)

    setup["hook"] = lost
    route = mailbox.S3MailboxSocket(setup["op"])
    route.__enter__()
    try:
        route.connection.sendall(b"data")
        route.connection.settimeout(3)
        assert route.connection.recv(1) == b""
    finally:
        route.close()
    assert len([r for r in setup["seen"] if r[0] == "PUT"]) == 1 and setup["objects"]
    assert route.error == "holder_mailbox_unresolved_no_retry"


def test_wrong_ack_cannot_release_the_next_outbound_block(setup):
    def wrong(request):
        if request.method == "GET" and request.url.path.endswith("holder-ack"):
            raw = mailbox.frame(setup["op"], 0, 65, b"x" * 32)
            return reply(
                200,
                raw,
                headers={
                    "x-amz-server-side-encryption": "AES256",
                    "Content-Type": "application/octet-stream",
                },
            )

    setup["hook"] = wrong
    route = mailbox.S3MailboxSocket(setup["op"])
    route.__enter__()
    try:
        route.connection.sendall(b"data")
        route.connection.settimeout(3)
        assert route.connection.recv(1) == b""
    finally:
        route.close()
    assert route.error and len([r for r in setup["seen"] if r[0] == "PUT"]) == 1


@pytest.mark.parametrize("fault", ["delete_marker", "truncated", "encoding", "oversized"])
def test_ambiguous_or_changed_object_is_not_delivered(setup, fault):
    def bad(request):
        if fault == "delete_marker":
            return reply(404, headers={"x-amz-delete-marker": "true"})
        raw = mailbox.frame(setup["holder"], 0, 68, b"x")
        headers = {"x-amz-server-side-encryption": "AES256", "Content-Type": "application/octet-stream"}
        if fault == "truncated":
            headers["Content-Length"] = str(mailbox.FRAME_SIZE)
            raw = raw[:-1]
        elif fault == "encoding":
            headers["Content-Encoding"] = "gzip"
        else:
            raw += b"x"
        return reply(200, raw, headers)

    setup["hook"] = bad
    route = mailbox.S3MailboxSocket(setup["op"])
    route.__enter__()
    try:
        route.connection.settimeout(3)
        assert route.connection.recv(1) == b""
    finally:
        route.close()
    assert route.error and len(setup["seen"]) == 1


def test_idle_lifetime_and_request_ceiling_bound_polling(setup, monkeypatch):
    monkeypatch.setattr(mailbox, "MAX_REQUESTS", 2)
    route = mailbox.S3MailboxSocket(setup["op"], seconds=1)
    route.__enter__()
    try:
        route.connection.settimeout(3)
        assert route.connection.recv(1) == b""
    finally:
        route.close()
    assert route.error and len(setup["seen"]) == 2


@pytest.mark.parametrize("logger", ["httpx", "httpcore.connection", "botocore.auth", "botocore.endpoint"])
def test_logging_enabled_at_info_refuses_before_url_use(setup, caplog, logger):
    with caplog.at_level(logging.INFO, logger=logger):
        with pytest.raises(Rejected, match="private_logging"):
            mailbox.S3MailboxSocket(setup["op"]).__enter__()
    assert not setup["seen"]
    assert not any("X-Amz-" in r.getMessage() for r in caplog.records)


def test_private_manifest_rejects_noncanonical_and_unsafe_files(setup, tmp_path):
    path = tmp_path / "mailbox.json"
    raw = _canonical(setup["prepared"].holder)
    path.write_bytes(raw)
    path.chmod(0o600)
    assert mailbox.private_mailbox(path) == setup["prepared"].holder
    path.write_bytes(raw + b"\n")
    with pytest.raises(Rejected, match="canonical"):
        mailbox.private_mailbox(path)
    path.write_bytes(raw)
    path.chmod(0o644)
    with pytest.raises(Rejected, match="private_file"):
        mailbox.private_mailbox(path)


@pytest.mark.parametrize("method", ["send", "recv"])
def test_temporary_nonblocking_backpressure_does_not_destroy_route(setup, monkeypatch, method):
    op = mailbox.S3MailboxSocket(setup["op"], seconds=10)
    holder = mailbox.S3MailboxSocket(setup["holder"], seconds=10)
    with op, holder:
        target = holder.peer if method == "send" else op.peer
        original = getattr(socket.socket, method)
        attempts = []

        def once(sock, *args, **kwargs):
            if sock is target and not attempts:
                attempts.append(True)
                raise BlockingIOError()
            return original(sock, *args, **kwargs)

        monkeypatch.setattr(socket.socket, method, once)
        op.connection.sendall(b"partial")
        holder.connection.settimeout(3)
        assert exact(holder.connection, 7) == b"partial" and attempts == [True]
        op.connection.shutdown(socket.SHUT_WR)
        holder.connection.shutdown(socket.SHUT_WR)
        op.connection.settimeout(3)
        assert op.connection.recv(1) == holder.connection.recv(1) == b""
    assert not op.error and not holder.error


def test_failed_thread_start_closes_both_owned_sockets_without_a_request(setup, monkeypatch):
    route = mailbox.S3MailboxSocket(setup["op"])

    def stopped(_):
        raise RuntimeError("injected thread start failure")

    monkeypatch.setattr(threading.Thread, "start", stopped)
    with pytest.raises(RuntimeError, match="thread start"):
        route.__enter__()
    assert route.connection.fileno() == route.peer.fileno() == -1 and not setup["seen"]


def test_signing_failure_returns_no_partial_capabilities_or_raw_error(setup, monkeypatch):
    calls = []
    original = setup["sdk"].generate_presigned_url

    def fail_after_first(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("fixture-signing-secret")
        return original(*args, **kwargs)

    monkeypatch.setattr(setup["sdk"], "generate_presigned_url", fail_after_first)
    with pytest.raises(Rejected) as error:
        setup["prepare"]()
    assert len(calls) == 2 and not setup["seen"]
    assert str(error.value) == "holder_mailbox_signing_unresolved_no_urls_logged"


def test_cli_check_validates_private_mailbox_without_any_http_or_issuance(
    setup, certificates, tmp_path, monkeypatch, capsys
):
    import writer_holder
    from test_writer_holder import endpoint, profile

    s = setup["original"]
    p = profile(s, "publisher", endpoint(certificates))
    profile_file = tmp_path / "holder.json"
    mailbox_file = tmp_path / "mailbox.json"
    ca = tmp_path / "ca.pem"
    for path, value in [(profile_file, p), (mailbox_file, setup["prepared"].holder)]:
        path.write_bytes(_canonical(value))
        path.chmod(0o600)
    ca.write_text(certificates["ca"])

    def forbidden(*args, **kwargs):
        raise AssertionError("check mode must not start transport")

    monkeypatch.setattr(writer_holder, "S3MailboxSocket", forbidden)
    assert (
        writer_holder.main(
            ["--profile", str(profile_file), "--ca", str(ca), "--mailbox", str(mailbox_file), "--check"]
        )
        == 0
    )
    out = capsys.readouterr()
    assert json.loads(out.out) == {"configuration_validated": True, "external_calls": False}
    assert "X-Amz-" not in out.out + out.err and not setup["seen"] and not s["issuer"].requests
    with pytest.raises(SystemExit):
        writer_holder.main(
            [
                "--profile",
                str(profile_file),
                "--ca",
                str(ca),
                "--mailbox",
                str(mailbox_file),
                "--stdio",
                "--check",
            ]
        )


def test_url_expiry_is_not_refreshed_from_ambient_environment(setup, monkeypatch):
    value = deepcopy(setup["prepared"].holder)
    now = setup["holder"].expires + timedelta(seconds=1)
    monkeypatch.setenv("HTTP_PROXY", "https://unreviewed.invalid")
    monkeypatch.setenv("AWS_ENDPOINT_URL", "https://unreviewed.invalid")
    with pytest.raises(Rejected, match="expired"):
        mailbox.MailboxPlan(value, setup["binding"], "holder", clock=lambda: now)
    assert not setup["seen"]
