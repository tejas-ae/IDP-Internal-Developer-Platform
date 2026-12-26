"""Prove that both writers of one service are blocked while the native Terraform lock is held.

The order never changes: hold the lock, see both writers succeed, install the three deny policies, see the
same sessions refused, see new sessions refused, then read everything again. After a restart, each step
first looks for its own earlier result. An uncertain write is never sent twice.
"""

import json
import os
import re
import subprocess
import time
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

import httpx

from platform_core.cloud_bootstrap import signed_in_run
from platform_core.delete_execution import CHECKS
from platform_core.deletion_inventory import checksum, object_pin, of_verified_builds, require
from platform_core.local_manifests import service_name
from platform_core.parallel import together
from platform_core.publication_action import ActionPublicationFence
from platform_core.publication_fence import AwsFenceApi, durable_save, target
from platform_core.runner_association import RunnerAssociationReader
from platform_core.runner_contract import Rejected, digest
from platform_core.runner_fence import AwsRunnerFenceApi, RunnerFence, runner_target
from platform_core.runner_jobs import job_manifest
from platform_core.shared_state_reservation import open_shared_reservation
from platform_core.state_reservation import AwsStateReservationApi, state_target
from platform_core.web_identity import AwsFailure
from platform_core.writer_readers import RunnerIdentityStateReader
from platform_core.writer_samples import ROUNDS, runner_requests, stamp

WORKFLOW = ".github/workflows/writer-check.yml"
PUSH_REQUESTS = {"start_upload", "upload_part", "finish_upload", "put_image"}
RUNNER_SECONDS = 1200
POLL_SECONDS = 5
START_SECONDS = 600
END_SECONDS = 1500
# Installing the blocks takes two to three minutes, because each write is preceded by three full reads.
# The publisher watches for 720 seconds and the runner for 1200. Start only while enough of that is left.
PUBLISHER_AGE_SECONDS = 300
RUNNER_AGE_SECONDS = 780
BLOCK_SECONDS = 240


READS = ("batch-get-", "describe-", "get-", "head-", "list-")
# EKS answers with the plain number, the other services with a name.
TOO_MANY = {
    "429",
    "RequestLimitExceeded",
    "Throttling",
    "ThrottlingException",
    "ThrottledException",
    "TooManyRequestsException",
}


def operator_call(arguments, wait=time.sleep):
    """Ask AWS under the selected operator profile. The answer stays in memory.

    Several questions go out at once, and AWS may ask for a pause. Then the same question is repeated.
    A change is sent only once, whatever the answer is.
    """
    for pause in (1, 2, 4):
        try:
            return _send(arguments)
        except AwsFailure as error:
            if error.code not in TOO_MANY or not arguments[1].startswith(READS):
                raise
        wait(pause)
    return _send(arguments)


def _send(arguments):
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_ENDPOINT_URL", "TF_"))}
    environment.update(
        AWS_MAX_ATTEMPTS="1", AWS_RETRY_MODE="standard", AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off"
    )
    result = signed_in_run(
        ["aws", *arguments, "--region", "us-east-1", "--output", "json", "--no-cli-pager"],
        env=environment,
        capture_output=True,
        text=True,
        # A question that is not answered soon is asked again. A change gets the time that it needs.
        timeout=20 if arguments[1].startswith(READS) else 60,
        check=False,
    )
    if result.returncode:
        match = re.search(r"An error occurred \(([A-Za-z0-9.]+)\)", result.stderr)
        raise AwsFailure(match[1] if match else "unclassified")
    return json.loads(result.stdout) if result.stdout.strip() else {}


class KubectlReader:
    """GET one fixed Kubernetes path with the operator's kubectl profile. It has no write method."""

    def __init__(self, prefix):
        self.prefix = list(prefix)

    def get(self, path, follow_redirects=False):
        result = signed_in_run(
            [*self.prefix, "get", "--raw", path], capture_output=True, text=True, timeout=30, check=False
        )
        return httpx.Response(
            200 if result.returncode == 0 else 503,
            text=result.stdout,
            request=httpx.Request("GET", "https://kubernetes.invalid" + path),
        )


def saved(path):
    return json.loads(Path(path).read_text()) if Path(path).exists() else None


def check_operation(binding, attempt, kind):
    """Derive the same Job name after every restart. Kubernetes then refuses a second submission."""
    return str(uuid5(UUID(binding["operation_id"]), f"writer-check/{attempt}/{kind}"))


class CheckJobs:
    """Run the two runner sessions as ordinary reviewed runner Jobs in the service's own namespace."""

    def __init__(self, binding, client, image, source_commit, account, bucket, directory, attempt, pin):
        self.binding, self.client, self.image = deepcopy(binding), client, image
        self.source_commit, self.account, self.bucket = source_commit, account, bucket
        self.root, self.attempt, self.pin = Path(directory), attempt, pin

    def path(self, kind, suffix, attempt=None):
        return self.root / f"attempt-{attempt or self.attempt}" / f"{kind}-{suffix}.json"

    def job(self, kind):
        """Save the record before its first use, so a restart sends the same Job."""
        path = self.path(kind, "record")
        record = saved(path)
        if record is None:
            record = {
                "version": 1,
                "session": kind,
                "service_id": self.binding["service_id"],
                "operation_id": check_operation(self.binding, self.attempt, kind),
                "generation": self.binding["generation"],
                "source_commit": self.source_commit,
                "account_id": self.account,
                "bucket": self.bucket,
                "seconds": RUNNER_SECONDS,
                "created_at": stamp(),
            }
            durable_save(path, record)
        job, parameters = job_manifest(self.client.namespace, self.image, record, digest(record))
        return record, job, parameters

    def start(self, kind):
        record, job, parameters = self.job(kind)
        if self.client.get("job", job["metadata"]["name"]) is None:
            bundle = parameters["data"]["bundleName"]
            if self.client.get("configmap", bundle) is None:
                self.client.create(
                    [
                        {
                            "apiVersion": "v1",
                            "kind": "ConfigMap",
                            "metadata": {"name": bundle, "namespace": self.client.namespace},
                            "immutable": True,
                            "data": {"writer-check.json": json.dumps(record)},
                        }
                    ],
                    "writer-check-input-" + kind,
                )
            # Admission accepts one exact Job at a time. Point it at this one before submitting.
            self.pin(self.client, parameters)
        uid = self.client.submit(job)["uid"]
        durable_save(self.path(kind, "job"), {"uid": uid, "job": job})

    def events(self, kind):
        _, job, _ = self.job(kind)
        result = self.client.call(
            ["logs", "-n", self.client.namespace, "job/" + job["metadata"]["name"], "-c", "runner"],
            "writer-check-log-" + kind,
            allowed=True,
        )
        events = []
        for line in result.stdout.splitlines() if result.returncode == 0 else []:
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict) and value.get("writer_check") == 1:
                events.append({k: v for k, v in value.items() if k != "writer_check"})
        failed = [e for e in events if e["event"] == "finished" and e.get("success") is not True]
        require(not failed, "writer_check_runner_failed_" + str(failed[0].get("reason") if failed else ""))
        return events

    def saw(self, kind, event):
        return any(e["event"] == event for e in self.events(kind))

    def finished(self, kind):
        """Wait for Kubernetes to end the Job too. The last log line comes slightly earlier."""
        entry = saved(self.path(kind, "job"))
        require(entry is not None, "writer_check_" + kind + "_runner_was_never_submitted")
        status = self.client.observe(entry["job"], uid=entry["uid"], seconds=0)["status"]
        if status == "failed":
            self.events(kind)
            raise Rejected("writer_check_runner_failed_without_a_report")
        return status == "complete"

    def known(self):
        """Every check Job of every attempt. The final inventory accepts no other extra Job."""
        return [saved(path) for path in sorted(self.root.glob("attempt-*/*-job.json"))]


class CheckRun:
    """One GitHub run, found by its title. A lost dispatch reply therefore needs no second dispatch."""

    def __init__(self, api, download, selected, path):
        self.api, self.download = api, download
        self.selected, self.path = deepcopy(selected), Path(path)

    def find(self):
        body = self.api("actions/workflows/writer-check.yml/runs?event=workflow_dispatch&per_page=100")
        title = "writer-check-" + self.selected["check_id"]
        rows = [r for r in body["workflow_runs"] if r.get("display_title") == title]
        require(len(rows) < 2, "writer_check_run_is_ambiguous")
        if not rows:
            return None
        run = rows[0]
        require(
            run["head_sha"] == self.selected["source_commit"]
            and run["head_branch"] == "main"
            and run["path"] == WORKFLOW
            and run["run_attempt"] == 1
            and str(run["repository"]["id"])
            == str(run["head_repository"]["id"])
            == self.selected["repository_id"],
            "writer_check_run_changed",
        )
        return run

    def start(self):
        if self.find() is not None:
            return
        require(not self.path.exists(), "writer_check_dispatch_is_unresolved")
        durable_save(self.path, {"requested_at": stamp(), **self.selected})
        self.api(
            "actions/workflows/writer-check.yml/dispatches",
            "POST",
            {
                "ref": "main",
                "inputs": {k: self.selected[k] for k in ("check_id", "service_id", "image_digest")},
            },
        )

    def running(self):
        """Return the run while it can still report. A run that ended early has already failed."""
        run = self.find()
        require(run is None or run["status"] != "completed", "writer_check_publisher_ended_early")
        return run

    def report(self):
        run = self.find()
        if run is None or run["status"] != "completed":
            return None
        report = self.download(run)
        require(
            report.get("success") is True and run["conclusion"] == "success",
            "writer_check_publisher_failed_" + str(report.get("reason", "")),
        )
        require(
            report.get("schema") == 1
            and report["run_id"] == str(run["id"])
            and report["run_attempt"] == "1"
            and report["image_tag"] == "writer-check-" + str(run["id"])
            and all(
                report[k] == self.selected[k]
                for k in ("check_id", "service_id", "image_digest", "source_commit")
            ),
            "writer_check_report_belongs_to_another_run",
        )
        return report


class Registry:
    """Compare the service's images with the admitted builds. The only extra names are check tags.

    A closed release never went online, but its build may have left an image. That one belongs to us too.
    """

    def __init__(self, call, service_id, closed=frozenset()):
        self.call, self.name, self.closed = call, "idp/services/" + service_id, closed

    def images(self):
        body = self.call(["ecr", "describe-images", "--repository-name", self.name])
        require(
            not body.get("nextToken") and not body.get("NextToken"), "writer_check_image_list_is_incomplete"
        )
        return {row["imageDigest"]: sorted(row.get("imageTags", [])) for row in body["imageDetails"]}

    def reconcile(self, published, tag, image_digest):
        images = self.images()
        require(tag in images.get(image_digest, []), "writer_check_tag_is_missing")
        remaining = {
            key: [t for t in tags if key != image_digest or not re.fullmatch(r"writer-check-[0-9]+", t)]
            for key, tags in images.items()
        }
        require(
            of_verified_builds(remaining, self.closed)
            == {key: sorted(tags) for key, tags in published.items()},
            "writer_check_images_do_not_match_the_admitted_builds",
        )
        return images


def published_images(pool, service_id):
    """Read what the catalog admitted, never what the registry claims."""
    with pool.connection() as c:
        rows = c.execute(
            "SELECT r.proof->>'image_digest',r.proof->>'image_tag' FROM catalog.build_results r "
            "JOIN catalog.build_requests b ON b.operation_id=r.operation_id "
            "JOIN catalog.operations o ON o.id=r.operation_id "
            # A return to an earlier version has no run. It published nothing.
            "WHERE b.service_id=%s AND b.run_id IS NOT NULL AND NOT (o.kind='release' AND o.state='failed')",
            (service_id,),
        ).fetchall()
    images = {}
    for image_digest, tag in rows:
        images.setdefault(image_digest, []).append(tag)
    require(bool(images), "writer_check_no_admitted_build")
    return images


def deployment_selection(snapshot, client):
    """Pin the release that is live now, so that an old writer's condition can no longer match."""
    previous = snapshot["execution"]["previous_operation_id"]
    ownership = snapshot["execution"]["plan"]["ownership"]
    rows = [r for r in snapshot["git_writes"] if r["operation_id"] == previous and r["state"] == "published"]
    require(len(rows) == 1, "writer_check_previous_release_is_missing")
    name = service_name(snapshot["binding"]["service_id"])
    response = client.get("/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/" + name)
    require(response.status_code == 200, "writer_check_application_is_unavailable")
    return {
        "branch": ownership["branch"],
        "head": rows[0]["candidate_commit"],
        "application": object_pin(
            response.json(), "Application", name, "argocd", ownership["application_uid"]
        ),
    }


def open_state_lock(pool, binding, backend, guard):
    """Continue the original reservation. Select the current state only when none exists yet."""
    api = AwsStateReservationApi(backend, binding["service_id"])
    try:
        return open_shared_reservation(pool, binding, backend, api, guard)
    except Rejected as error:
        if str(error) != "shared_reservation_selection_required":
            raise
    selected = state_target(api.read(), backend, binding["service_id"])
    return open_shared_reservation(pool, binding, backend, api, guard, selected=selected)


def open_publisher_block(binding, guard, call, account, path):
    sid = binding["service_id"]
    api = AwsFenceApi(call, "idp-publish-" + sid.replace("-", ""), "idp/services/" + sid, AwsFailure)
    journal = saved(path)
    selected = journal["component"]["target"] if journal else target(api.snapshot(), sid, account)
    return ActionPublicationFence(binding, selected, api, guard, partial(durable_save, path), journal=journal)


def open_runner_block(binding, guard, call, account, bucket, path):
    sid = binding["service_id"]
    backend = {
        "bucket": bucket,
        "key": f"operator/identity/services/{sid}/terraform.tfstate",
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": "operator-discovery/identity/" + sid,
        "allowed_account_ids": [account],
    }
    state = RunnerIdentityStateReader(binding, backend, guard)
    associations = RunnerAssociationReader(call, account)
    api = AwsRunnerFenceApi(call, "idp-run-" + sid.replace("-", ""), AwsFailure)
    journal = saved(path)
    if journal:
        selected = journal["target"]
    else:
        (body, observation), role, inventory = together(state.collect, api.snapshot, associations.collect)
        selected = runner_target(
            role, body, backend, observation, sid, account, association_observation=inventory
        )
    return RunnerFence(
        binding,
        selected,
        api,
        guard,
        partial(durable_save, path),
        state_reader=state.observation,
        association_reader=associations.collect,
        journal=journal,
    )


def accept_sessions(events, role_id, requests):
    """Accept one writer only if its own events tell the whole story, in order, for the pinned role."""
    events = [e for e in events if e["event"] != "finished"]
    require(
        [(e["event"], e["session"]) for e in events]
        == [
            ("started", "held"),
            ("allowed", "held"),
            ("refused", "held"),
            ("started", "new"),
            ("refused", "new"),
        ],
        "writer_check_events_are_incomplete",
    )
    held, new = ({e["session_sha256"] for e in rows} for rows in (events[:3], events[3:]))
    require(len(held) == len(new) == 1 and held != new, "writer_check_sessions_were_mixed")
    principal = sha256(role_id.encode()).hexdigest()
    require(
        all(e["principal_sha256"] == principal for e in events if e["event"] == "started"),
        "writer_check_session_used_another_role",
    )
    times = [datetime.fromisoformat(e["at"]) for e in events]
    require(all(t.tzinfo for t in times) and times == sorted(times), "writer_check_events_out_of_order")
    for event in events:
        if event["event"] == "started":
            continue
        require(
            event["results"] == dict.fromkeys(requests, event["event"])
            and (event["event"] == "allowed" or event["rounds"] >= ROUNDS),
            "writer_check_result_is_incomplete",
        )
    return {
        "allowed_at": events[1]["at"],
        "held_session_refused_at": events[2]["first_refused_at"],
        "new_session_refused_at": events[4]["first_refused_at"],
        "requests": sorted(requests),
        "events_sha256": checksum(events),
    }


@dataclass
class Parts:
    lock: Any
    publisher: Any
    runner: Any
    jobs: Any
    run: Any
    registry: Any
    # Both return fresh facts on every call.
    published: Any
    observe: Any
    progress: Any = print


def run_check(parts, *, clock=time.monotonic, sleep=time.sleep, now=lambda: datetime.now(UTC)):
    """Run or continue one check. Any refusal leaves the lock, blocks and records in place."""

    def wait(condition, seconds, reason):
        end = clock() + seconds
        while not (value := condition()):
            require(clock() < end, reason)
            sleep(POLL_SECONDS)
        return value

    def age(timestamp):
        return (now() - datetime.fromisoformat(timestamp)).total_seconds()

    def install(*calls):
        """Settle a lost reply by reading again. The journals never let the same policy go out twice."""
        try:
            return all(call() for call in calls)
        except (AwsFailure, subprocess.TimeoutExpired) as error:
            parts.progress("block not confirmed yet: " + str(getattr(error, "code", "timeout")))
            return False
        except Rejected as error:
            # One slow answer makes a whole reading too old. Nothing was decided with it, so read again.
            if str(error) != "delete_guard_stale_observation":
                raise
            parts.progress("block not confirmed yet: the last reading took too long")
            return False

    require(parts.lock.acquire() is True, "writer_check_state_lock_is_unresolved")
    parts.progress("state lock held")
    image = parts.run.selected["image_digest"]
    steps = [*parts.publisher.journal["steps"].values(), parts.runner.journal]
    if not any(step["state"] in {"dispatched", "observed"} for step in steps):
        parts.jobs.start("held")
        wait(lambda: parts.jobs.saw("held", "allowed"), START_SECONDS, "writer_check_runner_never_ready")
        parts.progress("runner can write")
        parts.run.start()
        run = wait(parts.run.running, START_SECONDS, "writer_check_run_never_appeared")
        tag = "writer-check-" + str(run["id"])
        wait(
            lambda: parts.run.running() and tag in parts.registry.images().get(image, []),
            START_SECONDS,
            "writer_check_publisher_never_ready",
        )
        parts.progress("publisher can write")
        # Once a block exists, no session can show the allowed side again. Start only with time to spare.
        run, events = parts.run.running(), parts.jobs.events("held")
        require(
            run is not None
            and age(run["run_started_at"]) <= PUBLISHER_AGE_SECONDS
            and events[-1]["event"] == "allowed"
            and age(events[-1]["at"]) <= RUNNER_AGE_SECONDS,
            "writer_check_sessions_are_too_old_to_block",
        )
    wait(
        lambda: all(
            together(
                lambda: install(
                    lambda: parts.publisher.install("identity"), lambda: parts.publisher.install("repository")
                ),
                lambda: install(parts.runner.install),
            )
        ),
        BLOCK_SECONDS,
        "writer_check_block_is_unresolved",
    )
    parts.progress("three blocks installed")
    wait(lambda: parts.jobs.finished("held"), END_SECONDS, "writer_check_runner_never_ended")
    report = wait(parts.run.report, END_SECONDS, "writer_check_publisher_never_ended")
    parts.progress("held sessions refused")
    parts.jobs.start("new")
    wait(lambda: parts.jobs.finished("new"), START_SECONDS, "writer_check_new_runner_never_ended")
    parts.progress("new sessions refused")
    sid = parts.run.selected["service_id"]
    sessions = {
        "runner": accept_sessions(
            parts.jobs.events("held") + parts.jobs.events("new"),
            parts.runner.selected["role"]["id"],
            set(runner_requests({"service_id": sid, "bucket": "", "account_id": ""})),
        ),
        "publisher": accept_sessions(report["events"], parts.publisher.selected["role"]["id"], PUSH_REQUESTS),
    }
    images = parts.registry.reconcile(parts.published(), report["image_tag"], image)
    lock = parts.lock.read()
    require(lock is not None, "writer_check_state_lock_is_missing")
    observation = parts.observe(parts.jobs.known())
    return {
        "observed_at": observation["observed_at"],
        "sessions": sessions,
        "images": images,
        "state_lock": lock,
        "observation": observation,
    }


def writer_proof(evidence):
    """Name the three facts that the catalog requires. run_check stops earlier if one is not shown."""
    checks = evidence["observation"]["checks"]
    result = {
        "publication_runs_closed": checks["publication_attempts_observed_terminal"],
        "publisher_access_fenced": checks["publisher_policy_documents_observed"]
        and set(evidence["sessions"]) == {"runner", "publisher"},
        "no_unresolved_catalog_writers": checks["original_runner_jobs_and_pods_observed_terminal"]
        and checks["old_deployment_conditions_invalidated"]
        and checks["runner_policy_document_observed"]
        and bool(evidence["state_lock"]),
    }
    require(
        set(result) == set(CHECKS["writers_fenced"]) and all(v is True for v in result.values()),
        "writer_check_proof_is_incomplete",
    )
    return {
        "checks": result,
        "evidence_mode": "aws",
        "observed_at": evidence["observed_at"],
        "snapshot_sha256": checksum(evidence),
    }
