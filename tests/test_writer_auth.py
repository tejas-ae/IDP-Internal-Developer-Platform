# ruff: noqa: F811
"""Generated GitHub signatures and simulated cluster verification; no live calls."""

import base64
import json
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import httpx
import jwt
import pytest
import test_writer_probe_credentials as credential_tests
from cryptography.hazmat.primitives.asymmetric import rsa
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401
from test_writer_acquisition import setup as acquisition_case  # noqa: F401
from test_writer_barriers import setup as barriers_case  # noqa: F401
from test_writer_context import setup as context_case  # noqa: F401
from test_writer_probe_credentials import setup as issuer_case  # noqa: F401

from platform_core.runner_contract import Rejected
from platform_core.writer_auth import GITHUB_KEYS, TOKEN_REVIEW, HolderTokenVerifier
from platform_core.writer_context import REPOSITORY, WriterHoldingContexts


@pytest.fixture
def setup(context_case, monkeypatch, signing_key):
    s = context_case
    issuer = s["acquisition"]["issuer"]
    contexts = WriterHoldingContexts(s["publisher"], s["runner"])
    verifier = HolderTokenVerifier(contexts, clock=issuer.clock)
    github_read = s["gh"].read
    s["check_run"] = "999"

    def read(path):
        if path == "actions/jobs/345":
            s["gh"].calls.append(path)
            s["gh"].hook(path)
            return deepcopy(s["gh"].job) | {"check_run_url": s["check_url"]}
        return github_read(path)

    s["check_url"] = f"https://api.github.com/repos/{REPOSITORY}/check-runs/999"
    s["gh"].read = read
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    public.update(kid="fixture-key", alg="RS256", use="sig")
    s.update(
        keys={"keys": [public]},
        remote=[],
        key_status=200,
        key_raw=None,
        after_keys=lambda: None,
        review_status=201,
        review_changes={},
        review_raw=None,
        after_review=lambda: None,
    )
    s["claims"] = {
        "publisher": issuer.oidc | {"aud": verifier.audience, "jti": str(uuid4()), "check_run_id": "999"},
        "runner": jwt.decode(issuer.raw_pod_token, options={"verify_signature": False})
        | {"aud": [verifier.audience], "jti": str(uuid4()), "exp": int(issuer.now.timestamp()) + 300},
    }
    c = issuer.context
    user = {
        "username": f"system:serviceaccount:{c['namespace']}:terraform",
        "uid": c["service_account_uid"],
        "groups": [
            "system:serviceaccounts",
            "system:serviceaccounts:" + c["namespace"],
            "system:authenticated",
        ],
        "extra": {
            "authentication.kubernetes.io/pod-name": [c["pod_name"]],
            "authentication.kubernetes.io/pod-uid": [c["pod_uid"]],
            "authentication.kubernetes.io/credential-id": ["JTI=" + s["claims"]["runner"]["jti"]],
        },
    }
    s["review"] = {"authenticated": True, "audiences": [verifier.audience], "user": user}

    def keys(request):
        assert str(request.url) == GITHUB_KEYS and request.method == "GET"
        s["remote"].append("github_keys")
        s["after_keys"]()
        if s["key_raw"] is not None:
            return httpx.Response(s["key_status"], content=s["key_raw"])
        return httpx.Response(s["key_status"], json=s["keys"])

    def client(**options):
        assert options == {"timeout": 5, "follow_redirects": False, "trust_env": False}
        return credential_tests.ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(keys))

    monkeypatch.setattr(httpx, "Client", client)
    old_transport = s["client"]._transport

    def kube(request):
        if request.url.path != TOKEN_REVIEW:
            return old_transport.handle_request(request)
        assert request.method == "POST" and request.url.host == "eks.invalid" and not request.url.query
        s["remote"].append("token_review")
        body = json.loads(request.content)
        assert body["spec"]["audiences"] == [verifier.audience]
        s["after_review"]()
        if s["review_raw"] is not None:
            return httpx.Response(s["review_status"], content=s["review_raw"])
        return httpx.Response(
            s["review_status"],
            json={
                "apiVersion": "authentication.k8s.io/v1",
                "kind": "TokenReview",
                "spec": body["spec"],
                "status": deepcopy(s["review"]),
            }
            | s["review_changes"],
        )

    kube_client = credential_tests.ORIGINAL_CLIENT(
        base_url="https://eks.invalid", transport=httpx.MockTransport(kube)
    )
    s["runner"].client = kube_client
    s.update(verifier=verifier, issuer=issuer, sign=lambda kind: issuer.sign(s["claims"][kind]))
    try:
        yield s
    finally:
        kube_client.close()


MISSING = object()


def rejected(s, kind, token=MISSING):
    value = s["sign"](kind) if token is MISSING else token
    with pytest.raises(Rejected) as error:
        s["verifier"].verify(kind, value)
    assert str(error.value) == "holder_token_verification_failed_no_token_or_response_logged"
    if isinstance(value, str) and value:
        assert value not in str(error.value)
    assert "fixture-private-response" not in str(error.value)
    assert s["verifier"].last_authentication is None


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_verify_pins_original_context_and_omits_tokens_without_authorizing_commands(setup, kind):
    s = setup
    directory = s["acquisition"]["directory"]
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    token = s["sign"](kind)
    result = s["verifier"].verify(kind, token)
    assert result["token_authenticated"] and result["kind"] == kind
    assert all(
        result[k] is False
        for k in [
            "message_integrity_verified",
            "replay_prevention_established",
            "command_authorized",
            "permission_denial_verified",
        ]
    )
    assert token not in json.dumps(result) + repr(s["verifier"]) and "JTI=" not in json.dumps(result)
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before
    assert not s["issuer"].requests and not s["issuer"].begins
    if kind == "publisher":
        assert len(s["gh"].calls) == 18 and s["remote"] == ["github_keys"] and not s["kube_calls"]
    else:
        assert len(s["kube_calls"]) == 12 and s["remote"] == ["token_review"] and not s["gh"].calls
    result["kind"] = "changed"
    assert s["verifier"].last_authentication["kind"] == kind


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize(
    "token", ["", "plain", "a.b", "a.b.c.d", "a=.b.c", "a.b.c\n", "a" * 32769, None, b"bytes"]
)
def test_malformed_tokens_never_reach_remote_verification(setup, kind, token):
    rejected(setup, kind, token=token)
    assert not setup["remote"] and not setup["gh"].calls and not setup["kube_calls"]


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize(
    "field,value",
    [
        ("iat", True),
        ("nbf", "1"),
        ("exp", 0),
        ("iat", -1),
        ("jti", ""),
        ("jti", ["bad"]),
        ("jti", "x" * 257),
        ("jti", None),
    ],
)
def test_invalid_numeric_dates_or_token_id_refuse_before_network(setup, kind, field, value):
    setup["claims"][kind][field] = value
    rejected(setup, kind)
    assert not setup["remote"]


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("change", ["future", "not_yet", "near_expiry", "too_long", "missing_exp"])
def test_token_time_windows_are_checked_with_the_operator_clock(setup, kind, change):
    claims = setup["claims"][kind]
    now = int(setup["issuer"].now.timestamp())
    if change == "future":
        claims.update(iat=now + 6, nbf=now + 6)
    elif change == "not_yet":
        claims["nbf"] = now + 6
    elif change == "near_expiry":
        claims["exp"] = now + 30
    elif change == "too_long":
        claims["exp"] = claims["iat"] + 601
    else:
        claims.pop("exp")
    rejected(setup, kind)
    assert not setup["remote"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("iss", "https://foreign.invalid"),
        ("aud", "sts.amazonaws.com"),
        ("aud", ["wrong"]),
        ("sub", "repo:other:ref:refs/heads/main"),
        ("repository", "other/repo"),
        ("repository_id", "1"),
        ("repository_owner_id", "1"),
        ("ref", "refs/heads/other"),
        ("ref_type", "tag"),
        ("sha", "b" * 40),
        ("workflow_sha", "b" * 40),
        ("workflow_ref", "foreign"),
        ("run_id", "124"),
        ("run_attempt", "2"),
        ("event_name", "pull_request"),
        ("runner_environment", "self-hosted"),
        ("check_run_id", "345"),
        ("check_run_id", 999),
    ],
)
def test_github_token_cannot_change_execution_workflow_repository_or_job(setup, field, value):
    setup["claims"]["publisher"][field] = value
    rejected(setup, "publisher")


def test_github_signature_is_verified_with_real_generated_rsa_keys(setup):
    foreign = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(
        setup["claims"]["publisher"], foreign, algorithm="RS256", headers={"kid": "fixture-key"}
    )
    rejected(setup, "publisher", token)
    assert setup["remote"] == ["github_keys"]


@pytest.mark.parametrize(
    "change", ["missing", "duplicate", "wrong_alg", "wrong_use", "private", "malformed", "weak"]
)
def test_unusable_or_ambiguous_github_keys_refuse(setup, change):
    key = setup["keys"]["keys"][0]
    if change == "missing":
        key["kid"] = "foreign"
    elif change == "duplicate":
        setup["keys"]["keys"].append(deepcopy(key))
    elif change == "wrong_alg":
        key["alg"] = "HS256"
    elif change == "wrong_use":
        key["use"] = "enc"
    elif change == "private":
        key["d"] = "private"
    elif change == "malformed":
        setup["keys"]["keys"] = ["bad"]
    else:
        weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        key.update(json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(weak.public_key())))
    rejected(setup, "publisher")


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("change", ["algorithm", "key_url", "critical", "duplicate"])
def test_token_headers_cannot_choose_a_key_server_or_ambiguous_claims(setup, kind, change):
    token = setup["sign"](kind)
    parts = token.split(".")
    if change == "duplicate":
        payload = json.dumps(setup["claims"][kind])[:-1] + ',"jti":"duplicate"}'
        parts[1] = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    else:
        header = {"alg": "RS256", "kid": "fixture-key"}
        if change == "algorithm":
            header["alg"] = "none"
        elif change == "key_url":
            header["jku"] = "https://foreign.invalid/keys"
        else:
            header["crit"] = ["foreign"]
        parts[0] = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip("=")
    rejected(setup, kind, ".".join(parts))
    assert not setup["remote"]


@pytest.mark.parametrize(
    "change",
    ["issuer", "audience", "extra_audience", "subject", "namespace", "sa_uid", "pod_uid", "pod_name"],
)
def test_runner_local_filters_bind_the_separate_projected_token(setup, change):
    claims = setup["claims"]["runner"]
    private = claims["kubernetes.io"]
    if change == "issuer":
        claims["iss"] = "https://foreign.invalid"
    elif change == "audience":
        claims["aud"] = ["pods.eks.amazonaws.com"]
    elif change == "extra_audience":
        claims["aud"].append("https://kubernetes.default.svc")
    elif change == "subject":
        claims["sub"] = "foreign"
    elif change == "namespace":
        private["namespace"] = "foreign"
    elif change == "sa_uid":
        private["serviceaccount"]["uid"] = str(uuid4())
    elif change == "pod_uid":
        private["pod"]["uid"] = str(uuid4())
    else:
        private["pod"]["name"] = "foreign"
    rejected(setup, "runner")
    assert not setup["remote"]


@pytest.mark.parametrize(
    "change",
    [
        "denied",
        "error",
        "missing_audience",
        "foreign_audience",
        "truthy",
        "uid",
        "user",
        "group",
        "pod_name",
        "pod_uid",
        "jti",
        "missing_extra",
        "spec",
        "kind",
        "version",
    ],
)
def test_runner_requires_current_token_review_audience_and_exact_bound_identity(setup, change):
    review = setup["review"]
    user = review["user"]
    extra = user["extra"]
    if change == "denied":
        review["authenticated"] = False
    elif change == "error":
        review["error"] = "fixture-private-response"
    elif change == "missing_audience":
        review.pop("audiences")
    elif change == "foreign_audience":
        review["audiences"] = ["pods.eks.amazonaws.com"]
    elif change == "truthy":
        review["authenticated"] = "true"
    elif change == "uid":
        user["uid"] = str(uuid4())
    elif change == "user":
        user["username"] = "foreign"
    elif change == "group":
        user["groups"].append("system:masters")
    elif change == "pod_name":
        extra["authentication.kubernetes.io/pod-name"] = ["foreign"]
    elif change == "pod_uid":
        extra["authentication.kubernetes.io/pod-uid"] = [str(uuid4())]
    elif change == "jti":
        extra["authentication.kubernetes.io/credential-id"] = ["JTI=foreign"]
    elif change == "missing_extra":
        user["extra"] = {}
    elif change == "spec":
        setup["review_changes"]["spec"] = {"token": "foreign", "audiences": []}
    elif change == "kind":
        setup["review_changes"]["kind"] = "Other"
    else:
        setup["review_changes"]["apiVersion"] = "authentication.k8s.io/v1beta1"
    rejected(setup, "runner")
    assert setup["remote"] == ["token_review"]


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("change", ["status", "redirect", "json", "oversize"])
def test_remote_errors_are_sanitized_and_never_create_authentication_receipts(setup, kind, change):
    prefix = "key" if kind == "publisher" else "review"
    if change in ["status", "redirect"]:
        setup[prefix + "_status"] = 500 if change == "status" else 302
    else:
        setup[prefix + "_raw"] = b"fixture-private-response" if change == "json" else b"x" * 1048577
    rejected(setup, kind)


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("seconds", [31, -1, 280])
def test_finish_rechecks_total_freshness_clock_direction_and_token_expiry(setup, kind, seconds):
    def advance():
        setup["issuer"].now += timedelta(seconds=seconds)

    setup["after_keys" if kind == "publisher" else "after_review"] = advance
    rejected(setup, kind)


def test_a_valid_github_token_refuses_when_the_current_job_check_run_changes(setup):
    setup["after_keys"] = lambda: setup.update(
        check_url=f"https://api.github.com/repos/{REPOSITORY}/check-runs/1000"
    )
    rejected(setup, "publisher")


def test_a_successful_token_review_refuses_when_the_selected_pod_is_deleted(setup):
    setup["after_review"] = lambda: setup["objects"]["pod"]["metadata"].update(
        deletionTimestamp=setup["issuer"].now.isoformat()
    )
    rejected(setup, "runner")


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_selected_action_scope_and_audience_cannot_be_changed_after_construction(setup, kind):
    setup["verifier"].audience = "sts.amazonaws.com"
    rejected(setup, kind)
    assert not setup["remote"]


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_each_call_verifies_again_without_claiming_replay_protection(setup, kind):
    token = setup["sign"](kind)
    for _ in range(2):
        assert setup["verifier"].verify(kind, token)["replay_prevention_established"] is False
    assert len(setup["remote"]) == 2
    setup["claims"][kind]["exp"] = 0
    rejected(setup, kind)
