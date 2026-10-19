# ruff: noqa: F401, F811
"""Real loopback acquisition TLS; issuer, context, cloud and TokenReview mocked."""

import json
import socket
import ssl
import threading
from copy import deepcopy
from datetime import timedelta

import httpx
import pytest
import test_writer_probe_credentials as credential_tests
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

from platform_core import writer_acquisition_tls as wire
from platform_core import writer_remote, writer_tokens
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition_tls import HolderAcquisitionTlsClient, TlsAcquisitionOperator
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import HolderObservationJournal
from platform_core.writer_tokens import GithubPurposeToken, PodPurposeToken


@pytest.fixture
def setup(remote_case, certificates):
    s = remote_case
    s.update(
        token_requests=[],
        client_errors=[],
        client_results=[],
        server_error=None,
        receipt=None,
        tick=0,
        completions=[],
    )

    def run(
        kind="publisher",
        sample="old",
        *,
        endpoint_change=None,
        client_change=None,
        operator_change=None,
        token_change=None,
    ):
        s.update(client_errors=[], client_results=[], server_error=None, receipt=None)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(1)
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
                s["token_requests"].append(audience)
                return token_change(len(s["token_requests"])) if token_change else s["sign"](kind)

            client = HolderAcquisitionTlsClient(
                s["holders"][kind], endpoint, certificates["ca"], tokens, monotonic=lambda: s["tick"]
            )
            if client_change:
                client_change(client)
            s["client"] = client

            def client_run():
                try:
                    s["client_results"].append(client.run())
                except Exception as error:
                    s["client_errors"].append(error)

            thread = threading.Thread(target=client_run, daemon=True)
            thread.start()
            try:
                accepted, _ = listener.accept()
                with accepted:
                    operator = TlsAcquisitionOperator(
                        s["remote_acquisition"],
                        accepted,
                        certificates["server"](),
                        monotonic=lambda: s["tick"],
                    )
                    s["operator"] = operator
                    if operator_change:
                        operator_change(operator)
                    s["receipt"] = operator.collect(kind, sample)
            except Exception as error:
                s["server_error"] = error
            finally:
                thread.join(3)
            assert not thread.is_alive()
        return s

    s["run_tls"] = run
    return s


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_tls_acquisition_confirms_original_durable_result_and_actual_held_executor(setup, kind):
    s = setup["run_tls"](kind)
    assert not s["client_errors"] and s["server_error"] is None
    row = s["driver"]._load()["slots"][kind + ":old"]
    assert s["client_results"] == [
        {"reply_sent": True, "operator_receipt_confirmed": True, "acquisition_sha256": checksum(row)}
    ]
    assert s["client"].executor.session is s["holders"][kind].held["old"]
    assert s["client"].executor is s["holders"][kind].executor("old", row)
    assert s["holders"][kind].confirmed["old"]["acquisition"] == row
    assert s["holders"][kind].confirmed["old"]["receipt_sha256"] == checksum(s["receipt"])
    assert s["token_requests"] == [s["verifier"].audience] * 3
    assert not s["driver"].held
    assert all(
        s["receipt"][k] is False
        for k in [
            "message_transport_verified",
            "independent_cloud_observation",
            "permission_denial_verified",
            "issued_after_barrier_verified",
        ]
    )
    m = HolderObservationJournal(s["driver"], s["verifier"], create=True, clock=s["issuer"].clock)
    command = m.prepare(kind, "old")
    result = s["client"].executor.execute(_canonical(command))
    assert (
        m.dispatch(command, lambda raw: (s["sign"](kind), result))["session"]["session_sha256"]
        == row["session"]["session_sha256"]
    )
    text = s["remote_acquisition"].path.read_text() + s["driver"].path.read_text() + repr(s["client_results"])
    assert all(
        v not in text
        for v in [
            "fixture-secret",
            "fixture-agent-secret",
            "fixture-access-",
            "fixture-agent-access",
            s["sign"](kind),
            s["issuer"].raw_pod_token,
        ]
    )


def test_both_held_objects_continue_through_later_tls_acquisitions(setup):
    s = setup
    for kind in ["publisher", "runner"]:
        s["run_tls"](kind)
        assert s["server_error"] is None and not s["client_errors"]
    old = {k: h.held["old"] for k, h in s["holders"].items()}
    controls = s["acquisition"]["s"]
    controls["publisher"].install("identity")
    s["run_tls"]("publisher", "later")
    assert not s["client_errors"] and s["server_error"] is None
    controls["publisher"].install("repository")
    controls["runner"].install()
    s["issuer"].agent_changes["AccessKeyId"] = "fixture-agent-new"
    s["run_tls"]("runner", "later")
    assert not s["client_errors"] and s["server_error"] is None
    assert all(
        h.held["old"] is old[k] and set(h.confirmed) == {"old", "later"} for k, h in s["holders"].items()
    )


@pytest.mark.parametrize("change", ["hostname", "pin", "ca"])
def test_operator_identity_checked_before_any_token_or_issuance(setup, change):
    def endpoint(e):
        if change == "hostname":
            e["server_name"] = "other.test"
        if change == "pin":
            e["certificate_sha256"] = "0" * 64

    def client(c):
        if change == "ca":
            c.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            c.context.minimum_version = ssl.TLSVersion.TLSv1_3
            c.context.set_alpn_protocols([wire.PROTOCOL])

    s = setup["run_tls"](endpoint_change=endpoint, client_change=client)
    assert s["client_errors"] and s["server_error"] and not s["token_requests"]
    assert not s["issuer"].requests and not s["driver"]._load()["slots"]


@pytest.mark.parametrize("number", [1, 2, 3])
def test_holder_authentication_precedes_request_begin_and_result_admission(setup, number):
    s = setup
    s["run_tls"](
        token_change=lambda n: "fixture-private-bad-bearer" if n == number else s["sign"]("publisher")
    )
    assert s["client_errors"] and s["server_error"]
    assert len(s["issuer"].requests) == (2 if number == 3 else 0)
    assert s["remote_acquisition"].read()["requests"]["publisher:old"]["state"] == "dispatched"
    assert s["client"].executor is None and s["holders"]["publisher"].poisoned
    assert "fixture-private" not in str(s["server_error"]) + str(s["client_errors"])


@pytest.mark.parametrize("point", ["begin", "completion"])
def test_lost_acknowledgement_cannot_reissue_or_release_an_executor(setup, monkeypatch, point):
    original = wire._send

    def send(channel, data, limit, budget):
        try:
            value = json.loads(data)
        except ValueError, UnicodeError:
            value = {}
        if isinstance(value, dict) and (
            (
                point == "begin"
                and set(value) == {"schema", "request_sha256", "intent_sha256", "acquisition_id"}
            )
            or (point == "completion" and "acquisition" in value)
        ):
            raise OSError("fixture-private-ack-lost")
        return original(channel, data, limit, budget)

    monkeypatch.setattr(wire, "_send", send)
    s = setup["run_tls"]()
    assert s["client_errors"] and s["server_error"] and s["client"].executor is None
    assert len(s["issuer"].requests) == (0 if point == "begin" else 2)
    state = "dispatched" if point == "begin" else "observed"
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == state
    assert s["remote_acquisition"].read()["requests"]["publisher:old"]["state"] == state
    assert not s["holders"]["publisher"].confirmed and s["holders"]["publisher"].poisoned
    count = len(s["issuer"].requests)
    with pytest.raises(Rejected):
        s["client"].run()
    with pytest.raises(Rejected):
        s["operator"].collect("publisher", "old")
    assert len(s["issuer"].requests) == count


@pytest.mark.parametrize(
    "field", ["schema", "request_sha256", "acquisition", "receipt_sha256", "SecretAccessKey"]
)
def test_holder_refuses_changed_or_overclaiming_completion(setup, monkeypatch, field):
    original = wire._send

    def send(channel, data, limit, budget):
        try:
            value = json.loads(data)
        except ValueError, UnicodeError:
            value = {}
        if isinstance(value, dict) and "acquisition" in value:
            value[field] = True
            data = _canonical(value)
        return original(channel, data, limit, budget)

    monkeypatch.setattr(wire, "_send", send)
    s = setup["run_tls"]()
    assert s["client_errors"] and s["client"].executor is None
    assert s["holders"]["publisher"].poisoned and not s["holders"]["publisher"].confirmed
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"


@pytest.mark.parametrize("point", [1, 2, 3])
def test_one_total_budget_covers_tokens_issuance_and_acknowledgement(setup, point):
    s = setup

    def token(n):
        if n == point:
            s["tick"] = 31
        return s["sign"]("publisher")

    s["run_tls"](token_change=token)
    assert s["client_errors"] and s["server_error"] and s["client"].executor is None
    assert len(s["issuer"].requests) == (2 if point == 3 else 0)


def test_changed_catalog_during_initial_auth_prevents_request_and_issuer(setup):
    s = setup
    s["after_keys"] = lambda: s["acquisition"]["s"]["catalog"]["service"].update(generation=999)
    s["run_tls"]()
    assert s["client_errors"] and s["server_error"] and not s["issuer"].requests
    assert len(s["token_requests"]) == 1


def test_changed_barrier_before_completion_does_not_confirm_holder(setup):
    s = setup

    def operator(o):
        complete = o._complete

        def changed(receipt):
            s["acquisition"]["s"]["publisher"].install("identity")
            return complete(receipt)

        o._complete = changed

    s["run_tls"](operator_change=operator)
    assert s["server_error"] and s["client_errors"] and s["client"].executor is None
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"


@pytest.mark.parametrize("bad", [b"{}", b"[]", b'{"schema":1,"schema":1}', b'{"x":NaN}', b"x" * 16385])
def test_malformed_request_never_reaches_holder_issuer(setup, monkeypatch, bad):
    original = wire._send

    def send(channel, data, limit, budget):
        if b'"command":"acquire_session"' in data:
            data = bad
        return original(channel, data, limit, budget)

    monkeypatch.setattr(wire, "_send", send)
    s = setup["run_tls"]()
    assert s["server_error"] and s["client_errors"] and not s["issuer"].requests


def test_environment_cannot_enable_proxy_roots_or_key_logging(setup, monkeypatch, tmp_path):
    keylog = tmp_path / "must-not-exist"
    for k, v in {
        "SSLKEYLOGFILE": str(keylog),
        "HTTPS_PROXY": "http://127.0.0.1:1",
        "SSL_CERT_FILE": str(tmp_path / "missing"),
        "REQUESTS_CA_BUNDLE": str(tmp_path / "missing"),
    }.items():
        monkeypatch.setenv(k, v)
    s = setup["run_tls"]()
    assert s["server_error"] is None and not s["client_errors"] and not keylog.exists()


def test_shared_http_application_protocol_is_refused(setup):
    s = setup["run_tls"](client_change=lambda c: c.context.set_alpn_protocols(["http/1.1"]))
    assert s["server_error"] and s["client_errors"] and not s["token_requests"] and not s["issuer"].requests


def test_source_objects_refuse_concurrent_socket_reuse(setup):
    s = setup["run_tls"]()
    assert not s["client_errors"] and s["server_error"] is None
    with s["client"].lock:
        with pytest.raises(Rejected, match="busy"):
            s["client"].run()
    with s["operator"].lock:
        with pytest.raises(Rejected, match="busy"):
            s["operator"].collect("publisher", "old")


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_maintained_purpose_sources_supply_each_token_after_tls_identity_checks(
    setup, monkeypatch, tmp_path, kind
):
    s = setup
    calls = []
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")

    def source_http(**options):
        assert options["trust_env"] is False and options["follow_redirects"] is False
        assert options["timeout"] == 5 and isinstance(options["verify"], ssl.SSLContext)

        def handle(request):
            assert request.url.host == "fixture.actions.githubusercontent.com"
            assert request.url.params["audience"] == s["verifier"].audience
            calls.append("github-purpose")
            return httpx.Response(
                200, stream=httpx.ByteStream(json.dumps({"value": s["sign"]("publisher")}).encode())
            )

        return credential_tests.ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(writer_tokens, "Client", source_http)
    token_file = tmp_path / "holder-purpose-token"
    token_file.write_text(s["sign"]("runner"))
    token_file.chmod(0o400)
    monkeypatch.setattr(writer_tokens, "PROJECTED_TOKEN", token_file)
    if kind == "publisher":
        provider = GithubPurposeToken(
            s["driver"].binding,
            s["issuer"].execution,
            s["check_run"],
            clock=s["issuer"].clock,
            monotonic=lambda: 0,
        )
    else:
        provider = PodPurposeToken(
            s["driver"].binding, s["issuer"].context, clock=s["issuer"].clock, monotonic=lambda: 0
        )
        obtain = provider._obtain

        def read(audience):
            calls.append("pod-purpose")
            return obtain(audience)

        provider._obtain = read
    s["run_tls"](kind, client_change=lambda c: setattr(c, "tokens", provider))
    assert not s["client_errors"] and s["server_error"] is None and len(calls) == 3
    assert not provider.poisoned and s["client"].executor.session is s["holders"][kind].held["old"]


@pytest.mark.parametrize("point", ["begin", "observed"])
def test_file_save_failure_never_becomes_a_successful_tls_confirmation(setup, monkeypatch, point):
    original = writer_remote.durable_save

    def save(path, data):
        row = data.get("requests", {}).get("publisher:old", {})
        if (point == "begin" and "begin" in row) or (point == "observed" and row.get("state") == "observed"):
            raise OSError("fixture-private-save-failed")
        return original(path, data)

    monkeypatch.setattr(writer_remote, "durable_save", save)
    s = setup["run_tls"]()
    assert s["server_error"] and s["client_errors"] and s["client"].executor is None
    assert not s["holders"]["publisher"].confirmed
    assert len(s["issuer"].requests) == (0 if point == "begin" else 2)


@pytest.mark.parametrize("change", ["elapsed", "reverse"])
def test_final_confirmation_remains_inside_the_shared_clock_budget(setup, change):
    s = setup

    def operator(o):
        complete = o._complete

        def changed(receipt):
            if change == "elapsed":
                s["tick"] = 31
            else:
                s["issuer"].now -= timedelta(seconds=1)
            return complete(receipt)

        o._complete = changed

    s["run_tls"](operator_change=operator)
    assert s["server_error"] and s["client_errors"] and s["client"].executor is None
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"


@pytest.mark.parametrize(
    "field,value",
    [
        ("port", True),
        ("port", 0),
        ("port", 65536),
        ("address", "0.0.0.0"),
        ("address", "224.0.0.1"),
        ("address", "operator.test"),
        ("certificate_sha256", "invalid"),
        ("server_name", "bad\nname"),
    ],
)
def test_invalid_explicit_endpoint_is_refused_without_network_or_token_requests(
    setup, certificates, field, value
):
    s = setup
    endpoint = {
        "address": "127.0.0.1",
        "port": 443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }
    endpoint[field] = value
    with pytest.raises((Rejected, ValueError)):
        HolderAcquisitionTlsClient(
            s["holders"]["publisher"], endpoint, certificates["ca"], lambda audience: pytest.fail("no token")
        )
    assert not s["issuer"].requests
