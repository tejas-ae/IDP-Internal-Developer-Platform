"""Fetch one private job-bound profile, then run the existing publisher holder once."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta

from writer_holder import build_holder

from platform_core.build_admission import GithubReader
from platform_core.deletion_inventory import require
from platform_core.writer_context import REPOSITORY, github_holding_job
from platform_core.writer_exchange import _canonical
from platform_core.writer_mailbox import S3MailboxSocket
from platform_core.writer_messages import _json, _stamp
from platform_core.writer_profile_fetch import FetchGrant, HostedExecution, PublisherProfileFetcher

FAILURE_CODES = frozenset(
    {
        "profile_grant_size",
        "profile_grant_shape",
        "profile_grant_window",
        "profile_grant_url",
        "profile_grant_object",
        "profile_grant_signature",
        "profile_grant_signature_scope",
        "profile_grant_expired",
        "profile_fetch_inputs",
        "profile_fetch_native_source",
        "profile_fetch_native_environment",
        "profile_fetch_original_grant",
        "profile_fetch_repository",
        "profile_fetch_clock",
        "profile_fetch_deadline",
        "profile_fetch_job_inventory",
        "profile_fetch_job_id",
        "profile_fetch_job_time",
        "profile_fetch_check_run",
        "profile_fetch_http_target",
        "profile_fetch_http_response",
        "profile_fetch_http_size",
        "profile_fetch_http_truncated",
        "profile_fetch_http_deadline",
        "profile_fetch_deleted_object",
        "profile_fetch_request_limit",
        "profile_fetch_payload_size",
        "profile_fetch_payload_scope",
        "profile_fetch_payload_window",
        "profile_fetch_holder_scope",
        "profile_fetch_mailbox_scope",
        "profile_fetch_job_changed",
        "profile_fetch_unresolved_no_retry",
        "writer_context_job_inventory",
        "writer_context_job_changed",
        "writer_context_job_steps",
        "writer_context_holding_step_missing",
        "writer_context_setup_incomplete",
        "writer_context_holding_step_not_running",
        "writer_context_later_step_started",
        "holder_mailbox_private_logging_required",
        "github_build_read_failed_no_raw_response_logged",
        "publisher_profile_runtime_window",
        "publisher_holder_result",
        "publisher_diagnostic_job_inventory",
        "publisher_diagnostic_job_id",
        "publisher_diagnostic_job_time",
    }
)


def failure_reason(error):
    """Expose only fixed codes, including a wrapped preflight rejection."""
    reason, seen = "unclassified", set()
    for _ in range(8):
        if error is None or id(error) in seen:
            break
        seen.add(id(error))
        if len(error.args) == 1 and isinstance(error.args[0], str) and error.args[0] in FAILURE_CODES:
            reason = error.args[0]
        error = error.__cause__ if error.__cause__ is not None else error.__context__
    return reason


def bootstrap_diagnostic(raw, binding, nonce, secret_name, *, reader=None, clock=None):
    """Inspect historical grant bytes and this job; never use a storage URL."""
    value = _json(raw)
    require(
        isinstance(value, dict) and "created_at" in value and _canonical(value) == raw, "profile_grant_shape"
    )
    created = _stamp(value["created_at"])
    # This clock is confined to offline structure validation. No fetcher or
    # runtime receives this object, and the URL is never followed.
    grant = FetchGrant(raw, clock=lambda: created)
    execution = HostedExecution(binding, nonce, secret_name)
    require(
        execution.binding == grant["binding_sha256"] and execution.nonce == grant["nonce"],
        "profile_fetch_original_grant",
    )
    reader = reader or GithubReader(REPOSITORY)
    require(reader.repository == REPOSITORY, "profile_fetch_repository")
    now = (clock or (lambda: datetime.now(UTC)))()
    context = execution.context
    jobs = reader.read(
        f"actions/runs/{context['run_id']}/attempts/{context['attempt']}/jobs?per_page=100&page=1"
    )
    require(
        isinstance(jobs, dict) and isinstance(jobs.get("jobs"), list) and len(jobs["jobs"]) == 1,
        "publisher_diagnostic_job_inventory",
    )
    job = jobs["jobs"][0]
    require(
        isinstance(job, dict) and type(job.get("id")) is int and job["id"] > 0,
        "publisher_diagnostic_job_id",
    )
    statuses = {"queued", "pending", "in_progress", "completed", "waiting"}
    conclusions = {None, "success", "failure", "skipped", "cancelled", "timed_out", "neutral"}
    rows = job.get("steps", [])
    safe_steps = []
    if isinstance(rows, list) and len(rows) <= 30:
        for row in rows:
            if not isinstance(row, dict):
                continue
            number = row.get("number")
            safe_steps.append(
                {
                    "number": number if type(number) is int and 0 < number <= 1000 else None,
                    "status": row.get("status") if row.get("status") in statuses else "unexpected",
                    "conclusion": row.get("conclusion")
                    if row.get("conclusion") in conclusions
                    else "unexpected",
                    "started_at_present": row.get("started_at") is not None,
                    "completed_at_present": row.get("completed_at") is not None,
                }
            )

    def check_time(raw_time):
        require(_stamp(raw_time) <= now + timedelta(seconds=5), "publisher_diagnostic_job_time")

    reason = None
    try:
        github_holding_job(jobs, context, job["id"], check_time)
    except Exception as error:
        reason = failure_reason(error)
    execution.current()
    return {
        "diagnostic_only": True,
        "historical_grant_structure_validated": True,
        "grant_expired_now": now >= grant.expires,
        "native_environment_validated": True,
        "job_metadata_validated": reason is None,
        "job_rejection_reason": reason,
        "job_status": job.get("status") if job.get("status") in statuses else "unexpected",
        "job_completed_at_present": job.get("completed_at") is not None,
        "steps": safe_steps,
        "storage_url_used": False,
        "writer_credentials_requested": False,
        "holder_started": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Validate private grant and native metadata without external calls",
    )
    mode.add_argument("--diagnose", action="store_true", help="Inspect grant structure and own job only")
    args = parser.parse_args(argv)
    stage = "grant"
    try:
        raw = os.environ.pop("IDP_HOLDER_FETCH_GRANT", "")
        if args.diagnose:
            stage = "bootstrap_diagnostic"
            result = bootstrap_diagnostic(
                raw.encode("ascii"),
                os.environ.pop("IDP_HOLDER_BINDING", ""),
                os.environ.pop("IDP_HOLDER_NONCE", ""),
                os.environ.pop("IDP_HOLDER_SECRET_NAME", ""),
            )
            del raw
            print(json.dumps(result, sort_keys=True))
            return 0
        grant = FetchGrant(raw.encode("ascii"))
        del raw
        stage = "native_metadata"
        execution = HostedExecution(
            os.environ.pop("IDP_HOLDER_BINDING", ""),
            os.environ.pop("IDP_HOLDER_NONCE", ""),
            os.environ.pop("IDP_HOLDER_SECRET_NAME", ""),
        )
        fetcher = PublisherProfileFetcher(grant, execution)
        if args.check:
            result = {"configuration_validated": True, "external_calls": False}
        else:
            stage = "profile_fetch"
            bundle = fetcher.fetch(build_holder)
            stage = "runtime"
            remaining = min(
                bundle.profile["lifetime_seconds"], int((bundle.expires - grant.clock()).total_seconds())
            )
            require(remaining > 30, "publisher_profile_runtime_window")
            profile = dict(bundle.profile, lifetime_seconds=remaining)
            with S3MailboxSocket(bundle.mailbox, seconds=remaining) as stream:
                runtime = build_holder(profile, bundle.ca, connected_socket=stream.connection)
                completed = runtime.run()
            require(type(completed.get("commands_completed")) is int, "publisher_holder_result")
            result = {
                "commands_completed": completed["commands_completed"],
                "permission_denial_verified": False,
            }
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as error:
        print(
            json.dumps(
                {"publisher_stopped": True, "stage": stage, "reason": failure_reason(error)},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
