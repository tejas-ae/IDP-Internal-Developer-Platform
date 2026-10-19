"""Collect one bounded writer session through its original credential path.

No CLI/workflow/Pod is installed here. Trusted callers provide original role and
Pod selections and a durable, one-shot begin callback. These observations are
not permission-denial, issuance-time, catalog-admission or writer-closure proof.
"""

import json
import os
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import jwt
from github_identity_check import verified_identity

from platform_core.ci_contract import identity_receipt
from platform_core.delete_guard import canonical_uuid, fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.web_identity import exchange_token
from platform_core.writer_session import WriterSession, writer_role

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/writer-probes.yml"
AGENT = "http://169.254.170.23/v1/credentials"
TOKEN_FILE = Path("/var/run/secrets/pods.eks.amazonaws.com/serviceaccount/eks-pod-identity-token")
API_TOKEN = Path("/var/run/secrets/kubernetes.io/serviceaccount/token")


def _time(clock):
    value = clock()
    require(isinstance(value, datetime) and value.tzinfo is not None, "writer_credentials_clock")
    return value


def _fresh(started, clock):
    now = _time(clock)
    require(now >= started, "writer_credentials_clock_reversed")
    fresh(started.isoformat(), now)
    return now


def _begin(begin, intent, previous):
    require(callable(begin), "writer_credentials_durable_begin_required")
    require(previous is None or isinstance(previous, WriterSession), "writer_credentials_previous_session")
    prior = previous.verify() if previous is not None else None
    require(
        prior is None or prior["kind"] == intent["kind"] and prior["role_sha256"] == checksum(intent["role"]),
        "writer_credentials_previous_scope",
    )
    intent = {
        **intent,
        "acquisition_id": str(uuid4()),
        "previous_session_sha256": prior["session_sha256"] if prior else None,
    }
    # The trusted callback must commit original-action scope and refuse replay.
    require(begin(deepcopy(intent)) == intent["acquisition_id"], "writer_credentials_begin_acknowledgement")
    return intent


def _finish(session, intent, provenance, previous, started, clock):
    observation = session.verify()
    prior = None
    if previous is not None:
        prior = previous.verify()
        require(
            prior["session_sha256"] == intent["previous_session_sha256"],
            "writer_credentials_previous_changed",
        )
        require(
            observation["session_sha256"] != prior["session_sha256"],
            "writer_credentials_cached_session_not_fresh",
        )
    finished = _fresh(started, clock)
    require(
        all(
            (datetime.fromisoformat(value["expires_at"]) - finished).total_seconds() > 30
            for value in (observation, prior)
            if value is not None
        ),
        "writer_credentials_lifetime_insufficient",
    )
    return session, {
        "classification": "Issuer-path collection and original role/session observation; no denial or issuance-time proof",
        "acquisition_id": intent["acquisition_id"],
        "intent_sha256": checksum(intent),
        "provenance": provenance,
        "session": observation,
        "different_snapshot_from_previous": None if previous is None else True,
        "issued_after_barrier_verified": False,
        "permission_denial_verified": False,
    }


def publisher_session(service_id, account, role, execution, begin, *, previous=None, clock=None, reader=None):
    clock = clock or (lambda: datetime.now(UTC))
    started = _time(clock)
    selected = writer_role(service_id, account, "publisher", role)
    require(
        isinstance(execution, dict) and set(execution) == {"source", "run_id", "attempt"},
        "writer_credentials_execution",
    )
    execution = deepcopy(execution)
    require(
        all(isinstance(execution[k], str) for k in execution)
        and re.fullmatch(r"[a-f0-9]{40}", execution["source"])
        and all(re.fullmatch(r"[1-9][0-9]*", execution[k]) for k in ("run_id", "attempt")),
        "writer_credentials_execution",
    )
    contract = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    contract["workflow"] = WORKFLOW
    session_name = "idp-writer-" + uuid4().hex
    intent = _begin(
        begin,
        {
            "kind": "publisher",
            "role": selected,
            "service_id": service_id,
            "execution": execution,
            "workflow": WORKFLOW,
            "session_name": session_name,
        },
        previous,
    )
    token, claims = verified_identity(contract)
    try:
        expected = identity_receipt(
            claims, contract, execution["source"], execution["run_id"], execution["attempt"]
        )
        _fresh(started, clock)
        credentials = exchange_token(token, selected["arn"], session_name)
    finally:
        del token
    session = WriterSession(
        service_id,
        account,
        "publisher",
        selected,
        credentials,
        clock=clock,
        reader=reader,
        session_name=session_name,
    )
    del credentials
    return _finish(
        session,
        intent,
        {"kind": "verified_github_oidc", "execution_sha256": checksum(expected)},
        previous,
        started,
        clock,
    )


def _pod_context(context, selected):
    require(
        isinstance(context, dict)
        and set(context) == {"issuer", "namespace", "service_account_uid", "pod_name", "pod_uid"},
        "writer_credentials_pod_context",
    )
    context = deepcopy(context)
    issuer = urlsplit(context["issuer"]) if isinstance(context["issuer"], str) else None
    require(
        issuer is not None
        and issuer.scheme == "https"
        and issuer.netloc == "oidc.eks.us-east-1.amazonaws.com"
        and re.fullmatch(r"/id/[A-Za-z0-9]{32}", issuer.path)
        and not issuer.query
        and not issuer.fragment
        and context["namespace"] == selected["name"]
        and canonical_uuid(context["service_account_uid"])
        and canonical_uuid(context["pod_uid"])
        and isinstance(context["pod_name"], str)
        and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]|[a-z0-9]", context["pod_name"]),
        "writer_credentials_pod_context",
    )
    return context


def _pod_token(context, clock):
    require(
        os.environ.get("AWS_CONTAINER_CREDENTIALS_FULL_URI") == AGENT
        and os.environ.get("AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE") == str(TOKEN_FILE)
        and not API_TOKEN.exists(),
        "writer_credentials_pod_environment",
    )
    try:
        with TOKEN_FILE.open("rb") as handle:
            raw = handle.read(65537)
        require(0 < len(raw) <= 65536, "writer_credentials_pod_token_size")
        token = raw.decode().strip()
        header = jwt.get_unverified_header(token)
        # Consistency checks only: the fixed agent authenticates this JWT.
        claims = jwt.decode(token, options={"verify_signature": False})
        now = _time(clock).timestamp()
        require(
            header.get("alg") == "RS256" and isinstance(header.get("kid"), str) and bool(header["kid"]),
            "writer_credentials_pod_token_header",
        )
        require(
            claims.get("iss") == context["issuer"]
            and claims.get("sub") == "system:serviceaccount:" + context["namespace"] + ":terraform"
            and claims.get("aud") in ("pods.eks.amazonaws.com", ["pods.eks.amazonaws.com"])
            and all(type(claims.get(k)) is int for k in ("exp", "iat", "nbf"))
            and claims["exp"] > now + 30
            and claims["iat"] <= now + 5
            and claims["nbf"] <= now + 5
            and claims["exp"] > max(claims["iat"], claims["nbf"]),
            "writer_credentials_pod_token_claims",
        )
        kube = claims.get("kubernetes.io", {})
        require(
            kube.get("namespace") == context["namespace"]
            and kube.get("serviceaccount") == {"name": "terraform", "uid": context["service_account_uid"]}
            and kube.get("pod") == {"name": context["pod_name"], "uid": context["pod_uid"]},
            "writer_credentials_pod_token_binding",
        )
    except OSError, UnicodeError, jwt.PyJWTError, TypeError, ValueError, AttributeError:
        raise Rejected("writer_credentials_pod_token_invalid") from None
    return token


def _agent_credentials(token):
    try:
        with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", AGENT, headers={"Authorization": token}) as response:
                require(response.status_code == 200, "writer_credentials_agent_unavailable")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    require(len(data) <= 1000000, "writer_credentials_agent_response_size")
        result = json.loads(data)
    except httpx.HTTPError, ValueError, UnicodeError:
        raise Rejected("writer_credentials_agent_response_invalid") from None
    require(isinstance(result, dict), "writer_credentials_agent_response_invalid")
    return result


def runner_session(service_id, account, role, context, begin, *, previous=None, clock=None, reader=None):
    clock = clock or (lambda: datetime.now(UTC))
    started = _time(clock)
    selected = writer_role(service_id, account, "runner", role)
    context = _pod_context(context, selected)
    # Projected volumes may use symlinks; retain the fixed kubelet-injected path.
    token = _pod_token(context, clock)
    intent = _begin(
        begin,
        {"kind": "runner", "role": selected, "service_id": service_id, "pod_context": context},
        previous,
    )
    try:
        _fresh(started, clock)
        value = _agent_credentials(token)
    finally:
        del token
    require(
        value.get("RoleArn", selected["arn"]) == selected["arn"]
        and value.get("AccountId", account) == account,
        "writer_credentials_agent_scope",
    )
    credentials = {
        "AccessKeyId": value.get("AccessKeyId"),
        "SecretAccessKey": value.get("SecretAccessKey"),
        "SessionToken": value.get("Token"),
        "Expiration": value.get("Expiration"),
    }
    session = WriterSession(service_id, account, "runner", selected, credentials, clock=clock, reader=reader)
    del credentials, value
    return _finish(
        session,
        intent,
        {
            "kind": "fixed_pod_identity_agent",
            "pod_context_sha256": checksum(context),
            "token_claims_signature_verified_locally": False,
        },
        previous,
        started,
        clock,
    )
