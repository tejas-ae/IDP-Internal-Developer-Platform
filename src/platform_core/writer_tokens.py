"""Purpose-token sources for the existing holder TLS client.

Local claim checks are filters, not authentication. The original operator token
verifier still checks signatures or TokenReview and current bound contexts.
"""

import os
import re
import ssl
import stat
import threading
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import certifi
from httpx import URL, Client

from platform_core.ci_contract import identity_receipt
from platform_core.delete_guard import canonical_uuid, validate_binding
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_auth import GITHUB_ISSUER, _json, _token
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID, WORKFLOW

PROJECTED_TOKEN = Path("/var/run/secrets/idp-writer-holder/token")
TOKEN_LIMIT = 32768
RESPONSE_LIMIT = 65536


class _PurposeSource:
    def __init__(self, binding, selected, clock, monotonic):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
            "holder_source_original_action",
        )
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.scope = checksum({"binding": self.binding, "selected": self.selected})
        self.audience = "urn:idp:writer-holder:" + checksum(binding)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.monotonic = monotonic or time.monotonic
        self.poisoned, self.lock = False, threading.Lock()

    def _now(self):
        now = self.clock()
        require(isinstance(now, datetime) and now.tzinfo is not None, "holder_source_clock")
        return now

    def _current(self, audience):
        require(
            audience == self.audience == "urn:idp:writer-holder:" + checksum(self.binding)
            and checksum({"binding": self.binding, "selected": self.selected}) == self.scope,
            "holder_source_changed_scope",
        )

    def _claims(self, token, audience):
        self._current(audience)
        _, claims = _token(token)
        now = self._now().timestamp()
        require(
            all(type(claims.get(k)) is int for k in ("iat", "nbf", "exp"))
            and 0 < claims["iat"] <= claims["nbf"] <= now + 5
            and now + 30 < claims["exp"] <= claims["iat"] + 600
            and isinstance(claims.get("jti"), str)
            and re.fullmatch(r"[A-Za-z0-9_.:-]{1,256}", claims["jti"]),
            "holder_source_token_time",
        )
        return claims

    def __call__(self, audience):
        require(self.lock.acquire(blocking=False), "holder_source_busy")
        try:
            require(not self.poisoned, "holder_source_restart_required")
            self.poisoned = True
            self._current(audience)
            token = self._obtain(audience)
            self._current(audience)
            self.poisoned = False
            return token
        except Exception:
            raise Rejected("holder_source_unavailable_no_token_or_response_logged") from None
        finally:
            self.lock.release()


class GithubPurposeToken(_PurposeSource):
    """Fetch one current job token for the original audience; never exchange AWS roles.

    Each successful call fetches again, without a token cache. Any failure poisons
    this instance. The reviewed execution/check-run selection comes from the
    original holder bootstrap; runtime environment values cannot replace it.
    """

    def __init__(self, binding, execution, check_run_id, *, clock=None, monotonic=None):
        require(
            isinstance(execution, dict)
            and set(execution) == {"source", "run_id", "attempt"}
            and isinstance(execution["source"], str)
            and re.fullmatch(r"[a-f0-9]{40}", execution["source"])
            and all(
                isinstance(execution[k], str) and re.fullmatch(r"[1-9][0-9]*", execution[k])
                for k in ("run_id", "attempt")
            )
            and isinstance(check_run_id, str)
            and re.fullmatch(r"[1-9][0-9]*", check_run_id),
            "holder_source_github_selection",
        )
        super().__init__(binding, {"execution": execution, "check_run_id": check_run_id}, clock, monotonic)

    def _environment(self, audience):
        execution = self.selected["execution"]
        require(
            all(
                os.environ.get(k) == execution[v]
                for k, v in [
                    ("GITHUB_SHA", "source"),
                    ("GITHUB_RUN_ID", "run_id"),
                    ("GITHUB_RUN_ATTEMPT", "attempt"),
                ]
            )
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch",
            "holder_source_github_environment",
        )
        raw = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
        require(
            isinstance(raw, str) and 0 < len(raw) <= 4096 and all(32 < ord(c) < 127 for c in raw),
            "holder_source_github_url",
        )
        parsed = urlsplit(raw)
        require(
            parsed.scheme == "https"
            and parsed.hostname is not None
            and parsed.hostname.endswith(".actions.githubusercontent.com")
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 443)
            and not parsed.fragment,
            "holder_source_github_url",
        )
        query = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=64)
        require(
            not any(key.lower() == "audience" for key, value in query),
            "holder_source_github_existing_audience",
        )
        url = urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, urlencode(query + [("audience", audience)]), "")
        )
        secret = os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
        require(
            isinstance(secret, str)
            and 0 < len(secret) <= TOKEN_LIMIT
            and all(32 < ord(c) < 127 for c in secret),
            "holder_source_github_request_token",
        )
        return url, secret

    def _obtain(self, audience):
        started, tick = self._now(), self.monotonic()
        last_wall, last_tick = started, tick

        def within_budget():
            nonlocal last_wall, last_tick
            now, current = self._now(), self.monotonic()
            require(
                now >= last_wall
                and current >= last_tick
                and (now - started).total_seconds() <= 5
                and current - tick <= 5,
                "holder_source_github_deadline",
            )
            last_wall, last_tick = now, current

        url, secret = self._environment(audience)
        # A direct context avoids environment-controlled roots and TLS key logs.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cafile=certifi.where())
        within_budget()
        with Client(verify=context, timeout=5, follow_redirects=False, trust_env=False) as client:
            with client.stream(
                "GET", url, headers={"Authorization": "Bearer " + secret, "Accept-Encoding": "identity"}
            ) as response:
                del secret
                within_budget()
                require(
                    response.status_code == 200
                    and response.request.method == "GET"
                    and response.request.url == URL(url)
                    and response.headers.get("content-encoding", "identity") == "identity",
                    "holder_source_github_response",
                )
                length = response.headers.get("content-length")
                require(
                    length is None
                    or re.fullmatch(r"[0-9]{1,5}", length)
                    and 0 < int(length) <= RESPONSE_LIMIT,
                    "holder_source_github_response_size",
                )
                raw = bytearray()
                for chunk in response.iter_raw(chunk_size=4096):
                    within_budget()
                    require(len(raw) + len(chunk) <= RESPONSE_LIMIT, "holder_source_github_response_size")
                    raw.extend(chunk)
                require(length is None or len(raw) == int(length), "holder_source_github_response_length")
        within_budget()
        data = _json(raw)
        require(
            isinstance(data, dict)
            and "value" in data
            and set(data) <= {"value", "count"}
            and ("count" not in data or type(data["count"]) is int and data["count"] == 1),
            "holder_source_github_response_shape",
        )
        token = data["value"]
        claims = self._claims(token, audience)
        contract = {
            "repository": REPOSITORY,
            "repository_id": str(REPOSITORY_ID),
            "repository_owner_id": str(OWNER_ID),
            "subject_prefix": f"repo:tejas-ae@{OWNER_ID}/IDP-Internal-Developer-Platform@{REPOSITORY_ID}",
            "ref": "refs/heads/main",
            "workflow": WORKFLOW,
            "audience": audience,
            "issuer": GITHUB_ISSUER,
        }
        execution = self.selected["execution"]
        identity_receipt(claims, contract, execution["source"], execution["run_id"], execution["attempt"])
        require(claims.get("check_run_id") == self.selected["check_run_id"], "holder_source_github_check_run")
        require(self._environment(audience)[0] == url, "holder_source_github_environment_changed")
        within_budget()
        return token


class PodPurposeToken(_PurposeSource):
    """Reread the dedicated kubelet projection, including atomic symlink rotation.

    This never reads the AWS agent/default API token or calls TokenRequest. The
    operator's fresh TokenReview authenticates this locally filtered JWT later.
    """

    def __init__(self, binding, context, *, clock=None, monotonic=None):
        require(
            isinstance(context, dict)
            and set(context) == {"issuer", "namespace", "service_account_uid", "pod_name", "pod_uid"}
            and all(isinstance(value, str) for value in context.values())
            and re.fullmatch(
                r"https://oidc\.eks\.us-east-1\.amazonaws\.com/id/[A-Za-z0-9]{32}", context["issuer"]
            )
            and re.fullmatch(r"idp-run-[a-f0-9]{32}", context["namespace"])
            and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]|[a-z0-9]", context["pod_name"])
            and canonical_uuid(context["service_account_uid"])
            and canonical_uuid(context["pod_uid"]),
            "holder_source_pod_selection",
        )
        require(
            context["namespace"] == "idp-run-" + binding["service_id"].replace("-", ""),
            "holder_source_pod_original_service",
        )
        super().__init__(binding, context, clock, monotonic)

    def _obtain(self, audience):
        started, tick = self._now(), self.monotonic()
        fd = os.open(PROJECTED_TOKEN, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as handle:
            before = os.fstat(handle.fileno())
            require(
                stat.S_ISREG(before.st_mode)
                and before.st_uid in {0, os.getuid()}
                and before.st_nlink == 1
                and stat.S_IMODE(before.st_mode) in {0o400, 0o440}
                and 0 < before.st_size <= TOKEN_LIMIT,
                "holder_source_pod_private_projection",
            )
            raw = handle.read(TOKEN_LIMIT + 1)
            after = os.fstat(handle.fileno())
        attributes = (
            "st_dev",
            "st_ino",
            "st_mode",
            "st_uid",
            "st_gid",
            "st_nlink",
            "st_size",
            "st_mtime_ns",
            "st_ctime_ns",
        )
        require(
            all(getattr(before, key) == getattr(after, key) for key in attributes)
            and 0 < len(raw) <= TOKEN_LIMIT
            and len(raw) == after.st_size,
            "holder_source_pod_projection_changed",
        )
        token = raw.decode("ascii")
        claims = self._claims(token, audience)
        c = self.selected
        require(
            claims.get("iss") == c["issuer"]
            and claims.get("aud") == [audience]
            and claims.get("sub") == "system:serviceaccount:" + c["namespace"] + ":terraform"
            and isinstance(claims.get("kubernetes.io"), dict)
            and claims["kubernetes.io"].get("namespace") == c["namespace"]
            and claims["kubernetes.io"].get("serviceaccount")
            == {"name": "terraform", "uid": c["service_account_uid"]}
            and claims["kubernetes.io"].get("pod") == {"name": c["pod_name"], "uid": c["pod_uid"]},
            "holder_source_pod_claims",
        )
        now, current = self._now(), self.monotonic()
        require(
            started <= now and 0 <= (now - started).total_seconds() <= 5 and 0 <= current - tick <= 5,
            "holder_source_pod_deadline",
        )
        return token
