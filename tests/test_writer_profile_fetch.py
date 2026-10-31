# ruff: noqa: F401, F811
"""Real SDK dummy signing and strict parsing; GitHub/S3 and runtime handoff simulated."""

import hashlib
import json
import logging
import threading
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
import test_writer_probe_credentials as credential_tests
import writer_holder
import writer_publisher
import yaml
from test_writer_holder import endpoint, profile
from test_writer_mailbox import (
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
)
from test_writer_mailbox import setup as mailbox_case

from platform_core import writer_profile_fetch as fetch
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_mailbox import S3MailboxSocket
from platform_core.writer_runtime import OperatorHolderConnection


@pytest.fixture
def setup(mailbox_case, monkeypatch, certificates):
    m = mailbox_case
    s = m["original"]
    nonce = str(uuid4())
    target = f"holder-bootstrap/{checksum(m['binding'])}/{nonce}/publisher.json"
    url = m["sdk"].generate_presigned_url(
        "get_object",
        Params={"Bucket": m["op"].bucket, "Key": target, "ExpectedBucketOwner": m["account"]},
        ExpiresIn=600,
        HttpMethod="GET",
    )
    date = parse_qs(urlsplit(url).query)["X-Amz-Date"][0]
    created = datetime.strptime(date, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    grant = {
        "schema": 1,
        "binding_sha256": checksum(m["binding"]),
        "nonce": nonce,
        "bucket": m["op"].bucket,
        "owner": m["account"],
        "created_at": created.isoformat(),
        "expires_at": (created + timedelta(seconds=600)).isoformat(),
        "url": url,
        "certificate_sha256": certificates["pin"],
        "ca_sha256": hashlib.sha256(certificates["ca"].encode()).hexdigest(),
    }
    c = s["acquisition"]["contexts"]["publisher"]
    for k, v in fetch.NATIVE.items():
        monkeypatch.setenv(k, v)
    for k, v in {
        "GITHUB_SHA": c["source"],
        "GITHUB_WORKFLOW_SHA": c["source"],
        "GITHUB_RUN_ID": c["run_id"],
    }.items():
        monkeypatch.setenv(k, v)
    name = f"IDP_HOLDER_{grant['binding_sha256']}_{nonce.replace('-', '')}".upper()
    execution = fetch.HostedExecution(grant["binding_sha256"], nonce, name)
    bundle = {
        "schema": 1,
        "binding_sha256": grant["binding_sha256"],
        "nonce": nonce,
        "job_id": 345,
        "created_at": max(created, s["issuer"].now).isoformat(),
        "expires_at": (created + timedelta(seconds=590)).isoformat(),
        "profile": profile(s, "publisher", endpoint(certificates)),
        "ca_pem": certificates["ca"],
        "mailbox": m["prepared"].holder,
    }
    state = {
        "grant_value": grant,
        "bundle": bundle,
        "execution": execution,
        "name": name,
        "s": s,
        "calls": [],
        "jobs": [],
        "options": [],
        "response": None,
        "before_http": lambda: None,
        "after_jobs": lambda n: None,
        "missing": 0,
    }

    class Reader:
        repository = fetch.REPOSITORY

        def read(self, path):
            state["jobs"].append(path)
            value = deepcopy(s["gh"].read(path))
            value["jobs"][0]["check_run_url"] = s["check_url"]
            state["after_jobs"](len(state["jobs"]))
            return value

    def response(request):
        state["calls"].append((request.method, request.url.path))
        assert request.method == "GET" and request.url.path == "/" + target
        assert request.headers["x-amz-expected-bucket-owner"] == m["account"]
        assert "authorization" not in request.headers
        state["before_http"]()
        if state["response"] is not None:
            return state["response"]()
        if len(state["calls"]) <= state["missing"]:
            return reply(404, b"<Error>NoSuchKey</Error>")
        return reply(200, _canonical(state["bundle"]))

    def client(**options):
        state["options"].append(options)
        assert options["trust_env"] is options["follow_redirects"] is False
        assert options["verify"].keylog_filename is None and options["verify"].check_hostname
        return credential_tests.ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(response))

    monkeypatch.setattr(fetch, "Client", client)
    state["reader"] = Reader()
    state["mailbox_case"] = m
    state["grant"] = lambda: fetch.FetchGrant(_canonical(state["grant_value"]), clock=s["issuer"].clock)
    state["make"] = lambda **kw: fetch.PublisherProfileFetcher(
        state["grant"](), execution, reader=Reader(), sleep=lambda _: None, **kw
    )
    return state


def reply(status, raw=b"", headers=None):
    base = {
        "Content-Length": str(len(raw)),
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
        "x-amz-server-side-encryption": "AES256",
    }
    return httpx.Response(status, stream=httpx.ByteStream(raw), headers=base | (headers or {}))


def test_delayed_profile_is_fetched_once_and_bound_to_actual_job_before_runtime(setup):
    s = setup
    s["missing"] = 2
    fetcher = s["make"]()
    result = fetcher.fetch(writer_holder.build_holder)
    assert result.profile == s["bundle"]["profile"] and result.ca == s["bundle"]["ca_pem"]
    assert len(s["calls"]) == 3 and len(s["jobs"]) == 2 and not s["s"]["issuer"].requests
    assert not s["s"]["driver"]._load()["slots"]
    assert s["grant_value"]["url"] not in repr(result) + repr(s["grant"]())
    with pytest.raises(Rejected, match="already_used"):
        fetcher.fetch(writer_holder.build_holder)


@pytest.mark.parametrize("key", list(fetch.NATIVE))
def test_native_environment_mismatch_refuses_before_http(setup, monkeypatch, key):
    monkeypatch.setenv(key, "wrong")
    with pytest.raises(Rejected):
        setup["make"]().fetch(writer_holder.build_holder)
    assert not setup["calls"]


@pytest.mark.parametrize(
    "fault", ["host", "path", "duplicate", "header", "window", "expired", "signature", "ca_shape", "extra"]
)
def test_foreign_or_malformed_grant_refuses(setup, fault):
    g = setup["grant_value"]
    if fault == "host":
        g["url"] = g["url"].replace(".s3.us-east-1.amazonaws.com", ".foreign.invalid")
    elif fault == "path":
        g["url"] = g["url"].replace("/publisher.json", "/other.json")
    elif fault == "duplicate":
        g["url"] += "&X-Amz-Expires=600"
    elif fault == "header":
        g["url"] = g["url"].replace("host%3Bx-amz-expected-bucket-owner", "host")
    elif fault == "window":
        g["expires_at"] = (datetime.now(UTC) + timedelta(seconds=901)).isoformat()
    elif fault == "expired":
        g["expires_at"] = g["created_at"]
    elif fault == "signature":
        g["url"] = g["url"].replace("AWS4-HMAC-SHA256", "invalid")
    elif fault == "ca_shape":
        g["ca_sha256"] = "wrong"
    else:
        g["extra"] = True
    with pytest.raises(Rejected):
        setup["grant"]()
    assert not setup["calls"]


@pytest.mark.parametrize(
    "fault",
    [
        "schema",
        "binding",
        "nonce",
        "job",
        "check_run",
        "source",
        "owner",
        "kind",
        "tls_pin",
        "ca",
        "mailbox_owner",
        "extra",
        "expired",
        "lifetime",
    ],
)
def test_payload_cannot_substitute_original_scope_or_tls_anchor(setup, fault):
    b = setup["bundle"]
    if fault == "schema":
        b["schema"] = True
    elif fault == "binding":
        b["binding_sha256"] = "0" * 64
    elif fault == "nonce":
        b["nonce"] = str(uuid4())
    elif fault == "job":
        b["job_id"] = 346
    elif fault == "check_run":
        b["profile"]["check_run_id"] = "1000"
    elif fault == "source":
        b["profile"]["context"]["source"] = "f" * 40
    elif fault == "owner":
        b["profile"]["account"] = "222233334444"
    elif fault == "kind":
        b["profile"]["kind"] = "runner"
    elif fault == "tls_pin":
        b["profile"]["endpoint"]["certificate_sha256"] = "0" * 64
    elif fault == "ca":
        b["ca_pem"] += "\nPRIVATE KEY\n"
    elif fault == "mailbox_owner":
        b["mailbox"]["owner"] = "222233334444"
    elif fault == "extra":
        b["extra"] = "not-allowed"
    elif fault == "expired":
        b["expires_at"] = b["created_at"]
    else:
        b["profile"]["lifetime_seconds"] = 901
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert len(setup["calls"]) == 1 and not setup["s"]["issuer"].requests


@pytest.mark.parametrize("status", [301, 403, 409, 412, 429, 500])
def test_non_missing_http_failure_stops_without_retry(setup, status):
    setup["response"] = lambda: reply(status, b"private-server-diagnostic")
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert len(setup["calls"]) == 1


@pytest.mark.parametrize(
    "fault", ["truncated", "oversized", "encoded", "deleted", "duplicate_json", "invalid_json"]
)
def test_bad_http_or_json_refuses_without_logging_bearer_value(setup, fault, capsys):
    def response():
        raw = _canonical(setup["bundle"])
        if fault == "truncated":
            return reply(200, raw, {"Content-Length": str(len(raw) + 1)})
        if fault == "oversized":
            return reply(200, raw, {"Content-Length": str(fetch.BODY_LIMIT + 1)})
        if fault == "encoded":
            return reply(200, raw, {"Content-Encoding": "gzip"})
        if fault == "deleted":
            return reply(404, b"", {"x-amz-delete-marker": "true"})
        if fault == "duplicate_json":
            return reply(200, b'{"schema":1,"schema":1}')
        return reply(200, b"invalid-private-json")

    setup["response"] = response
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert len(setup["calls"]) == 1
    assert setup["grant_value"]["url"] not in str(capsys.readouterr())


def test_changed_job_after_download_prevents_runtime_use(setup):
    setup["before_http"] = lambda: setup["s"]["gh"].job.update(status="completed", conclusion="success")
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert len(setup["jobs"]) == 2 and not setup["s"]["issuer"].requests


def test_missing_profile_has_request_limit_and_no_fallback(setup):
    setup["missing"] = 1000
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert len(setup["calls"]) == fetch.REQUEST_LIMIT


def test_lost_response_is_not_retried(setup):
    def lost():
        raise TimeoutError("private-url-diagnostic")

    setup["response"] = lost
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert len(setup["calls"]) == 1


def test_expiry_during_job_read_prevents_any_fetch(setup):
    setup["after_jobs"] = lambda n: setattr(
        setup["s"]["issuer"], "now", setup["s"]["issuer"].now + timedelta(seconds=601)
    )
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert not setup["calls"]


def test_cli_check_consumes_private_env_without_http_or_transport(setup, monkeypatch, capsys):
    s = setup
    for k, v in {
        "IDP_HOLDER_FETCH_GRANT": _canonical(s["grant_value"]).decode(),
        "IDP_HOLDER_BINDING": s["grant_value"]["binding_sha256"],
        "IDP_HOLDER_NONCE": s["grant_value"]["nonce"],
        "IDP_HOLDER_SECRET_NAME": s["name"],
    }.items():
        monkeypatch.setenv(k, v)
    assert writer_publisher.main(["--check"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out) == {"configuration_validated": True, "external_calls": False} and not out.err
    import os

    assert "IDP_HOLDER_FETCH_GRANT" not in os.environ and not s["calls"] and not s["jobs"]


def test_manual_workflow_has_only_reviewed_hosted_holder_capabilities():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/writer-probes.yml"
    value = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    assert set(value["on"]) == {"workflow_dispatch"} and set(value["jobs"]) == {"hold"}
    job = value["jobs"]["hold"]
    assert job["name"] == "Hold writer credentials" and job["runs-on"] == "ubuntu-24.04"
    assert job["permissions"] == {"contents": "read", "actions": "read", "id-token": "write"}
    assert int(job["timeout-minutes"]) <= 20 and value["concurrency"]["cancel-in-progress"] == "false"
    assert "github.run_attempt == 1" in job["if"] and "refs/heads/main" in job["if"]
    steps = job["steps"]
    assert steps[0]["with"] == {"ref": "${{ github.sha }}", "persist-credentials": "false"}
    assert steps[-1]["name"] == "Hold the original writer session"
    assert steps[-1]["env"]["IDP_HOLDER_FETCH_GRANT"] == "${{ secrets[inputs.bootstrap_secret] }}"
    assert value["on"]["workflow_dispatch"]["inputs"]["diagnostic_only"] == {
        "description": "Inspect stored grant structure and this job without storage or writer access",
        "required": "false",
        "type": "boolean",
        "default": "false",
    }
    assert steps[-1]["env"]["IDP_PUBLISHER_DIAGNOSTIC_ONLY"] == "${{ inputs.diagnostic_only }}"
    assert "--diagnose" in steps[-1]["run"] and "*) exit 2" in steps[-1]["run"]
    assert not any("upload-artifact" in step.get("uses", "") for step in steps)
    assert all("${{" not in step.get("run", "") for step in steps)


def test_cli_fetch_to_real_inner_tls_keeps_the_actual_session_in_holder(
    setup, monkeypatch, certificates, capsys
):
    state = setup
    s = state["s"]
    for key, value in {
        "IDP_HOLDER_FETCH_GRANT": _canonical(state["grant_value"]).decode(),
        "IDP_HOLDER_BINDING": state["grant_value"]["binding_sha256"],
        "IDP_HOLDER_NONCE": state["grant_value"]["nonce"],
        "IDP_HOLDER_SECRET_NAME": state["name"],
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(fetch, "GithubReader", lambda repository: state["reader"])
    original_collect = writer_holder.publisher_session
    monkeypatch.setattr(
        writer_holder,
        "publisher_session",
        lambda *args, **kw: original_collect(*args, **kw, reader=s["issuer"].actor),
    )
    original_build = writer_holder.build_holder
    clients = []

    def build(*args, **kw):
        kw["clock"] = s["issuer"].clock
        runtime = original_build(*args, **kw)
        runtime.tokens = lambda audience: s["sign"]("publisher")
        if kw.get("connected_socket") is not None:
            clients.append(runtime)
        return runtime

    monkeypatch.setattr(writer_publisher, "build_holder", build)
    route = S3MailboxSocket(state["mailbox_case"]["op"], seconds=60)
    route.__enter__()
    outcomes = []
    worker = threading.Thread(target=lambda: outcomes.append(writer_publisher.main([])), daemon=True)
    worker.start()
    operator = OperatorHolderConnection(
        s["remote_acquisition"], s["journal"], "publisher", route.connection, certificates["server"]()
    )
    try:
        operator.open()
        operator.acquire("old")
        actual = clients[0].holder.held["old"]
        observed = operator.observe("old")
        assert observed["session"]["session_sha256"] == actual.verify()["session_sha256"]
        assert clients[0].holder.executors["old"].session is actual
        operator.finish()
        worker.join(8)
        assert not worker.is_alive() and outcomes == [0] and not s["driver"].held
        route.__exit__(None, None, None)
        output = capsys.readouterr()
        assert (
            json.loads(output.out) == {"commands_completed": 2, "permission_denial_verified": False}
            and not output.err
        )
    finally:
        operator.close()
        route.close()
        worker.join(8)


def test_sensitive_logging_refuses_before_job_or_url_use(setup, caplog):
    with caplog.at_level(logging.INFO, logger="httpx"):
        with pytest.raises(Rejected, match="unresolved_no_retry"):
            setup["make"]().fetch(writer_holder.build_holder)
    assert not setup["calls"] and not setup["jobs"]


def test_profile_expiry_stops_transport_even_when_signed_mailbox_urls_last_longer(setup):
    result = setup["make"]().fetch(writer_holder.build_holder)
    setup["s"]["issuer"].now = result.expires + timedelta(seconds=1)
    route = S3MailboxSocket(result.mailbox, seconds=60)
    try:
        with pytest.raises(Rejected, match="expired"):
            route.__enter__()
    finally:
        route.close()


def test_payload_published_before_its_grant_is_refused(setup):
    grant_created = datetime.fromisoformat(setup["grant_value"]["created_at"])
    setup["bundle"]["created_at"] = (grant_created - timedelta(milliseconds=1)).isoformat()
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        setup["make"]().fetch(writer_holder.build_holder)
    assert not setup["s"]["issuer"].requests


def test_expired_grant_diagnostic_never_uses_the_url_or_weakens_live_expiry(setup, monkeypatch):
    s = setup
    s["s"]["gh"].job["steps"][-1]["status"] = "pending"
    raw = _canonical(s["grant_value"])
    future = datetime.fromisoformat(s["grant_value"]["expires_at"]) + timedelta(seconds=1)
    with pytest.raises(Rejected, match="profile_grant_expired"):
        fetch.FetchGrant(raw, clock=lambda: future)

    def forbidden(*args, **kwargs):
        raise AssertionError("diagnostic must not enter fetch, transport or holder runtime")

    for name in ("PublisherProfileFetcher", "S3MailboxSocket", "build_holder"):
        monkeypatch.setattr(writer_publisher, name, forbidden)
    result = writer_publisher.bootstrap_diagnostic(
        raw,
        s["execution"].binding,
        s["execution"].nonce,
        s["name"],
        reader=s["reader"],
        clock=lambda: future,
    )
    assert result["historical_grant_structure_validated"] and result["grant_expired_now"]
    assert result["native_environment_validated"] and result["job_metadata_validated"]
    assert (
        result["storage_url_used"]
        is result["writer_credentials_requested"]
        is result["holder_started"]
        is False
    )
    assert len(s["jobs"]) == 1 and not s["calls"] and not s["s"]["issuer"].requests
    public = json.dumps(result)
    assert s["grant_value"]["url"] not in public and s["grant_value"]["owner"] not in public


def test_cli_diagnostic_cannot_enter_the_live_fetch_path(setup, monkeypatch, capsys):
    s = setup
    for key, value in {
        "IDP_HOLDER_FETCH_GRANT": _canonical(s["grant_value"]).decode(),
        "IDP_HOLDER_BINDING": s["execution"].binding,
        "IDP_HOLDER_NONCE": s["execution"].nonce,
        "IDP_HOLDER_SECRET_NAME": s["name"],
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(writer_publisher, "GithubReader", lambda repository: s["reader"])

    def forbidden(*args, **kwargs):
        raise AssertionError("live fetch is forbidden")

    monkeypatch.setattr(writer_publisher, "PublisherProfileFetcher", forbidden)
    assert writer_publisher.main(["--diagnose"]) == 0
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert not output.err and result["diagnostic_only"] and result["job_metadata_validated"]
    assert not s["calls"] and not s["s"]["issuer"].requests


@pytest.mark.parametrize(
    "status, public_status", [("waiting", "waiting"), ("private-url-value", "unexpected")]
)
def test_diagnostic_reports_provider_step_mismatch_without_accepting_it(setup, status, public_status):
    s = setup

    class Reader:
        repository = fetch.REPOSITORY

        def read(self, path):
            value = s["reader"].read(path)
            value["jobs"][0]["steps"][-1]["status"] = status
            value["jobs"][0]["steps"][-1]["name"] = "private-step-name"
            return value

    result = writer_publisher.bootstrap_diagnostic(
        _canonical(s["grant_value"]), s["execution"].binding, s["execution"].nonce, s["name"], reader=Reader()
    )
    assert result["job_metadata_validated"] is False
    assert result["job_rejection_reason"] == "writer_context_later_step_started"
    assert result["steps"][-1]["status"] == public_status
    assert "private-url-value" not in json.dumps(result) and "private-step-name" not in json.dumps(result)
    assert not s["calls"] and not s["s"]["issuer"].requests


def test_diagnostic_native_mismatch_stops_before_job_read(setup, monkeypatch):
    s = setup
    monkeypatch.setenv("GITHUB_JOB", "other-job")
    with pytest.raises(Rejected, match="profile_fetch_native_environment"):
        writer_publisher.bootstrap_diagnostic(
            _canonical(s["grant_value"]),
            s["execution"].binding,
            s["execution"].nonce,
            s["name"],
            reader=s["reader"],
        )
    assert not s["jobs"] and not s["calls"] and not s["s"]["issuer"].requests


def test_diagnostic_malformed_private_grant_is_not_logged(monkeypatch, capsys):
    raw = '{"created_at":"private-value"} '
    monkeypatch.setenv("IDP_HOLDER_FETCH_GRANT", raw)
    assert writer_publisher.main(["--diagnose"]) == 1
    output = capsys.readouterr()
    assert not output.out and raw not in output.err and "private-value" not in output.err
    assert json.loads(output.err)["reason"] == "profile_grant_shape"


def test_diagnostic_and_live_check_modes_cannot_be_combined(monkeypatch):
    monkeypatch.setenv("IDP_HOLDER_FETCH_GRANT", "unconsumed")
    with pytest.raises(SystemExit) as error:
        writer_publisher.main(["--check", "--diagnose"])
    assert error.value.code == 2


def test_live_profile_fetch_accepts_unstarted_pending_cleanup_steps(setup):
    s = setup
    later = s["s"]["gh"].job["steps"][-1]
    later.update(status="pending", started_at=None, completed_at=None)
    result = s["make"]().fetch(writer_holder.build_holder)
    assert result.profile["kind"] == "publisher"
    assert not s["s"]["issuer"].requests
