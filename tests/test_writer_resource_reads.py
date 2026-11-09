# ruff: noqa: F401, F811
"""Real SDK clients and original collectors; service responses are simulated."""

import fcntl
import hashlib
import io
import json
import os
import socket
import threading
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timedelta
from urllib.parse import quote

import httpx
import pytest
from botocore.awsrequest import AWSResponse
from botocore.exceptions import ClientError, EndpointConnectionError
from test_writer_pod import running
from test_writer_pod import setup as pod_case
from test_writer_probe_credentials import ORIGINAL_CLIENT
from test_writer_sources import (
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
    model,
    open_operator,
    policy_case,
    publication_case,
    remote_case,
    wired,
)

from platform_core import writer_bootstrap
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.state_reservation import MAX_OBJECT_BYTES
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_context import GithubHoldingReader
from platform_core.writer_preparation_continuation import OriginalPreparationContinuation
from platform_core.writer_preparation_review import review_incomplete_preparation
from platform_core.writer_remote import HeldWriterAcquisitions
from platform_core.writer_resource_reads import ConnectedWriterResources, OriginalWriterReadPool
from platform_core.writer_runtime import HolderRuntime, OperatorHolderConnection
from platform_core.writer_sources import WriterResourceFailure
from platform_core.writer_startup import HolderStartupBudget


@pytest.fixture
def connected(wired, monkeypatch):
    s = wired
    data = model(s)
    for role in data["roles"].values():
        role["created_at"] = role["created_at"].replace("Z", "+00:00")
    data["repository"]["created_at"] = data["repository"]["created_at"].replace("Z", "+00:00")
    s["b"]["b"]["catalog"]["execution"]["plan"]["ownership"]["repository_created_at"] = data["repository"][
        "created_at"
    ]
    s["path"].write_text(json.dumps(data))
    pool = OriginalWriterReadPool(s["identity"], s["b"]["catalog"])
    original_factory = pool._make_client
    state = {"calls": [], "created": [], "bodies": [], "fault": None, "after": lambda: None}

    def response(service, operation, p):
        state["calls"].append((service, operation, deepcopy(p)))
        state["after"]()
        if state["fault"] == "transport":
            raise EndpointConnectionError(endpoint_url="https://private.invalid/secret")
        if state["fault"] == "denied":
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "private-value"}}, operation)
        d = model(s)
        if service == "sts":
            return {
                "Account": s["identity"].context["account_id"],
                "Arn": s["identity"].context["principal_arn"],
            }
        if service == "iam":
            r = d["roles"].get(p.get("RoleName"))
            if operation == "GetRole":
                value = {
                    "RoleName": r["name"],
                    "Arn": r["arn"],
                    "RoleId": r["id"],
                    "CreateDate": datetime.fromisoformat(r["created_at"]),
                    "Path": r["path"],
                    "AssumeRolePolicyDocument": r["trust"],
                    "MaxSessionDuration": r["max_session"],
                }
                if r["boundary"]:
                    value["PermissionsBoundary"] = r["boundary"]
                return {"Role": value}
            if operation == "ListRolePolicies":
                return {"PolicyNames": list(r["inline"]), "IsTruncated": state["fault"] == "truncated"}
            if operation == "ListAttachedRolePolicies":
                return {"AttachedPolicies": r["attached"]}
            if operation == "ListRoleTags":
                return {"Tags": [{"Key": k, "Value": v} for k, v in r["tags"].items()]}
            if operation == "GetRolePolicy":
                return {"PolicyDocument": r["inline"][p["PolicyName"]]}
            if operation in {"GetPolicy", "GetPolicyVersion"}:
                m = next(
                    r["managed_policies"][p["PolicyArn"]]
                    for r in d["roles"].values()
                    if p["PolicyArn"] in r["managed_policies"]
                )
                return (
                    {"Policy": {"PolicyId": m["id"], "DefaultVersionId": m["version"]}}
                    if operation == "GetPolicy"
                    else {
                        "PolicyVersion": {
                            "VersionId": m["version"],
                            "IsDefaultVersion": True,
                            "Document": m["document"],
                        }
                    }
                )
        if service == "ecr":
            r = d["repository"]
            if operation == "DescribeRepositories":
                return {
                    "repositories": [
                        {
                            "repositoryName": r["name"],
                            "repositoryArn": r["arn"],
                            "createdAt": datetime.fromisoformat(r["created_at"]),
                            "imageTagMutability": r["mutability"],
                            "encryptionConfiguration": r["encryption"],
                        }
                    ]
                }
            if operation == "ListTagsForResource":
                return {"tags": [{"Key": k, "Value": v} for k, v in r["tags"].items()]}
            if operation == "GetRepositoryPolicy":
                if d["repository_policy"] is None:
                    raise ClientError({"Error": {"Code": "RepositoryPolicyNotFoundException"}}, operation)
                return {"policyText": json.dumps(d["repository_policy"])}
            if operation == "DescribeImages":
                return {"imageDetails": []}
            if operation == "BatchGetImage":
                return {"images": [], "failures": []}
        if service == "eks":
            a = d["associations"]
            return (
                {"associations": a["summaries_before"]}
                if operation.startswith("List")
                else {
                    "association": next(
                        v for v in a["details_before"] if v["associationId"] == p["associationId"]
                    )
                }
            )
        if service == "s3api":
            if p["Key"].endswith(".tflock"):
                raise ClientError({"Error": {"Code": "NoSuchKey"}}, operation)
            raw = json.dumps(d["state"]).encode()
            body = io.BytesIO(raw)
            state["bodies"].append(body)
            return {
                "Body": body,
                "ContentLength": len(raw),
                "ServerSideEncryption": "AES256",
                "ETag": '"' + hashlib.md5(raw).hexdigest() + '"',
                "VersionId": "current-version",
            }
        raise AssertionError((service, operation, p))

    def factory(service):
        client = original_factory(service)
        state["created"].append((service, client))
        monkeypatch.setattr(client, "_make_api_call", lambda op, p: response(service, op, p))
        return client

    monkeypatch.setattr(pool, "_make_client", factory)
    with pool:
        r = ConnectedWriterResources(
            s["identity"],
            s["b"]["catalog"],
            s["tool"],
            hashlib.sha256(s["tool"].read_bytes()).hexdigest(),
            read_pool=pool,
        )
        yield s, r, pool, state


def stable(value):
    if isinstance(value, dict):
        return {
            k: stable(v) for k, v in value.items() if k not in {"started_at", "observed_at", "selected_at"}
        }
    return [stable(v) for v in value] if isinstance(value, list) else value


def test_same_native_targets_with_fresh_reads_and_one_client_per_service(connected):
    s, r, pool, state = connected
    legacy = s["r"].select()
    before = len(model(s)["requests"])
    selected = r.select()
    assert stable(selected) == stable(legacy)
    first = len(state["calls"])
    r.runner_api.snapshot()
    r.state.collect()
    assert len(state["calls"]) > first
    assert len(model(s)["requests"]) == before  # SDK reads spawn no CLI processes.
    assert {name for name, _ in state["created"]} == {"sts", "iam", "ecr", "eks", "s3api"}
    assert len(state["created"]) == 5
    assert all(body.closed for body in state["bodies"])
    assert pool.requests == r.commands == len(state["calls"])


def test_fresh_snapshots_observe_changed_native_authority(connected):
    s, r, pool, state = connected
    original = r.select()
    d = model(s)
    d["roles"][r.roles["runner"]]["id"] = "AROA" + "Z" * 17
    s["path"].write_text(json.dumps(d))
    assert r.runner_api.snapshot()["role"]["id"] != original["runner"]["role"]["id"]


@pytest.mark.parametrize(
    "args",
    [
        ["sts", "assume-role"],
        ["ecr", "get-authorization-token"],
        ["iam", "delete-role"],
        ["iam", "put-role-policy"],
        ["ecr", "set-repository-policy"],
        ["s3api", "put-object"],
        ["sts", "get-caller-identity", "--endpoint-url", "https://other.invalid"],
        ["iam", "get-role", "--role-name", "foreign"],
    ],
)
def test_sdk_transport_refuses_writes_and_unscoped_reads(connected, args):
    s, r, pool, state = connected
    with pytest.raises(Rejected):
        pool.read(r, args)
    assert state["calls"] == [] and state["created"] == []
    assert not model(s)["writes"]


@pytest.mark.parametrize(
    "fault,code", [("denied", "AccessDenied"), ("transport", "sdk_transport_read_failed")]
)
def test_read_failures_are_sanitized_and_never_retried(connected, fault, code):
    s, r, pool, state = connected
    state["fault"] = fault
    with pytest.raises(WriterResourceFailure) as caught:
        r.call(["sts", "get-caller-identity"])
    assert str(caught.value) == code and len(state["calls"]) == 1


def test_incomplete_iam_inventory_is_rejected_without_automatic_pagination(connected):
    s, r, pool, state = connected
    state["fault"] = "truncated"
    with pytest.raises(Rejected, match="incomplete_list"):
        r.publisher_api.snapshot()
    assert [op for _, op, _ in state["calls"]] == ["GetRole", "ListRolePolicies"]


def test_original_policy_writes_still_use_the_retained_cli_dispatch(connected):
    s, r, pool, state = connected
    s["r"] = r
    with open_operator(s) as op:
        r.bind(op)
        assert op.publisher.install("identity")
        assert op.publisher.install("repository")
        assert op.runner.install()
    assert model(s)["writes"] == ["put-role-policy", "set-repository-policy", "put-role-policy"]
    assert len(model(s)["requests"]) == 3
    assert all(not op.startswith(("Put", "Set", "Delete", "Create")) for _, op, _ in state["calls"])


@pytest.mark.parametrize("fault", ["pool", "endpoint", "retry", "credentials", "closed"])
def test_changed_or_closed_connection_scope_is_rejected(connected, fault):
    s, r, pool, state = connected
    r.call(["sts", "get-caller-identity"])
    client = pool._clients["sts"]
    if fault == "pool":
        r.read_pool = OriginalWriterReadPool(s["identity"], s["b"]["catalog"])
    elif fault == "endpoint":
        client._endpoint.host = "https://foreign.invalid"
    elif fault == "retry":
        client.meta.config.retries["total_max_attempts"] = 2
    elif fault == "credentials":
        s["credentials"].write_bytes(s["credentials"].read_bytes() + b"\n")
    else:
        pool.close()
    with pytest.raises(Rejected):
        r.call(["sts", "get-caller-identity"])
    assert len(state["calls"]) == 1


@pytest.mark.parametrize("status", [200, 500])
def test_actual_signed_iam_wire_decodes_policy_and_sends_only_once(connected, monkeypatch, status):
    s, r, pool, state = connected
    client = OriginalWriterReadPool._make_client(pool, "iam")
    pool._clients["iam"] = pool._pins["iam"] = client
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Deny",
                "Action": "test:Read",
                "Resource": "*",
                "Condition": {"StringEquals": {"ResponseMetadata": "preserve-domain-data"}},
            }
        ],
    }
    payload = (
        '<GetRolePolicyResponse xmlns="https://iam.amazonaws.com/doc/2010-05-08/">'
        "<GetRolePolicyResult><PolicyDocument>" + quote(json.dumps(policy)) + "</PolicyDocument>"
        "</GetRolePolicyResult></GetRolePolicyResponse>"
        if status == 200
        else "<ErrorResponse><Error><Code>InternalFailure</Code><Message>private diagnostic</Message>"
        "</Error></ErrorResponse>"
    ).encode()
    sends = []

    class Raw:
        def stream(self, amt=None, decode_content=False):
            yield payload

    def send(request):
        sends.append(request)
        expected = s["identity"]._credentials.get_frozen_credentials()
        assert request.headers["Authorization"].startswith(
            b"AWS4-HMAC-SHA256 Credential=" + expected.access_key.encode()
        )
        assert request.url == "https://iam.amazonaws.com/"
        return AWSResponse(request.url, status, {"Content-Type": "text/xml"}, Raw())

    monkeypatch.setattr(client._endpoint.http_session, "send", send)
    args = ["iam", "get-role-policy", "--role-name", r.roles["publisher"], "--policy-name", "ServiceAccess"]
    if status == 200:
        assert r.call(args) == {"PolicyDocument": policy}
    else:
        with pytest.raises(WriterResourceFailure, match="InternalFailure"):
            r.call(args)
    assert len(sends) == 1


@pytest.mark.parametrize(
    "fault", ["oversize", "short", "extra", "empty", "mode", "hardlink", "symlink", "parent", "nonempty"]
)
def test_state_stream_is_bounded_private_and_always_closed(tmp_path, fault):
    directory = tmp_path / "state"
    directory.mkdir(mode=0o700)
    path = directory / "object"
    path.touch(mode=0o600)
    body = io.BytesIO(b"state")
    response = {"Body": body, "ContentLength": 5}
    if fault == "oversize":
        response["ContentLength"] = MAX_OBJECT_BYTES + 1
    elif fault == "short":
        response["ContentLength"] = 6
    elif fault == "extra":
        response["ContentLength"] = 4
    elif fault == "empty":
        response["ContentLength"] = 0
    elif fault == "mode":
        path.chmod(0o644)
    elif fault == "hardlink":
        os.link(path, directory / "other")
    elif fault == "symlink":
        path.rename(directory / "other")
        path.symlink_to(directory / "other")
    elif fault == "parent":
        directory.chmod(0o755)
    else:
        path.write_bytes(b"existing")
    with pytest.raises(Rejected):
        OriginalWriterReadPool._body(response, path)
    assert body.closed


@pytest.mark.parametrize("fault", ["bucket", "key", "owner", "duplicate", "foreign_fixture"])
def test_state_and_fixture_scope_refused_before_any_request(connected, tmp_path, fault):
    s, r, pool, state = connected
    args = [
        "s3api",
        "get-object",
        "--bucket",
        r.backend["bucket"],
        "--key",
        r.backend["key"],
        "--expected-bucket-owner",
        r.account,
        str(tmp_path / "object"),
    ]
    if fault == "bucket":
        args[3] = "foreign-bucket"
    elif fault == "key":
        args[5] += ".foreign"
    elif fault == "owner":
        args[7] = "999988887777"
    elif fault == "duplicate":
        args[4] = "--bucket"
    else:
        args = ["ecr", "describe-images", "--registry-id", r.account, "--repository-name", "foreign"]
    with pytest.raises(Rejected):
        pool.read(r, args)
    assert not state["calls"] and not state["created"]


def test_ambient_provider_endpoint_and_proxy_cannot_redirect_the_pool(connected, monkeypatch):
    s, r, pool, state = connected
    for name in ["AWS_PROFILE", "AWS_CONFIG_FILE", "AWS_ENDPOINT_URL", "HTTPS_PROXY"]:
        monkeypatch.setenv(name, "/nonexistent-private-configuration")
    r.call(["sts", "get-caller-identity"])
    client = pool._clients["sts"]
    assert client.meta.endpoint_url == "https://sts.us-east-1.amazonaws.com"
    assert client.meta.config.proxies == {}


def test_guard_failure_after_state_get_closes_unconsumed_body(connected):
    s, r, pool, state = connected

    def change():
        if state["calls"][-1][0] == "s3api" and not state["calls"][-1][2]["Key"].endswith(".tflock"):
            s["credentials"].write_bytes(s["credentials"].read_bytes() + b"\n")

    state["after"] = change
    with pytest.raises(Rejected):
        r.state.collect()
    assert state["bodies"] and all(b.closed for b in state["bodies"])


def _exercise_pooled_selection_assembly_and_tls(
    connected,
    pod_case,
    certificates,
    per_read_seconds,
    use_continuation,
    monkeypatch,
    guard_seconds=0,
    tls_expired=False,
    http_read_seconds=0,
    github_observation_seconds=0,
):
    s, r, pool, state = connected
    template = pod_case["sources"]()
    running(pod_case)
    tick = [100.0]
    if guard_seconds:
        original_guard = OriginalWriterOperator.guard

        def charged_guard(self, binding):
            tick[0] += guard_seconds
            return original_guard(self, binding)

        monkeypatch.setattr(OriginalWriterOperator, "guard", charged_guard)
    if github_observation_seconds:
        original_collect = GithubHoldingReader.collect

        def charged_collect(self):
            tick[0] += github_observation_seconds
            return original_collect(self)

        monkeypatch.setattr(GithubHoldingReader, "collect", charged_collect)
    holder = template.runner_holder
    context = holder.selected["context"]
    token_reviews = []
    native = holder.client._transport
    claims = deepcopy(s["b"]["s"]["claims"]["runner"])
    claims["iss"] = context["issuer"]
    claims["kubernetes.io"] = {
        "namespace": context["namespace"],
        "serviceaccount": {"name": "terraform", "uid": context["service_account_uid"]},
        "pod": {"name": context["pod_name"], "uid": context["pod_uid"]},
    }

    def kube(request):
        tick[0] += http_read_seconds
        if request.url.path != "/apis/authentication.k8s.io/v1/tokenreviews":
            return native.handle_request(request)
        body = json.loads(request.content)
        token_reviews.append(body)
        return httpx.Response(
            201,
            json={
                "apiVersion": "authentication.k8s.io/v1",
                "kind": "TokenReview",
                "spec": body["spec"],
                "status": {
                    "authenticated": True,
                    "audiences": body["spec"]["audiences"],
                    "user": {
                        "username": "system:serviceaccount:" + context["namespace"] + ":terraform",
                        "uid": context["service_account_uid"],
                        "groups": [
                            "system:serviceaccounts",
                            "system:serviceaccounts:" + context["namespace"],
                            "system:authenticated",
                        ],
                        "extra": {
                            "authentication.kubernetes.io/pod-name": [context["pod_name"]],
                            "authentication.kubernetes.io/pod-uid": [context["pod_uid"]],
                            "authentication.kubernetes.io/credential-id": ["JTI=" + claims["jti"]],
                        },
                    },
                },
            },
        )

    with (
        ORIGINAL_CLIENT(base_url="https://eks.invalid", transport=httpx.MockTransport(kube)) as client,
        ExitStack() as stack,
    ):
        holder = type(holder)(r.binding, holder.selected, client, r.catalog.guard, clock=r.catalog.clock)
        preparation = None
        if use_continuation:
            r.select()
            parent_sources = r.sources(
                template.publisher_holder,
                holder,
                template.publications,
                template.jobs,
                template.deployment_selection,
                template.deployment_reader,
            )

            def stop(directory, *args, **kwargs):
                (directory / "acquisitions.lock").touch(mode=0o600)
                raise RuntimeError("simulated_original_incomplete_preparation")

            with monkeypatch.context() as changes:
                changes.setattr(writer_bootstrap, "WriterAcquisitions", stop)
                with pytest.raises(RuntimeError, match="simulated_original_incomplete_preparation"):
                    with OriginalWriterOperator(s["b"]["selection"], r.catalog, parent_sources, create=True):
                        pytest.fail("Original preparation must stop before the acquisition journal")
            parent_directory = s["b"]["directory"]
            parent_bytes = {p.name: p.read_bytes() for p in parent_directory.iterdir()}
            hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in parent_bytes.items()}
            preparation = stack.enter_context(OriginalPreparationContinuation(r, hashes))
            preparation.directory.mkdir(mode=0o700, parents=True)

            def unchanged():
                assert parent_bytes == {p.name: p.read_bytes() for p in parent_directory.iterdir()}

            stack.callback(unchanged)
            r = ConnectedWriterResources(
                s["identity"],
                r.catalog,
                s["tool"],
                hashlib.sha256(s["tool"].read_bytes()).hexdigest(),
                read_pool=pool,
            )
        budget = HolderStartupBudget(
            r.binding, holder.selected, r.catalog.guard, clock=r.catalog.clock, monotonic=lambda: tick[0]
        )
        client.startup = budget
        tick_at_budget_start = tick[0]
        budget.start(started_at=r.catalog.clock() - timedelta(seconds=20))
        charged_start = len(state["calls"])
        state["after"] = lambda: tick.__setitem__(0, tick[0] + per_read_seconds)
        r.select()
        budget.remaining()
        sources = r.sources(
            template.publisher_holder,
            holder,
            template.publications,
            template.jobs,
            template.deployment_selection,
            template.deployment_reader,
        )
        operator = OriginalWriterOperator(
            s["b"]["selection"], r.catalog, sources, create=True, startup=budget, continuation=preparation
        )
        if per_read_seconds == 1.0 or guard_seconds == 3.0:
            with pytest.raises(Rejected, match="holder_startup_deadline"):
                with operator:
                    pytest.fail("Slow reads cannot release another startup window")
            assert budget.state == "failed" and token_reviews == []
            return
        with operator:
            r.bind(operator)
            charged = state["calls"][charged_start:]
            for role in r.roles.values():
                # Selection plus two acquisition-context checks. Empty probe
                # initialization no longer repeats the native read pair.
                assert sum(op == "GetRole" and p.get("RoleName") == role for _, op, p in charged) == 3
            assert 0 < budget.remaining() <= 40 - len(charged) * per_read_seconds
            claims["aud"] = [operator.verifier.audience]
            purpose_token = s["b"]["a"]["issuer"].sign(claims)
            held = HeldWriterAcquisitions(
                r.binding,
                operator.verifier.scope,
                "runner",
                lambda *a: pytest.fail("Authentication must not acquire a sample"),
            )
            results, errors = [], []
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                listener.settimeout(3)
                endpoint = {
                    "address": "127.0.0.1",
                    "port": listener.getsockname()[1],
                    "server_name": "operator.test",
                    "certificate_sha256": certificates["pin"],
                }
                runtime = HolderRuntime(held, endpoint, certificates["ca"], lambda audience: purpose_token)

                def run():
                    try:
                        results.append(runtime.run())
                    except Exception as error:
                        errors.append(error)

                thread = threading.Thread(target=run, daemon=True)
                thread.start()
                accepted, _ = listener.accept()
                connection = OperatorHolderConnection(
                    operator.remote,
                    operator.observations,
                    "runner",
                    accepted,
                    certificates["server"](),
                    startup=budget,
                )
                try:
                    if tls_expired:
                        # remaining() can be limited by wall time before the
                        # simulated monotonic clock. Expire this clock explicitly.
                        tick[0] += budget.seconds + 1
                        with pytest.raises(Rejected, match="holder_runtime_open_unresolved_no_retry"):
                            connection.open()
                        assert budget.state == "failed" and token_reviews == []
                    else:
                        connection.open()
                        assert budget.state == "completed" and token_reviews
                        connection.finish()
                    assert operator.remote.read()["requests"] == {} and not held.held
                finally:
                    connection.close()
                    thread.join(3)
                assert not thread.is_alive()
                if not tls_expired:
                    assert not errors
                    assert results == [{"commands_completed": 0, "permission_denial_verified": False}]
        return {
            "modeled_native_age_seconds": 20 + tick[0] - tick_at_budget_start,
            "budget_state": budget.state,
        }


@pytest.mark.parametrize("per_read_seconds", [0.025, 0.5, 1.0])
@pytest.mark.parametrize("use_continuation", [False, True])
def test_real_pooled_selection_assembly_and_tls_share_one_startup_budget(
    connected, pod_case, certificates, per_read_seconds, use_continuation, monkeypatch
):
    _exercise_pooled_selection_assembly_and_tls(
        connected, pod_case, certificates, per_read_seconds, use_continuation, monkeypatch
    )


@pytest.fixture
def partial(connected, monkeypatch):
    s, r, pool, state = connected

    def stop(directory, *args, **kwargs):
        (directory / "acquisitions.lock").touch(mode=0o600)
        raise RuntimeError("simulated_constructor_stop_before_acquisition_journal")

    monkeypatch.setattr(writer_bootstrap, "WriterAcquisitions", stop)
    s["r"] = r
    with pytest.raises(RuntimeError, match="simulated_constructor_stop"):
        with open_operator(s):
            pytest.fail("Incomplete construction must not return an operator")
    directory = s["b"]["directory"]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    return s, r, pool, state, directory, hashes


def test_incomplete_preparation_review_preserves_files_and_gives_no_recovery_capability(partial):
    s, r, pool, state, directory, hashes = partial
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    for _ in range(2):
        report = review_incomplete_preparation(r, hashes)
        assert report["native_role_repository_state_and_association_checks_pass"]
        assert not report["normal_reopen_supported"] and not report["recovery_authorized"]
        assert report["new_journals_created"] == report["policy_writes"] == 0
        assert before == {p.name: p.read_bytes() for p in directory.iterdir()}
    assert not model(s)["writes"]


@pytest.mark.parametrize(
    "fault",
    ["hash", "publisher_intent", "runner_intent", "unknown", "missing", "mode", "role", "state", "busy"],
)
def test_changed_or_progressed_incomplete_preparation_refuses_review(partial, fault):
    s, r, pool, state, directory, hashes = partial
    fd = None
    if fault == "hash":
        hashes["runner-fence.json"] = "f" * 64
    elif fault in {"publisher_intent", "runner_intent"}:
        p = directory / ("publisher-fence.json" if fault == "publisher_intent" else "runner-fence.json")
        value = json.loads(p.read_text())
        if fault == "publisher_intent":
            value["component"]["steps"] = {"identity": {"state": "intent"}}
        else:
            value["state"] = "intent"
        p.write_text(json.dumps(value))
        hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    elif fault == "unknown":
        (directory / "acquisitions.json").write_text("{}")
    elif fault == "missing":
        (directory / "runner-fence.json").unlink()
    elif fault == "mode":
        (directory / "operator.lock").chmod(0o644)
    elif fault in {"role", "state"}:
        value = model(s)
        if fault == "role":
            value["roles"][r.roles["runner"]]["id"] = "AROA" + "Z" * 17
        else:
            value["state"]["serial"] += 1
        s["path"].write_text(json.dumps(value))
    else:
        fd = os.open(directory / "operator.lock", os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    try:
        with pytest.raises(Rejected):
            review_incomplete_preparation(r, hashes)
        assert before == {p.name: p.read_bytes() for p in directory.iterdir()}
    finally:
        if fd is not None:
            os.close(fd)


@pytest.mark.parametrize("use_continuation", [False, True])
def test_catalog_custody_revalidation_cost_consumes_original_startup_budget(
    connected, pod_case, certificates, use_continuation, monkeypatch
):
    _exercise_pooled_selection_assembly_and_tls(
        connected,
        pod_case,
        certificates,
        0.025,
        use_continuation,
        monkeypatch,
        guard_seconds=3.0,
    )


@pytest.mark.parametrize("use_continuation", [False, True])
def test_authentication_arriving_after_budget_is_refused_without_samples(
    connected, pod_case, certificates, use_continuation, monkeypatch
):
    _exercise_pooled_selection_assembly_and_tls(
        connected,
        pod_case,
        certificates,
        0.025,
        use_continuation,
        monkeypatch,
        tls_expired=True,
    )


@pytest.mark.parametrize("use_continuation", [False, True])
def test_combined_native_read_and_guard_cost_fits_modeled_budget(
    connected, pod_case, certificates, use_continuation, monkeypatch
):
    # One prior native Kubernetes request took ~1.394s, with ~0.225s
    # validation phases. The GitHub observation cost below is synthetic.
    # This is a stress model, not a forecast of a new live attempt.
    result = _exercise_pooled_selection_assembly_and_tls(
        connected,
        pod_case,
        certificates,
        0.025,
        use_continuation,
        monkeypatch,
        guard_seconds=0.225,
        http_read_seconds=1.394,
        github_observation_seconds=1.0,
    )
    assert result["budget_state"] == "completed"
    assert 20 < result["modeled_native_age_seconds"] < 60
