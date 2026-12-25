# ruff: noqa: F811
"""Original-action discovery; simulated catalog rows, real private selector files."""

import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import pytest
from test_delete_guard import case  # noqa: F401

from platform_core import writer_operator as operator
from platform_core.config import Settings
from platform_core.runner_contract import Rejected


class Pool:
    def __init__(self, value):
        self.value, self.calls = value, []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    @contextmanager
    def connection(self):
        yield self

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, query, args=None):
        self.calls.append((query, args))
        assert query in {operator.QUERY, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"}
        if query == operator.QUERY:
            assert args == (self.value["service"]["id"],)
        return self

    def fetchone(self):
        return (deepcopy(self.value),)


@pytest.fixture
def setup(case):
    binding, snapshot, _, _, now = case
    snapshot = deepcopy(snapshot)
    snapshot["binding"]["evidence_mode"] = "aws"
    snapshot["execution"]["plan"]["evidence_mode"] = "aws"
    expected = {
        "service_id": binding["service_id"],
        "previous_operation_id": snapshot["execution"]["previous_operation_id"],
        "provisioning_operation_id": snapshot["execution"]["provisioning_operation_id"],
        "database": "idp_fixture",
    }
    previous = [
        {
            "id": expected[key],
            "service_id": expected["service_id"],
            "generation": generation,
            "kind": kind,
            "state": "succeeded",
            "result": {"status": "verified"},
        }
        for generation, kind, key in [
            (1, "create", "provisioning_operation_id"),
            (2, "release", "previous_operation_id"),
        ]
    ]
    value = {
        "database": expected["database"],
        "read_only": "on",
        "revision": operator.CATALOG_REVISION,
        "observed_at": now.isoformat(),
        "service": snapshot["service"],
        "operations": previous + [snapshot["operation"]],
        "executions": [snapshot["execution"]],
        "actions": [snapshot["action"]],
        "writer_observations": 0,
        "outbox": {
            "operation_id": binding["operation_id"],
            "workflow_type": "AwsServiceDeleteWorkflowV1",
            "dispatch_state": "ready",
            "workflow_namespace": binding["namespace"],
            "task_queue": snapshot["execution"]["task_queue"],
        },
        "git_writes": snapshot["git_writes"],
        "application_writes": snapshot["application_writes"],
    }
    pool = Pool(value)
    state = {"selection_checks": 0}

    def check_selection():
        state["selection_checks"] += 1

    reader = operator.WriterOperatorCatalog(
        pool, expected, check_selection=check_selection, clock=lambda: now
    )
    state.update(value=value, pool=pool, reader=reader, expected=expected, now=now)
    return state


def present(s):
    v = s["value"]
    v["service"].update(generation=2, desired_state="present")
    v["operations"].pop()
    v["executions"].clear()
    v["actions"].clear()


def test_actual_binding_is_discovered_without_publishing_it_or_claiming_runtime_ready(setup):
    s = setup
    result = s["reader"].inspect()
    assert result["status"] == "current_action_observed" and result["current_action_observed"]
    assert result["runtime_ready"] is False and result["catalog_writes"] == result["cloud_requests"] == 0
    assert s["reader"].binding["action_id"] == s["value"]["actions"][0]["id"]
    assert len(s["pool"].calls) == 2 and s["selection_checks"] == 2
    public = json.dumps(result)
    for value in s["expected"].values():
        assert value not in public


def test_present_original_release_has_no_fabricated_action(setup):
    present(setup)
    before = deepcopy(setup["value"])
    result = setup["reader"].inspect()
    assert result["status"] == "deletion_request_required" and not result["current_action_observed"]
    assert setup["reader"].binding is None and setup["value"] == before


@pytest.mark.parametrize(
    "stage,status",
    [
        ("requested", "deletion_activation_required"),
        ("activated", "deletion_workflow_required"),
        ("running", "writer_action_required"),
        ("synthetic", "aws_action_required"),
        ("terminal", "deletion_not_running"),
        ("admitted", "writer_step_already_advanced"),
        ("later", "writer_step_already_advanced"),
    ],
)
def test_missing_or_consumed_prerequisites_never_create_a_binding(setup, stage, status):
    v = setup["value"]
    if stage in {"requested", "activated"}:
        v["operations"][-1].update(state="accepted", workflow_run_id=None)
        v["actions"].clear()
        if stage == "requested":
            v["executions"].clear()
    elif stage == "running":
        v["actions"].clear()
    elif stage == "synthetic":
        v["executions"][0]["plan"]["evidence_mode"] = "synthetic"
    elif stage == "terminal":
        v["operations"][-1]["state"] = "failed"
    elif stage == "admitted":
        v["writer_observations"] = 1
    else:
        v["actions"].append(v["actions"][0] | {"ordinal": 2, "step": "git_retired"})
    assert setup["reader"].inspect()["status"] == status
    assert setup["reader"].binding is None


@pytest.mark.parametrize("field,value", [("database", "other"), ("revision", "old"), ("read_only", "off")])
def test_wrong_catalog_or_transaction_cannot_supply_a_binding(setup, field, value):
    setup["value"][field] = value
    with pytest.raises(Rejected, match="original_catalog"):
        setup["reader"].inspect()
    assert setup["reader"].binding is None


@pytest.mark.parametrize(
    "field,value",
    [("id", str(uuid4())), ("state", "running"), ("kind", "delete"), ("result", {"status": "other"})],
    ids=["operation", "state", "kind", "result"],
)
def test_changed_original_release_refuses(setup, field, value):
    setup["value"]["operations"][1][field] = value
    with pytest.raises(Rejected, match="previous_result_changed"):
        setup["reader"].inspect()


@pytest.mark.parametrize("field", ["operations", "actions", "git_writes", "application_writes"])
def test_capped_inventory_cannot_be_mistaken_for_complete(setup, field):
    limit = {"operations": 4, "actions": 8, "git_writes": 257, "application_writes": 257}[field]
    setup["value"][field] = [setup["value"][field][0]] * limit
    with pytest.raises(Rejected, match="inventory_bound"):
        setup["reader"].inspect()


def test_later_service_generation_requires_new_scope_review(setup):
    setup["value"]["service"]["generation"] = 4
    with pytest.raises(Rejected, match="original_service_changed"):
        setup["reader"].inspect()


def test_unresolved_writer_refuses_actual_action_binding(setup):
    setup["value"]["git_writes"][0].update(state="writing", resolved_at=None)
    with pytest.raises(Rejected, match="writer_unresolved"):
        setup["reader"].inspect()


def test_changed_dispatch_or_original_action_refuses(setup):
    setup["value"]["outbox"]["dispatch_state"] = "held"
    with pytest.raises(Rejected, match="original_dispatch"):
        setup["reader"].inspect()


def test_original_selection_is_rechecked_after_database_read(setup):
    def changed():
        if setup["pool"].calls:
            raise Rejected("original selectors changed")

    setup["reader"].check_selection = changed
    with pytest.raises(Rejected, match="original selectors changed"):
        setup["reader"].inspect()
    assert setup["reader"].binding is None


def test_failed_second_inspection_clears_previous_candidate(setup):
    setup["reader"].inspect()
    setup["value"]["read_only"] = "off"
    with pytest.raises(Rejected):
        setup["reader"].inspect()
    assert setup["reader"].binding is None


def test_stale_database_observation_cannot_be_a_current_candidate(setup):
    setup["value"]["observed_at"] = (setup["now"] - timedelta(seconds=31)).isoformat()
    with pytest.raises(Rejected, match="stale_observation"):
        setup["reader"].inspect()


def test_later_guard_requires_discovered_binding_and_uses_original_pool(setup, monkeypatch):
    reader = setup["reader"]
    with pytest.raises(Rejected, match="original_binding_required"):
        reader.guard({})
    reader.inspect()
    original = deepcopy(reader.binding)
    calls = []

    class Guard:
        def __init__(self, pool):
            assert pool is setup["pool"]

        def snapshot(self, binding):
            calls.append(binding)
            return {"fresh": "actual guard result"}

    monkeypatch.setattr(operator, "DeleteGuardCatalog", Guard)
    assert reader.guard(original) == {"fresh": "actual guard result"}
    assert calls == [original]
    original["action_id"] = str(uuid4())
    with pytest.raises(Rejected, match="original_binding_required"):
        reader.guard(original)
    assert len(calls) == 1


def test_fresh_inspection_keeps_the_original_binding_visible_to_other_readers(setup, monkeypatch):
    reader = setup["reader"]
    reader.inspect()
    binding = deepcopy(reader.binding)
    observed, release = Event(), Event()
    fetch = setup["pool"].fetchone
    failures = []

    def pause_read():
        observed.set()
        assert release.wait(5)
        return fetch()

    def inspect():
        try:
            reader.inspect()
        except BaseException as exc:
            failures.append(exc)

    monkeypatch.setattr(setup["pool"], "fetchone", pause_read)
    thread = Thread(target=inspect)
    thread.start()
    try:
        assert observed.wait(5)
        assert reader.binding == binding
    finally:
        release.set()
        thread.join(5)
    assert not failures and not thread.is_alive()


def test_guard_during_another_read_still_finds_the_current_action(setup, monkeypatch):
    reader, fetch = setup["reader"], setup["pool"].fetchone
    reader.inspect()
    binding = deepcopy(reader.binding)
    reading, release = Event(), Event()

    def pause_first_read():
        if not reading.is_set():
            reading.set()
            assert release.wait(5)
        return fetch()

    class Guard:
        def __init__(self, pool):
            assert pool is setup["pool"]

        def snapshot(self, value):
            assert value == binding
            return {"fresh": "guard result"}

    monkeypatch.setattr(setup["pool"], "fetchone", pause_first_read)
    monkeypatch.setattr(operator, "DeleteGuardCatalog", Guard)
    with ThreadPoolExecutor(2) as threads:
        inspection = threads.submit(reader.inspect)
        try:
            assert reading.wait(5)
            guarded = threads.submit(reader.guard, binding)
            # Let the guard run while the read is still paused. It may wait, but not fail.
            wait([guarded], timeout=0.2)
        finally:
            release.set()
        assert guarded.result(5) == {"fresh": "guard result"}
        assert inspection.result(5)["status"] == "current_action_observed"
    assert reader.binding == binding


@pytest.fixture
def files(tmp_path):
    private = tmp_path / ".local/cloud"
    original = private / "original-preparation"
    original.mkdir(parents=True, mode=0o700)
    sid, other, previous, provision = [str(uuid4()) for _ in range(4)]
    release = {
        "service_id": sid,
        "denied_service_id": other,
        "operation_id": previous,
        "create_operation_id": provision,
        "create_verified": True,
        "release_verified": True,
        "generation": 2,
        "completed": False,
        "database": "idp_fixture",
        "private_fixture_secret": "never-print-this",
    }
    selected = {
        "service_id": sid,
        "previous_operation_id": previous,
        "provisioning_operation_id": provision,
        "authorizes_removal": False,
    }
    values = {
        private / "aws-release-fixture.json": release,
        private / "aws-delete-preparation-recovery.json": {"directory": str(original)},
        original / "selection.json": selected,
    }
    for p, value in values.items():
        p.write_text(json.dumps(value))
        p.chmod(0o600)
    return {
        "root": tmp_path,
        "values": values,
        "release": release,
        "selected": selected,
        "selection_path": original / "selection.json",
    }


def test_original_selector_files_are_read_without_creating_another_directory(files):
    before = set(files["root"].rglob("*"))
    selected = operator.RetainedWriterSelection(files["root"])
    selected.current()
    assert selected.expected["service_id"] == files["release"]["service_id"]
    assert set(files["root"].rglob("*")) == before
    assert "never-print-this" not in repr(selected.expected) + repr(selected.inputs)


@pytest.mark.parametrize("fault", ["foreign", "permission", "link", "duplicate", "changed"])
def test_original_selector_faults_cannot_be_adopted(files, fault):
    p = files["selection_path"]
    selected = operator.RetainedWriterSelection(files["root"])
    if fault == "foreign":
        files["selected"]["service_id"] = str(uuid4())
        p.write_text(json.dumps(files["selected"]))
    elif fault == "permission":
        p.chmod(0o644)
    elif fault == "link":
        target = p.with_suffix(".retained")
        p.rename(target)
        p.symlink_to(target)
    elif fault == "duplicate":
        p.write_text('{"authorizes_removal":true,' + p.read_text()[1:])
    else:
        p.write_text(p.read_text() + "\n")
    with pytest.raises(Rejected):
        selected.current()


@pytest.fixture
def cli():
    path = Path(__file__).resolve().parents[1] / "scripts/writer_operator.py"
    spec = importlib.util.spec_from_file_location("writer_operator_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_uses_fixed_original_database_and_does_not_report_secret(files, setup, cli, monkeypatch, capsys):
    present(setup)
    # Connect the simulated rows to the actual private selector fixture.
    expected = operator.RetainedWriterSelection(files["root"]).expected
    setup["value"]["service"]["id"] = expected["service_id"]
    for row, key in zip(setup["value"]["operations"], ["provisioning_operation_id", "previous_operation_id"]):
        row.update(id=expected[key], service_id=expected["service_id"])
    settings = Settings.load(files["root"])
    secrets = files["root"] / ".local/secrets"
    secrets.mkdir()
    (secrets / "catalog-owner-password").write_text("never-print-this")
    monkeypatch.setattr(cli, "ROOT", files["root"])
    monkeypatch.setattr(
        cli.Settings, "load", lambda root: replace(settings, host="127.0.0.1", database="ambient_wrong")
    )

    def pool(conninfo, **kwargs):
        assert "dbname=idp_fixture" in conninfo and "ambient_wrong" not in conninfo
        assert kwargs == {"min_size": 1, "max_size": 1, "timeout": 5}
        return setup["pool"]

    monkeypatch.setattr(cli, "ConnectionPool", pool)
    assert cli.main(["--check"]) == 2
    output = capsys.readouterr().out
    assert json.loads(output)["status"] == "deletion_request_required" and "never-print-this" not in output


def test_cli_failure_is_sanitized_and_has_no_live_or_force_mode(cli, monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "RetainedWriterSelection",
        lambda _: (_ for _ in ()).throw(RuntimeError("private-fixture-secret")),
    )
    assert cli.main(["--check"]) == 1
    output = capsys.readouterr().out
    assert "private-fixture-secret" not in output and not json.loads(output)["runtime_ready"]
    with pytest.raises(SystemExit):
        cli.main([])
    with pytest.raises(SystemExit):
        cli.main(["--check", "--force"])


def test_consumed_step_after_inspection_cannot_reuse_cached_candidate(setup, monkeypatch):
    reader = setup["reader"]
    reader.inspect()
    original = deepcopy(reader.binding)
    setup["value"]["writer_observations"] = 1
    calls = []

    class Guard:
        def __init__(self, pool):
            pass

        def snapshot(self, binding):
            calls.append(binding)
            return {"binding": binding}

    monkeypatch.setattr(operator, "DeleteGuardCatalog", Guard)
    with pytest.raises(Rejected, match="original_binding_required"):
        reader.guard(original)
    assert not calls and reader.binding is None
