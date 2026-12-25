# ruff: noqa: F401, F811
"""Actual private files/CLI processes; AWS replies and original catalog simulated."""

import hashlib
import json
import os
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_runner_fence import fence_case
from test_writer_connections import ACCOUNT, ARN, KEY, SECRET
from test_writer_pod import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import policies
from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_connections import RetainedAwsIdentity
from platform_core.writer_sources import OriginalWriterResources, WriterResourceFailure


@pytest.fixture
def wired(bootstrap_case, tmp_path, monkeypatch):
    b = bootstrap_case
    b["catalog"].clock = lambda: datetime.now(UTC)
    home = tmp_path / "identity-home"
    (home / ".aws").mkdir(parents=True, mode=0o700)
    monkeypatch.setattr(Path, "home", classmethod(lambda _: home))
    monkeypatch.delenv("AWS_SHARED_CREDENTIALS_FILE", raising=False)
    credentials = home / ".aws/credentials"
    credentials.write_text(f"[original]\naws_access_key_id={KEY}\naws_secret_access_key={SECRET}\n")
    credentials.chmod(0o600)
    private = b["selection"].root / ".local/cloud"
    _, api, _, _, state, backend, _, _ = fence_case(b["catalog"].binding, b["b"]["catalog"])
    state["terraform_version"], state["lineage"] = "1.15.8", "11111111-1111-4111-8111-111111111111"
    context = {
        "account_id": ACCOUNT,
        "principal_arn": ARN,
        "principal_type": "user",
        "profile": "original",
        "region": "us-east-1",
    }
    foundation = {"account_id": ACCOUNT, "region": "us-east-1", "state_bucket_name": backend["bucket"]}
    for name, value in (("context.json", context), ("bootstrap.tfvars.json", foundation)):
        p = private / name
        p.write_text(json.dumps(value))
        p.chmod(0o600)
    identity = RetainedAwsIdentity(b["selection"])
    publisher = deepcopy(b["b"]["p_api"].value)
    runner = deepcopy(api.value)
    roles = {v["role"]["name"]: v["role"] for v in (publisher, runner)}
    for role in roles.values():
        role.setdefault("path", "/")
        role.setdefault("created_at", "2026-10-16T00:00:00Z")
        role.setdefault("max_session", 3600)
        role.setdefault("boundary", None)
        role.setdefault("managed_policies", {})
    model = {
        "roles": roles,
        "repository": publisher["repository"],
        "repository_policy": None,
        "state": state,
        "associations": b["b"]["runner"].association_reader(),
        "requests": [],
        "writes": [],
        "fault": None,
    }
    path = tmp_path / "aws-replies.json"
    path.write_text(json.dumps(model))
    path.chmod(0o600)
    tool = tmp_path / "aws-source"
    tool.write_text(f"""#!{sys.executable}
import fcntl,hashlib,json,os,stat,sys
from pathlib import Path
# Several questions arrive at once, and each one reads and rewrites the same file.
turn=open(__file__);fcntl.flock(turn,fcntl.LOCK_EX)
p=Path({str(path)!r});s=json.loads(p.read_bytes())
argv=sys.argv[1:];args=argv[argv.index('--no-cli-auto-prompt')+1:];service,op=args[:2]
options={{args[i]:args[i+1] for i in range(2,len(args)-1) if args[i].startswith('--') and args[i]!='--no-paginate'}}
s['requests'].append({{'argv':argv,'env_names':sorted(os.environ),'identity_matches':os.environ.get('AWS_ACCESS_KEY_ID')=={KEY!r} and os.environ.get('AWS_SECRET_ACCESS_KEY')=={SECRET!r}}})
def finish(value=None,error=None):
 p.write_text(json.dumps(s))
 if error:
  print('An error occurred ('+error+') when calling the operation: private diagnostic '+{SECRET!r},file=sys.stderr);sys.exit(254)
 print(json.dumps(value or {{}}));sys.exit(0)
if s['fault']=='denied':finish(error='AccessDenied')
if service=='sts':finish({{'Account':{ACCOUNT!r},'Arn':{ARN!r}}})
if service=='iam':
 name=options.get('--role-name');r=s['roles'].get(name)
 if op=='get-role':
  v={{'RoleName':name,'Arn':r['arn'],'RoleId':r['id'],'CreateDate':r['created_at'],'Path':r['path'],'AssumeRolePolicyDocument':r['trust'],'MaxSessionDuration':r['max_session']}}
  if r['boundary']:v['PermissionsBoundary']=r['boundary']
  finish({{'Role':v}})
 if op=='list-role-policies':finish({{'PolicyNames':list(r['inline'])}})
 if op=='get-role-policy':finish({{'PolicyDocument':r['inline'][options['--policy-name']]}})
 if op=='list-attached-role-policies':finish({{'AttachedPolicies':r['attached']}})
 if op=='list-role-tags':finish({{'Tags':[{{'Key':k,'Value':v}} for k,v in r['tags'].items()]}})
 if op in ('get-policy','get-policy-version'):
  m=next(v['managed_policies'][options['--policy-arn']] for v in s['roles'].values() if options['--policy-arn'] in v['managed_policies'])
  finish({{'Policy':{{'PolicyId':m['id'],'DefaultVersionId':m['version']}}}} if op=='get-policy' else {{'PolicyVersion':{{'VersionId':m['version'],'IsDefaultVersion':True,'Document':m['document']}}}})
 if op=='put-role-policy':
  r['inline'][options['--policy-name']]=json.loads(options['--policy-document']);s['writes'].append(op)
  finish(error='RequestTimeout' if s['fault']=='lost_write' else None)
if service=='ecr':
 r=s['repository']
 if op=='describe-repositories':finish({{'repositories':[{{'repositoryName':r['name'],'repositoryArn':r['arn'],'createdAt':r['created_at'],'imageTagMutability':r['mutability'],'encryptionConfiguration':r['encryption']}}]}})
 if op=='list-tags-for-resource':finish({{'tags':[{{'Key':k,'Value':v}} for k,v in r['tags'].items()]}})
 if op=='get-repository-policy':
  if s['repository_policy'] is None:finish(error='RepositoryPolicyNotFoundException')
  finish({{'policyText':json.dumps(s['repository_policy'])}})
 if op=='set-repository-policy':
  s['repository_policy']=json.loads(options['--policy-text']);s['writes'].append(op);finish()
if service=='eks':
 a=s['associations'];finish({{'associations':a['summaries_before']}} if op.startswith('list-') else {{'association':next(v for v in a['details_before'] if v['associationId']==options['--association-id'])}})
if service=='s3api':
 if options['--key'].endswith('.tflock') and s['fault']!='locked':finish(error='NoSuchKey')
 out=Path(args[-1]);assert stat.S_IMODE(out.stat().st_mode)==0o600
 raw=json.dumps(s['state']).encode();out.write_bytes(raw)
 finish({{'ContentLength':len(raw),'ServerSideEncryption':'AES256','ETag':'"'+hashlib.md5(raw).hexdigest()+'"','VersionId':None if s['fault']=='version' else 'current-version'}})
finish(error='UnexpectedOperation')
""")
    tool.chmod(0o700)
    resources = OriginalWriterResources(
        identity, b["catalog"], tool, hashlib.sha256(tool.read_bytes()).hexdigest()
    )
    return {
        "b": b,
        "identity": identity,
        "r": resources,
        "path": path,
        "tool": tool,
        "credentials": credentials,
    }


def model(s):
    return json.loads(s["path"].read_bytes())


def fault(s, name):
    value = model(s)
    value["fault"] = name
    s["path"].write_text(json.dumps(value))


def test_actual_cli_selects_owned_resources_and_current_state_without_writes(wired):
    s = wired
    before = set(s["b"]["directory"].iterdir())
    selected = s["r"].select()
    assert selected["runner"]["backend"] == s["r"].backend
    assert selected["runner"]["state_sha256"] == checksum(model(s)["state"])
    assert selected["publisher"]["repository"]["arn"] == s["r"].repository_arn
    assert set(s["b"]["directory"].iterdir()) == before == set()
    assert not model(s)["writes"]
    with pytest.raises(Rejected, match="already_selected"):
        s["r"].select()


def test_frozen_cli_ignores_ambient_provider_and_endpoint_configuration(wired, monkeypatch):
    s = wired
    for key in [
        "AWS_PROFILE",
        "AWS_ENDPOINT_URL",
        "AWS_DATA_PATH",
        "SSLKEYLOGFILE",
        "TF_CLI_ARGS",
        "HTTPS_PROXY",
    ]:
        monkeypatch.setenv(key, "foreign")
    s["r"].call(["sts", "get-caller-identity"])
    call = model(s)["requests"][-1]
    assert call["identity_matches"]
    assert not set(call["env_names"]) & {
        "AWS_PROFILE",
        "AWS_ENDPOINT_URL",
        "AWS_DATA_PATH",
        "SSLKEYLOGFILE",
        "HTTPS_PROXY",
    }
    assert call["argv"][call["argv"].index("--endpoint-url") + 1] == "https://sts.us-east-1.amazonaws.com"


@pytest.mark.parametrize(
    "args",
    [
        ["sts", "assume-role"],
        ["ecr", "get-authorization-token"],
        ["iam", "get-role", "--role-name", "foreign"],
        ["iam", "delete-role", "--role-name", "foreign"],
        ["ecr", "describe-repositories", "--repository-names", "foreign"],
        ["eks", "list-pod-identity-associations", "--cluster-name", "foreign", "--max-results", "100"],
        ["sts", "get-caller-identity", "--endpoint-url", "https://foreign.invalid"],
        ["sts", "get-caller-identity", "--region", "us-west-2"],
        ["s3api", "get-object", "--bucket", "foreign"],
        ["iam", "get-policy", "--policy-arn", "arn:aws:iam::111122223333:policy/not-observed"],
    ],
)
def test_other_resources_credentials_and_commands_refuse_before_launch(wired, args):
    with pytest.raises(Rejected):
        wired["r"].call(args)
    assert not model(wired)["requests"]


@pytest.mark.parametrize("kind", ["publisher", "repository", "runner"])
def test_policy_adapters_cannot_write_before_original_operator_binding(wired, kind):
    r = wired["r"]
    with pytest.raises(Rejected, match="unbound_policy_write"):
        if kind == "runner":
            r.runner_api.put(
                __import__("platform_core.runner_fence", fromlist=["runner_policy"]).runner_policy()
            )
        else:
            key = "identity" if kind == "publisher" else "repository"
            r.publisher_api.put(key, policies(r.repository_arn)[key])
    assert not model(wired)["requests"]


@pytest.mark.parametrize("change", ["credentials", "tool", "scope"])
def test_changed_original_inputs_stop_before_launch(wired, change):
    if change == "credentials":
        wired["credentials"].write_text(wired["credentials"].read_text() + "\n")
    elif change == "tool":
        wired["tool"].write_text(wired["tool"].read_text() + "\n")
    else:
        wired["r"].backend["bucket"] = "foreign"
    with pytest.raises(Rejected):
        wired["r"].call(["sts", "get-caller-identity"])
    assert not model(wired)["requests"]


def test_cloud_error_exposes_only_its_code_and_keeps_diagnostics_private(wired):
    fault(wired, "denied")
    with pytest.raises(WriterResourceFailure) as caught:
        wired["r"].call(["sts", "get-caller-identity"])
    assert caught.value.code == str(caught.value) == "AccessDenied"
    assert SECRET not in str(caught.value)


@pytest.mark.parametrize("name", ["locked", "version"])
def test_locked_or_unversioned_state_does_not_become_a_runner_selection(wired, name):
    fault(wired, name)
    with pytest.raises(Rejected):
        wired["r"].state.collect()
    assert not model(wired)["writes"]


def open_operator(s):
    r, b = s["r"], s["b"]
    r.select()
    original = b["source"]
    sources = r.sources(
        original.publisher_holder,
        original.runner_holder,
        original.publications,
        original.jobs,
        original.deployment_selection,
        original.deployment_reader,
    )
    return OriginalWriterOperator(b["selection"], b["catalog"], sources, create=True)


def test_original_operator_dispatches_each_exact_policy_through_frozen_identity(wired):
    s = wired
    with open_operator(s) as op:
        s["r"].bind(op)
        assert op.publisher.install("identity")
        assert op.publisher.install("repository")
        assert op.runner.install()
        assert op.publisher.install("identity") and op.runner.install()
    assert model(s)["writes"] == ["put-role-policy", "set-repository-policy", "put-role-policy"]


def test_lost_policy_reply_keeps_the_original_dispatch_and_refuses_resend(wired):
    s = wired
    with open_operator(s) as op:
        s["r"].bind(op)
        fault(s, "lost_write")
        with pytest.raises(WriterResourceFailure):
            op.publisher.install("identity")
        assert op.publisher.journal["steps"]["identity"]["state"] == "dispatched"
        fault(s, None)
        assert op.publisher.install("identity")
        assert model(s)["writes"] == ["put-role-policy"]


def test_bound_adapter_still_requires_the_original_durable_dispatch(wired):
    with open_operator(wired) as op:
        wired["r"].bind(op)
        with pytest.raises(Rejected, match="original_dispatch_required"):
            wired["r"].publisher_api.put("identity", policies(wired["r"].repository_arn)["identity"])
    assert not model(wired)["writes"]


@pytest.mark.parametrize(
    "change",
    ["publisher_identity", "repository_birth", "repository_tag", "runner_session", "association_reuse"],
)
def test_drifted_resource_cannot_become_an_original_selection(wired, change):
    s = wired
    value = model(s)
    if change == "publisher_identity":
        value["roles"][s["r"].roles["publisher"]]["id"] = "AROA" + "C" * 17
    elif change == "repository_birth":
        value["repository"]["created_at"] = "2026-10-17T00:00:00Z"
    elif change == "repository_tag":
        value["repository"]["tags"]["ServiceId"] = "other"
    elif change == "runner_session":
        value["roles"][s["r"].roles["runner"]]["max_session"] = 7200
    else:
        inventory = value["associations"]
        detail = deepcopy(inventory["details_before"][0])
        detail["associationId"] = "a-" + "b" * 17
        detail["associationArn"] = detail["associationArn"].rsplit("/", 1)[0] + "/" + detail["associationId"]
        summary = {key: detail[key] for key in inventory["summaries_before"][0]}
        inventory["summaries_before"].append(summary)
        inventory["details_before"].append(detail)
    s["path"].write_text(json.dumps(value))
    with pytest.raises(Rejected):
        s["r"].select()
    assert s["r"].selected is None and not model(s)["writes"]


def test_closed_operator_cannot_authorize_an_adapter_write(wired):
    s = wired
    with open_operator(s) as op:
        s["r"].bind(op)
    with pytest.raises(Rejected, match="not_open"):
        s["r"].publisher_api.put("identity", policies(s["r"].repository_arn)["identity"])
    assert not model(s)["writes"]


def test_failed_runner_selection_consumes_the_prepared_publisher(wired, monkeypatch):
    resources = wired["r"]
    resources.select_publisher()

    def fail_state():
        raise TimeoutError("state unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(resources.state, "collect", fail_state)
        with pytest.raises(TimeoutError):
            resources.select()

    def fail_publisher():
        raise TimeoutError("publisher unavailable")

    monkeypatch.setattr(resources.publisher_api, "snapshot", fail_publisher)
    with pytest.raises(TimeoutError, match="publisher unavailable"):
        resources.select()
