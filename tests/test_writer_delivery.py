# ruff: noqa: F401, F811
"""Actual private journals/CLI subprocess and SDK serialization; all services simulated."""

import base64
import hashlib
import json
import os
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import boto3
import botocore.auth
import pytest
import test_writer_probe_credentials
import writer_holder
from botocore.awsrequest import AWSResponse
from botocore.config import Config
from test_writer_bootstrap import (
    acquisition_case,
    attachment_case,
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
from test_writer_bootstrap import setup as bootstrap_case
from test_writer_operator import present

from platform_core import writer_delivery as delivery
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_profile_fetch import NATIVE, HostedExecution, validate_payload


@pytest.fixture
def setup(bootstrap_case, certificates, tmp_path, monkeypatch):
    b = bootstrap_case

    def signing_clock(remove_tzinfo=True):
        now = b["catalog"].clock()
        return now.replace(tzinfo=None) if remove_tzinfo else now

    monkeypatch.setattr(botocore.auth, "get_current_datetime", signing_clock)
    source = b["source"].publisher_holder.selected["context"]["source"]
    state_path = tmp_path / "github-state.json"
    state_path.write_text(
        json.dumps(
            {"source": source, "secrets": [], "calls": [], "secret_writes": 0, "dispatches": 0, "mode": None}
        )
    )
    state_path.chmod(0o600)
    executable = tmp_path / "gh"
    executable.write_text(f"""#!{sys.executable}
import sys,os,json,hashlib
from pathlib import Path
p=Path({str(state_path)!r})
s=json.loads(p.read_bytes())
a=sys.argv[1:]
raw=sys.stdin.buffer.read() if a[:2]==['secret','set'] or '--input' in a else b''
s['calls'].append({{'args':a,'stdin_sha256':hashlib.sha256(raw).hexdigest() if raw else None,'env_names':list(os.environ)}})
def save(): p.write_text(json.dumps(s))
if a[:2]==['secret','set']:
    s['secret_writes']+=1
    s['secrets'].append({{'name':a[2]}})
    save()
    if s['mode']=='secret_lost': sys.exit(2)
    sys.exit(0)
path=a[a.index('--method')+2]
if path=='repos/tejas-ae/IDP-Internal-Developer-Platform':
    result={{'id':1417915690,'full_name':'tejas-ae/IDP-Internal-Developer-Platform','owner':{{'id':201814263 if s['mode']!='foreign_repo' else 1}}}}
elif path.endswith('/git/ref/heads/main'):
    result={{'ref':'refs/heads/main','object':{{'type':'commit','sha':s['source']}}}}
elif 'actions/secrets?' in path:
    result={{'total_count':len(s['secrets']),'secrets':s['secrets']}}
elif path.endswith('/dispatches'):
    s['dispatches']+=1
    assert json.loads(raw)['return_run_details'] is True
    if s['mode']=='dispatch_lost':
        save();sys.exit(2)
    result={{'workflow_run_id':123,'run_url':'https://api.github.com/repos/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/123','html_url':'https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/123'}}
    if s['mode']=='bad_urls': result['html_url']='https://github.com/foreign/repository/actions/runs/123'
else: raise AssertionError(path)
save();print(json.dumps(result))
""")
    executable.chmod(0o700)
    github = delivery.PrivateGithubDelivery(executable, hashlib.sha256(executable.read_bytes()).hexdigest())
    sdk = boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url="https://s3.us-east-1.amazonaws.com",
        aws_access_key_id="AKIA" + "A" * 16,
        aws_secret_access_key="dummy-signing-secret",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
            retries={"total_max_attempts": 1, "mode": "standard"},
            proxies={},
            connect_timeout=3,
            read_timeout=5,
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
    directory = b["selection"].root / ".local/cloud/writer-delivery" / checksum(b["b"]["binding"])
    directory.mkdir(parents=True, mode=0o700)
    endpoint = {
        "address": "127.0.0.1",
        "port": 15443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }
    state = {
        "b": b,
        "source": source,
        "path": state_path,
        "directory": directory,
        "sdk": sdk,
        "github": github,
        "tool": executable,
        "sent": [],
        "mode": None,
        "after_send": lambda: None,
        "endpoint": endpoint,
        "certificates": certificates,
    }

    def make(**kw):
        return delivery.PublisherDelivery(
            b["selection"],
            b["catalog"],
            github,
            sdk,
            "idp-state-abcdefghijklmnop",
            "111122223333",
            source,
            endpoint,
            certificates["ca"],
            **kw,
        )

    state["make"] = make

    class Raw:
        def stream(self, amt=None, decode_content=False):
            yield b""

    def send(request):
        raw = request.body if isinstance(request.body, bytes) else request.body.read()
        state["sent"].append(request.url)
        state["payload"] = json.loads(raw)
        state["after_send"]()
        if state["mode"] == "lost":
            raise TimeoutError("private-network-diagnostic")
        headers = {
            "ETag": '"' + hashlib.md5(raw).hexdigest() + '"',
            "x-amz-version-id": "version-1",
            "x-amz-server-side-encryption": "AES256",
            "x-amz-checksum-sha256": base64.b64encode(hashlib.sha256(raw).digest()).decode(),
            "Content-Length": "0",
        }
        return AWSResponse(request.url, 200, headers, Raw())

    monkeypatch.setattr(sdk._endpoint.http_session, "send", send)
    return state


def gh(s):
    return json.loads(s["path"].read_bytes())


def mode(s, value):
    data = gh(s)
    data["mode"] = value
    s["path"].write_text(json.dumps(data))


def prepare(s, op):
    grant = op.prepare_grant(seconds=600)
    s["b"]["a"]["issuer"].now = max(s["b"]["a"]["issuer"].now, grant.created)
    return grant


def test_sdk_signing_uses_the_simulated_catalog_clock(setup):
    s = setup
    s["b"]["a"]["issuer"].now += timedelta(seconds=10)
    expected = s["b"]["catalog"].clock().replace(microsecond=0)
    with s["make"](create=True) as operator:
        grant = prepare(s, operator)
        assert grant.created == expected


def ready(s, d):
    grant = prepare(s, d)
    d.install_secret()
    d.dispatch()
    return grant


def test_original_grant_secret_and_exact_run_are_retained_without_exposing_stdin(setup, monkeypatch):
    s = setup
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "must-not-inherit")
    monkeypatch.setenv("GH_DEBUG", "api")
    with s["make"](create=True) as d:
        grant = ready(s, d)
        row = d._read()
        assert row["steps"]["dispatch"]["response"]["workflow_run_id"] == 123
        secret = [c for c in gh(s)["calls"] if c["args"][:2] == ["secret", "set"]][0]
        assert secret["stdin_sha256"] == hashlib.sha256(grant.raw).hexdigest()
        assert "AWS_SECRET_ACCESS_KEY" not in secret["env_names"] and "GH_DEBUG" not in secret["env_names"]
        assert grant["url"] not in json.dumps(gh(s)["calls"]) + repr(d) + repr(s["github"])
    assert gh(s)["secret_writes"] == gh(s)["dispatches"] == 1 and not s["sent"]
    before = (s["directory"] / "delivery.json").read_bytes()
    with s["make"]() as reopened:
        assert reopened.grant().raw == grant.raw
        with pytest.raises(Rejected):
            reopened.dispatch()
    assert (s["directory"] / "delivery.json").read_bytes() == before and gh(s)["dispatches"] == 1


def test_sdk_conditional_publication_produces_a_payload_accepted_by_existing_fetcher(setup, monkeypatch):
    s = setup
    with s["make"](create=True) as d:
        grant = ready(s, d)
        with s["b"]["make"](create=True) as operator:
            pair = prepare_mailboxes(
                d.binding,
                grant["bucket"],
                grant["owner"],
                operator.guard,
                s["sdk"],
                clock=s["b"]["catalog"].clock,
            )
            result = d.publish(operator, pair.holder)
            assert result["VersionId"] == "version-1" and len(s["sent"]) == 1
            for key, value in NATIVE.items():
                monkeypatch.setenv(key, value)
            for key, value in {
                "GITHUB_SHA": s["source"],
                "GITHUB_WORKFLOW_SHA": s["source"],
                "GITHUB_RUN_ID": "123",
            }.items():
                monkeypatch.setenv(key, value)
            name = f"IDP_HOLDER_{checksum(d.binding)}_{grant['nonce'].replace('-', '')}".upper()
            execution = HostedExecution(checksum(d.binding), grant["nonce"], name)
            fetched = validate_payload(
                _canonical(s["payload"]),
                grant,
                execution,
                {"id": 345, "check_run_id": "999"},
                writer_holder.build_holder,
            )
            assert fetched.profile["holder_selection_sha256"] == operator.verifier.scope
            assert not operator.acquisitions.held and not s["b"]["a"]["issuer"].requests
            with pytest.raises(Rejected):
                d.publish(operator, pair.holder)
            assert len(s["sent"]) == 1


@pytest.mark.parametrize("lost", ["secret_lost", "dispatch_lost"])
def test_lost_github_reply_consumes_original_slot_across_restart(setup, lost):
    s = setup
    with s["make"](create=True) as d:
        prepare(s, d)
        if lost == "dispatch_lost":
            d.install_secret()
        mode(s, lost)
        with pytest.raises(Rejected, match="unresolved"):
            (d.install_secret if lost == "secret_lost" else d.dispatch)()
    before = gh(s)
    mode(s, None)
    with s["make"]() as d:
        with pytest.raises(Rejected):
            (d.install_secret if lost == "secret_lost" else d.dispatch)()
    assert gh(s)["secret_writes"] == before["secret_writes"] and gh(s)["dispatches"] == before["dispatches"]
    row = json.loads((s["directory"] / "delivery.json").read_bytes())
    assert row["steps"]["secret" if lost == "secret_lost" else "dispatch"]["state"] == "dispatched"


def test_invalid_dispatch_reply_keeps_returned_run_id_before_refusal(setup):
    s = setup
    with s["make"](create=True) as d:
        prepare(s, d)
        d.install_secret()
        mode(s, "bad_urls")
        with pytest.raises(Rejected):
            d.dispatch()
        assert d._read()["steps"]["dispatch"]["response"]["workflow_run_id"] == 123
    assert gh(s)["dispatches"] == 1


@pytest.mark.parametrize("fault", ["lost", "late_guard"])
def test_publication_uncertainty_keeps_original_dispatch_and_returned_version(setup, fault):
    s = setup
    with s["make"](create=True) as d:
        grant = ready(s, d)
        with s["b"]["make"](create=True) as operator:
            pair = prepare_mailboxes(
                d.binding,
                grant["bucket"],
                grant["owner"],
                operator.guard,
                s["sdk"],
                clock=s["b"]["catalog"].clock,
            )
            if fault == "lost":
                s["mode"] = "lost"
            else:
                s["after_send"] = lambda: s["b"]["value"].update(writer_observations=1)
            with pytest.raises(Rejected):
                d.publish(operator, pair.holder)
            row = d._read()["steps"]["publish"]
            assert row["state"] == ("dispatched" if fault == "lost" else "returned")
            if fault == "late_guard":
                assert row["response"]["VersionId"] == "version-1"
    assert len(s["sent"]) == 1


def test_sdk_internal_retry_cannot_send_a_second_put(setup):
    s = setup
    with s["make"](create=True) as d:
        grant = ready(s, d)
        with s["b"]["make"](create=True) as operator:
            pair = prepare_mailboxes(
                d.binding,
                grant["bucket"],
                grant["owner"],
                operator.guard,
                s["sdk"],
                clock=s["b"]["catalog"].clock,
            )
            s["sdk"].meta.events.register_first(
                "needs-retry.s3.PutObject",
                lambda **kw: 0 if kw.get("response") is not None else None,
                unique_id="force-retry",
            )
            with pytest.raises(Rejected):
                d.publish(operator, pair.holder)
            assert len(s["sent"]) == 1 and d._read()["steps"]["publish"]["state"] == "dispatched"


def test_missing_action_never_creates_delivery_files(setup):
    s = setup
    present(s["b"])
    with pytest.raises(Rejected):
        s["make"](create=True).__enter__()
    assert not list(s["directory"].iterdir()) and not gh(s)["calls"]


@pytest.mark.parametrize("fault", ["missing", "symlink", "hardlink", "foreign", "extra", "unsafe"])
def test_unsafe_or_missing_delivery_history_is_never_adopted(setup, tmp_path, fault):
    s = setup
    with s["make"](create=True):
        pass
    p = s["directory"] / "delivery.json"
    if fault == "missing":
        p.unlink()
    elif fault == "symlink":
        other = tmp_path / "old"
        p.rename(other)
        p.symlink_to(other)
    elif fault == "hardlink":
        os.link(p, tmp_path / "alias")
    elif fault == "foreign":
        value = json.loads(p.read_bytes())
        value["binding"]["action_id"] = "00000000-0000-4000-8000-000000000000"
        p.write_text(json.dumps(value))
    elif fault == "extra":
        (s["directory"] / "copy").write_text("{}")
    else:
        p.chmod(0o644)
    before = {x.name: x.read_bytes() for x in s["directory"].iterdir() if x.is_file()}
    with pytest.raises((Rejected, FileNotFoundError)):
        s["make"]().__enter__()
    assert {x.name: x.read_bytes() for x in s["directory"].iterdir() if x.is_file()} == before


def test_second_context_refuses_held_delivery_lock(setup):
    with setup["make"](create=True):
        with pytest.raises(Rejected, match="busy"):
            setup["make"]().__enter__()


def test_existing_secret_is_not_overwritten(setup):
    s = setup
    with s["make"](create=True) as d:
        grant = prepare(s, d)
        value = gh(s)
        value["secrets"] = [
            {"name": f"IDP_HOLDER_{checksum(d.binding)}_{grant['nonce'].replace('-', '')}".upper()}
        ]
        s["path"].write_text(json.dumps(value))
        with pytest.raises(Rejected, match="secret_exists"):
            d.install_secret()
    assert gh(s)["secret_writes"] == 0


def test_partial_initial_save_is_preserved_without_reset(setup, monkeypatch):
    s = setup
    original = delivery.durable_save

    def failed(path, value):
        original(path, value)
        raise TimeoutError("private-diagnostic")

    monkeypatch.setattr(delivery, "durable_save", failed)
    with pytest.raises(TimeoutError):
        s["make"](create=True).__enter__()
    before = (s["directory"] / "delivery.json").read_bytes()
    monkeypatch.setattr(delivery, "durable_save", original)
    with pytest.raises(Rejected):
        s["make"](create=True).__enter__()
    with s["make"]():
        pass
    assert (s["directory"] / "delivery.json").read_bytes() == before


def test_returned_but_invalid_dispatch_cannot_authorize_publication_after_reopen(setup):
    s = setup
    with s["make"](create=True) as d:
        prepare(s, d)
        d.install_secret()
        mode(s, "bad_urls")
        with pytest.raises(Rejected):
            d.dispatch()
    mode(s, None)
    with s["make"]() as d:
        with s["b"]["make"](create=True) as operator:
            grant = d.grant()
            pair = prepare_mailboxes(
                d.binding,
                grant["bucket"],
                grant["owner"],
                operator.guard,
                s["sdk"],
                clock=s["b"]["catalog"].clock,
            )
            with pytest.raises(Rejected):
                d.publish(operator, pair.holder)
    assert not s["sent"]


def test_returned_secret_ack_without_a_fresh_guard_cannot_dispatch_after_reopen(setup, monkeypatch):
    s = setup
    original = s["github"].install_secret

    def accepted(*args):
        result = original(*args)
        s["b"]["value"]["writer_observations"] = 1
        return result

    monkeypatch.setattr(s["github"], "install_secret", accepted)
    with s["make"](create=True) as d:
        prepare(s, d)
        with pytest.raises(Rejected):
            d.install_secret()
        assert d._read()["steps"]["secret"]["state"] == "returned"
    s["b"]["value"]["writer_observations"] = 0
    with s["make"]() as d:
        with pytest.raises(Rejected):
            d.dispatch()
    assert gh(s)["dispatches"] == 0


def test_source_drift_prevents_secret_installation(setup):
    s = setup
    with s["make"](create=True) as d:
        prepare(s, d)
        value = gh(s)
        value["source"] = "f" * 40
        s["path"].write_text(json.dumps(value))
        with pytest.raises(Rejected, match="main_changed"):
            d.install_secret()
    assert gh(s)["secret_writes"] == 0


def test_retrying_sdk_configuration_refuses_before_any_local_or_remote_write(setup):
    s = setup
    s["sdk"].meta.config.retries["total_max_attempts"] = 2
    with pytest.raises(Rejected, match="single_attempt"):
        s["make"](create=True)
    assert not list(s["directory"].iterdir()) and not gh(s)["calls"]


def test_changed_reviewed_cli_refuses_before_receiving_private_stdin(setup):
    s = setup
    with s["make"](create=True) as d:
        prepare(s, d)
        s["tool"].write_text(s["tool"].read_text() + "\n# changed\n")
        with pytest.raises(Rejected):
            d.install_secret()
    assert gh(s)["secret_writes"] == 0


def test_changed_repository_owner_refuses_before_grant_preparation(setup):
    s = setup
    mode(s, "foreign_repo")
    with pytest.raises(Rejected, match="repository_changed"):
        s["make"](create=True).__enter__()
    assert not (s["directory"] / "delivery.json").exists() and gh(s)["secret_writes"] == 0


@pytest.mark.parametrize("fault", ["verification", "proxy", "keylog"])
def test_unsafe_s3_transport_refuses_before_grant_or_delivery_files(setup, tmp_path, fault):
    s = setup
    if fault == "verification":
        s["sdk"]._endpoint.http_session._verify = False
    elif fault == "proxy":
        s["sdk"].meta.config.proxies["https"] = "http://127.0.0.1:9"
    else:
        s["sdk"]._endpoint.http_session._manager.connection_pool_kw["ssl_context"].keylog_filename = str(
            tmp_path / "unused-keylog"
        )
    with pytest.raises(Rejected, match="single_attempt"):
        s["make"](create=True)
    assert not list(s["directory"].iterdir()) and not gh(s)["calls"]
