"""Authenticate a holder token against current original-action contexts.

This internal verifier installs no listener and authorizes no command. The later
transport must bind messages, prevent replay and keep credentials in the holder.
"""

import base64
import json
import re
from copy import deepcopy
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
import jwt

from platform_core.ci_contract import identity_receipt
from platform_core.delete_guard import fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID, WORKFLOW, WriterHoldingContexts

GITHUB_ISSUER = "https://token.actions.githubusercontent.com"
GITHUB_KEYS = GITHUB_ISSUER + "/.well-known/jwks"
TOKEN_REVIEW = "/apis/authentication.k8s.io/v1/tokenreviews"


def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "holder_duplicate_json_key")
        result[key] = value
    return result


def _json(raw):
    return json.loads(raw, object_pairs_hook=_pairs)


def _token(token):
    require(isinstance(token, str) and 0 < len(token) <= 32768, "holder_token_size")
    parts = token.split(".")
    require(
        len(parts) == 3 and all(re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in parts),
        "holder_token_encoding",
    )
    header, claims = [_json(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))) for part in parts[:2]]
    require(
        isinstance(header, dict)
        and {"alg", "kid"}.issubset(header)
        and set(header) <= {"alg", "kid", "typ"}
        and header["alg"] == "RS256"
        and header.get("typ", "JWT") == "JWT"
        and isinstance(header["kid"], str)
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,256}", header["kid"])
        and isinstance(claims, dict),
        "holder_token_shape",
    )
    return header, claims


class HolderTokenVerifier:
    """Pin bearer identity, audience and current holder; do not admit messages.

    contexts contains the concrete trusted readers and their original catalog
    guard. The runner client must authenticate to the reviewed cluster with TLS
    verification and no token-bearing logging hooks. A fresh TokenReview is
    required for every runner verification; offline JWT parsing is only a filter.
    """

    def __init__(self, contexts, *, clock=None):
        require(isinstance(contexts, WriterHoldingContexts), "holder_concrete_contexts_required")
        self.contexts = contexts
        self.clock = clock or (lambda: datetime.now(UTC))
        self.guard = contexts.publisher.guard
        self.binding = deepcopy(contexts.binding)
        self.scope = checksum(self._selection())
        self.audience = "urn:idp:writer-holder:" + checksum(self.binding)
        self.last_authentication = None

    def _selection(self):
        return {
            "binding": self.contexts.binding,
            "publisher": self.contexts.publisher.selected,
            "runner": self.contexts.runner.selected,
        }

    def _now(self):
        now = self.clock()
        require(isinstance(now, datetime) and now.tzinfo is not None, "holder_clock")
        return now

    def _current(self, kind):
        require(
            self.scope == checksum(self._selection())
            and self.contexts.binding == self.binding
            and self.contexts.publisher.guard == self.contexts.runner.guard == self.guard
            and self.audience == "urn:idp:writer-holder:" + checksum(self.binding),
            "holder_selection_changed",
        )
        return self.contexts(kind)

    def _times(self, claims):
        now = self._now().timestamp()
        require(
            all(type(claims.get(k)) is int for k in ("iat", "nbf", "exp"))
            and 0 < claims["iat"] <= claims["nbf"] <= now + 5
            and claims["iat"] <= now + 5
            and now + 30 < claims["exp"] <= claims["iat"] + 600
            and isinstance(claims.get("jti"), str)
            and re.fullmatch(r"[A-Za-z0-9_.:-]{1,256}", claims["jti"]),
            "holder_token_time_or_identifier",
        )

    def _github_job(self):
        reader = self.contexts.publisher
        job = reader.reader.read(f"actions/jobs/{reader.selected['job_id']}")
        # Reuse the exact job/step checks, then bind its separate check-run ID.
        reader._job({"total_count": 1, "jobs": [job]})
        url = job.get("check_run_url")
        prefix = f"https://api.github.com/repos/{REPOSITORY}/check-runs/"
        require(
            isinstance(url, str)
            and url.startswith(prefix)
            and re.fullmatch(r"[1-9][0-9]*", url[len(prefix) :]),
            "holder_github_check_run",
        )
        return url[len(prefix) :]

    def _github(self, token, header, claims):
        require(
            claims.get("iss") == GITHUB_ISSUER and claims.get("aud") == self.audience,
            "holder_github_audience",
        )
        check_run = self._github_job()
        require(claims.get("check_run_id") == check_run, "holder_github_job_identity")
        with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
            response = client.get(GITHUB_KEYS)
        require(
            response.status_code == 200
            and response.request.method == "GET"
            and str(response.request.url) == GITHUB_KEYS
            and len(response.content) <= 65536,
            "holder_github_keys_response",
        )
        keys = _json(response.content)["keys"]
        require(isinstance(keys, list) and 0 < len(keys) <= 20, "holder_github_keys_shape")
        require(all(isinstance(k, dict) for k in keys), "holder_github_keys_shape")
        selected = [k for k in keys if k.get("kid") == header["kid"]]
        require(len(selected) == 1, "holder_github_key_ambiguous")
        key = selected[0]
        require(
            key.get("kty") == "RSA"
            and key.get("alg") == "RS256"
            and key.get("use") == "sig"
            and not any(k in key for k in ("d", "p", "q", "dp", "dq", "qi")),
            "holder_github_key_type",
        )
        public = jwt.PyJWK.from_dict(key, algorithm="RS256").key
        require(2048 <= public.key_size <= 8192, "holder_github_key_size")
        verified = jwt.decode(
            token,
            public,
            algorithms=["RS256"],
            audience=self.audience,
            issuer=GITHUB_ISSUER,
            options={
                "require": ["exp", "iat", "nbf", "sub", "aud", "iss", "jti"],
                "strict_aud": True,
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
            },
        )
        require(verified == claims, "holder_github_decoding_changed")
        execution = self.contexts.publisher.selected["context"]
        contract = {
            "repository": REPOSITORY,
            "repository_id": str(REPOSITORY_ID),
            "repository_owner_id": str(OWNER_ID),
            "subject_prefix": f"repo:tejas-ae@{OWNER_ID}/IDP-Internal-Developer-Platform@{REPOSITORY_ID}",
            "ref": "refs/heads/main",
            "workflow": WORKFLOW,
            "audience": self.audience,
            "issuer": GITHUB_ISSUER,
        }
        identity_receipt(verified, contract, execution["source"], execution["run_id"], execution["attempt"])
        require(self._github_job() == check_run, "holder_github_job_changed")

    def _pod(self, token, claims):
        reader = self.contexts.runner
        c = reader.selected["context"]
        user = "system:serviceaccount:" + c["namespace"] + ":terraform"
        private = claims.get("kubernetes.io")
        require(
            claims.get("iss") == c["issuer"]
            and claims.get("aud") == [self.audience]
            and claims.get("sub") == user
            and isinstance(private, dict)
            and private.get("namespace") == c["namespace"]
            and private.get("serviceaccount") == {"name": "terraform", "uid": c["service_account_uid"]}
            and private.get("pod") == {"name": c["pod_name"], "uid": c["pod_uid"]},
            "holder_pod_claims",
        )
        spec = {"token": token, "audiences": [self.audience]}
        response = reader.client.post(
            TOKEN_REVIEW,
            json={"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview", "spec": spec},
            follow_redirects=False,
        )
        url = urlsplit(str(response.request.url))
        require(
            response.status_code == 201
            and response.request.method == "POST"
            and (url.scheme, url.netloc) == reader.origin
            and url.path == TOKEN_REVIEW
            and not url.query
            and len(response.content) <= 1048576,
            "holder_token_review_response",
        )
        result = _json(response.content)
        require(
            result.get("apiVersion") == "authentication.k8s.io/v1"
            and result.get("kind") == "TokenReview"
            and result.get("spec") == spec,
            "holder_token_review_scope",
        )
        status = result.get("status", {})
        require(
            status.get("authenticated") is True
            and not status.get("error")
            and status.get("audiences") == [self.audience],
            "holder_token_review_denied_or_wrong_audience",
        )
        identity = status.get("user", {})
        extra = identity.get("extra", {})
        require(
            identity.get("username") == user
            and identity.get("uid") == c["service_account_uid"]
            and sorted(identity.get("groups", []))
            == sorted(
                ["system:serviceaccounts", "system:serviceaccounts:" + c["namespace"], "system:authenticated"]
            )
            and extra.get("authentication.kubernetes.io/pod-name") == [c["pod_name"]]
            and extra.get("authentication.kubernetes.io/pod-uid") == [c["pod_uid"]]
            and extra.get("authentication.kubernetes.io/credential-id") == ["JTI=" + claims["jti"]],
            "holder_token_review_bound_identity",
        )

    def verify(self, kind, token):
        self.last_authentication = None
        try:
            require(kind in {"publisher", "runner"}, "holder_kind")
            started = self._now()
            header, claims = _token(token)
            self._times(claims)
            before = self._current(kind)
            if kind == "publisher":
                self._github(token, header, claims)
            else:
                self._pod(token, claims)
            after = self._current(kind)
            require(before["context"] == after["context"], "holder_context_changed")
            finished = self._now()
            require(finished >= started, "holder_clock_reversed")
            fresh(started.isoformat(), finished)
            self._times(claims)
            result = {
                "classification": "Current original-action holder bearer token verification; no command authorization",
                "binding_sha256": checksum(self.binding),
                "selection_sha256": self.scope,
                "kind": kind,
                "started_at": started.isoformat(),
                "observed_at": finished.isoformat(),
                "expires_at": datetime.fromtimestamp(claims["exp"], UTC).isoformat(),
                "token_identity_sha256": checksum({k: claims[k] for k in ("iss", "sub", "aud", "jti")}),
                "token_authenticated": True,
                "message_integrity_verified": False,
                "replay_prevention_established": False,
                "command_authorized": False,
                "permission_denial_verified": False,
            }
            self.last_authentication = deepcopy(result)
            return result
        except Exception:
            raise Rejected("holder_token_verification_failed_no_token_or_response_logged") from None
