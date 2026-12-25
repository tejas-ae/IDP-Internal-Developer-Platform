"""Simulated AWS answers: these tests run both writers' own code, but prove nothing about live AWS."""

import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

import platform_core.runner_contract as contract
import platform_core.writer_samples as samples
from platform_core.runner_contract import Rejected, digest, validate_writer_check
from platform_core.writer_check import PUSH_REQUESTS, accept_sessions
from platform_core.writer_samples import SampleFailure

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = "111122223333"
ROLE_ID = "AROA" + "A" * 17


def load(path, **modules):
    """Import a script the way its own environment does, with its neighbours under their short names."""
    before = {name: sys.modules.get(name) for name in modules}
    sys.modules.update(modules)
    try:
        spec = importlib.util.spec_from_file_location("loaded_" + Path(path).stem, ROOT / path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for name, value in before.items():
            if value is None:
                sys.modules.pop(name)
            else:
                sys.modules[name] = value
    return module


@pytest.fixture(scope="module")
def entry():
    return load("deploy/runner/entry.py", contract=contract, samples=samples)


@pytest.fixture(scope="module")
def publisher():
    identity = load("scripts/github_identity_check.py")
    return load(
        "scripts/publisher_writer_check.py",
        github_identity_check=identity,
        publish_service_image=load("scripts/publish_service_image.py", github_identity_check=identity),
    )


class Aws:
    """Answer like AWS does: check permission first, then report the collision or accept the request."""

    def __init__(self, sid, role):
        self.sid, self.role = sid, role
        self.role_id = ROLE_ID
        # `blocked` is asked once per request, so a test can switch or flap it in the middle.
        self.blocked = lambda credentials: False
        self.expired, self.lock_held = set(), True
        self.requests, self.tags = [], {}
        self.manifest = json.dumps({"schemaVersion": 2, "service": sid})
        self.digest = "sha256:" + hashlib.sha256(self.manifest.encode()).hexdigest()
        self.uploads, self.finished = {}, []

    def __call__(self, arguments, credentials):
        key = credentials["AWS_ACCESS_KEY_ID"]
        operation = arguments[1]
        self.requests.append((key, operation))
        if key in self.expired:
            return None, "ExpiredToken"
        if operation == "get-caller-identity":
            return {
                "Account": ACCOUNT,
                "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{self.role}/session",
                "UserId": self.role_id + ":session",
            }, None
        if self.blocked(key):
            return None, "AccessDenied" if operation == "put-object" else "AccessDeniedException"
        values = dict(zip(arguments[2::2], arguments[3::2]))
        if operation == "put-object":
            return (None, "PreconditionFailed") if self.lock_held else ({}, None)
        if operation == "create-repository":
            return None, "RepositoryAlreadyExistsException"
        assert values["--repository-name"] == "idp/services/" + self.sid
        if operation == "batch-get-image":
            image = {"imageManifest": self.manifest, "imageManifestMediaType": "application/test"}
            return {"images": [image] if values["--image-ids"].endswith(self.digest) else []}, None
        if operation == "initiate-layer-upload":
            upload = str(uuid4())
            self.uploads[upload] = False
            return {"uploadId": upload}, None
        if operation == "upload-layer-part":
            assert Path(values["--layer-part-blob"].removeprefix("fileb://")).stat().st_size == 5242880
            self.uploads[values["--upload-id"]] = True
            return {}, None
        if operation == "complete-layer-upload":
            assert self.uploads.pop(values["--upload-id"]) is True
            self.finished.append(values["--layer-digests"])
            return {}, None
        assert operation == "put-image" and values["--image-manifest"] == self.manifest
        if values["--image-tag"] in self.tags:
            return None, "ImageAlreadyExistsException"
        self.tags[values["--image-tag"]] = self.digest
        return {}, None


def key(name):
    return {"AWS_ACCESS_KEY_ID": name, "AWS_SECRET_ACCESS_KEY": "s", "AWS_SESSION_TOKEN": "t"}


class Clock:
    """A clock that moves only when the code under test waits."""

    def __init__(self, on_sleep=lambda: None):
        self.value, self.on_sleep = 0, on_sleep

    def __call__(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds
        self.on_sleep()


@pytest.fixture
def runner():
    sid = str(uuid4())
    aws = Aws(sid, "idp-run-" + sid.replace("-", ""))
    record = {
        "version": 1,
        "session": "held",
        "service_id": sid,
        "operation_id": str(uuid4()),
        "generation": 3,
        "source_commit": "a" * 40,
        "account_id": ACCOUNT,
        "bucket": "idp-state-" + "b" * 20,
        "seconds": 600,
        "created_at": datetime.now(UTC).isoformat(),
    }
    return aws, record


def run_runner(aws, record, credentials, clock=None):
    events, clock = [], clock or Clock()

    def emit(event, **values):
        events.append({"event": event, "at": samples.stamp(), **values})

    try:
        samples.runner_sample(record, credentials, emit, request=aws, clock=clock, sleep=clock.sleep)
    except SampleFailure as failure:
        return events, str(failure)
    return events, None


def block_after(aws, waits):
    """Let the block take effect after a number of pauses, as a real policy change would."""
    count = [0]

    def step():
        count[0] += 1
        if count[0] == waits:
            aws.blocked = lambda key: True

    return Clock(step)


def test_runner_shows_allowed_then_refused_and_a_new_session_is_refused_at_once(runner):
    aws, record = runner
    held, failure = run_runner(aws, record, key("one"), block_after(aws, 2))
    assert failure is None
    new, failure = run_runner(aws, record | {"session": "new"}, key("two"))
    assert failure is None
    result = accept_sessions(held + new, ROLE_ID, set(samples.runner_requests(record)))
    assert result["requests"] == ["repository_create", "state_lock_write"]
    assert "one" not in json.dumps(held) and ACCOUNT not in json.dumps(held + new)


def test_one_refusal_is_not_enough_while_a_policy_change_is_still_spreading(runner):
    aws, record = runner
    # Refused, refused, allowed, then refused for good. Both requests of a round get the same answer.
    answers = iter([False] * 2 + [True] * 4 + [False] * 2 + [True] * 100)
    aws.blocked = lambda key: next(answers)
    events, failure = run_runner(aws, record, key("one"))
    assert failure is None and events[-1]["event"] == "refused"
    assert events[-1]["rounds"] == 6


def test_a_block_that_never_works_ends_with_a_clear_failure(runner):
    aws, record = runner
    events, failure = run_runner(aws, record, key("one"))
    assert failure == "not_refused_in_time" and events[-1]["event"] == "allowed"


def test_a_session_that_was_never_allowed_proves_nothing(runner):
    aws, record = runner
    aws.blocked = lambda key: True
    assert run_runner(aws, record, key("one"))[1] == "session_was_not_allowed_before_the_block"


def test_an_expired_session_is_not_reported_as_blocked(runner):
    aws, record = runner
    clock = Clock(lambda: aws.expired.add("one"))
    assert run_runner(aws, record, key("one"), clock)[1] == "not_refused_in_time"

    # Refused three times, but expired by the time AWS is asked again who this is.
    aws.expired.clear()
    count = iter(range(1, 100))

    def blocked(name):
        number = next(count)
        if number == 8:
            aws.expired.add(name)
        return number > 2

    aws.blocked = blocked
    assert run_runner(aws, record, key("one"))[1] == "unexpected_session_identity"


def test_a_new_session_that_still_works_is_a_failure(runner):
    aws, record = runner
    assert run_runner(aws, record | {"session": "new"}, key("two"))[1] == "new_session_is_still_allowed"


def test_a_missing_lock_stops_the_check_at_once(runner):
    aws, record = runner
    aws.lock_held = False
    _, failure = run_runner(aws, record, key("one"))
    assert failure == "session_was_not_allowed_before_the_block"
    assert [name for _, name in aws.requests].count("put-object") == 1


def test_another_role_is_refused_before_any_request(runner):
    aws, record = runner
    aws.role = "idp-run-" + "0" * 32
    assert run_runner(aws, record, key("one"))[1] == "unexpected_session_identity"
    assert [name for _, name in aws.requests] == ["get-caller-identity"]


@pytest.mark.parametrize(
    "change",
    [
        {"session": "other"},
        {"version": True},
        {"generation": 1},
        {"source_commit": "b" * 40},
        {"account_id": "1"},
        {"bucket": "somebody-elses-bucket"},
        {"seconds": 5000},
        {"created_at": (datetime.now(UTC) - timedelta(minutes=31)).isoformat()},
        {"created_at": "yesterday"},
        {"extra": 1},
    ],
)
def test_the_image_accepts_only_its_own_fresh_record(runner, change):
    _, record = runner

    def validate(value, environment=None):
        sha = digest(value)
        environment = environment or {
            "RUNNER_SERVICE_ID": value["service_id"],
            "RUNNER_OPERATION_ID": value["operation_id"],
            "RUNNER_GENERATION": str(value["generation"]),
            "RUNNER_APPROVAL_SHA256": sha,
        }
        validate_writer_check(value, record_sha=sha, environment=environment, source_commit="a" * 40)

    validate(record)
    with pytest.raises(Rejected, match="writer_check"):
        validate(record | change)
    with pytest.raises(Rejected, match="writer_check_environment"):
        validate(record, {"RUNNER_SERVICE_ID": record["service_id"]})


def test_the_job_prints_one_line_per_event_and_never_a_key(entry, runner, monkeypatch, capsys, tmp_path):
    aws, record = runner
    source = tmp_path / "record.json"
    source.write_text(json.dumps(record))
    build = tmp_path / "build.json"
    build.write_text(json.dumps({"source_commit": "a" * 40}))
    monkeypatch.setattr(entry, "WRITER_CHECK", source)
    monkeypatch.setattr(
        entry,
        "Path",
        lambda value: {
            "/opt/runner/build.json": build,
            "/work/writer-check-body.json": tmp_path / "body.json",
        }.get(value, tmp_path / "absent"),
    )
    monkeypatch.setattr(entry, "pod_session", lambda: key("ASIASECRETKEY"))
    clock = block_after(aws, 1)
    monkeypatch.setattr(
        entry,
        "runner_sample",
        lambda r, c, e: samples.runner_sample(r, c, e, request=aws, clock=clock, sleep=clock.sleep),
    )
    for name, value in {
        "RUNNER_SERVICE_ID": record["service_id"],
        "RUNNER_OPERATION_ID": record["operation_id"],
        "RUNNER_GENERATION": "3",
        "RUNNER_APPROVAL_SHA256": digest(record),
        "AWS_CONTAINER_CREDENTIALS_FULL_URI": entry.CREDENTIALS_URI,
        "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE": entry.CREDENTIALS_TOKEN,
    }.items():
        monkeypatch.setenv(name, value)
    for name in (
        "AWS_PROFILE",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "PYTHONPATH",
    ):
        monkeypatch.delenv(name, raising=False)
    assert entry.check_writer() == 0
    output = capsys.readouterr().out
    lines = [json.loads(line) for line in output.splitlines()]
    assert [line["event"] for line in lines] == ["started", "allowed", "refused", "finished"]
    assert all(line["writer_check"] == 1 for line in lines) and "ASIASECRETKEY" not in output

    monkeypatch.setenv("AWS_PROFILE", "somebody")
    assert entry.check_writer() == 1
    last = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert last["success"] is False and last["reason"] == "unexpected_credential_or_cli_override"


@pytest.fixture
def push(publisher):
    sid = str(uuid4())
    role = "idp-publish-" + sid.replace("-", "")
    aws = Aws(sid, role)
    environment = {
        "IDP_CHECK_ID": str(uuid4()),
        "IDP_SERVICE_ID": sid,
        "IDP_IMAGE_DIGEST": aws.digest,
        "IDP_PUBLISH_ROLE_ARN": f"arn:aws:iam::{ACCOUNT}:role/{role}",
        "GITHUB_RUN_ID": "77",
    }
    opened = []

    def run(clock):
        report = {"events": [], "success": False}

        def open_session(contract, arn, run_id):
            assert contract["workflow"] == publisher.WORKFLOW
            assert arn == f"arn:aws:iam::{ACCOUNT}:role/{role}"
            opened.append(key("session-" + str(len(opened))))
            return opened[-1], {"run_id": run_id}

        try:
            publisher.check(
                report,
                lambda: None,
                environment=environment,
                open_session=open_session,
                request=aws,
                clock=clock,
                sleep=clock.sleep,
            )
        except SampleFailure as failure:
            report["reason"] = str(failure)
        return report

    return aws, environment, run


def test_publisher_pushes_for_real_and_is_then_refused_on_every_request(push):
    aws, _, run = push
    report = run(block_after(aws, 3))
    assert report["success"] is True
    result = accept_sessions(report["events"], ROLE_ID, PUSH_REQUESTS)
    assert result["requests"] == sorted(PUSH_REQUESTS)
    # One finished layer and one extra name on the published image. Waiting adds nothing more.
    assert aws.tags == {"writer-check-77": aws.digest} and len(aws.finished) == 1
    assert ACCOUNT not in json.dumps(report["events"])


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("never_blocked", "not_refused_in_time"),
        ("already_blocked", "push_was_not_possible_before_the_block"),
        ("unknown_image", "published_image_was_not_found"),
        ("only_the_held_session", "new_session_is_still_allowed"),
    ],
)
def test_publisher_reports_why_the_check_failed(push, fault, reason):
    aws, environment, run = push
    clock = block_after(aws, 3)
    if fault == "never_blocked":
        clock = Clock()
    elif fault == "already_blocked":
        aws.blocked = lambda key: True
    elif fault == "unknown_image":
        environment["IDP_IMAGE_DIGEST"] = "sha256:" + "0" * 64
    else:
        clock.on_sleep = lambda: setattr(aws, "blocked", lambda key: key == "session-0")
    report = run(clock)
    assert report["success"] is False and report["reason"] == reason


@pytest.mark.parametrize(
    "name,value",
    [
        ("IDP_SERVICE_ID", "../5f0c1d2e-0000-4000-8000-00000000000a"),
        ("IDP_CHECK_ID", "check"),
        ("IDP_IMAGE_DIGEST", "latest"),
        ("IDP_PUBLISH_ROLE_ARN", f"arn:aws:iam::{ACCOUNT}:role/admin"),
    ],
)
def test_publisher_refuses_a_wrong_selection_before_opening_a_session(push, name, value):
    aws, environment, run = push
    environment[name] = value
    assert run(Clock())["reason"] == "invalid_check_selection" and aws.requests == []


def test_the_publisher_role_follows_from_the_service_and_not_from_the_secret(push):
    """Several services share the secret. The check has to use the role of the one that is removed."""
    aws, environment, run = push
    environment["IDP_PUBLISH_ROLE_ARN"] = f"arn:aws:iam::{ACCOUNT}:role/idp-publish-" + "a" * 32
    assert run(block_after(aws, 3))["success"] is True


@pytest.mark.parametrize(
    "change,reason",
    [
        (lambda e: e.pop(1), "events_are_incomplete"),
        (lambda e: e[4].update(session_sha256=e[0]["session_sha256"]), "sessions_were_mixed"),
        (lambda e: e[3].update(session_sha256=e[0]["session_sha256"]), "sessions_were_mixed"),
        (lambda e: e[3].update(principal_sha256="0" * 64), "used_another_role"),
        (lambda e: e[1].update(at="2026-01-01T00:00:00+00:00"), "out_of_order"),
        (lambda e: e[2]["results"].pop("put_image"), "result_is_incomplete"),
        (lambda e: e[4]["results"].update(put_image="unclear"), "result_is_incomplete"),
        (lambda e: e[2].update(rounds=1), "result_is_incomplete"),
    ],
)
def test_the_operator_accepts_only_a_complete_story(push, change, reason):
    aws, _, run = push
    events = run(block_after(aws, 3))["events"]
    change(events)
    with pytest.raises(Rejected, match=reason):
        accept_sessions(events, ROLE_ID, PUSH_REQUESTS)
