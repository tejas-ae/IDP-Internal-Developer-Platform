"""Shared rules for the writer check: how one AWS answer is read and when a session counts as blocked.

A writer proves its own block. It first shows that a request is allowed, keeps repeating that request
while the operator installs the deny policies, and records when AWS starts to refuse it. The runner
image, the GitHub job and the operator all use this file, so it needs only the standard library.
"""

import hashlib
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime

REFUSED = {"AccessDenied", "AccessDeniedException"}
# IAM changes reach AWS services gradually, so one refusal is not enough.
ROUNDS = 3
PAUSE_SECONDS = 5


class SampleFailure(RuntimeError):
    """The session did not show what the check needs. The message is safe to log."""


def stamp():
    return datetime.now(UTC).isoformat()


def session_digest(credentials):
    """Tell sessions apart without recording a key."""
    return hashlib.sha256(credentials["AWS_ACCESS_KEY_ID"].encode()).hexdigest()


def call(arguments, credentials, *, timeout=60):
    """Run one AWS command with credentials that stay in memory. Return its answer and its error code."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("AWS_") and key.lower() not in {"http_proxy", "https_proxy", "all_proxy"}
    }
    environment.update(
        credentials,
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_MAX_ATTEMPTS="1",
        AWS_PAGER="",
    )
    try:
        result = subprocess.run(
            ["aws", *arguments, "--region", "us-east-1", "--output", "json", "--no-cli-pager"],
            env=environment,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "timeout"
    if result.returncode == 0:
        return (json.loads(result.stdout) if result.stdout.strip() else {}), None
    match = re.search(r"An error occurred \(([A-Za-z0-9.]{1,80})\)", result.stderr)
    return None, match[1] if match else "unclassified"


def outcome(code, allowed):
    """Classify one answer. `allowed` holds the codes that prove permission; None means success."""
    if code in REFUSED:
        return "refused"
    if code in allowed:
        return "allowed"
    # A request chosen to be harmless must never succeed by surprise.
    return "changed" if code is None else "unclear"


def expect(results, wanted, reason):
    if not results or set(results.values()) != {wanted}:
        raise SampleFailure(reason)
    return results


def wait_until_refused(attempt, *, seconds, may_be_allowed, clock=time.monotonic, sleep=time.sleep):
    """Repeat one round of harmless requests until AWS refuses all of them several times in a row."""
    end = clock() + seconds
    streak, first, rounds = 0, None, 0
    while clock() < end:
        results = attempt()
        rounds += 1
        if "changed" in results.values():
            raise SampleFailure("request_took_effect")
        if "allowed" in results.values() and not may_be_allowed:
            raise SampleFailure("new_session_is_still_allowed")
        if set(results.values()) == {"refused"}:
            first = first or stamp()
            streak += 1
            if streak == ROUNDS:
                return {
                    "first_refused_at": first,
                    "refused_at": stamp(),
                    "rounds": rounds,
                    "results": results,
                }
        else:
            streak, first = 0, None
        sleep(PAUSE_SECONDS)
    raise SampleFailure("not_refused_in_time")


def runner_requests(record):
    """Two real write requests that AWS stops for another reason while they are still allowed.

    The deletion operator already holds the lock object and the repository already exists. Permission is
    checked first, so an allowed request ends at that collision and a blocked one ends at the refusal.
    """
    sid = record["service_id"]
    return {
        "state_lock_write": (
            [
                "s3api",
                "put-object",
                "--bucket",
                record["bucket"],
                "--key",
                f"services/{sid}/terraform.tfstate.tflock",
                "--if-none-match",
                "*",
                "--body",
                "/work/writer-check-body.json",
                "--server-side-encryption",
                "AES256",
                "--expected-bucket-owner",
                record["account_id"],
            ],
            {"PreconditionFailed"},
        ),
        "repository_create": (
            [
                "ecr",
                "create-repository",
                "--repository-name",
                "idp/services/" + sid,
                "--image-tag-mutability",
                "IMMUTABLE",
                "--tags",
                "Key=Project,Value=idp",
                "Key=ServiceId,Value=" + sid,
                "Key=ManagedBy,Value=terraform",
            ],
            {"RepositoryAlreadyExistsException"},
        ),
    }


def require_session(credentials, account, role, *, request=call):
    """Confirm who AWS says this session is. This call works even when everything else is denied."""
    actor, code = request(["sts", "get-caller-identity"], credentials)
    if (
        code is not None
        or actor["Account"] != account
        or not actor["Arn"].startswith(f"arn:aws:sts::{account}:assumed-role/{role}/")
    ):
        raise SampleFailure("unexpected_session_identity")
    return hashlib.sha256(actor["UserId"].split(":")[0].encode()).hexdigest()


def sample(kind, credentials, account, role, emit, *, allow, attempt, seconds, request=call, **timing):
    """Follow one session. `held` stays open across the block, `new` is opened after it."""
    session = {"session": kind, "session_sha256": session_digest(credentials)}
    principal = require_session(credentials, account, role, request=request)
    emit("started", **session, principal_sha256=principal)
    if kind == "held":
        results = expect(allow(), "allowed", "session_was_not_allowed_before_the_block")
        emit("allowed", **session, results=results)
    refused = wait_until_refused(attempt, seconds=seconds, may_be_allowed=kind == "held", **timing)
    # An expired session is refused too. Asking again shows that this one is still valid.
    require_session(credentials, account, role, request=request)
    emit("refused", **session, **refused)


def runner_sample(record, credentials, emit, *, request=call, **timing):
    requests = runner_requests(record)

    def attempt():
        return {
            name: outcome(request(arguments, credentials)[1], allowed)
            for name, (arguments, allowed) in requests.items()
        }

    sample(
        record["session"],
        credentials,
        record["account_id"],
        "idp-run-" + record["service_id"].replace("-", ""),
        emit,
        allow=attempt,
        attempt=attempt,
        seconds=record["seconds"],
        request=request,
        **timing,
    )
