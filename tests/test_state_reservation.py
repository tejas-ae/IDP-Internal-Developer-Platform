# ruff: noqa: F811
"""Simulated versioned S3 objects and CLI faults; no live lock or AWS calls."""

import base64
import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from uuid import uuid4

import pytest
from test_delete_guard import case  # noqa: F401

import platform_core.state_reservation as module
from platform_core.runner_contract import Rejected
from platform_core.state_reservation import AwsStateReservationApi, StateReservation, state_target


def obj(value, version="original-state"):
    body = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return {"body": body, "version_id": version, "etag": '"' + hashlib.md5(body).hexdigest() + '"'}


@pytest.fixture
def setup(case):
    return state_case(case[0], case[1])


def state_case(binding, catalog):
    binding, catalog = deepcopy((binding, catalog))
    # Fresh in-memory AWS-mode action, not a conversion of retained history.
    binding["evidence_mode"] = catalog["execution"]["plan"]["evidence_mode"] = "aws"
    catalog["binding"] = deepcopy(binding)
    sid = binding["service_id"]
    backend = {
        "bucket": "idp-state-" + "a" * 20,
        "key": f"services/{sid}/terraform.tfstate",
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": f"workspace-discovery/services/{sid}",
        "allowed_account_ids": ["111122223333"],
    }
    name = "idp/services/" + sid
    state = {
        "version": 4,
        "terraform_version": "1.15.8",
        "lineage": str(uuid4()),
        "serial": 2,
        "resources": [
            {
                "mode": "managed",
                "type": "aws_ecr_repository",
                "name": "service",
                "instances": [
                    {
                        "attributes": {
                            "id": name,
                            "name": name,
                            "arn": f"arn:aws:ecr:us-east-1:111122223333:repository/{name}",
                            "image_tag_mutability": "IMMUTABLE",
                            "force_delete": False,
                            "encryption_configuration": [{"encryption_type": "AES256", "kms_key": ""}],
                            "tags": {"Project": "idp", "ServiceId": sid, "ManagedBy": "terraform"},
                        },
                    }
                ],
            }
        ],
    }

    class Api:
        def __init__(self):
            self.state, self.lock = obj(state), None
            self.reads, self.puts = 0, []
            self.before_read = lambda: None
            self.before_put = lambda: None

        def read(self):
            self.reads += 1
            self.before_read()
            now = datetime.now(UTC).isoformat()
            return {
                "backend_sha256": module.checksum(backend),
                "started_at": now,
                "observed_at": now,
                "state": deepcopy(self.state),
                "lock_before": deepcopy(self.lock),
                "lock_after": deepcopy(self.lock),
            }

        def create(self, lock):
            self.puts.append(deepcopy(lock))
            self.before_put()
            if self.lock is not None:
                raise Rejected("simulated_s3_precondition_failed")
            self.lock = obj(lock, "original-lock-version")

    api, records = Api(), []
    selected = state_target(api.read(), backend, sid)

    def guard(_):
        return deepcopy(catalog)

    def save(record):
        records.append(deepcopy(record))

    return binding, catalog, selected, api, records, guard, save


def controller(setup, **kwargs):
    binding, _, selected, api, _, guard, save = setup
    return StateReservation(binding, selected, api, guard, kwargs.pop("save", save), **kwargs)


def test_original_lock_binding_and_read_only_restart(setup):
    binding, _, selected, api, records, *_ = setup
    c = controller(setup)
    assert c.acquire() is True and len(api.puts) == 1
    lock = api.puts[0]
    assert lock["Path"] == selected["backend"]["bucket"] + "/" + selected["backend"]["key"]
    assert lock["Who"] == "idp-deletion-operator" and lock["Info"] == module.checksum(binding)
    assert [r["status"] for r in records] == ["prepared", "intent", "dispatched", "held"]
    assert controller(setup, journal=records[-1]).acquire() is True
    assert len(api.puts) == 1
    assert c.read() == records[-1]["lock_receipt"]
    assert not hasattr(c, "release") and not hasattr(api, "delete")


@pytest.mark.parametrize("accepted", [True, False])
def test_lost_put_reply_never_retries_even_when_absent(setup, accepted):
    *_, api, records, guard, save = setup
    original = api.create

    def lost(lock):
        if accepted:
            original(lock)
        else:
            api.puts.append(deepcopy(lock))
        raise TimeoutExpired("simulated S3 write", 1)

    api.create = lost
    c = controller(setup)
    with pytest.raises(TimeoutExpired):
        c.acquire()
    assert records[-1]["status"] == "dispatched"
    assert c.acquire() is accepted
    restarted = controller(setup, journal=records[-1])
    assert restarted.acquire() is accepted and len(api.puts) == 1


@pytest.mark.parametrize("stage", [1, 2, 3, 4])
@pytest.mark.parametrize("after_save", [True, False])
def test_failed_journal_ack_requires_restart_and_never_replays_put(setup, stage, after_save):
    records, api = setup[4], setup[3]
    calls = 0

    def save(record):
        nonlocal calls
        calls += 1
        if calls == stage and not after_save:
            raise OSError("injected before durable save")
        records.append(deepcopy(record))
        if calls == stage:
            raise OSError("injected lost durable acknowledgement")

    c = None
    with pytest.raises(OSError):
        c = controller(setup, save=save)
        c.acquire()
    assert len(api.puts) == (1 if stage == 4 else 0)
    if c:
        with pytest.raises(Rejected, match="restart_required"):
            c.acquire()
    if records:
        recovered = controller(setup, journal=records[-1])
        uncertain_before_put = stage == 3 and after_save
        assert recovered.acquire() is (not uncertain_before_put)
        assert len(api.puts) == (0 if uncertain_before_put else 1)


@pytest.mark.parametrize(
    "field,value",
    [
        ("version_id", "new-state-version"),
        ("etag", '"' + "f" * 32 + '"'),
        ("body", b'{"serial":3}'),
        ("version_id", "null"),
        ("etag", "missing-quotes"),
    ],
)
def test_changed_or_unversioned_current_state_blocks_before_write(setup, field, value):
    c = controller(setup)
    setup[3].state[field] = value
    with pytest.raises(Rejected):
        c.acquire()
    assert not setup[3].puts


@pytest.mark.parametrize("stage", ["intent", "dispatched"])
@pytest.mark.parametrize("changed", ["state", "action"])
def test_post_persistence_changes_refuse_before_put(setup, stage, changed):
    binding, catalog, _, api, records, *_ = setup

    def save(record):
        records.append(deepcopy(record))
        if record["status"] == stage:
            if changed == "state":
                api.state["version_id"] = "new-version-after-persistence"
            else:
                catalog["action"]["id"] = str(uuid4())

    c = controller(setup, save=save)
    with pytest.raises(Rejected):
        c.acquire()
    assert not api.puts
    assert records[-1]["binding"] == binding


@pytest.mark.parametrize(
    "change", ["missing", "different_id", "new_version", "new_etag", "same_json_new_bytes"]
)
def test_held_lock_loss_or_replacement_never_repaired(setup, change):
    c = controller(setup)
    assert c.acquire()
    api = setup[3]
    if change == "missing":
        api.lock = None
    elif change == "different_id":
        body = json.loads(api.lock["body"])
        body["ID"] = str(uuid4())
        api.lock = obj(body, "foreign")
    elif change == "same_json_new_bytes":
        api.lock["body"] += b"\n"
    else:
        api.lock[{"new_version": "version_id", "new_etag": "etag"}[change]] = (
            "recreated" if change == "new_version" else '"' + "e" * 32 + '"'
        )
    with pytest.raises(Rejected):
        c.acquire()
    assert len(api.puts) == 1 and setup[4][-1]["status"] == "held"


def test_existing_lock_cannot_be_adopted_before_dispatch(setup):
    c = controller(setup)
    setup[3].lock = obj(c.journal["lock"], "unexpected")
    with pytest.raises(Rejected, match="foreign_lock"):
        c.acquire()
    assert not setup[3].puts


def test_competing_original_actions_cannot_both_claim_state(setup):
    first = controller(setup)
    second_setup = list(deepcopy(setup[:3])) + list(setup[3:])
    binding, catalog = second_setup[:2]
    binding["action_id"] = catalog["action"]["id"] = str(uuid4())
    catalog["binding"] = deepcopy(binding)
    second_setup[5] = lambda _: deepcopy(catalog)
    second = controller(second_setup)
    assert first.acquire()
    with pytest.raises(Rejected, match="foreign_lock"):
        second.acquire()
    assert len(setup[3].puts) == 1


def test_conditional_collision_between_read_and_put_remains_dispatched(setup):
    api = setup[3]
    api.before_put = lambda: setattr(api, "lock", obj({"ID": "unrelated"}, "foreign"))
    c = controller(setup)
    with pytest.raises(Rejected, match="precondition_failed"):
        c.acquire()
    with pytest.raises(Rejected, match="foreign_lock"):
        c.acquire()
    assert len(api.puts) == 1 and setup[4][-1]["status"] == "dispatched"


@pytest.mark.parametrize("change", ["stale", "future", "reversed", "lock_changed", "missing_field"])
def test_incomplete_or_inconsistent_reads_are_not_readiness(setup, change):
    api = setup[3]
    original = api.read

    def read():
        value = original()
        if change in {"stale", "future", "reversed"}:
            offset = {"stale": -31, "future": 6, "reversed": 1}[change]
            value["started_at"] = (datetime.now(UTC) + timedelta(seconds=offset)).isoformat()
        elif change == "lock_changed":
            value["lock_after"] = obj({"ID": "foreign"}, "changed")
        else:
            value.pop("lock_after")
        return value

    api.read = read
    c = controller(setup)
    with pytest.raises(Rejected):
        c.acquire()
    assert not api.puts


@pytest.mark.parametrize(
    "field,value",
    [
        ("key", "foundation/development/terraform.tfstate"),
        ("use_lockfile", False),
        ("region", "us-west-2"),
        ("encrypt", 1),
        ("workspace_key_prefix", "foreign"),
        ("allowed_account_ids", ["*"]),
        ("bucket", "other-bucket"),
        ("role_arn", "foreign"),
    ],
)
def test_backend_bypass_or_foreign_scope_refused(setup, field, value):
    selected = setup[2]
    selected["backend"][field] = value
    with pytest.raises(Rejected):
        controller(setup)
    assert not setup[3].puts and not setup[4]


@pytest.mark.parametrize(
    "field,value",
    [
        ("force_delete", True),
        ("image_tag_mutability", "MUTABLE"),
        ("tags", {"Project": "other"}),
        ("name", "foreign"),
        ("arn", "foreign"),
    ],
)
def test_state_selector_checks_owned_repository_not_only_key(setup, field, value):
    binding, _, selected, api, *_ = setup
    state = json.loads(api.state["body"])
    state["resources"][0]["instances"][0]["attributes"][field] = value
    api.state = obj(state)
    with pytest.raises(Rejected):
        state_target(api.read(), selected["backend"], binding["service_id"])


@pytest.mark.parametrize(
    "body", [b'{"serial":1,"serial":2}', b'{"value":NaN}', b'{"value":Infinity}', b"[]", b"\xff"]
)
def test_ambiguous_or_invalid_json_is_refused(setup, body):
    setup[3].state["body"] = body
    with pytest.raises(Rejected):
        controller(setup).acquire()
    assert not setup[3].puts


@pytest.mark.parametrize("status", ["prepared", "intent", "dispatched", "held"])
def test_changed_binding_or_unknown_journal_never_upgraded(setup, status):
    c = controller(setup)
    record = deepcopy(c.journal)
    record["status"] = status
    record["schema"] = 0
    before = deepcopy(record)
    with pytest.raises(Rejected, match="journal_changed"):
        controller(setup, journal=record)
    assert record == before and len(setup[4]) == 1 and not setup[3].puts


def test_synthetic_binding_refuses_before_guard_or_persistence(setup):
    setup[0]["evidence_mode"] = "synthetic"
    setup = list(setup)
    setup[5] = lambda _: pytest.fail("guard should not run")
    with pytest.raises(Rejected, match="live_action_required"):
        controller(setup)
    assert not setup[4] and not setup[3].puts


def cli_metadata(value):
    return {
        "VersionId": value["version_id"],
        "ETag": value["etag"],
        "ContentLength": len(value["body"]),
        "ServerSideEncryption": "AES256",
    }


def test_production_adapter_wire_scope_private_files_and_single_attempt(setup, monkeypatch):
    selected, memory = setup[2:4]
    api = AwsStateReservationApi(selected["backend"], setup[0]["service_id"])
    calls = []
    monkeypatch.setenv("AWS_ENDPOINT_URL", "https://untrusted.invalid")
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://untrusted.invalid")
    monkeypatch.setenv("AWS_MAX_ATTEMPTS", "12")
    monkeypatch.setenv("TF_CLI_ARGS", "-lock=false")

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["env"]["AWS_MAX_ATTEMPTS"] == "1"
        assert kwargs["env"]["AWS_RETRY_MODE"] == "standard"
        assert not any(k.startswith(("AWS_ENDPOINT_URL", "TF_CLI_ARGS")) for k in kwargs["env"])
        assert command[command.index("--endpoint-url") + 1] == "https://s3.us-east-1.amazonaws.com"
        assert command[command.index("--region") + 1] == "us-east-1"
        assert command[command.index("--expected-bucket-owner") + 1] == "111122223333"
        assert command[command.index("--bucket") + 1] == selected["backend"]["bucket"]
        assert "--version-id" not in command
        if "get-object" in command:
            key = command[command.index("--key") + 1]
            if key.endswith(".tflock"):
                return CompletedProcess(
                    command,
                    254,
                    "",
                    "An error occurred (NoSuchKey) when calling the GetObject operation: missing",
                )
            target = Path(command[command.index("--key") + 2])
            target.write_bytes(memory.state["body"])
            assert target.parent.stat().st_mode & 0o777 == 0o700
            return CompletedProcess(command, 0, json.dumps(cli_metadata(memory.state)), "")
        assert "put-object" in command
        assert command[command.index("--key") + 1] == selected["backend"]["key"] + ".tflock"
        assert command[command.index("--if-none-match") + 1] == "*"
        path = Path(command[command.index("--body") + 1])
        body = path.read_bytes()
        assert path.stat().st_mode & 0o777 == 0o600
        assert (
            command[command.index("--checksum-sha256") + 1]
            == base64.b64encode(hashlib.sha256(body).digest()).decode()
        )
        assert command[command.index("--server-side-encryption") + 1] == "AES256"
        return CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(module.subprocess, "run", run)
    read = api.read()
    assert state_target(read, selected["backend"], setup[0]["service_id"])["state"] == selected["state"]
    c = controller(setup)
    api.create(c.journal["lock"])
    assert len(calls) == 4
    assert not any("delete-object" in command or "force-unlock" in command for command in calls)


@pytest.mark.parametrize("error", ["AccessDenied", "NoSuchBucket", "NotFound", "NoSuchKey"])
def test_only_explicit_missing_key_is_absence_and_never_for_put(setup, monkeypatch, error):
    api = AwsStateReservationApi(setup[2]["backend"], setup[0]["service_id"])
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        op = "GetObject" if "get-object" in command else "PutObject"
        return CompletedProcess(
            command, 254, "", f"An error occurred ({error}) when calling the {op} operation: simulated"
        )

    monkeypatch.setattr(module.subprocess, "run", run)
    if error == "NoSuchKey":
        assert api.read()["state"] is None
    else:
        with pytest.raises(Rejected, match="aws_request_failed"):
            api.read()
    c = controller(setup)
    with pytest.raises(Rejected, match="aws_request_failed"):
        api.create(c.journal["lock"])
    assert sum("put-object" in call for call in calls) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("VersionId", "null"),
        ("ContentLength", 1),
        ("ServerSideEncryption", "aws:kms"),
        ("DeleteMarker", True),
    ],
)
def test_adapter_rejects_unretained_or_inconsistent_object_metadata(setup, monkeypatch, field, value):
    api = AwsStateReservationApi(setup[2]["backend"], setup[0]["service_id"])
    memory = setup[3]

    def run(command, **kwargs):
        target = Path(command[command.index("--key") + 2])
        target.write_bytes(memory.state["body"])
        result = cli_metadata(memory.state)
        result[field] = value
        return CompletedProcess(command, 0, json.dumps(result), "")

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises(Rejected):
        api.read()


def test_fresh_snapshot_from_another_backend_is_not_adopted(setup):
    api = setup[3]
    original = api.read

    def read():
        value = original()
        value["backend_sha256"] = "f" * 64
        return value

    api.read = read
    with pytest.raises(Rejected, match="read_backend"):
        controller(setup).acquire()
    assert not api.puts
