# ruff: noqa: F811
"""A full writer check with the real lock, fences and final inventory, against simulated services.

Sessions react to the simulated policies. Nothing here shows how fast or whether real AWS does the same.
"""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401
from test_runner_drain import physical_for
from test_state_reservation import state_case
from test_writer_barriers import setup as barriers  # noqa: F401

from platform_core import publication_action
from platform_core.delete_execution import CHECKS
from platform_core.runner_contract import Rejected, digest
from platform_core.runner_jobs import verify_existing_job
from platform_core.state_reservation import StateReservation
from platform_core.web_identity import AwsFailure
from platform_core.writer_check import (
    PUSH_REQUESTS,
    WORKFLOW,
    CheckJobs,
    CheckRun,
    Parts,
    Registry,
    operator_call,
    run_check,
    writer_proof,
)
from platform_core.writer_samples import ROUNDS, runner_requests, stamp

ACCOUNT = "111122223333"
IMAGE_DIGEST = "sha256:" + "1" * 64
IMAGE = "example@sha256:" + "2" * 64


class Crash(BaseException):
    """Stop the operator at one exact call. No handler in the code under test may swallow it."""


class World:
    """One namespace, one GitHub workflow and one registry, as the operator's clients see them."""

    def __init__(self, barriers, directory):
        self.s, self.directory = barriers, directory
        self.binding = barriers["binding"]
        self.sid = self.binding["service_id"]
        self.namespace = "idp-run-" + self.sid.replace("-", "")
        self.configmaps, self.jobs, self.pinned, self.submitted = {}, {}, None, []
        self.run, self.dispatches = None, 0
        self.published = {IMAGE_DIGEST: ["build-1"], "sha256:" + "3" * 64: ["build-2"]}
        self.extra_images = {}
        self.selected = {
            "check_id": str(uuid4()),
            "service_id": self.sid,
            "image_digest": IMAGE_DIGEST,
            "source_commit": "a" * 40,
            "repository_id": "1417915690",
        }
        self.runner_ignores_block = self.publisher_ignores_block = False
        self.run_age = 30
        *_, self.state_target, self.lock_api, self.lock_saved, _, self.lock_save = state_case(
            self.binding, barriers["catalog"]
        )
        for source, name in [
            (barriers["runner"], "state_reader"),
            (barriers["runner"], "association_reader"),
            (barriers["r_api"], "snapshot"),
        ]:
            setattr(source, name, self.current(getattr(source, name)))
        # Every outside call passes here, so a test can stop the operator at any one of them.
        self.calls, self.crash = 0, None
        for api, name in [
            (self.lock_api, "read"),
            (self.lock_api, "create"),
            (barriers["p_api"], "snapshot"),
            (barriers["p_api"], "put"),
            (barriers["r_api"], "snapshot"),
            (barriers["r_api"], "put"),
        ]:
            setattr(api, name, self.counted(getattr(api, name)))
        for name in ("get", "create", "submit", "observe", "call", "api", "download", "aws"):
            setattr(self, name, self.counted(getattr(self, name)))

    @staticmethod
    def current(read):
        """Real services answer with the current time. A slow test machine must not make them look old."""

        def wrapper():
            now = stamp()
            return {**read(), "started_at": now, "observed_at": now}

        return wrapper

    def counted(self, function):
        def wrapper(*args, **kwargs):
            self.s["catalog"]["observed_at"] = self.s["deployment"]["observed_at"] = stamp()
            self.calls += 1
            number = self.calls
            if self.crash == (number, "before"):
                raise Crash(number)
            result = function(*args, **kwargs)
            if self.crash == (number, "after"):
                raise Crash(number)
            return result

        return wrapper

    # What the sessions see. A policy is enforced as soon as the simulated service stores it.
    def runner_blocked(self):
        return self.s["r_api"].value["runner_fence"] is not None and not self.runner_ignores_block

    def publisher_blocked(self):
        value = self.s["p_api"].value
        return None not in (value["identity_fence"], value["repository_fence"]) and (
            not self.publisher_ignores_block
        )

    def session(self, kind, name, role_id, requests, blocked, base):
        start = datetime.fromisoformat(base) + timedelta(milliseconds=0 if kind == "held" else 10)
        shared = {"session": kind, "session_sha256": sha256(name.encode()).hexdigest()}

        def event(number, name, **values):
            at = (start + timedelta(milliseconds=number)).isoformat()
            return {"event": name, "at": at, **shared, **values}

        events = [event(0, "started", principal_sha256=sha256(role_id.encode()).hexdigest())]
        if kind == "held":
            events.append(event(1, "allowed", results=dict.fromkeys(requests, "allowed")))
        if blocked:
            refused = {"first_refused_at": stamp(), "refused_at": stamp(), "rounds": ROUNDS}
            events.append(event(2, "refused", results=dict.fromkeys(requests, "refused"), **refused))
        return events

    # Kubernetes
    def get(self, kind, name):
        if kind == "configmap":
            return self.configmaps.get(name)
        return self.jobs.get(name, {}).get("object")

    def create(self, objects, label):
        for value in objects:
            assert value["metadata"]["name"] not in self.configmaps
            self.configmaps[value["metadata"]["name"]] = value

    def pin(self, client, parameters):
        assert client is self
        self.pinned = parameters["data"]["jobName"]

    def submit(self, job):
        name = job["metadata"]["name"]
        if name not in self.jobs:
            assert self.pinned == name, "admission would refuse this Job"
            bundle = job["spec"]["template"]["spec"]["volumes"][0]["configMap"]["name"]
            record = json.loads(self.configmaps[bundle]["data"]["writer-check.json"])
            assert digest(record) == job["spec"]["template"]["spec"]["containers"][0]["env"][-1]["value"]
            row = {"job": job, "job_uid": "check-" + name, "service_id": self.sid}
            physical = physical_for(row, datetime.now(UTC))
            physical["pods"]["items"][0]["metadata"]["uid"] = "pod-" + name
            self.jobs[name] = {
                "object": physical["jobs_before"]["items"][0],
                "kind": record["session"],
                "started_at": stamp(),
            }
            self.submitted.append(record["session"])
            self.s["physical"]["jobs_before"]["items"] += physical["jobs_before"]["items"]
            self.s["physical"]["pods"]["items"] += physical["pods"]["items"]
        return {"uid": verify_existing_job(self.jobs[name]["object"], job)}

    def job_events(self, name):
        entry = self.jobs[name]
        role_id = self.s["runner"].selected["role"]["id"]
        requests = set(runner_requests({"service_id": self.sid, "bucket": "", "account_id": ""}))
        blocked = self.runner_blocked()
        events = self.session(
            entry["kind"], "runner-" + entry["kind"], role_id, requests, blocked, entry["started_at"]
        )
        fenced = self.s["r_api"].value["runner_fence"] is not None
        if blocked:
            events.append({"event": "finished", "at": stamp(), "success": True})
        elif fenced or entry["kind"] == "new":
            events.append(
                {"event": "finished", "at": stamp(), "success": False, "reason": "not_refused_in_time"}
            )
        return events

    def observe(self, job, *, uid, seconds):
        assert self.jobs[job["metadata"]["name"]]["object"]["metadata"]["uid"] == uid and seconds == 0
        last = self.job_events(job["metadata"]["name"])[-1]
        status = "running" if last["event"] != "finished" else "complete" if last["success"] else "failed"
        return {"uid": uid, "status": status}

    def call(self, arguments, label, allowed):
        assert arguments[:3] == ["logs", "-n", self.namespace] and allowed is True
        name = arguments[3].removeprefix("job/")
        if name not in self.jobs:
            return SimpleNamespace(returncode=1, stdout="")
        lines = [
            "some unrelated line",
            *(json.dumps({"writer_check": 1, **e}) for e in self.job_events(name)),
        ]
        return SimpleNamespace(returncode=0, stdout="\n".join(lines))

    # GitHub
    def api(self, path, method="GET", body=None):
        if method == "POST":
            assert path == "actions/workflows/writer-check.yml/dispatches" and body["ref"] == "main"
            self.dispatches += 1
            repository = {"id": int(self.selected["repository_id"])}
            self.run = {
                "id": 900,
                "display_title": "writer-check-" + body["inputs"]["check_id"],
                "head_sha": self.selected["source_commit"],
                "head_branch": "main",
                "path": WORKFLOW,
                "run_attempt": 1,
                "repository": repository,
                "head_repository": repository,
                "run_started_at": (datetime.now(UTC) - timedelta(seconds=self.run_age)).isoformat(),
            }
            return {}
        assert path.startswith("actions/workflows/writer-check.yml/runs?")
        if self.run is None:
            return {"workflow_runs": []}
        value = self.s["p_api"].value
        ended = None not in (value["identity_fence"], value["repository_fence"])
        conclusion = ("success" if self.publisher_blocked() else "failure") if ended else None
        status = "completed" if ended else "in_progress"
        return {"workflow_runs": [{**self.run, "status": status, "conclusion": conclusion}]}

    def download(self, run):
        role_id, blocked = self.s["publisher"].selected["role"]["id"], self.publisher_blocked()
        events = []
        for kind in ("held", "new"):
            events += self.session(
                kind, "push-" + kind, role_id, PUSH_REQUESTS, blocked, self.run["run_started_at"]
            )
        report = {
            "schema": 1,
            "run_id": str(run["id"]),
            "run_attempt": "1",
            "image_tag": "writer-check-" + str(run["id"]),
            **{k: self.selected[k] for k in ("check_id", "service_id", "image_digest", "source_commit")},
            "events": events,
            "success": blocked,
        }
        return report if blocked else report | {"reason": "not_refused_in_time"}

    # ECR
    def aws(self, arguments):
        assert arguments == ["ecr", "describe-images", "--repository-name", "idp/services/" + self.sid]
        images = deepcopy(self.published) | self.extra_images
        if self.run is not None:
            images[IMAGE_DIGEST].append("writer-check-" + str(self.run["id"]))
        return {"imageDetails": [{"imageDigest": k, "imageTags": v} for k, v in images.items()]}

    def parts(self):
        """Build every controller again from what was saved, as a restarted operator process does."""
        restarted = self.s["restart"]()
        publisher, runner = restarted.publisher, restarted.runner
        lock = StateReservation(
            self.binding,
            self.state_target,
            self.lock_api,
            publisher.guard,
            self.lock_save,
            journal=self.lock_saved[-1] if self.lock_saved else None,
        )
        bucket = self.state_target["backend"]["bucket"]
        jobs = CheckJobs(
            self.binding, self, IMAGE, "a" * 40, ACCOUNT, bucket, self.directory / "check", 1, self.pin
        )
        return Parts(
            lock=lock,
            publisher=publisher,
            runner=runner,
            jobs=jobs,
            run=CheckRun(self.api, self.download, self.selected, self.directory / "check/run.json"),
            registry=Registry(self.aws, self.sid),
            published=lambda: self.published,
            observe=lambda known: self.s["open"](publisher, runner, check_jobs=known).observe(),
            progress=lambda message: None,
        )

    def check(self, **options):
        ticks = iter(range(0, 10**9, 5))
        return run_check(self.parts(), clock=lambda: next(ticks), sleep=lambda seconds: None, **options)

    def writes(self):
        return {
            "lock": len(self.lock_api.puts),
            "jobs": sorted(self.submitted),
            "runs": self.dispatches,
            "publisher": self.s["p_api"].writes,
            "runner": len(self.s["r_api"].writes),
        }


# Outside calls in one undisturbed check. The restart test stops at each of them.
CALLS = 46
COMPLETE = {
    "lock": 1,
    "jobs": ["held", "new"],
    "runs": 1,
    "publisher": ["identity", "repository"],
    "runner": 1,
}


@pytest.fixture
def world(barriers, tmp_path):
    return World(barriers, tmp_path)


def test_one_run_shows_both_writers_allowed_then_refused_while_the_lock_is_held(world):
    evidence = world.check()
    assert world.writes() == COMPLETE and world.calls == CALLS
    proof = writer_proof(evidence)
    assert set(proof["checks"]) == set(CHECKS["writers_fenced"]) and proof["evidence_mode"] == "aws"
    assert evidence["observation"]["observations"]["runner_work"]["writer_check_jobs"] == 2
    assert evidence["state_lock"] == world.lock_saved[-1]["lock_receipt"]
    # Running it again only reads.
    assert writer_proof(world.check())["checks"] == proof["checks"]
    assert world.writes() == COMPLETE


@pytest.mark.parametrize("moment", ["before", "after"])
@pytest.mark.parametrize("number", range(1, CALLS + 1))
def test_stopping_at_any_call_never_repeats_a_write(world, number, moment):
    """`after` loses the reply of a call that worked. Every stop must end in a safe place."""
    world.crash = (number, moment)
    with pytest.raises(Crash):
        world.check()
    try:
        writer_proof(world.check())
        assert world.writes() == COMPLETE
    except Rejected as error:
        # A stop between the saved "sent" mark and the write itself leaves an unknown outcome.
        assert str(error) in {
            "writer_check_state_lock_is_unresolved",
            "writer_check_dispatch_is_unresolved",
            "writer_check_block_is_unresolved",
        }
        assert all(len(v) == len(set(v)) for v in (world.submitted, world.s["p_api"].writes))
        assert max(len(world.lock_api.puts), world.dispatches, len(world.s["r_api"].writes)) <= 1


def test_a_lost_policy_reply_is_settled_by_reading_in_the_same_run(world):
    for api in (world.s["p_api"], world.s["r_api"]):
        send = api.put

        def lost(*args, send=send):
            send(*args)
            raise AwsFailure("RequestTimeout")

        api.put = lost
    writer_proof(world.check())
    assert world.writes() == COMPLETE


def test_an_answer_that_came_too_late_is_asked_for_again(world, monkeypatch):
    """An answer of AWS once took a minute. The block was in place, and still the removal stopped."""
    late = []

    def fresh(timestamp, now):
        if world.s["p_api"].writes and not late:
            late.append(timestamp)
            raise Rejected("delete_guard_stale_observation")

    monkeypatch.setattr(publication_action, "fresh", fresh)
    writer_proof(world.check())
    assert late and world.writes() == COMPLETE


@pytest.mark.parametrize(
    "fault,reason,blocks",
    [
        ("runner_ignores_block", "runner_failed_not_refused_in_time", 1),
        ("publisher_ignores_block", "publisher_failed_not_refused_in_time", 1),
        ("old_run", "sessions_are_too_old_to_block", 0),
        ("foreign_lock", "state_reservation_preexisting_lock|state_reservation_foreign_lock", 0),
        ("unknown_image", "images_do_not_match_the_admitted_builds", 1),
        ("unknown_job", "runner_drain_job_inventory_changed", 1),
        ("lock_removed", "state_reservation_held_lock_disappeared", 1),
    ],
)
def test_each_fault_stops_without_a_proof_and_keeps_everything(world, fault, reason, blocks):
    if fault.endswith("ignores_block"):
        setattr(world, fault, True)
    elif fault == "old_run":
        world.run_age = 301
    elif fault == "foreign_lock":
        world.lock_api.lock = deepcopy(world.lock_api.state)
    elif fault == "unknown_image":
        world.extra_images["sha256:" + "9" * 64] = ["surprise"]
    elif fault == "unknown_job":
        extra = deepcopy(world.s["physical"]["jobs_before"]["items"][0])
        extra["metadata"].update(uid="another", name="another")
        world.s["physical"]["jobs_before"]["items"].append(extra)
    else:
        download = world.download

        def remove_lock(run):
            world.lock_api.lock = None
            return download(run)

        world.download = remove_lock
    with pytest.raises(Rejected, match=reason):
        world.check()
    assert len(world.s["r_api"].writes) == blocks
    assert (world.lock_api.lock is None) == (fault == "lock_removed")


def test_a_second_attempt_after_the_blocks_cannot_replace_lost_evidence(world):
    world.check()
    parts = world.parts()
    parts.jobs.attempt = 2
    with pytest.raises(Rejected, match="held_runner_was_never_submitted"):
        run_check(parts, sleep=lambda seconds: None)


def test_a_run_from_another_commit_or_a_second_run_is_refused(world):
    parts = world.parts()
    parts.run.start()
    world.run["head_sha"] = "f" * 40
    with pytest.raises(Rejected, match="writer_check_run_changed"):
        parts.run.running()
    listing = parts.run.api
    parts.run.api = lambda path: {"workflow_runs": listing(path)["workflow_runs"] * 2}
    with pytest.raises(Rejected, match="writer_check_run_is_ambiguous"):
        parts.run.running()


def test_an_incomplete_image_list_is_refused(world):
    registry = Registry(lambda arguments: {"imageDetails": [], "NextToken": "more"}, world.sid)
    with pytest.raises(Rejected, match="image_list_is_incomplete"):
        registry.images()


@pytest.mark.parametrize("busy", ["429", "ThrottlingException", "RequestLimitExceeded"])
def test_a_question_is_repeated_when_aws_is_busy_and_a_change_never(monkeypatch, busy):
    sent, pauses, answers = [], [], [busy, busy, None]

    def run(command, **_):
        sent.append(command[1:3])
        code = answers.pop(0)
        failure = f"An error occurred ({code}) when calling the operation: private details"
        return SimpleNamespace(returncode=bool(code), stderr=failure if code else "", stdout='{"found": 1}')

    monkeypatch.setattr("platform_core.writer_check.subprocess.run", run)

    def ask(*arguments):
        return operator_call(list(arguments), pauses.append)

    assert ask("eks", "list-pod-identity-associations") == {"found": 1}
    assert len(sent) == 3 and pauses == [1, 2]
    # AWS may have carried out the first attempt, so nobody sends a change again without looking.
    sent.clear()
    answers[:] = [busy]
    with pytest.raises(AwsFailure, match="aws_request_failed_" + busy):
        ask("iam", "delete-role")
    # A clear refusal is an answer. Asking again would not change it.
    answers[:] = ["AccessDenied"]
    with pytest.raises(AwsFailure, match="AccessDenied"):
        ask("iam", "get-role")
    assert len(sent) == 2 and pauses == [1, 2]
    answers[:] = [busy] * 4
    with pytest.raises(AwsFailure, match=busy):
        ask("iam", "list-roles")
    assert len(sent) == 6 and pauses == [1, 2, 1, 2, 4]
