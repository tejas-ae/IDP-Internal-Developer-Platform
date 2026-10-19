# ruff: noqa: F401, F811
"""Real token files/TLS; generated JWTs and simulated issuer/TokenReview replies."""

import json
import os
import ssl
from copy import deepcopy
from datetime import timedelta
from urllib.parse import parse_qsl
from uuid import uuid4

import httpx
import pytest
from test_writer_exchange import (
    acquisition_case,
    auth_case,
    barriers_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    populated,
    publication_case,
)
from test_writer_exchange import setup as exchange_case
from test_writer_messages import setup as message_case
from test_writer_probe_credentials import ORIGINAL_CLIENT

from platform_core import writer_tokens as sources
from platform_core.runner_contract import Rejected
from platform_core.writer_tokens import GithubPurposeToken, PodPurposeToken


@pytest.fixture
def setup(exchange_case, monkeypatch, tmp_path):
    s = exchange_case
    binding = s["acquisition"]["driver"].binding
    s.update(
        source_requests=[],
        source_options=[],
        source_hook=lambda: None,
        source_status=200,
        source_raw=None,
        source_headers={},
        source_tick=0,
    )
    s["purpose_file"] = tmp_path / "holder-purpose-token"
    monkeypatch.setattr(sources, "PROJECTED_TOKEN", s["purpose_file"])
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")

    def handle(request):
        s["source_requests"].append(request)
        s["source_hook"]()
        raw = s["source_raw"]
        if raw is None:
            raw = json.dumps({"count": 1, "value": s["sign"]("publisher")}).encode()
        return httpx.Response(s["source_status"], stream=httpx.ByteStream(raw), headers=s["source_headers"])

    def client(**options):
        assert options["timeout"] == 5 and options["follow_redirects"] is options["trust_env"] is False
        context = options["verify"]
        assert isinstance(context, ssl.SSLContext) and context.check_hostname
        assert context.verify_mode == ssl.CERT_REQUIRED and context.keylog_filename is None
        assert context.cert_store_stats()["x509_ca"] > 0
        s["source_options"].append(options)
        return ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(sources, "Client", client)
    s["new_github_source"] = lambda: GithubPurposeToken(
        binding,
        s["issuer"].execution,
        s["check_run"],
        clock=s["issuer"].clock,
        monotonic=lambda: s["source_tick"],
    )
    s["new_pod_source"] = lambda: PodPurposeToken(
        binding, s["issuer"].context, clock=s["issuer"].clock, monotonic=lambda: s["source_tick"]
    )
    s["github_source"], s["pod_source"] = s["new_github_source"](), s["new_pod_source"]()

    def write_pod():
        if s["purpose_file"].exists():
            s["purpose_file"].unlink()
        s["purpose_file"].write_text(s["sign"]("runner"))
        s["purpose_file"].chmod(0o400)

    s["write_pod"] = write_pod
    write_pod()
    return s


def reject(s, source, audience=None):
    with pytest.raises(Rejected) as error:
        source(audience or s["verifier"].audience)
    assert str(error.value) == "holder_source_unavailable_no_token_or_response_logged"
    assert "fixture-private" not in str(error.value)
    assert source.poisoned
    return error


def test_github_fetches_each_time_for_exact_execution_and_single_encoded_audience(setup):
    s = setup
    for _ in range(2):
        token = s["github_source"](s["verifier"].audience)
        assert token == s["sign"]("publisher") and not s["github_source"].poisoned
    assert len(s["source_requests"]) == 2
    request = s["source_requests"][0]
    query = parse_qsl(request.url.query.decode())
    assert [value for key, value in query if key == "audience"] == [s["verifier"].audience]
    assert request.headers["Authorization"] == "Bearer fixture-request-token"
    assert request.headers["Accept-Encoding"] == "identity"
    assert request.method == "GET" and request.url.host == "fixture.actions.githubusercontent.com"
    assert token not in repr(vars(s["github_source"]))


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_sources_plug_into_real_tls_client_and_original_journal(setup, exchange_case, kind):
    s = setup
    assert exchange_case is s
    provider = s["github_source"] if kind == "publisher" else s["pod_source"]
    s["run"](kind, client_change=lambda client: setattr(client, "tokens", provider))
    assert not s["server_error"] and not s["client_errors"]
    assert len(s["source_requests"]) == (2 if kind == "publisher" else 0)
    assert len(s["identity_reads"]) == 1
    assert s["receipt"]["permission_denial_verified"] is s["receipt"]["message_transport_verified"] is False
    assert s["sign"](kind) not in s["messages"].path.read_text()


@pytest.mark.parametrize(
    "raw",
    [
        "http://fixture.actions.githubusercontent.com/token",
        "https://github.com/token",
        "https://fixture.actions.githubusercontent.com.evil.invalid/token",
        "https://user:pass@fixture.actions.githubusercontent.com/token",
        "https://fixture.actions.githubusercontent.com:444/token",
        "https://fixture.actions.githubusercontent.com/token#fragment",
        "https://fixture.actions.githubusercontent.com/token?audience=other",
        "https://fixture.actions.githubusercontent.com/token?Audience=other",
        "https://fixture.actions.githubusercontent.com/token\n",
    ],
)
def test_runtime_endpoint_cannot_redirect_the_request_secret(setup, monkeypatch, raw):
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", raw)
    reject(setup, setup["github_source"])
    assert not setup["source_requests"]


@pytest.mark.parametrize(
    "variable,value",
    [
        ("GITHUB_SHA", "b" * 40),
        ("GITHUB_RUN_ID", "999"),
        ("GITHUB_RUN_ATTEMPT", "2"),
        ("GITHUB_REF", "refs/heads/other"),
        ("GITHUB_EVENT_NAME", "push"),
        ("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "fixture-private\nsecret"),
    ],
)
def test_changed_runtime_execution_or_invalid_request_secret_refuses_before_http(
    setup, monkeypatch, variable, value
):
    monkeypatch.setenv(variable, value)
    reject(setup, setup["github_source"])
    assert not setup["source_requests"]


@pytest.mark.parametrize("status", [301, 302, 401, 429, 500])
def test_failed_issuer_reply_is_not_followed_logged_or_retried(setup, status):
    s = setup
    s.update(source_status=status, source_raw=b"fixture-private-response")
    reject(s, s["github_source"])
    reject(s, s["github_source"])
    assert len(s["source_requests"]) == 1


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{",
        b"[]",
        b'{"value":"one","value":"two"}',
        b'{"value":NaN}',
        b'{"count":true,"value":"x"}',
        b'{"value":"x","credentials":"fixture-private-secret"}',
        b"x" * 65537,
    ],
)
def test_issuer_body_is_bounded_and_unambiguous(setup, raw):
    s = setup
    s["source_raw"] = raw
    reject(s, s["github_source"])
    assert len(s["source_requests"]) == 1


@pytest.mark.parametrize(
    "headers",
    [
        {"content-length": "65537"},
        {"content-length": "-1"},
        {"content-length": "wrong"},
        {"content-length": "1"},
        {"content-encoding": "gzip"},
    ],
)
def test_unexpected_encoding_and_length_refuse_without_decoding_large_payloads(setup, headers):
    setup["source_headers"] = headers
    reject(setup, setup["github_source"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("aud", "sts.amazonaws.com"),
        ("repository_id", "999"),
        ("repository_owner_id", "999"),
        ("run_id", "999"),
        ("run_attempt", "2"),
        ("sha", "b" * 40),
        ("ref", "refs/heads/other"),
        ("workflow_ref", "wrong"),
        ("check_run_id", "345"),
        ("iss", "https://other.invalid"),
        ("jti", ""),
    ],
)
def test_github_source_filters_claims_before_token_leaves_holder(setup, field, value):
    setup["claims"]["publisher"][field] = value
    reject(setup, setup["github_source"])


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("change", ["expired", "reserve", "long_lifetime", "future", "boolean", "reversed"])
def test_both_sources_enforce_the_original_token_lifetime_contract(setup, kind, change):
    s = setup
    claims = s["claims"][kind]
    now = int(s["issuer"].now.timestamp())
    if change == "expired":
        claims["exp"] = now - 1
    elif change == "reserve":
        claims["exp"] = now + 30
    elif change == "long_lifetime":
        claims["exp"] = claims["iat"] + 601
    elif change == "future":
        claims["nbf"] = now + 6
    elif change == "boolean":
        claims["exp"] = True
    else:
        claims["nbf"] = claims["iat"] - 1
    if kind == "runner":
        s["write_pod"]()
    reject(s, s["github_source"] if kind == "publisher" else s["pod_source"])


def test_pod_rereads_atomic_projection_rotation_instead_of_caching(setup, tmp_path, monkeypatch):
    s = setup
    first = s["pod_source"](s["verifier"].audience)
    link = tmp_path / "projected-link"
    link.symlink_to(s["purpose_file"])
    monkeypatch.setattr(sources, "PROJECTED_TOKEN", link)
    s["claims"]["runner"]["jti"] = str(uuid4())
    replacement = tmp_path / "new-projection"
    replacement.write_text(s["sign"]("runner"))
    replacement.chmod(0o440)
    link.unlink()
    link.symlink_to(replacement)
    second = s["pod_source"](s["verifier"].audience)
    assert first != second and second not in repr(vars(s["pod_source"]))
    assert not s["source_requests"]


@pytest.mark.parametrize(
    "change",
    ["missing", "directory", "fifo", "hardlink", "world_readable", "writable", "empty", "large", "encoding"],
)
def test_pod_file_cannot_be_replaced_with_an_unsafe_or_unbounded_source(setup, tmp_path, change):
    s = setup
    path = s["purpose_file"]
    if change in {"missing", "directory", "fifo"}:
        path.unlink()
    if change == "directory":
        path.mkdir()
    elif change == "fifo":
        os.mkfifo(path, 0o400)
    elif change == "hardlink":
        os.link(path, tmp_path / "extra-link")
    elif change == "world_readable":
        path.chmod(0o444)
    elif change == "writable":
        path.chmod(0o600)
    elif change in {"empty", "large", "encoding"}:
        path.unlink()
        path.write_bytes(b"" if change == "empty" else b"x" * 32769 if change == "large" else b"\xff")
        path.chmod(0o400)
    reject(s, s["pod_source"])
    assert not s["source_requests"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("aud", ["pods.eks.amazonaws.com"]),
        ("iss", "https://other.invalid"),
        ("sub", "system:serviceaccount:other:terraform"),
        ("namespace", "other"),
        ("serviceaccount", {"name": "terraform", "uid": str(uuid4())}),
        ("pod", {"name": "other", "uid": str(uuid4())}),
    ],
)
def test_pod_claims_pin_the_original_bound_objects_and_separate_audience(setup, field, value):
    s = setup
    if field in {"namespace", "serviceaccount", "pod"}:
        s["claims"]["runner"]["kubernetes.io"][field] = value
    else:
        s["claims"]["runner"][field] = value
    s["write_pod"]()
    reject(s, s["pod_source"])


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_local_claim_filter_does_not_replace_operator_authentication(setup, kind):
    s = setup
    if kind == "publisher":
        token = s["sign"](kind)
        head, body, signature = token.split(".")
        s["source_raw"] = json.dumps({"value": head + "." + body + "." + "A" * len(signature)}).encode()
        token = s["github_source"](s["verifier"].audience)
    else:
        token = s["pod_source"](s["verifier"].audience)
        s["review"]["authenticated"] = False
    with pytest.raises(Rejected):
        s["verifier"].verify(kind, token)


@pytest.mark.parametrize(
    "change", ["timeout", "elapsed", "wall_reversal", "monotonic_reversal", "environment"]
)
def test_provider_failure_during_fetch_poisoned_without_automatic_retry(setup, monkeypatch, change):
    s = setup

    def hook():
        if change == "timeout":
            raise httpx.ReadTimeout("fixture-private-secret")
        if change == "elapsed":
            s["source_tick"] = 6
        elif change == "monotonic_reversal":
            s["source_tick"] = -1
        elif change == "wall_reversal":
            s["issuer"].now -= timedelta(seconds=1)
        else:
            monkeypatch.setenv("GITHUB_SHA", "b" * 40)

    s["source_hook"] = hook
    reject(s, s["github_source"])
    reject(s, s["github_source"])
    assert len(s["source_requests"]) == 1


def test_environment_does_not_enable_key_logging_proxy_or_alternate_root_bundle(setup, monkeypatch, tmp_path):
    path = tmp_path / "must-not-exist.keys"
    monkeypatch.setenv("SSLKEYLOGFILE", str(path))
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing-ca"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "missing-dir"))
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    setup["github_source"](setup["verifier"].audience)
    assert not path.exists()


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_wrong_audience_and_changed_selection_cannot_repurpose_the_provider(setup, kind):
    s = setup
    source = s["github_source"] if kind == "publisher" else s["pod_source"]
    reject(s, source, "sts.amazonaws.com")
    source = s["new_github_source"]() if kind == "publisher" else s["new_pod_source"]()
    source.binding["service_id"] = str(uuid4())
    reject(s, source)
    assert not s["source_requests"]


def test_same_provider_cannot_overlap_requests(setup):
    s = setup

    def hook():
        with pytest.raises(Rejected, match="holder_source_busy"):
            s["github_source"](s["verifier"].audience)

    s["source_hook"] = hook
    s["github_source"](s["verifier"].audience)
    assert len(s["source_requests"]) == 1 and not s["github_source"].poisoned
