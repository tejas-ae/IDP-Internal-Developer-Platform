"""Fetch one job-bound publisher profile; no issuer, journal or transport startup."""

import hashlib
import os
import re
import ssl
import time
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from urllib.parse import parse_qsl, urlsplit

import certifi
from httpx import URL, Client

from platform_core.build_admission import GithubReader
from platform_core.delete_guard import canonical_uuid, fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap_deadline import PROFILE_FETCH_SECONDS
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID, WORKFLOW, github_holding_job
from platform_core.writer_exchange import _canonical
from platform_core.writer_mailbox import GET_HEADERS, MailboxPlan, quiet_http
from platform_core.writer_messages import _hash, _json, _stamp

BODY_LIMIT = 98304
REQUEST_LIMIT = 128
NATIVE = {
    "GITHUB_ACTIONS": "true",
    "GITHUB_REPOSITORY": REPOSITORY,
    "GITHUB_REPOSITORY_ID": str(REPOSITORY_ID),
    "GITHUB_REPOSITORY_OWNER_ID": str(OWNER_ID),
    "GITHUB_REF": "refs/heads/main",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
    "GITHUB_WORKFLOW_REF": f"{REPOSITORY}/{WORKFLOW}@refs/heads/main",
    "GITHUB_JOB": "hold",
    "GITHUB_RUN_ATTEMPT": "1",
    "RUNNER_ENVIRONMENT": "github-hosted",
    "RUNNER_OS": "Linux",
    "RUNNER_ARCH": "X64",
}


@dataclass(frozen=True, repr=False)
class FetchGrant:
    raw: bytes
    clock: object = None

    def __post_init__(self):
        require(isinstance(self.raw, bytes) and 0 < len(self.raw) <= 16384, "profile_grant_size")
        value = _json(self.raw)
        require(
            _canonical(value) == self.raw
            and isinstance(value, dict)
            and set(value)
            == {
                "schema",
                "binding_sha256",
                "nonce",
                "bucket",
                "owner",
                "created_at",
                "expires_at",
                "url",
                "certificate_sha256",
                "ca_sha256",
            }
            and type(value["schema"]) is int
            and value["schema"] == 1
            and all(_hash(value[k]) for k in ("binding_sha256", "certificate_sha256", "ca_sha256"))
            and canonical_uuid(value["nonce"])
            and isinstance(value["bucket"], str)
            and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", value["bucket"])
            and isinstance(value["owner"], str)
            and re.fullmatch(r"[0-9]{12}", value["owner"]),
            "profile_grant_shape",
        )
        object.__setattr__(self, "data", MappingProxyType(value))
        object.__setattr__(self, "clock", self.clock or (lambda: datetime.now(UTC)))
        object.__setattr__(self, "created", _stamp(value["created_at"]))
        object.__setattr__(self, "expires", _stamp(value["expires_at"]))
        require(30 <= (self.expires - self.created).total_seconds() <= 900, "profile_grant_window")
        self._url()
        self.remaining()

    def __getitem__(self, key):
        return self.data[key]

    def __repr__(self):
        return "FetchGrant(private_capabilities=1)"

    def _url(self):
        raw = self["url"]
        require(
            isinstance(raw, str) and 0 < len(raw) <= 8192 and all(32 < ord(c) < 127 for c in raw),
            "profile_grant_url",
        )
        url = urlsplit(raw)
        require(
            url.scheme == "https"
            and url.netloc == f"{self['bucket']}.s3.us-east-1.amazonaws.com"
            and not url.fragment
            and not url.username
            and not url.password
            and url.path == f"/holder-bootstrap/{self['binding_sha256']}/{self['nonce']}/publisher.json",
            "profile_grant_object",
        )
        pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=8, strict_parsing=True)
        q = dict(pairs)
        require(
            len(q) == len(pairs)
            and set(q) - {"X-Amz-Security-Token"}
            == {
                "X-Amz-Algorithm",
                "X-Amz-Credential",
                "X-Amz-Date",
                "X-Amz-Expires",
                "X-Amz-SignedHeaders",
                "X-Amz-Signature",
            }
            and q["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256"
            and q["X-Amz-SignedHeaders"] == GET_HEADERS
            and re.fullmatch(r"[a-f0-9]{64}", q["X-Amz-Signature"])
            and re.fullmatch(r"[1-9][0-9]{1,2}", q["X-Amz-Expires"])
            and 30 <= int(q["X-Amz-Expires"]) <= 900,
            "profile_grant_signature",
        )
        issued = datetime.strptime(q["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        credential = re.fullmatch(
            r"((?:AKIA|ASIA)[A-Z0-9]{16})/([0-9]{8})/us-east-1/s3/aws4_request", q["X-Amz-Credential"]
        )
        require(
            credential is not None
            and credential[2] == issued.strftime("%Y%m%d")
            and (
                (credential[1].startswith("ASIA") and bool(q.get("X-Amz-Security-Token")))
                or (credential[1].startswith("AKIA") and "X-Amz-Security-Token" not in q)
            )
            and self.created <= issued <= self.created.replace(microsecond=0) + timedelta(seconds=5)
            and self.expires <= issued + timedelta(seconds=int(q["X-Amz-Expires"])),
            "profile_grant_signature_scope",
        )

    def remaining(self):
        now = self.clock()
        require(
            isinstance(now, datetime)
            and now.tzinfo is not None
            and self.created <= now + timedelta(seconds=5)
            and now < self.expires,
            "profile_grant_expired",
        )
        return (self.expires - now).total_seconds()


class HostedExecution:
    """Native metadata is a local filter; purpose verification authenticates separately."""

    def __init__(self, binding_hash, nonce, secret_name):
        require(
            _hash(binding_hash)
            and canonical_uuid(nonce)
            and secret_name == f"IDP_HOLDER_{binding_hash}_{nonce.replace('-', '')}".upper(),
            "profile_fetch_inputs",
        )
        self.binding, self.nonce = binding_hash, nonce
        self.expected = {
            **NATIVE,
            **{k: os.environ.get(k) for k in ("GITHUB_SHA", "GITHUB_WORKFLOW_SHA", "GITHUB_RUN_ID")},
        }
        require(
            isinstance(self.expected["GITHUB_SHA"], str)
            and re.fullmatch(r"[a-f0-9]{40}", self.expected["GITHUB_SHA"])
            and self.expected["GITHUB_WORKFLOW_SHA"] == self.expected["GITHUB_SHA"]
            and isinstance(self.expected["GITHUB_RUN_ID"], str)
            and re.fullmatch(r"[1-9][0-9]*", self.expected["GITHUB_RUN_ID"]),
            "profile_fetch_native_source",
        )
        self.context = {
            "source": self.expected["GITHUB_SHA"],
            "run_id": self.expected["GITHUB_RUN_ID"],
            "attempt": "1",
        }
        self.current()

    def current(self):
        require(
            all(os.environ.get(k) == v for k, v in self.expected.items()), "profile_fetch_native_environment"
        )


@dataclass(repr=False)
class FetchedPublisher:
    profile: dict
    ca: str
    mailbox: MailboxPlan
    expires: datetime

    def __repr__(self):
        return "FetchedPublisher(private_profile=True)"


def validate_payload(raw, grant, execution, job, build_holder):
    require(isinstance(raw, bytes) and 0 < len(raw) <= BODY_LIMIT, "profile_fetch_payload_size")
    value = _json(raw)
    require(
        isinstance(value, dict)
        and _canonical(value) == raw
        and set(value)
        == {
            "schema",
            "binding_sha256",
            "nonce",
            "job_id",
            "created_at",
            "expires_at",
            "profile",
            "ca_pem",
            "mailbox",
        }
        and type(value["schema"]) is int
        and value["schema"] == 1
        and value["binding_sha256"] == execution.binding == grant["binding_sha256"]
        and value["nonce"] == execution.nonce == grant["nonce"]
        and type(value["job_id"]) is int
        and value["job_id"] == job["id"],
        "profile_fetch_payload_scope",
    )
    now = grant.clock()
    created, expires = _stamp(value["created_at"]), _stamp(value["expires_at"])
    fresh(value["created_at"], now)
    require(
        grant.created <= created <= now + timedelta(seconds=5)
        and now + timedelta(seconds=30) < expires <= grant.expires,
        "profile_fetch_payload_window",
    )
    p, ca = value["profile"], value["ca_pem"]
    require(
        isinstance(p, dict)
        and isinstance(ca, str)
        and 0 < len(ca) <= 65536
        and "PRIVATE KEY" not in ca
        and hashlib.sha256(ca.encode("ascii")).hexdigest() == grant["ca_sha256"]
        and p.get("kind") == "publisher"
        and p.get("context") == execution.context
        and p.get("check_run_id") == job["check_run_id"]
        and p.get("account") == grant["owner"]
        and checksum(p.get("binding")) == execution.binding
        and p.get("endpoint", {}).get("certificate_sha256") == grant["certificate_sha256"]
        and p["endpoint"].get("address") == "127.0.0.1"
        and p.get("userspace_proxy") is None
        and type(p.get("lifetime_seconds")) is int
        and 1 <= p["lifetime_seconds"] <= 900,
        "profile_fetch_holder_scope",
    )
    plan = MailboxPlan(value["mailbox"], p["binding"], "holder", clock=grant.clock)
    require(
        plan.owner == grant["owner"] and plan.bucket == grant["bucket"] and expires <= plan.expires,
        "profile_fetch_mailbox_scope",
    )
    # Narrow the local transport deadline too; signed URLs themselves are not revoked.
    plan = MailboxPlan(
        value["mailbox"] | {"expires_at": expires.isoformat()}, p["binding"], "holder", clock=grant.clock
    )
    build_holder(p, ca, clock=grant.clock)
    return FetchedPublisher(deepcopy(p), ca, plan, expires)


class PublisherProfileFetcher:
    def __init__(self, grant, execution, *, reader=None, monotonic=None, sleep=None):
        require(
            isinstance(grant, FetchGrant)
            and isinstance(execution, HostedExecution)
            and execution.binding == grant["binding_sha256"]
            and execution.nonce == grant["nonce"],
            "profile_fetch_original_grant",
        )
        self.grant, self.execution = grant, execution
        self.reader = reader or GithubReader(REPOSITORY)
        require(self.reader.repository == REPOSITORY, "profile_fetch_repository")
        self.monotonic, self.sleep = monotonic or time.monotonic, sleep or time.sleep
        self.used = False

    def _remaining(self):
        self.execution.current()
        now, tick = self.grant.clock(), self.monotonic()
        require(now >= self.last_wall and tick >= self.last_tick, "profile_fetch_clock")
        self.last_wall, self.last_tick = now, tick
        left = min(self.deadline - tick, 120 - (now - self.started).total_seconds(), self.grant.remaining())
        require(left > 0, "profile_fetch_deadline")
        return left

    def _job(self):
        self._remaining()
        c = self.execution.context
        value = self.reader.read(
            f"actions/runs/{c['run_id']}/attempts/{c['attempt']}/jobs?per_page=100&page=1"
        )
        self._remaining()
        require(
            isinstance(value, dict) and isinstance(value.get("jobs"), list) and len(value["jobs"]) == 1,
            "profile_fetch_job_inventory",
        )
        job = value["jobs"][0]
        require(
            isinstance(job, dict) and type(job.get("id")) is int and job["id"] > 0, "profile_fetch_job_id"
        )

        def check_time(raw):
            require(_stamp(raw) <= self.grant.clock() + timedelta(seconds=5), "profile_fetch_job_time")

        pin = github_holding_job(value, c, job["id"], check_time)
        prefix = f"https://api.github.com/repos/{REPOSITORY}/check-runs/"
        url = job.get("check_run_url")
        require(
            isinstance(url, str)
            and url.startswith(prefix)
            and re.fullmatch(r"[1-9][0-9]*", url[len(prefix) :]),
            "profile_fetch_check_run",
        )
        return pin | {"check_run_id": url[len(prefix) :]}

    def fetch(self, build_holder):
        require(not self.used, "profile_fetch_already_used")
        self.used = True
        try:
            quiet_http()
            self.started = self.last_wall = self.grant.clock()
            self.last_tick = self.monotonic()
            self.deadline = self.last_tick + PROFILE_FETCH_SECONDS
            self._remaining()
            job = self._job()
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_verify_locations(cafile=certifi.where())
            url = self.grant["url"]
            with Client(verify=context, trust_env=False, follow_redirects=False, timeout=2) as client:
                for _ in range(REQUEST_LIMIT):
                    quiet_http()
                    request_deadline = self.monotonic() + min(5, self._remaining())
                    headers = {
                        "x-amz-expected-bucket-owner": self.grant["owner"],
                        "Accept-Encoding": "identity",
                    }
                    with client.stream(
                        "GET", url, headers=headers, timeout=min(2, self._remaining())
                    ) as response:
                        self._remaining()
                        require(
                            response.request.method == "GET"
                            and response.request.url == URL(url)
                            and response.headers.get("content-encoding", "identity") == "identity",
                            "profile_fetch_http_target",
                        )
                        if response.status_code == 404:
                            require(
                                "x-amz-delete-marker" not in response.headers, "profile_fetch_deleted_object"
                            )
                            raw = None
                        else:
                            require(
                                response.status_code == 200
                                and response.headers.get("content-type") == "application/json"
                                and response.headers.get("x-amz-server-side-encryption") == "AES256"
                                and response.headers.get("cache-control") == "no-store",
                                "profile_fetch_http_response",
                            )
                            length = response.headers.get("content-length", "")
                            require(
                                re.fullmatch(r"[1-9][0-9]{0,5}", length) and int(length) <= BODY_LIMIT,
                                "profile_fetch_http_size",
                            )
                            data = bytearray()
                            for block in response.iter_raw(chunk_size=4096):
                                self._remaining()
                                require(
                                    self.monotonic() < request_deadline
                                    and len(data) + len(block) <= int(length),
                                    "profile_fetch_http_size",
                                )
                                data.extend(block)
                            require(len(data) == int(length), "profile_fetch_http_truncated")
                            raw = bytes(data)
                    self._remaining()
                    require(self.monotonic() < request_deadline, "profile_fetch_http_deadline")
                    if raw is None:
                        self.sleep(min(1, self._remaining()))
                        continue
                    result = validate_payload(raw, self.grant, self.execution, job, build_holder)
                    require(self._job() == job, "profile_fetch_job_changed")
                    self._remaining()
                    return result
                raise Rejected("profile_fetch_request_limit")
        except Exception:
            raise Rejected("profile_fetch_unresolved_no_retry") from None
