"""Local process and durable-file failure checks. No Terraform or cloud effects."""

import hashlib
import json
import os
import subprocess
import sys
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest

import platform_core.operator_process as process
from platform_core.operator_process import OperatorWriter, no_unresolved_writer
from platform_core.runner_contract import Rejected

BINDING = {
    "profile": "service",
    "service_id": "f4f61d41-83c1-4a7f-a332-28bf685b0797",
    "mode": "delete",
    "source_commit": "a" * 40,
    "plan_sha256": "b" * 64,
    "selection_sha256": "c" * 64,
}


def read(directory):
    return json.loads((directory / "process.json").read_text())


class Child:
    pid = 12345

    def __init__(self, code=0):
        self.code = code
        self.waits = 0

    def wait(self):
        self.waits += 1
        return self.code

    def poll(self):
        return self.code if self.waits else None


@pytest.mark.parametrize("code", [0, 1, 47, -15])
def test_intent_is_durable_before_spawn_and_exit_observation_precedes_stopped(tmp_path, monkeypatch, code):
    child = Child(code)
    calls = []

    def spawn(command, **kwargs):
        record = read(tmp_path)
        assert record["status"] == "starting" and record["pid"] is None
        assert record["binding"] == BINDING and record["attempt"] == "original-attempt"
        assert (tmp_path / "process.json").stat().st_mode & 0o777 == 0o600
        with pytest.raises(Rejected):
            no_unresolved_writer(tmp_path)
        calls.append((command, kwargs))
        return child

    monkeypatch.setattr(process.subprocess, "Popen", spawn)
    writer = OperatorWriter(tmp_path, "original-attempt", BINDING)
    assert writer.start(["reviewed-program"], start_new_session=True) is child
    assert read(tmp_path)["status"] == "running"
    assert writer.wait() == code and child.waits == 1
    assert read(tmp_path)["status"] == "stopped" and read(tmp_path)["returncode"] == code
    no_unresolved_writer(tmp_path)
    assert calls == [(["reviewed-program"], {"start_new_session": True})]


@pytest.mark.parametrize("stage", [1, 2, 3])
@pytest.mark.parametrize("after_save", [False, True])
def test_persistence_interruption_never_replays_a_dispatched_child(tmp_path, monkeypatch, stage, after_save):
    real_save = process.durable_save
    calls = []
    count = 0

    def save(path, record):
        nonlocal count
        count += 1
        if count == stage and not after_save:
            raise OSError("injected persistence interruption")
        real_save(path, record)
        if count == stage and after_save:
            raise OSError("injected lost persistence acknowledgement")

    monkeypatch.setattr(process, "durable_save", save)
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **k: calls.append(a) or Child())
    writer = OperatorWriter(tmp_path, "original-attempt", BINDING)
    with pytest.raises(OSError):
        writer.start(["reviewed-program"])
        writer.wait()
    assert len(calls) == (0 if stage == 1 else 1)
    if stage == 1 and not after_save:
        assert not (tmp_path / "process.json").exists()
    elif stage == 3 and after_save:
        assert read(tmp_path)["status"] == "stopped"
        no_unresolved_writer(tmp_path)
    else:
        with pytest.raises(Rejected):
            no_unresolved_writer(tmp_path)
        with pytest.raises(Rejected):
            OperatorWriter(tmp_path, "new-attempt", BINDING).start(["reviewed-program"])
        assert len(calls) == (0 if stage == 1 else 1)


def test_spawn_error_leaves_original_intent_blocked(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("injected launch failure")

    monkeypatch.setattr(process.subprocess, "Popen", fail)
    with pytest.raises(OSError):
        OperatorWriter(tmp_path, "original-attempt", BINDING).start(["reviewed-program"])
    assert read(tmp_path)["status"] == "starting"
    with pytest.raises(Rejected):
        OperatorWriter(tmp_path, "new-attempt", BINDING).start(["reviewed-program"])


def test_observer_interruption_does_not_probe_kill_or_mark_child_stopped(tmp_path, monkeypatch):
    class Interrupted(Child):
        def wait(self):
            raise KeyboardInterrupt

    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **k: Interrupted())
    writer = OperatorWriter(tmp_path, "original-attempt", BINDING)
    writer.start(["reviewed-program"])
    with pytest.raises(KeyboardInterrupt):
        writer.wait()
    assert read(tmp_path)["status"] == "running"
    with pytest.raises(Rejected):
        no_unresolved_writer(tmp_path)


@pytest.fixture
def apply_case(tmp_path, monkeypatch):
    import hashlib
    from datetime import UTC, datetime

    import platform_core.operator_terraform as operator
    from platform_core.runner_contract import digest

    directory, recovery = tmp_path / "operator", tmp_path / "recovery"
    directory.mkdir()
    variables = {"account_id": "111122223333", "service_id": BINDING["service_id"]}
    backend = {"key": "synthetic-exact-state"}
    raw = b"synthetic reviewed plan; no executable Terraform contents"
    snapshot = {"synthetic-source": "d" * 64}
    actor = {"Account": variables["account_id"], "Arn": "synthetic-operator", "UserId": "original"}
    record = {
        **BINDING,
        "mode": "create",
        "planned_at": datetime.now(UTC).isoformat(),
        "plan_sha256": hashlib.sha256(raw).hexdigest(),
        "selection_sha256": digest({"variables": variables, "backend": backend}),
        "input_checksums": snapshot,
        "account_id": actor["Account"],
        "operator_arn": actor["Arn"],
        "operator_id": actor["UserId"],
        "changes": [],
    }
    for name, value in [("variables.json", variables), ("backend.json", backend), ("review.json", record)]:
        (directory / name).write_text(json.dumps(value))
    (directory / "selected.tfplan").write_bytes(raw)
    from contextlib import nullcontext
    from types import SimpleNamespace

    class Admission:
        def __init__(self, *args, removal=None):
            assert removal is None

        def running(self, pid):
            pass

        def finish(self, code):
            pass

    monkeypatch.setattr(operator, "operator_catalog", lambda: SimpleNamespace(conninfo=lambda _: "fixture"))
    monkeypatch.setattr(operator, "ConnectionPool", lambda *args, **kwargs: nullcontext(object()))
    monkeypatch.setattr(operator, "catalog_identity", lambda *args: None)
    monkeypatch.setattr(operator, "OperatorAdmission", Admission)
    calls = []
    monkeypatch.setattr(operator, "paths", lambda *args: (directory, recovery))
    monkeypatch.setattr(operator, "selected", lambda *args: (variables, backend))
    monkeypatch.setattr(operator, "inputs", lambda *args: snapshot)
    monkeypatch.setattr(operator, "committed", lambda *args: BINDING["source_commit"])
    monkeypatch.setattr(operator, "operator", lambda *args: actor)
    monkeypatch.setattr(operator, "check_collisions", lambda *args: None)
    monkeypatch.setattr(
        operator,
        "state_snapshot",
        lambda *args: calls.append("state_read") or {"state_present": False, "backup_verified": False},
    )
    return operator, directory, record, calls


@pytest.mark.parametrize("code", [0, 47])
def test_actual_apply_path_uses_durable_launcher_and_keeps_native_locking(apply_case, monkeypatch, code):
    operator, directory, record, calls = apply_case

    def spawn(command, **kwargs):
        assert read(directory)["status"] == "starting"
        assert command[:3] == ["terraform", "-chdir=infra/service", "apply"]
        assert "-lock-timeout=5s" in command
        assert not any("-lock=false" in arg or "force-unlock" in arg for arg in command)
        assert kwargs["start_new_session"] is True
        assert read(directory)["binding"] == {k: record[k] for k in BINDING}
        calls.append("spawn")
        return Child(code)

    monkeypatch.setattr(process.subprocess, "Popen", spawn)
    # The existing caller lock is separately retained; isolate this test's private files.
    result = operator.apply.__wrapped__("service", BINDING["service_id"], record["plan_sha256"])
    assert result["success"] is (code == 0) and result["writer_stopped"] is True
    assert read(directory)["status"] == "stopped"
    assert calls == ["state_read", "spawn", "state_read"]
    assert json.loads((directory / "last-result.json").read_text()) == result


def test_actual_apply_pending_launch_blocks_before_another_cloud_read(apply_case, monkeypatch):
    operator, directory, record, calls = apply_case
    real_save = process.durable_save

    def save(path, value):
        if value["status"] == "running":
            raise OSError("injected observer interruption before PID persistence")
        real_save(path, value)

    monkeypatch.setattr(process, "durable_save", save)
    monkeypatch.setattr(process.subprocess, "Popen", lambda *args, **kwargs: calls.append("spawn") or Child())
    with pytest.raises(OSError):
        operator.apply.__wrapped__("service", BINDING["service_id"], record["plan_sha256"])
    assert read(directory)["status"] == "starting"
    previous = list(calls)
    with pytest.raises(Rejected, match="original_operator_writer"):
        operator.apply.__wrapped__("service", BINDING["service_id"], record["plan_sha256"])
    assert calls == previous == ["state_read", "spawn"]


def test_file_and_parent_directory_sync_finish_before_process_launch(tmp_path, monkeypatch):
    import stat

    syncs = []
    real_sync = os.fsync

    def sync(fd):
        real_sync(fd)
        syncs.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")

    def spawn(*args, **kwargs):
        assert syncs == ["file", "directory"]
        return Child()

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(process.subprocess, "Popen", spawn)
    writer = OperatorWriter(tmp_path, "original-attempt", BINDING)
    writer.start(["reviewed-program"])
    writer.wait()
    assert syncs == ["file", "directory"] * 3


def test_existing_operator_lock_prevents_a_competing_apply_before_selection(tmp_path, monkeypatch):
    import platform_core.cloud_foundation as foundation
    import platform_core.operator_terraform as operator

    monkeypatch.setattr(foundation, "PRIVATE", tmp_path)
    monkeypatch.setattr(foundation, "PATIENCE", 0)
    monkeypatch.setattr(operator, "paths", lambda *args: pytest.fail("competing apply entered selection"))
    with foundation.operation_lock():
        with pytest.raises(RuntimeError, match="Another foundation operation"):
            operator.apply("service", BINDING["service_id"], "b" * 64)


def test_saved_reviews_bind_the_new_launcher_and_durable_save_dependencies():
    import platform_core.operator_terraform as operator

    files = operator.inputs("service")
    assert {
        "src/platform_core/operator_process.py",
        "src/platform_core/publication_fence.py",
        "src/platform_core/deletion_inventory.py",
        "src/platform_core/runner_contract.py",
    }.issubset(files)


@pytest.mark.parametrize("change", ["replace", "remove", "corrupt"])
def test_changed_journal_is_not_overwritten_when_original_child_finishes(tmp_path, monkeypatch, change):
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **k: Child())
    writer = OperatorWriter(tmp_path, "original-attempt", BINDING)
    writer.start(["reviewed-program"])
    path = tmp_path / "process.json"
    match change:
        case "replace":
            altered = read(tmp_path)
            altered["attempt"] = "another-attempt"
            path.write_text(json.dumps(altered))
        case "remove":
            path.unlink()
        case "corrupt":
            path.write_text("{")
    expected = path.read_bytes() if path.exists() else None
    with pytest.raises(Rejected):
        writer.wait()
    assert (path.read_bytes() if path.exists() else None) == expected


@pytest.mark.parametrize(
    "value",
    [
        "{",
        "null",
        "[]",
        "1",
        '{"status":"starting"}',
        '{"status":"running","pid":1}',
        '{"status":"stopped"}',
        '{"status":"stopped","returncode":true}',
        '{"schema":3,"status":"stopped","returncode":0,"pid":1}',
        '{"schema":2,"status":"stopped","returncode":0,"pid":null}',
    ],
)
def test_invalid_or_uncertain_journal_refuses_start_before_popen(tmp_path, monkeypatch, value):
    (tmp_path / "process.json").write_text(value)
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected spawn"))
    with pytest.raises(Rejected):
        OperatorWriter(tmp_path, "new-attempt", BINDING).start(["reviewed-program"])
    assert (tmp_path / "process.json").read_text() == value


@pytest.mark.parametrize(
    "key,value",
    [
        ("profile", "foundation"),
        ("service_id", "../other"),
        ("mode", "destroy-all"),
        ("source_commit", "bad"),
        ("plan_sha256", "bad"),
        ("selection_sha256", "bad"),
    ],
)
def test_launch_binding_refuses_wrong_scope(tmp_path, key, value):
    binding = deepcopy(BINDING)
    binding[key] = value
    with pytest.raises(Rejected):
        OperatorWriter(tmp_path, "original-attempt", binding)


def test_binding_is_copied_and_same_instance_or_attempt_cannot_launch_again(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **k: calls.append(a) or Child())
    binding = deepcopy(BINDING)
    writer = OperatorWriter(tmp_path, "original-attempt", binding)
    binding["plan_sha256"] = "d" * 64
    writer.start(["reviewed-program"])
    writer.wait()
    assert read(tmp_path)["binding"] == BINDING
    with pytest.raises(Rejected):
        writer.start(["reviewed-program"])
    with pytest.raises(Rejected):
        OperatorWriter(tmp_path, "original-attempt", BINDING).start(["reviewed-program"])
    assert len(calls) == 1


def test_legacy_stopped_record_remains_usable_without_rewriting_it(tmp_path, monkeypatch):
    path = tmp_path / "process.json"
    path.write_text('{"status":"stopped","returncode":1}')
    before = path.read_bytes()
    no_unresolved_writer(tmp_path)
    assert path.read_bytes() == before
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **k: Child())
    writer = OperatorWriter(tmp_path, "new-attempt", BINDING)
    writer.start(["reviewed-program"])
    writer.wait()
    assert read(tmp_path)["schema"] == 2


@pytest.mark.parametrize("command", [[], "program", [""], ["bad\x00argument"]])
def test_invalid_command_never_creates_intent(tmp_path, command):
    with pytest.raises(Rejected):
        OperatorWriter(tmp_path, "original-attempt", BINDING).start(command)
    assert not (tmp_path / "process.json").exists()


def test_process_class_has_no_automatic_wait_timeout_or_cleanup(tmp_path, monkeypatch):
    class Waiting(Child):
        def wait(self, *args, **kwargs):
            assert not args and not kwargs
            return 0

    def spawn(*args, **kwargs):
        assert "timeout" not in kwargs
        return Waiting()

    monkeypatch.setattr(process.subprocess, "Popen", spawn)
    writer = OperatorWriter(tmp_path, "original-attempt", BINDING)
    writer.start(["reviewed-program"])
    writer.wait()


def wait_file(path, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if path.exists():
            return
        time.sleep(0.02)
    pytest.fail("owned local fixture did not reach checkpoint")


@pytest.mark.parametrize("checkpoint", ["before_spawn", "after_spawn", "during_wait"])
def test_real_observer_exit_preserves_pending_original_and_refuses_relaunch(tmp_path, checkpoint):
    root = Path(__file__).resolve().parents[1]
    child_script = tmp_path / "child.py"
    child_script.write_text(
        "import os,time\nfrom pathlib import Path\np=Path(__file__).parent\n"
        "(p/'child.pid').write_text(str(os.getpid()))\n(p/'child.ready').touch()\n"
        "end=time.monotonic()+20\n"
        "while not (p/'release').exists() and time.monotonic()<end: time.sleep(0.02)\n"
        "(p/'child.done').touch()\n"
    )
    owner_script = tmp_path / "owner.py"
    owner_script.write_text(
        "import os,sys\nfrom pathlib import Path\n"
        "import platform_core.operator_process as process\n"
        "p=Path(__file__).parent\nreal=process.durable_save\n"
        "def save(path,record):\n"
        " if record['status']=='starting':\n"
        "  real(path,record)\n"
        "  if sys.argv[1]=='before_spawn': os._exit(47)\n"
        " elif record['status']=='running':\n"
        "  if sys.argv[1]=='after_spawn': os._exit(47)\n"
        "  real(path,record)\n"
        " else: real(path,record)\n"
        "process.durable_save=save\n"
        "writer=process.OperatorWriter(p,'original-attempt'," + repr(BINDING) + ")\n"
        "writer.start([sys.executable,str(p/'child.py')],stdout=open(p/'child.log','w'),stderr=-2,start_new_session=True)\n"
        "if sys.argv[1]=='during_wait':\n"
        " original_wait=writer.child.wait\n"
        " def observed_wait():\n"
        "  (p/'owner.waiting').touch()\n"
        "  return original_wait()\n"
        " writer.child.wait=observed_wait\n"
        "writer.wait()\n"
    )
    env = dict(os.environ, PYTHONPATH=str(root / "src"))
    owner = subprocess.Popen(
        [sys.executable, str(owner_script), checkpoint],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        if checkpoint == "during_wait":
            wait_file(tmp_path / "owner.waiting")
            owner.kill()
        stdout, stderr = owner.communicate(timeout=10)
        assert owner.returncode == (-9 if checkpoint == "during_wait" else 47), (stdout, stderr)
        record = read(tmp_path)
        assert record["status"] == ("running" if checkpoint == "during_wait" else "starting")
        if checkpoint == "before_spawn":
            assert not (tmp_path / "child.ready").exists()
        else:
            wait_file(tmp_path / "child.ready")
            assert not (tmp_path / "child.done").exists()
        child_started = (tmp_path / "child.ready").exists()
        child_active = child_started and not (tmp_path / "child.done").exists()
        with pytest.raises(Rejected):
            no_unresolved_writer(tmp_path)
        with pytest.raises(Rejected):
            OperatorWriter(tmp_path, "new-attempt", BINDING).start([sys.executable, str(child_script)])
        assert read(tmp_path) == record
    finally:
        (tmp_path / "release").touch()
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=5)
        if checkpoint != "before_spawn":
            wait_file(tmp_path / "child.done")
    with pytest.raises(Rejected):
        no_unresolved_writer(tmp_path)

    receipt = {
        "classification": "Actual test-owned local Python observer/child fault; no Terraform or AWS",
        "checkpoint": checkpoint,
        "observed_at": datetime.now(UTC).isoformat(),
        "observer_returncode": owner.returncode,
        "original_journal_status": record["status"],
        "original_journal_sha256": hashlib.sha256((tmp_path / "process.json").read_bytes()).hexdigest(),
        "child_started": child_started,
        "child_active_after_observer_exit": child_active,
        "child_finished_after_fixture_release": (tmp_path / "child.done").exists(),
        "replacement_launch_refused": True,
        "original_journal_unchanged": read(tmp_path) == record,
        "unresolved_after_child_finish": True,
        "terraform_process_started": False,
        "aws_calls": 0,
    }
    (tmp_path / "observation.json").write_text(json.dumps(receipt, indent=2) + "\n")
