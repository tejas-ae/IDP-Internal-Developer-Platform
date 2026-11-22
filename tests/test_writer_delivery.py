# ruff: noqa: F401, F811
"""Actual private journals/CLI subprocess and SDK serialization; all services simulated."""

import base64
import hashlib
import json
import os
import stat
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
from test_holder_creation import pod_case
from test_holder_creation import setup as creation_case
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
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery
from platform_core.writer_exchange import _canonical
from platform_core.writer_kubernetes import OriginalKubernetesClient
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
elif '/actions/runs/' in path and path.rsplit('/',1)[-1].isdigit():
    rid=int(path.rsplit('/',1)[-1]);assert 123<=rid<=122+s['dispatches']
    result={{'id':rid,'run_attempt':s.get('old_attempt',1) if rid==123 else s.get('prior_attempt',1),'status':s.get('prior_status','completed') if rid!=123 else 'completed','conclusion':s.get('old_conclusion','failure') if rid==123 else s.get('prior_conclusion','failure'),'head_sha':s['source'],'head_branch':'main','event':'workflow_dispatch','path':'.github/workflows/writer-probes.yml'}}
elif path.endswith('/dispatches'):
    s['dispatches']+=1
    assert json.loads(raw)['return_run_details'] is True
    if s['mode']=='dispatch_lost':
        save();sys.exit(2)
    rid=s.get('reply_id',123 if s['mode']=='same_old_run' else 122+s['dispatches'])
    result={{'workflow_run_id':rid,'run_url':'https://api.github.com/repos/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/'+str(rid),'html_url':'https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/'+str(rid)}}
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


@pytest.fixture
def recovery_setup(setup, creation_case, monkeypatch):
    s, c = setup, creation_case
    assert s["b"]["selection"] is c["selection"]
    with c["creation"](create=True) as creation:
        body = creation.prepare_pod()
        creation.dispatch("pod", body)
        creation.claim_send("pod", body)
        creation.acknowledge("pod", body, c["pod"])
        c["select"]()
        with s["make"](create=True) as parent:
            ready(s, parent)
        path = s["directory"] / "delivery.json"
        row = json.loads(path.read_bytes())
        # Simulate the prior run's expired signed grant before selecting its pin.
        old_time = s["b"]["catalog"].clock().replace(microsecond=0) - timedelta(seconds=900)
        monkeypatch.setattr(
            botocore.auth,
            "get_current_datetime",
            lambda remove_tzinfo=True: old_time.replace(tzinfo=None) if remove_tzinfo else old_time,
        )
        key = f"holder-bootstrap/{checksum(creation.binding)}/{row['nonce']}/publisher.json"
        row["grant"].update(
            created_at=old_time.isoformat(),
            expires_at=(old_time + timedelta(seconds=600)).isoformat(),
            url=s["sdk"].generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": row["scope"]["bucket"],
                    "Key": key,
                    "ExpectedBucketOwner": row["scope"]["owner"],
                },
                ExpiresIn=600,
                HttpMethod="GET",
            ),
        )
        durable_save(path, row)
        monkeypatch.setattr(
            botocore.auth,
            "get_current_datetime",
            lambda remove_tzinfo=True: (
                s["b"]["catalog"].clock().replace(tzinfo=None) if remove_tzinfo else s["b"]["catalog"].clock()
            ),
        )
        raw = path.read_bytes()
        directory = c["selection"].root / ".local/cloud/writer-delivery-recovery" / checksum(creation.binding)
        directory.mkdir(parents=True, mode=0o700)

        def make(**kw):
            return RecoveredPublisherDelivery(
                c["selection"],
                s["b"]["catalog"],
                s["github"],
                s["sdk"],
                row["scope"]["bucket"],
                row["scope"]["owner"],
                s["source"],
                s["endpoint"],
                s["certificates"]["ca"],
                original_creation=creation,
                parent_sha256=kw.pop("parent_sha256", hashlib.sha256(raw).hexdigest()),
                **kw,
            )

        s.update(recovery=make, parent_bytes=raw, recovery_directory=directory, creation=creation)
        yield s


def test_recovery_retains_parent_and_records_a_distinct_grant_and_dispatch(recovery_setup):
    s = recovery_setup
    with s["recovery"](create=True) as child:
        grant = ready(s, child)
        row = child._read()
        assert row["steps"]["dispatch"]["response"]["workflow_run_id"] == 124
        assert row["nonce"] != json.loads(s["parent_bytes"])["nonce"]
        assert row["scope"]["recovery_parent_sha256"] == hashlib.sha256(s["parent_bytes"]).hexdigest()
        assert grant.remaining() > 30
    assert (s["directory"] / "delivery.json").read_bytes() == s["parent_bytes"]
    assert gh(s)["dispatches"] == gh(s)["secret_writes"] == 2
    with s["recovery"]() as child:
        with pytest.raises(Rejected, match="no_resend"):
            child.dispatch()
    assert gh(s)["dispatches"] == 2


@pytest.mark.parametrize(
    "fault", ["success", "rerun", "operator_history", "secret_attempt", "parent_changed"]
)
def test_recovery_refuses_unsafe_parent_or_prior_progress(recovery_setup, fault):
    s = recovery_setup
    if fault in {"success", "rerun"}:
        data = gh(s)
        data["old_conclusion" if fault == "success" else "old_attempt"] = (
            "success" if fault == "success" else 2
        )
        s["path"].write_text(json.dumps(data))
    elif fault == "operator_history":
        (s["b"]["directory"] / "acquisitions.json").write_text("{}")
    elif fault == "secret_attempt":
        # Even an uncompleted original configuration slot blocks a fresh attempt.
        original = s["creation"]._read

        def changed():
            row = original()
            row["slots"]["secret"] = {"state": "partial"}
            return row

        s["creation"]._read = changed
    else:
        (s["directory"] / "delivery.json").write_bytes(s["parent_bytes"] + b" ")
    before = gh(s)["dispatches"]
    with pytest.raises((Rejected, ValueError)):
        with s["recovery"](create=True):
            pass
    assert gh(s)["dispatches"] == before


def test_recovery_rejects_a_replayed_parent_run_reply_without_resend(recovery_setup):
    s = recovery_setup
    mode(s, "same_old_run")
    with s["recovery"](create=True) as child:
        prepare(s, child)
        child.install_secret()
        with pytest.raises(Rejected, match="unresolved_no_resend"):
            child.dispatch()
        row = child._read()
        assert row["steps"]["dispatch"]["state"] == "returned"
        assert row["steps"]["dispatch"]["response"]["workflow_run_id"] == 123
        with pytest.raises(Rejected):
            child.dispatch()
    assert gh(s)["dispatches"] == 2


def test_recovery_keeps_the_parent_lock_until_close(recovery_setup):
    import fcntl

    s = recovery_setup
    with s["recovery"](create=True):
        with (s["directory"] / "delivery.lock").open("r+b") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert (s["directory"] / "delivery.json").read_bytes() == s["parent_bytes"]


@pytest.mark.parametrize("fault", ["publish_intent", "uncertain_dispatch", "nonce", "unexpired"])
def test_recovery_rejects_invalid_history_even_with_its_reviewed_hash(recovery_setup, fault):
    s = recovery_setup
    path = s["directory"] / "delivery.json"
    row = json.loads(path.read_bytes())
    if fault == "publish_intent":
        row["steps"]["publish"] = {"state": "dispatched"}
    elif fault == "uncertain_dispatch":
        row["steps"]["dispatch"]["state"] = "dispatched"
    elif fault == "nonce":
        from uuid import uuid4

        row["nonce"] = str(uuid4())
    else:
        now = s["b"]["catalog"].clock().replace(microsecond=0)
        key = f"holder-bootstrap/{checksum(s['creation'].binding)}/{row['nonce']}/publisher.json"
        row["grant"].update(
            created_at=now.isoformat(),
            expires_at=(now + timedelta(seconds=600)).isoformat(),
            url=s["sdk"].generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": row["scope"]["bucket"],
                    "Key": key,
                    "ExpectedBucketOwner": row["scope"]["owner"],
                },
                ExpiresIn=600,
                HttpMethod="GET",
            ),
        )
    durable_save(path, row)
    before = gh(s)["dispatches"]
    with pytest.raises(Rejected, match="preprofile_parent_required"):
        with s["recovery"](create=True, parent_sha256=hashlib.sha256(path.read_bytes()).hexdigest()):
            pass
    assert gh(s)["dispatches"] == before


@pytest.mark.parametrize("expire", [False, True])
def test_recovery_publishes_only_for_the_new_job_with_original_operator(recovery_setup, monkeypatch, expire):
    from dataclasses import replace

    import httpx
    from test_writer_pod import running

    from platform_core.writer_attach import PodStdioHoldingReader
    from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline
    from platform_core.writer_context import GithubHoldingReader

    s = recovery_setup
    b = s["b"]
    with s["recovery"](create=True) as child:
        ready(s, child)
        b["a"]["contexts"]["publisher"]["run_id"] = "124"
        github = b["s"]["gh"]
        github.run["id"] = github.attempt["id"] = 124
        github.job["run_id"] = 124
        selected = deepcopy(b["source"].publisher_holder.selected)
        selected["context"]["run_id"] = "124"
        publisher = GithubHoldingReader(
            child.binding, selected, github, b["catalog"].guard, clock=b["catalog"].clock
        )
        # Only the test's provider observation changes; no real holder starts.
        objects = b["s"]["objects"]
        running({"pod": objects["pod"]})
        plan = s["creation"].active_plan()
        paths = {
            "namespace": f"/api/v1/namespaces/{plan.namespace}",
            "service_account": f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform",
            "pod": f"/api/v1/namespaces/{plan.namespace}/pods/{plan.name}",
        }

        def read(request):
            assert request.method == "GET"
            key = next(k for k, v in paths.items() if v == request.url.path)
            return httpx.Response(200, json=deepcopy(objects[key]))

        client = test_writer_probe_credentials.ORIGINAL_CLIENT(
            base_url="https://eks.invalid", transport=httpx.MockTransport(read)
        )
        runner = PodStdioHoldingReader(
            child.binding,
            s["creation"].active_plan().selected,
            client,
            b["catalog"].guard,
            clock=b["catalog"].clock,
        )
        sources = replace(b["source"], publisher_holder=publisher, runner_holder=runner)
        with delivery.OriginalWriterOperator(b["selection"], b["catalog"], sources, create=True) as op:
            pair = prepare_mailboxes(
                child.binding,
                child.scope["bucket"],
                child.scope["owner"],
                op.guard,
                s["sdk"],
                clock=b["catalog"].clock,
            )
            tick = [0.0]
            budget = PublisherBootstrapDeadline(
                publisher.scope,
                b["catalog"].clock().isoformat(),
                b["catalog"].clock,
                monotonic=lambda: tick[0],
            )
            if expire:
                register = s["sdk"].meta.events.register_first

                def delayed(event, handler, **kwargs):
                    assert event == "before-send.s3.PutObject"

                    def expire_at_send(request, **event_data):
                        tick[0] = 120.0
                        return handler(request, **event_data)

                    return register(event, expire_at_send, **kwargs)

                monkeypatch.setattr(s["sdk"].meta.events, "register_first", delayed)
                before = list(s["sent"])
                with pytest.raises(Rejected, match="unresolved_no_resend"):
                    child.publish(op, pair.holder, preparation_budget=budget)
                assert s["sent"] == before
                assert child._read()["steps"]["publish"]["state"] == "dispatched"
            else:
                assert child.publish(op, pair.holder, preparation_budget=budget)["VersionId"] == "version-1"
                assert s["payload"]["profile"]["context"]["run_id"] == "124"
    assert (s["directory"] / "delivery.json").read_bytes() == s["parent_bytes"]


def expire_simulated_grant(s, path, monkeypatch):
    """Arrange an expired simulated history before selecting its immutable hash."""
    row = json.loads(path.read_bytes())
    now = s["b"]["catalog"].clock()
    earlier = now.replace(microsecond=0) - timedelta(seconds=900)
    monkeypatch.setattr(
        botocore.auth,
        "get_current_datetime",
        lambda remove_tzinfo=True: earlier.replace(tzinfo=None) if remove_tzinfo else earlier,
    )
    key = f"holder-bootstrap/{checksum(s['creation'].binding)}/{row['nonce']}/publisher.json"
    row["grant"].update(
        created_at=earlier.isoformat(),
        expires_at=(earlier + timedelta(seconds=600)).isoformat(),
        url=s["sdk"].generate_presigned_url(
            "get_object",
            Params={
                "Bucket": row["scope"]["bucket"],
                "Key": key,
                "ExpectedBucketOwner": row["scope"]["owner"],
            },
            ExpiresIn=600,
            HttpMethod="GET",
        ),
    )
    durable_save(path, row)
    monkeypatch.setattr(
        botocore.auth,
        "get_current_datetime",
        lambda remove_tzinfo=True: now.replace(tzinfo=None) if remove_tzinfo else now,
    )
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def continuation_setup(recovery_setup, monkeypatch):
    s = recovery_setup
    with s["recovery"](create=True) as prior:
        ready(s, prior)
    path = s["recovery_directory"] / "delivery.json"
    s["current_prior_grant"] = json.loads(path.read_bytes())["grant"]
    previous = expire_simulated_grant(s, path, monkeypatch)
    directory = (
        s["b"]["selection"].root
        / ".local/cloud/writer-delivery-continuations"
        / checksum(s["creation"].binding)
        / previous
    )
    directory.mkdir(parents=True, mode=0o700)
    s.update(chain=(previous,), prior_path=path, prior_bytes=path.read_bytes(), next_directory=directory)
    return s


def test_continuation_preserves_both_parents_and_records_a_distinct_job(continuation_setup):
    s = continuation_setup
    with s["recovery"](create=True, recovery_chain=s["chain"]) as child:
        ready(s, child)
        row = child._read()
        assert child.directory == s["next_directory"]
        assert row["scope"]["recovery_parent_sha256"] == s["chain"][-1]
        assert row["steps"]["dispatch"]["response"]["workflow_run_id"] == 125
        assert row["nonce"] not in {
            json.loads(s["prior_bytes"])["nonce"],
            json.loads(s["parent_bytes"])["nonce"],
        }
    assert s["prior_path"].read_bytes() == s["prior_bytes"]
    assert (s["directory"] / "delivery.json").read_bytes() == s["parent_bytes"]
    with s["recovery"](recovery_chain=s["chain"]) as child:
        with pytest.raises(Rejected, match="no_resend"):
            child.dispatch()
    assert gh(s)["dispatches"] == 3


def test_continuation_holds_all_ancestor_locks_until_close(continuation_setup):
    import fcntl

    s = continuation_setup
    with s["recovery"](create=True, recovery_chain=s["chain"]):
        for folder in (s["directory"], s["recovery_directory"]):
            with (folder / "delivery.lock").open("r+b") as handle:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    for folder in (s["directory"], s["recovery_directory"]):
        with (folder / "delivery.lock").open("r+b") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


@pytest.mark.parametrize(
    "fault", ["success", "rerun", "running", "changed_pin", "operator_history", "secret_attempt"]
)
def test_continuation_rejects_unsafe_prior_run_or_progress(continuation_setup, fault):
    s = continuation_setup
    if fault in {"success", "rerun", "running"}:
        d = gh(s)
        d[{"success": "prior_conclusion", "rerun": "prior_attempt", "running": "prior_status"}[fault]] = {
            "success": "success",
            "rerun": 2,
            "running": "in_progress",
        }[fault]
        s["path"].write_text(json.dumps(d))
    elif fault == "changed_pin":
        s["prior_path"].write_bytes(s["prior_bytes"] + b" ")
    elif fault == "operator_history":
        (s["b"]["directory"] / "acquisitions.json").write_text("{}")
    else:
        original = s["creation"]._read

        def progressed():
            row = original()
            row["slots"]["secret"] = {"state": "partial"}
            return row

        s["creation"]._read = progressed
    before = gh(s)["dispatches"]
    with pytest.raises((Rejected, ValueError)):
        with s["recovery"](create=True, recovery_chain=s["chain"]):
            pass
    assert gh(s)["dispatches"] == before


@pytest.mark.parametrize("fault", ["lineage", "published", "uncertain", "duplicate_run", "unexpired"])
def test_continuation_rejects_invalid_prior_even_when_its_hash_is_reviewed(continuation_setup, fault):
    s = continuation_setup
    row = json.loads(s["prior_path"].read_bytes())
    if fault == "lineage":
        row["scope"]["recovery_parent_sha256"] = "f" * 64
    elif fault == "published":
        row["steps"]["publish"] = {"state": "dispatched"}
    elif fault == "uncertain":
        row["steps"]["dispatch"]["state"] = "dispatched"
    elif fault == "duplicate_run":
        row["steps"]["dispatch"]["response"]["workflow_run_id"] = 123
    else:
        # Use the original correctly signed current grant, retained from the first child.
        row["grant"] = s["current_prior_grant"]
    durable_save(s["prior_path"], row)
    h = hashlib.sha256(s["prior_path"].read_bytes()).hexdigest()
    directory = s["next_directory"].parent / h
    directory.mkdir(mode=0o700)
    before = gh(s)["dispatches"]
    with pytest.raises(Rejected):
        with s["recovery"](create=True, recovery_chain=(h,)):
            pass
    assert gh(s)["dispatches"] == before


@pytest.mark.parametrize("reply", [123, 124])
def test_continuation_retains_a_reused_ancestor_reply_without_resend(continuation_setup, reply):
    s = continuation_setup
    d = gh(s)
    d["reply_id"] = reply
    s["path"].write_text(json.dumps(d))
    with s["recovery"](create=True, recovery_chain=s["chain"]) as child:
        prepare(s, child)
        child.install_secret()
        with pytest.raises(Rejected, match="unresolved_no_resend"):
            child.dispatch()
        row = child._read()
        assert (
            row["steps"]["dispatch"]["state"] == "returned"
            and row["steps"]["dispatch"]["response"]["workflow_run_id"] == reply
        )
        with pytest.raises(Rejected):
            child.dispatch()
    assert gh(s)["dispatches"] == 3


@pytest.mark.parametrize("chain", [[], ("f" * 64,) * 2, ("invalid",), ("f" * 64,) * 9])
def test_continuation_refuses_invalid_chain_selection(continuation_setup, chain):
    s = continuation_setup
    before = gh(s)["dispatches"]
    with pytest.raises(Rejected, match="chain_selection"):
        s["recovery"](create=True, recovery_chain=chain)
    assert gh(s)["dispatches"] == before


def test_continuation_extends_a_second_failed_child_without_moving_history(continuation_setup, monkeypatch):
    s = continuation_setup
    with s["recovery"](create=True, recovery_chain=s["chain"]) as child:
        ready(s, child)
    path = s["next_directory"] / "delivery.json"
    next_hash = expire_simulated_grant(s, path, monkeypatch)
    previous = path.read_bytes()
    directory = s["next_directory"].parent / next_hash
    directory.mkdir(mode=0o700)
    with s["recovery"](create=True, recovery_chain=(*s["chain"], next_hash)) as child:
        ready(s, child)
        assert child._read()["steps"]["dispatch"]["response"]["workflow_run_id"] == 126
        assert child.directory == directory
    assert (
        path.read_bytes() == previous
        and s["prior_path"].read_bytes() == s["prior_bytes"]
        and (s["directory"] / "delivery.json").read_bytes() == s["parent_bytes"]
    )


def test_continuation_parent_inspection_never_creates_a_child(continuation_setup):
    s = continuation_setup
    s["next_directory"].rmdir()
    before = gh(s)["dispatches"]
    candidate = s["recovery"](create=True, recovery_chain=s["chain"])
    report = candidate.inspect_parents()
    assert report["directory"] == s["next_directory"] and not s["next_directory"].exists()
    assert report["parents"] == [
        {"sha256": hashlib.sha256(s["parent_bytes"]).hexdigest(), "run_id": 123},
        {"sha256": s["chain"][0], "run_id": 124},
    ]
    assert gh(s)["dispatches"] == before
    assert (s["directory"] / "delivery.json").read_bytes() == s["parent_bytes"] and s[
        "prior_path"
    ].read_bytes() == s["prior_bytes"]
    with pytest.raises(Rejected, match="inspection_once"):
        candidate.inspect_parents()


def test_continuation_parent_inspection_applies_original_configuration_gate(continuation_setup):
    s = continuation_setup
    original = s["creation"]._read

    def progressed():
        row = original()
        row["slots"]["secret"] = {"state": "partial"}
        return row

    s["creation"]._read = progressed
    with pytest.raises(Rejected, match="unstarted_original_required"):
        s["recovery"](create=True, recovery_chain=s["chain"]).inspect_parents()
    assert not list(s["next_directory"].iterdir()) and gh(s)["dispatches"] == 2


@pytest.mark.parametrize("fault", ["bytes", "inventory", "lock_replacement"])
def test_continuation_rechecks_ancestor_files_before_delivery(continuation_setup, fault):
    s = continuation_setup
    with s["recovery"](create=True, recovery_chain=s["chain"]) as child:
        if fault == "bytes":
            s["prior_path"].write_bytes(s["prior_bytes"] + b" ")
        elif fault == "inventory":
            (s["recovery_directory"] / "unexpected.json").write_text("{}")
        else:
            lock = s["recovery_directory"] / "delivery.lock"
            lock.unlink()
            lock.write_bytes(b"")
            lock.chmod(0o600)
        with pytest.raises(Rejected):
            child.prepare_grant()
    assert gh(s)["dispatches"] == gh(s)["secret_writes"] == 2


def test_continuation_busy_ancestor_releases_earlier_locks(continuation_setup):
    import fcntl

    s = continuation_setup
    with (s["recovery_directory"] / "delivery.lock").open("r+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected, match="parent_busy"):
            with s["recovery"](create=True, recovery_chain=s["chain"]):
                pass
    with (s["directory"] / "delivery.lock").open("r+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert not list(s["next_directory"].iterdir()) and gh(s)["dispatches"] == 2


@pytest.fixture
def unissued_setup(continuation_setup):
    from platform_core.writer_unissued_delivery import UnissuedPublisherDelivery

    s = continuation_setup
    with s["recovery"](create=True, recovery_chain=s["chain"]) as unused:
        assert unused._read()["grant"] is None and unused._read()["steps"] == {}
    unused_path = s["next_directory"] / "delivery.json"
    raw = unused_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    new_directory = (
        s["creation"].selection.root
        / ".local/cloud/writer-delivery-unissued-successors"
        / checksum(s["creation"].binding)
        / digest
    )
    new_directory.mkdir(parents=True, mode=0o700)

    def make(**kw):
        original = s["recovery"](recovery_chain=s["chain"])
        return UnissuedPublisherDelivery(
            original.selection,
            original.catalog,
            original.github,
            original.s3,
            original.scope["bucket"],
            original.scope["owner"],
            original.scope["source"],
            original.scope["endpoint"],
            original.scope["ca_pem"],
            original_creation=original.creation,
            parent_sha256=original.parent.digest,
            recovery_chain=original.recovery_chain,
            unissued_sha256=kw.pop("unissued_sha256", digest),
            **kw,
        )

    s.update(unissued=make, unused_path=unused_path, unused_bytes=raw, unissued_directory=new_directory)
    return s


def test_unissued_branch_preserves_unused_attempt_without_a_phantom_run(unissued_setup):
    s = unissued_setup
    before = gh(s)
    with s["unissued"](create=True) as child:
        assert child.directory == s["unissued_directory"]
        assert child._read()["nonce"] != json.loads(s["unused_bytes"])["nonce"]
        assert (
            child._read()["scope"]["unissued_parent_sha256"] == hashlib.sha256(s["unused_bytes"]).hexdigest()
        )
        ready(s, child)
    assert s["unused_path"].read_bytes() == s["unused_bytes"]
    assert gh(s)["secret_writes"] == before["secret_writes"] + 1
    assert gh(s)["dispatches"] == before["dispatches"] + 1
    with s["unissued"]() as child, pytest.raises(Rejected, match="no_resend"):
        child.dispatch()


@pytest.mark.parametrize("fault", ["grant", "secret", "dispatch", "binding", "parent"])
def test_unissued_branch_refuses_any_prior_progress_or_foreign_binding(unissued_setup, fault):
    s = unissued_setup
    row = json.loads(s["unused_bytes"])
    if fault == "grant":
        row["grant"] = {"prepared": True}
    elif fault in {"secret", "dispatch"}:
        row["steps"][fault] = {"state": "dispatched", "request_sha256": "a" * 64}
    elif fault == "binding":
        row["binding"] = {"foreign": True}
    else:
        row["scope"]["recovery_parent_sha256"] = "f" * 64
    durable_save(s["unused_path"], row)
    digest = hashlib.sha256(s["unused_path"].read_bytes()).hexdigest()
    before = gh(s)
    with pytest.raises(Rejected, match="publisher_unissued_empty_attempt_required"):
        with s["unissued"](create=True, unissued_sha256=digest):
            pass
    assert gh(s)["dispatches"] == before["dispatches"] and gh(s)["secret_writes"] == before["secret_writes"]


def test_unissued_branch_holds_unused_journal_lock_and_refuses_byte_drift(unissued_setup):
    import fcntl

    s = unissued_setup
    with s["unissued"](create=True) as child:
        with (s["unused_path"].parent / "delivery.lock").open("r+b") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        s["unused_path"].write_bytes(s["unused_bytes"] + b"\n")
        with pytest.raises(Rejected):
            child.prepare_grant()


@pytest.mark.parametrize("fault", [None, "insecure_namespace", "existing_leaf"])
def test_pending_controller_prepares_real_delivery_under_missing_private_parents(
    unissued_setup, tmp_path, monkeypatch, fault
):
    import importlib.util
    from contextlib import ExitStack
    from types import SimpleNamespace

    s = unissued_setup
    directory = s["unissued_directory"]
    directory.rmdir()
    directory.parent.rmdir()
    directory.parent.parent.rmdir()
    for key in ["IDP_WRITER_LEDGER", "IDP_RETAINED_RUNTIME", "IDP_VERIFIED_CODE"]:
        monkeypatch.setenv(key, str(tmp_path))
    source = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/pending-helper-window.py"
    )
    spec = importlib.util.spec_from_file_location("pending_delivery_directory_regression", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RUNTIME = s["creation"].selection.root
    report = s["unissued"](create=True).inspect_parents()
    operator = tmp_path / "empty-reviewed-coordinator"
    operator.mkdir(mode=0o700)
    candidate = {"operator_directory": str(operator)}
    monkeypatch.setattr(module, "retained_pending_inputs", lambda: candidate)

    def make(live, *, create, creation=None):
        assert create and creation is s["creation"]
        return s["unissued"](create=True)

    monkeypatch.setattr(module, "make_delivery", make)
    if fault == "insecure_namespace":
        directory.parent.parent.mkdir(mode=0o755)
        directory.parent.parent.chmod(0o755)
    elif fault == "existing_leaf":
        directory.mkdir(parents=True, mode=0o700)
        (directory / "keep-original.txt").write_text("original leaf is not reusable")
    before = gh(s)
    with ExitStack() as stack:
        live = {
            "scope": {"delivery_directory": str(directory), "failed_deliveries": report["parents"]},
            "creation": s["creation"],
            "pending_candidate": candidate,
            "stack": stack,
            "preparation": SimpleNamespace(directory=operator, unprogressed=lambda: None),
        }
        operations = module.NativeOperations(live, "a" * 40)
        if fault:
            with pytest.raises(AssertionError):
                operations.prepare_delivery()
            assert "delivery" not in live
        else:
            operations.prepare_delivery()
            assert live["delivery"].directory == directory
            assert live["delivery"]._read()["grant"] is None and live["delivery"]._read()["steps"] == {}
            assert all(
                stat.S_IMODE(p.stat().st_mode) == 0o700
                for p in [directory.parent.parent, directory.parent, directory]
            )
    assert s["unused_path"].read_bytes() == s["unused_bytes"]
    assert gh(s)["secret_writes"] == before["secret_writes"] and gh(s)["dispatches"] == before["dispatches"]
    if fault == "existing_leaf":
        assert (directory / "keep-original.txt").read_text() == "original leaf is not reusable"
    assert not list(operator.iterdir())
