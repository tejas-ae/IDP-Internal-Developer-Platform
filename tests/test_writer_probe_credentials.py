"""Local signed-token and simulated HTTP/STS cases; no real issuer or AWS calls."""

import json
import sys
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import jwt
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import writer_probe_credentials as collectors  # noqa: E402

from platform_core.runner_contract import Rejected  # noqa: E402
from platform_core.web_identity import NS  # noqa: E402

SID = "ec2772e6-a404-4aef-a5fd-64a0250c1032"
ACCOUNT = "111122223333"
SOURCE = "a" * 40
ORIGINAL_CLIENT = httpx.Client


@pytest.fixture
def setup(monkeypatch, tmp_path, signing_key):
    now = datetime.now(UTC)
    state = SimpleNamespace(
        now=now,
        begins=[],
        requests=[],
        publisher_keys={},
        oidc_changes={},
        pod_changes={},
        agent_changes={},
        agent_status=200,
        agent_raw=None,
        oidc_status=200,
        sts_status=200,
        wrong_identity=False,
        after_oidc=lambda: None,
    )
    contract = json.loads((collectors.ROOT / "deploy/ci/trust.json").read_text())
    contract["workflow"] = collectors.WORKFLOW
    state.execution = {"source": SOURCE, "run_id": "123", "attempt": "1"}
    state.roles = {}
    for kind, prefix in [("publisher", "idp-publish-"), ("runner", "idp-run-")]:
        name = prefix + SID.replace("-", "")
        state.roles[kind] = {
            "name": name,
            "arn": f"arn:aws:iam::{ACCOUNT}:role/{name}",
            "id": "AROA" + ("A" if kind == "publisher" else "B") * 17,
        }
    state.context = {
        "issuer": "https://oidc.eks.us-east-1.amazonaws.com/id/" + "A" * 32,
        "namespace": state.roles["runner"]["name"],
        "service_account_uid": "71d58d11-2b11-4b5e-aebb-839cd01da371",
        "pod_name": "probe-selected",
        "pod_uid": "292ae9c0-9e13-4d73-b302-60be96fef9b3",
    }
    state.token_file = tmp_path / "eks-pod-identity-token"
    monkeypatch.setattr(collectors, "TOKEN_FILE", state.token_file)
    monkeypatch.setattr(collectors, "API_TOKEN", tmp_path / "api-token")
    state.oidc = {
        "iss": contract["issuer"],
        "aud": contract["audience"],
        "sub": contract["subject_prefix"] + ":ref:refs/heads/main",
        "repository": contract["repository"],
        "repository_id": contract["repository_id"],
        "repository_owner_id": contract["repository_owner_id"],
        "ref": "refs/heads/main",
        "ref_type": "branch",
        "sha": SOURCE,
        "workflow_sha": SOURCE,
        "workflow_ref": contract["repository"] + "/" + collectors.WORKFLOW + "@refs/heads/main",
        "run_id": "123",
        "run_attempt": "1",
        "event_name": "workflow_dispatch",
        "runner_environment": "github-hosted",
        "iat": int(now.timestamp()) - 1,
        "nbf": int(now.timestamp()) - 1,
        "exp": int(now.timestamp()) + 300,
    }
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    public.update(kid="fixture-key", alg="RS256", use="sig")
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [public]})

    def sign(claims):
        return jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "fixture-key"})

    state.sign = sign

    def pod_token():
        claims = {
            "iss": state.context["issuer"],
            "aud": ["pods.eks.amazonaws.com"],
            "sub": "system:serviceaccount:" + state.context["namespace"] + ":terraform",
            "iat": int(now.timestamp()) - 1,
            "nbf": int(now.timestamp()) - 1,
            "exp": int(now.timestamp()) + 3600,
            "kubernetes.io": {
                "namespace": state.context["namespace"],
                "serviceaccount": {"name": "terraform", "uid": state.context["service_account_uid"]},
                "pod": {"name": state.context["pod_name"], "uid": state.context["pod_uid"]},
            },
        }
        claims.update(state.pod_changes)
        token = sign(claims)
        state.token_file.write_text(token)
        return token

    state.pod_token = pod_token
    state.raw_pod_token = pod_token()
    for key, value in {
        "GITHUB_SHA": SOURCE,
        "GITHUB_RUN_ID": "123",
        "GITHUB_RUN_ATTEMPT": "1",
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://fixture.actions.githubusercontent.com/token?existing=1",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "fixture-request-token",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI": collectors.AGENT,
        "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE": str(state.token_file),
    }.items():
        monkeypatch.setenv(key, value)

    def handle(request):
        state.requests.append(request)
        if request.url.host == "fixture.actions.githubusercontent.com":
            assert (
                request.method == "GET" and request.headers["Authorization"] == "Bearer fixture-request-token"
            )
            assert request.url.params["audience"] == "sts.amazonaws.com"
            state.after_oidc()
            return httpx.Response(state.oidc_status, json={"value": sign(state.oidc | state.oidc_changes)})
        if request.url.host == "sts.us-east-1.amazonaws.com":
            form = parse_qs(request.content.decode())
            assert form["Action"] == ["AssumeRoleWithWebIdentity"] and form["DurationSeconds"] == ["900"]
            state.requested_session = form["RoleSessionName"][0]
            access = "fixture-access-" + str(len(state.publisher_keys) + 1)
            state.publisher_keys[access] = state.requested_session
            if state.sts_status != 200:
                return httpx.Response(
                    state.sts_status,
                    content=f'<ErrorResponse xmlns="{NS[1:-1]}"><Error><Code>AccessDenied</Code><Message>fixture-private-body</Message></Error></ErrorResponse>',
                )
            body = f'<AssumeRoleWithWebIdentityResponse xmlns="{NS[1:-1]}"><AssumeRoleWithWebIdentityResult><Credentials><AccessKeyId>{access}</AccessKeyId><SecretAccessKey>fixture-secret</SecretAccessKey><SessionToken>fixture-session-token</SessionToken><Expiration>{(now + timedelta(minutes=15)).isoformat()}</Expiration></Credentials></AssumeRoleWithWebIdentityResult></AssumeRoleWithWebIdentityResponse>'
            return httpx.Response(200, content=body)
        assert (
            str(request.url) == collectors.AGENT
            and request.method == "GET"
            and request.headers["Authorization"] == state.token_file.read_text().strip()
        )
        if state.agent_raw is not None:
            return httpx.Response(state.agent_status, content=state.agent_raw)
        return httpx.Response(
            state.agent_status,
            json={
                "AccessKeyId": "fixture-agent-access",
                "SecretAccessKey": "fixture-agent-secret",
                "Token": "fixture-agent-session",
                "Expiration": (now + timedelta(hours=6)).isoformat(),
                "RoleArn": state.roles["runner"]["arn"],
                "AccountId": ACCOUNT,
            }
            | state.agent_changes,
        )

    def client(**options):
        assert (
            options["follow_redirects"] is False
            and options["trust_env"] is False
            and options["timeout"] in [5, 15, 30]
        )
        return ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(httpx, "Client", client)

    def begin(intent):
        state.begins.append(deepcopy(intent))
        return intent["acquisition_id"]

    state.begin = begin

    def actor(env):
        kind = "runner" if env["AWS_ACCESS_KEY_ID"].startswith("fixture-agent") else "publisher"
        role = state.roles[kind]
        session = (
            "fixture-pod-session" if kind == "runner" else state.publisher_keys[env["AWS_ACCESS_KEY_ID"]]
        )
        return {
            "Account": ACCOUNT,
            "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{role['name']}/{session}",
            "UserId": ("AROA" + "C" * 17 if state.wrong_identity else role["id"]) + ":" + session,
        }

    state.actor = actor
    state.clock = lambda: state.now
    state.publisher = lambda **kwargs: collectors.publisher_session(
        SID,
        ACCOUNT,
        state.roles["publisher"],
        state.execution,
        state.begin,
        clock=state.clock,
        reader=state.actor,
        **kwargs,
    )
    state.runner = lambda **kwargs: collectors.runner_session(
        SID,
        ACCOUNT,
        state.roles["runner"],
        state.context,
        state.begin,
        clock=state.clock,
        reader=state.actor,
        **kwargs,
    )
    return state


def test_publisher_runs_real_local_signature_verification_then_exchange_and_role_check(setup):
    session, receipt = setup.publisher()
    assert (
        len(setup.requests) == 2
        and len(setup.begins) == 1
        and receipt["provenance"]["kind"] == "verified_github_oidc"
    )
    assert (
        receipt["permission_denial_verified"] is False and receipt["issued_after_barrier_verified"] is False
    )
    text = json.dumps(receipt) + json.dumps(setup.begins) + repr(session)
    assert all(v not in text for v in ["fixture-secret", "fixture-session-token", "fixture-request-token"])
    assert session.environment()["AWS_ACCESS_KEY_ID"].startswith("fixture-access-")


@pytest.mark.parametrize(
    "field",
    [
        "sub",
        "repository_id",
        "repository_owner_id",
        "ref",
        "sha",
        "workflow_sha",
        "workflow_ref",
        "run_id",
        "run_attempt",
        "event_name",
        "runner_environment",
    ],
)
def test_signed_but_wrong_execution_refuses_before_sts_exchange(setup, field):
    setup.oidc_changes[field] = "wrong"
    with pytest.raises(ValueError):
        setup.publisher()
    assert len(setup.requests) == 1


def test_wrong_signature_refuses_before_sts_exchange(setup, monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa

    wrong = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(wrong.public_key()))
    key.update(kid="fixture-key", alg="RS256", use="sig")
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [key]})
    with pytest.raises(jwt.InvalidSignatureError):
        setup.publisher()
    assert len(setup.requests) == 1


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_missing_or_failed_durable_intent_prevents_credential_request(setup, kind):
    def fail(intent):
        raise RuntimeError("intent-not-committed")

    with pytest.raises(RuntimeError, match="intent-not-committed"):
        if kind == "publisher":
            collectors.publisher_session(
                SID, ACCOUNT, setup.roles[kind], setup.execution, fail, clock=setup.clock, reader=setup.actor
            )
        else:
            collectors.runner_session(
                SID, ACCOUNT, setup.roles[kind], setup.context, fail, clock=setup.clock, reader=setup.actor
            )
    assert setup.requests == []


def test_wrong_intent_acknowledgement_prevents_any_token_or_sts_request(setup):
    with pytest.raises(Rejected, match="begin_acknowledgement"):
        collectors.publisher_session(
            SID,
            ACCOUNT,
            setup.roles["publisher"],
            setup.execution,
            lambda intent: "wrong",
            clock=setup.clock,
            reader=setup.actor,
        )
    assert setup.requests == []


@pytest.mark.parametrize("seconds", [-1, 31])
def test_clock_reversal_or_slow_oidc_verification_prevents_sts_exchange(setup, seconds):
    setup.after_oidc = lambda: setattr(setup, "now", setup.now + timedelta(seconds=seconds))
    with pytest.raises(Rejected):
        setup.publisher()
    assert len(setup.requests) == 1


def test_publisher_refuses_changed_role_incarnation_after_exchange(setup):
    setup.wrong_identity = True
    with pytest.raises(Rejected, match="identity_mismatch"):
        setup.publisher()
    assert len(setup.requests) == 2


def test_distinct_publisher_exchange_has_new_session_fingerprint(setup):
    old_session, old = setup.publisher()
    _, new = setup.publisher(previous=old_session)
    assert (
        new["different_snapshot_from_previous"] is True
        and new["session"]["session_sha256"] != old["session"]["session_sha256"]
    )


def test_runner_maps_agent_token_and_preserves_actual_expiry(setup):
    session, receipt = setup.runner()
    assert (
        len(setup.requests) == 1
        and len(setup.begins) == 1
        and session.environment()["AWS_SESSION_TOKEN"] == "fixture-agent-session"
    )
    assert (
        receipt["session"]["remaining_seconds"] == 21600
        and receipt["provenance"]["token_claims_signature_verified_locally"] is False
    )
    assert setup.raw_pod_token not in json.dumps(receipt) + json.dumps(setup.begins)


def test_cached_runner_credentials_are_not_called_fresh_or_retried(setup):
    old_session, old = setup.runner()
    with pytest.raises(Rejected, match="cached_session_not_fresh"):
        setup.runner(previous=old_session)
    assert len(setup.requests) == 2


def test_changed_agent_credentials_create_distinct_snapshot(setup):
    old_session, old = setup.runner()
    setup.agent_changes["AccessKeyId"] = "fixture-agent-fresh-access"
    _, new = setup.runner(previous=old_session)
    assert new["different_snapshot_from_previous"] is True and new["issued_after_barrier_verified"] is False


@pytest.mark.parametrize("field", ["iss", "aud", "sub", "exp", "iat", "nbf"])
def test_wrong_or_expired_projected_token_refuses_before_agent_request(setup, field):
    setup.pod_changes[field] = 0 if field in ["exp"] else 9999999999 if field in ["iat", "nbf"] else "wrong"
    setup.pod_token()
    with pytest.raises(Rejected):
        setup.runner()
    assert setup.requests == [] and setup.begins == []


@pytest.mark.parametrize("field", ["namespace", "serviceaccount", "pod"])
def test_projected_token_must_match_selected_pod_and_service_account_uids(setup, field):
    claims = jwt.decode(setup.raw_pod_token, options={"verify_signature": False})
    claims["kubernetes.io"][field] = "foreign"
    setup.token_file.write_text(setup.sign(claims))
    with pytest.raises(Rejected):
        setup.runner()
    assert setup.requests == []


@pytest.mark.parametrize("field", ["RoleArn", "AccountId", "Token", "Expiration"])
def test_foreign_or_incomplete_agent_response_refuses(setup, field):
    setup.agent_changes[field] = None
    with pytest.raises(Rejected):
        setup.runner()
    assert len(setup.requests) == 1


@pytest.mark.parametrize(
    "status,body",
    [(302, "redirect"), (403, "fixture-private-body"), (200, "not json"), (200, "[]"), (200, "x" * 1000001)],
)
def test_agent_redirect_auth_failure_and_bad_body_are_not_denial_proof(setup, status, body):
    setup.agent_status = status
    setup.agent_raw = body
    with pytest.raises(Rejected) as error:
        setup.runner()
    assert len(setup.requests) == 1 and "fixture-private-body" not in str(error.value)


@pytest.mark.parametrize(
    "key,value",
    [
        ("AWS_CONTAINER_CREDENTIALS_FULL_URI", "http://127.0.0.1/credentials"),
        ("AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE", "/tmp/foreign-token"),
    ],
)
def test_reject_arbitrary_agent_endpoint_or_token_path(setup, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(Rejected):
        setup.runner()
    assert setup.requests == []


def test_unexpected_kubernetes_api_token_refuses_before_agent_request(setup):
    collectors.API_TOKEN.write_text("fixture-api-token")
    with pytest.raises(Rejected):
        setup.runner()
    assert setup.requests == []


def test_projected_volume_symlink_is_supported_without_changing_pinned_path(setup):
    data = setup.token_file.with_name("projected-data")
    setup.token_file.rename(data)
    setup.token_file.symlink_to(data)
    _, receipt = setup.runner()
    assert receipt["provenance"]["kind"] == "fixed_pod_identity_agent"


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_unsupported_role_scope_refuses_before_issuer_io(setup, kind):
    setup.roles[kind]["id"] = "wrong"
    with pytest.raises(Rejected):
        getattr(setup, kind)()
    assert setup.requests == []


def test_expired_signed_github_token_does_not_reach_sts(setup):
    setup.oidc_changes["exp"] = int(setup.now.timestamp()) - 100
    with pytest.raises(jwt.ExpiredSignatureError):
        setup.publisher()
    assert len(setup.requests) == 1


def test_sts_denial_is_a_failed_collection_without_retry_or_raw_message(setup):
    from platform_core.web_identity import AwsFailure

    setup.sts_status = 403
    with pytest.raises(AwsFailure) as error:
        setup.publisher()
    assert len(setup.requests) == 2 and error.value.code == "AccessDenied"
    assert "fixture-private-body" not in str(error.value)


def test_agent_transport_timeout_does_not_retry_or_expose_token(setup, monkeypatch):

    # Exercise the actual HTTP collector's safe error conversion.
    def client(**options):
        def handle(request):
            setup.requests.append(request)
            raise httpx.ReadTimeout("fixture-private-transport")

        return ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(httpx, "Client", client)
    with pytest.raises(Rejected) as error:
        setup.runner()
    assert len(setup.requests) == 1 and "fixture-private-transport" not in str(error.value)


def test_naive_collector_clock_refuses_before_any_issuer_io(setup):
    setup.now = setup.now.replace(tzinfo=None)
    with pytest.raises(Rejected, match="clock"):
        setup.publisher()
    assert setup.requests == [] and setup.begins == []


def test_changed_expiry_for_same_cached_agent_key_is_still_not_fresh(setup):
    old_session, _ = setup.runner()
    setup.agent_changes["Expiration"] = (setup.now + timedelta(hours=7)).isoformat()
    with pytest.raises(Rejected, match="cached_session_not_fresh"):
        setup.runner(previous=old_session)


def test_uploaded_old_receipt_cannot_replace_the_held_session_object(setup):
    _, receipt = setup.runner()
    with pytest.raises(Rejected, match="previous_session"):
        setup.runner(previous=receipt["session"]["session_sha256"])
    assert len(setup.requests) == 1


def test_previous_session_for_another_kind_refuses_before_issuer_io(setup):
    old_session, _ = setup.publisher()
    with pytest.raises(Rejected, match="previous_scope"):
        setup.runner(previous=old_session)
    assert len(setup.requests) == 2


def test_total_collection_includes_both_old_session_rechecks(setup):
    old_session, _ = setup.runner()
    original_actor = setup.actor
    old_delays = iter([15, 1])

    def old_reader(env):
        setup.now += timedelta(seconds=next(old_delays))
        return original_actor(env)

    def new_reader(env):
        setup.now += timedelta(seconds=15)
        return original_actor(env)

    old_session._reader = old_reader
    setup.actor = new_reader
    setup.agent_changes["AccessKeyId"] = "fixture-agent-fresh-access"
    with pytest.raises(Rejected):
        setup.runner(previous=old_session)
    assert len(setup.requests) == 2
