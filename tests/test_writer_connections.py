# ruff: noqa: F811
"""Real private inputs and SDK HTTP serialization; external responses simulated."""

import configparser
import importlib.util
import json
import logging
import os
from pathlib import Path

import pytest
from botocore.awsrequest import AWSResponse
from botocore.credentials import Credentials
from test_writer_operator import files  # noqa: F401

from platform_core import writer_connections as connections
from platform_core.runner_contract import Rejected
from platform_core.writer_delivery import PrivateGithubDelivery, frozen_s3
from platform_core.writer_operator import RetainedWriterSelection

ACCOUNT = "111122223333"
ARN = f"arn:aws:iam::{ACCOUNT}:user/original-operator"
BUCKET = "idp-state-abcdefghijklmnop"
SOURCE = "a" * 40
KEY = "AKIA" + "A" * 16
SECRET = "b" * 40


class Github(PrivateGithubDelivery):
    def __init__(self):
        self.calls = []
        self.source = SOURCE

    def read(self, suffix):
        self.calls.append(suffix)
        if suffix == "":
            return {"id": 1417915690, "full_name": connections.REPOSITORY, "owner": {"id": 201814263}}
        assert suffix == "git/ref/heads/main"
        return {
            "ref": "refs/heads/main",
            "object": {"type": "commit", "sha": self.source, "url": "commit-url"},
        }


@pytest.fixture
def setup(files, tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".aws").mkdir(parents=True, mode=0o700)
    monkeypatch.setattr(Path, "home", classmethod(lambda _: home))
    for name in ("AWS_SHARED_CREDENTIALS_FILE", "SSLKEYLOGFILE", "AWS_DATA_PATH"):
        monkeypatch.delenv(name, raising=False)
    context = {
        "account_id": ACCOUNT,
        "principal_arn": ARN,
        "principal_type": "user",
        "profile": "original",
        "region": "us-east-1",
    }
    foundation = {"account_id": ACCOUNT, "region": "us-east-1", "state_bucket_name": BUCKET}
    paths = {
        "context": files["root"] / ".local/cloud/context.json",
        "foundation": files["root"] / ".local/cloud/bootstrap.tfvars.json",
        "credentials": home / ".aws/credentials",
    }
    for name, value in (("context", context), ("foundation", foundation)):
        paths[name].write_text(json.dumps(value))
        paths[name].chmod(0o600)
    paths["credentials"].write_text(f"[original]\naws_access_key_id={KEY}\naws_secret_access_key={SECRET}\n")
    paths["credentials"].chmod(0o600)
    return {
        "files": files,
        "paths": paths,
        "context": context,
        "foundation": foundation,
        "selection": RetainedWriterSelection(files["root"]),
    }


def identity(s):
    return connections.RetainedAwsIdentity(s["selection"])


@pytest.fixture
def wired(setup, monkeypatch):
    s = setup
    github = Github()
    preview = connections.WriterConnectionPreview(identity(s), github, SOURCE)
    state = {"preview": preview, "github": github, "sends": [], "fault": None, "after_send": lambda: None}
    selected = {}
    replies = {
        "GetCallerIdentity": f"<GetCallerIdentityResponse><GetCallerIdentityResult><Account>{ACCOUNT}</Account><Arn>{ARN}</Arn><UserId>USERID</UserId></GetCallerIdentityResult></GetCallerIdentityResponse>",
        "GetBucketLocation": '<LocationConstraint xmlns="http://s3.amazonaws.com/doc/2006-03-01/"/>',
        "GetBucketVersioning": "<VersioningConfiguration><Status>Enabled</Status></VersioningConfiguration>",
        "GetBucketEncryption": "<ServerSideEncryptionConfiguration><Rule><ApplyServerSideEncryptionByDefault><SSEAlgorithm>AES256</SSEAlgorithm></ApplyServerSideEncryptionByDefault></Rule></ServerSideEncryptionConfiguration>",
        "GetPublicAccessBlock": "<PublicAccessBlockConfiguration>"
        + "".join(
            f"<{k}>true</{k}>"
            for k in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")
        )
        + "</PublicAccessBlockConfiguration>",
        "GetBucketOwnershipControls": "<OwnershipControls><Rule><ObjectOwnership>BucketOwnerEnforced</ObjectOwnership></Rule></OwnershipControls>",
        "DescribeCluster": json.dumps(
            {
                "cluster": {
                    "name": connections.CLUSTER,
                    "arn": f"arn:aws:eks:us-east-1:{ACCOUNT}:cluster/{connections.CLUSTER}",
                    "status": "ACTIVE",
                    "endpoint": "https://original.us-east-1.eks.amazonaws.com",
                    "certificateAuthority": {"data": "original-ca-metadata"},
                }
            }
        ),
    }
    state["replies"] = replies

    class Raw:
        def __init__(self, raw):
            self.raw = raw

        def stream(self, amt=None, decode_content=False):
            yield self.raw

    def send(request):
        service, operation = selected["request"]
        state["sends"].append((service, operation, request))
        assert request.headers["Authorization"].startswith(b"AWS4-HMAC-SHA256 Credential=" + KEY.encode())
        if service == "s3":
            assert request.headers["x-amz-expected-bucket-owner"] == ACCOUNT.encode()
        state["after_send"]()
        if state["fault"] == "lost":
            raise TimeoutError("private-network-failure-with-secret")
        raw = replies[operation].encode()
        return AWSResponse(
            request.url,
            200,
            {
                "Content-Length": str(len(raw)),
                "Content-Type": "application/json" if service == "eks" else "application/xml",
            },
            Raw(raw),
        )

    for name, client in preview.clients.items():

        def choose(model, service=name, **_):
            selected["request"] = (service, model.name)

        client.meta.events.register("before-call.*.*", choose)
        monkeypatch.setattr(client._endpoint.http_session, "send", send)
    yield s, state
    preview.close()


def test_real_sdk_clients_read_exact_existing_resources_without_capabilities(wired):
    s, w = wired
    before = {str(p): p.read_bytes() for p in s["files"]["root"].rglob("*") if p.is_file()}
    result = w["preview"].inspect()
    assert result["status"] == "connection_reads_checked", result
    assert all(result["checks"].values()) and result["aws_http_sends"] == len(w["sends"]) == 7
    assert w["github"].calls == ["", "git/ref/heads/main"]
    assert not result["runtime_ready"] and not result["kubernetes_api_authenticated"]
    assert result["holder_dispatches"] == result["grants_prepared"] == result["external_writes"] == 0
    assert before == {str(p): p.read_bytes() for p in s["files"]["root"].rglob("*") if p.is_file()}
    for private in (ACCOUNT, ARN, BUCKET, KEY, SECRET):
        assert private not in json.dumps(result) + repr(w["preview"].identity)
    with pytest.raises(Rejected, match="consumed"):
        w["preview"].inspect()


def test_retained_addon_read_uses_only_original_cluster_and_endpoint(wired):
    _, w = wired
    args = {"clusterName": connections.CLUSTER, "addonName": connections.POD_IDENTITY_ADDON}
    w["replies"]["DescribeAddon"] = json.dumps({"addon": {"status": "ACTIVE"}})
    for changed in ({**args, "clusterName": "other"}, {**args, "addonName": "other"}):
        with pytest.raises(Rejected, match="fixed_read"):
            w["preview"]._call("eks", "describe_addon", **changed)
    assert not w["sends"]
    assert w["preview"]._call("eks", "describe_addon", **args)["addon"] == {"status": "ACTIVE"}
    [(service, operation, request)] = w["sends"]
    assert (service, operation, request.method) == ("eks", "DescribeAddon", "GET")
    assert (
        request.url
        == connections.ENDPOINTS["eks"] + "/clusters/idp-development/addons/eks-pod-identity-agent"
    )


def test_retained_update_poll_uses_only_the_original_addon_and_safe_update_id(wired):
    _, w = wired
    args = {
        "name": connections.CLUSTER,
        "addonName": connections.POD_IDENTITY_ADDON,
        "updateId": "fixture-update",
    }
    w["replies"]["DescribeUpdate"] = json.dumps({"update": {"id": "fixture-update", "status": "Successful"}})
    for changed in (
        {**args, "name": "other"},
        {**args, "addonName": "other"},
        {**args, "nodegroupName": "other"},
        {**args, "updateId": "../../addons"},
    ):
        with pytest.raises(Rejected, match="fixed_read|fixed_eks_update"):
            w["preview"]._call("eks", "describe_update", **changed)
    assert not w["sends"]
    assert w["preview"]._call("eks", "describe_update", **args)["update"]["status"] == "Successful"
    [(service, operation, request)] = w["sends"]
    assert (service, operation, request.method) == ("eks", "DescribeUpdate", "GET")
    assert request.url == (
        connections.ENDPOINTS["eks"]
        + "/clusters/idp-development/updates/fixture-update?addonName=eks-pod-identity-agent"
    )


@pytest.mark.parametrize("fault", ["mode", "symlink", "hardlink", "replaced", "changed"])
def test_changed_or_unsafe_original_credentials_cannot_be_adopted(setup, fault):
    s = setup
    selected = identity(s)
    p = s["paths"]["credentials"]
    if fault == "mode":
        p.chmod(0o644)
    elif fault in {"symlink", "replaced"}:
        old = p.with_suffix(".old")
        p.rename(old)
        if fault == "symlink":
            p.symlink_to(old)
        else:
            p.write_bytes(old.read_bytes())
            p.chmod(0o600)
    elif fault == "hardlink":
        os.link(p, p.with_suffix(".linked"))
    else:
        p.write_text(p.read_text().replace(SECRET, "c" * 40))
    with pytest.raises(Rejected):
        selected.current()


@pytest.mark.parametrize("fault", ["session", "process", "duplicate", "defaults", "foreign_profile"])
def test_no_provider_chain_temporary_session_or_inherited_defaults(setup, fault):
    p = setup["paths"]["credentials"]
    if fault in {"session", "process"}:
        key = "aws_session_token" if fault == "session" else "credential_process"
        p.write_text(p.read_text() + f"{key}=private-unsupported-value\n")
    elif fault == "duplicate":
        p.write_text(p.read_text() + f"aws_access_key_id={KEY}\n")
    elif fault == "defaults":
        p.write_text("[DEFAULT]\naws_session_token=private\n" + p.read_text())
    else:
        p.write_text(p.read_text().replace("[original]", "[foreign]"))
    with pytest.raises((Rejected, configparser.DuplicateOptionError)):
        identity(setup)


@pytest.mark.parametrize("which", ["context", "foundation"])
def test_original_account_context_changes_refuse_before_network(setup, which):
    selected = identity(setup)
    setup["paths"][which].write_text(json.dumps({**setup[which], "account_id": "999988887777"}))
    with pytest.raises(Rejected):
        selected.client("s3")


def test_ambient_profile_credentials_proxy_and_endpoint_do_not_select_clients(setup, monkeypatch):
    for key, value in {
        "AWS_PROFILE": "missing-dangerous-profile",
        "AWS_ACCESS_KEY_ID": "wrong",
        "AWS_SECRET_ACCESS_KEY": "wrong",
        "AWS_CONFIG_FILE": "/must/not/be/read",
        "AWS_ENDPOINT_URL": "https://foreign.invalid",
        "HTTPS_PROXY": "http://foreign.invalid:8080",
        "AWS_MAX_ATTEMPTS": "9",
    }.items():
        monkeypatch.setenv(key, value)
    client = identity(setup).client("s3")
    try:
        frozen_s3(client)
        assert client._request_signer._credentials.access_key == KEY
        assert client.meta.endpoint_url == connections.ENDPOINTS["s3"]
        assert client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].check_hostname
    finally:
        client.close()


@pytest.mark.parametrize("variable", ["SSLKEYLOGFILE", "AWS_DATA_PATH", "AWS_SHARED_CREDENTIALS_FILE"])
def test_ambient_instrumentation_or_alternate_credentials_refuse(setup, monkeypatch, variable):
    target = setup["files"]["root"] / "must-not-create"
    monkeypatch.setenv(variable, str(target))
    with pytest.raises(Rejected):
        identity(setup).client("s3")
    assert not target.exists()


def test_existing_principal_must_match_before_bucket_or_github_reads(wired):
    _, w = wired
    w["replies"]["GetCallerIdentity"] = w["replies"]["GetCallerIdentity"].replace(ARN, ARN + "-changed")
    result = w["preview"].inspect()
    assert result["stage"] == "operator_identity" and result["checks"] == {"operator_identity": False}
    assert len(w["sends"]) == 1 and not w["github"].calls


@pytest.mark.parametrize(
    "operation,old,new,stage",
    [
        ("GetBucketVersioning", "Enabled", "Suspended", "existing_bucket"),
        ("GetBucketEncryption", "AES256", "aws:kms", "existing_bucket"),
        ("GetPublicAccessBlock", "true", "false", "existing_bucket"),
        ("GetBucketOwnershipControls", "BucketOwnerEnforced", "ObjectWriter", "existing_bucket"),
        ("DescribeCluster", "ACTIVE", "DELETING", "existing_cluster_metadata"),
    ],
)
def test_incompatible_existing_configuration_is_reported_without_repair(wired, operation, old, new, stage):
    _, w = wired
    w["replies"][operation] = w["replies"][operation].replace(old, new)
    result = w["preview"].inspect()
    assert result["status"] == "connection_reads_unavailable" and result["stage"] == stage
    assert result["checks"][stage] is False and not w["github"].calls


def test_branch_movement_is_not_promoted_to_activation(wired):
    _, w = wired
    w["github"].source = "b" * 40
    result = w["preview"].inspect()
    assert result["checks"]["repository_source"] is False and not result["runtime_ready"]


def test_forced_sdk_retry_cannot_make_a_second_send_for_the_same_read(wired):
    _, w = wired
    client = w["preview"].clients["s3"]
    client.meta.events.register_first(
        "needs-retry.s3.GetBucketVersioning", lambda attempts, **_: 0 if attempts == 1 else None
    )
    result = w["preview"].inspect()
    assert result["stage"] == "existing_bucket" and result["checks"]["existing_bucket"] is False
    assert [op for _, op, _ in w["sends"]].count("GetBucketVersioning") == 1
    assert result["aws_http_sends"] == 3


def test_lost_response_is_sanitized_and_not_retried(wired):
    _, w = wired
    w["fault"] = "lost"
    result = w["preview"].inspect()
    assert result["stage"] == "operator_identity" and len(w["sends"]) == 1
    assert "private-network-failure" not in json.dumps(result)


@pytest.mark.parametrize("fault", ["credential", "endpoint", "proxy", "logging"])
def test_client_drift_is_refused_before_any_send(wired, caplog, fault):
    _, w = wired
    client = w["preview"].clients["sts"]
    if fault == "credential":
        client._request_signer._credentials = Credentials("foreign", "foreign")
    elif fault == "endpoint":
        client._endpoint.host = "https://foreign.invalid"
    elif fault == "proxy":
        client._endpoint.http_session._proxy_config._proxies["https"] = "http://foreign.invalid"
    else:
        caplog.set_level(logging.DEBUG, logger="botocore.auth")
    result = w["preview"].inspect()
    assert result["checks"] == {"operator_identity": False} and not w["sends"]


def test_inputs_changed_after_a_read_do_not_pass_that_observation(wired):
    s, w = wired

    def changed():
        s["paths"]["context"].write_text(json.dumps({**s["context"], "profile": "foreign"}))

    w["after_send"] = changed
    result = w["preview"].inspect()
    assert result["checks"] == {"operator_identity": False} and len(w["sends"]) == 1


def test_internal_read_seam_cannot_issue_writes_or_select_another_bucket(wired):
    _, w = wired
    for service, method, args in [
        ("s3", "put_object", {"Bucket": BUCKET, "Key": "forbidden", "Body": b"x"}),
        ("s3", "get_bucket_versioning", {"Bucket": "foreign", "ExpectedBucketOwner": ACCOUNT}),
        ("sts", "assume_role", {}),
    ]:
        with pytest.raises(Rejected, match="fixed_read"):
            w["preview"]._call(service, method, **args)
    assert not w["sends"]


def test_cli_refuses_live_mode_and_sanitizes_construction_failure(monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location(
        "writer_connections_cli", Path(__file__).resolve().parents[1] / "scripts/writer_connections.py"
    )
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(
        cli,
        "RetainedWriterSelection",
        lambda _: (_ for _ in ()).throw(RuntimeError("private-selection-failure")),
    )
    args = ["--check", "--source", SOURCE, "--gh-executable", "/reviewed/gh", "--gh-sha256", "a" * 64]
    assert cli.main(args) == 1
    result = capsys.readouterr().out
    assert "private-selection-failure" not in result and not json.loads(result)["runtime_ready"]
    with pytest.raises(SystemExit):
        cli.main([a for a in args if a != "--check"])
