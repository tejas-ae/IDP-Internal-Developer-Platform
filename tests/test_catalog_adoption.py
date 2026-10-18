"""A new window must preserve its review, ordering and uncertain outcomes."""

import json
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from alembic import command, op
from alembic.config import Config
from psycopg import sql

from platform_core.catalog_maintenance import (
    database_identity,
    maintenance_control,
    owner_engine,
    require_quiet,
)
from platform_core.config import CATALOG_REVISION
from scripts import catalog_adoption as adoption
from tests.test_catalog_cutover import mounts, worker


class Window:
    review_sha256 = "a" * 64

    def __init__(self, failure=None):
        self.calls, self.failure = [], failure

    def call(self, name):
        self.calls.append(name)
        if self.failure == name:
            raise RuntimeError("lost acknowledgement")

    def preflight(self):
        self.call("preflight")

    def backup(self):
        self.call("fresh_backups")

    def stop(self, p):
        self.call("stop_" + p)

    def close_admission(self, k):
        self.call("close_" + k)

    def closed_gate(self):
        self.call("verify_both_closed_and_quiet")

    def upgrade(self, k):
        self.call("migrate_" + k)

    def upgraded_gate(self):
        self.call("verify_both_upgraded")

    def open_admission(self, k):
        self.call("open_" + k)

    def start(self, p):
        self.call("start_" + p)

    def final_readback(self):
        self.call("final_readback")

    def publish(self):
        self.call("publish_current_selection")


ORDER = [
    "preflight",
    "fresh_backups",
    "stop_cloud",
    "stop_release",
    "close_local",
    "close_aws",
    "verify_both_closed_and_quiet",
    "migrate_local",
    "migrate_aws",
    "verify_both_upgraded",
    "open_local",
    "open_aws",
    "start_cloud",
    "start_release",
    "final_readback",
    "publish_current_selection",
]


def test_full_window_dispatch_intent_precedes_every_effect():
    api = Window()
    saved = []
    original = api.call

    def call(name):
        assert saved[-1]["steps"][-1] == {"name": name, "status": "dispatched"}
        original(name)

    api.call = call
    result = adoption.execute_window(api, lambda j: saved.append(deepcopy(j)))
    assert api.calls == ORDER
    assert result["success"] and all(s["status"] == "returned" for s in result["steps"])
    assert not saved[-2]["success"]


@pytest.mark.parametrize("failed", ORDER)
def test_each_lost_acknowledgement_stops_without_retry_or_compensation(failed):
    api = Window(failed)
    saved = []
    with pytest.raises(RuntimeError, match="lost acknowledgement"):
        adoption.execute_window(api, lambda j: saved.append(deepcopy(j)))
    assert api.calls == ORDER[: ORDER.index(failed) + 1]
    assert not saved[-1]["success"]
    assert saved[-1]["steps"][-1] == {"name": failed, "status": "dispatched"}


@pytest.mark.parametrize("write", [1, 2, 3, 8, 17, 31, 34])
def test_durable_write_failure_stops_dispatch(write):
    api = Window()
    calls = 0

    def save(journal):
        nonlocal calls
        calls += 1
        if calls == write:
            raise OSError("sync failed")

    with pytest.raises(OSError, match="sync failed"):
        adoption.execute_window(api, save)
    # No action is sent until its preceding dispatch save returned successfully.
    assert len(api.calls) <= max(0, (write - 1) // 2)


@pytest.fixture
def review():
    return {
        "schema": 1,
        "window_id": "123456abcdef",
        "created_at": datetime.now(UTC).isoformat(),
        "old_revision": adoption.OLD_REVISION,
        "target_revision": CATALOG_REVISION,
        "canonical_catalog": "selected_aws",
        "inventory": {"databases": {"aws": "selected_aws"}},
    }


def test_exact_recent_review_accepted(review):
    adoption.validate_review(review, adoption.digest(review), datetime.now(UTC))


@pytest.mark.parametrize("binding", ["executor", "catalogs", "workers", "bound_files"])
def test_preflight_inventory_change_refused_before_opening_migration_connections(binding, monkeypatch):
    api = object.__new__(adoption.LocalAdoption)
    expected = {k: "original" for k in ("executor", "catalogs", "workers", "bound_files")}
    observed = {**expected, binding: "changed"}
    api.review = {"inventory": expected}
    api.collect = lambda: observed

    def unexpected_connection(*args, **kwargs):
        pytest.fail("migration connection opened before inventory gate")

    monkeypatch.setattr(adoption, "owner_engine", unexpected_connection)
    with pytest.raises(RuntimeError, match="review_inventory_changed"):
        api.preflight()


@pytest.mark.parametrize(
    "change", ["digest", "future", "expired", "canonical", "old", "target", "window", "schema"]
)
def test_rebound_or_expired_review_refused(review, change):
    approval = adoption.digest(review)
    if change == "future":
        review["created_at"] = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()
    elif change == "expired":
        review["created_at"] = (datetime.now(UTC) - timedelta(minutes=31)).isoformat()
    elif change == "canonical":
        review["canonical_catalog"] = "default_catalog"
    elif change == "old":
        review["old_revision"] = "catalog_delete_execution"
    elif change == "target":
        review["target_revision"] = "other"
    elif change == "window":
        review["window_id"] = "../escape"
    elif change == "schema":
        review["schema"] = 2
    if change != "digest":
        approval = adoption.digest(review)
    else:
        approval = "f" * 64
    with pytest.raises(RuntimeError):
        adoption.validate_review(review, approval, datetime.now(UTC))


@pytest.fixture
def original_writer(tmp_path):
    p = tmp_path / ".local/cloud/operator/service/original"
    p.mkdir(parents=True)
    record = {"status": "stopped", "pid": 123, "returncode": 0, "attempt": "original"}
    result = {"returncode": 0, "writer_stopped": True, "success": True}
    (p / "process.json").write_text(json.dumps(record))
    (p / "last-result.json").write_text(json.dumps(result))
    return tmp_path, p, record, result


def test_legacy_original_writer_bound_without_importing_or_editing(original_writer):
    root, p, _, _ = original_writer
    before = {q.name: q.read_bytes() for q in p.iterdir()}
    assert len(adoption.writer_inventory(root)) == 2
    assert before == {q.name: q.read_bytes() for q in p.iterdir()}


@pytest.mark.parametrize(
    "change",
    [
        "starting",
        "running",
        "failed",
        "missing_exit",
        "missing_result",
        "missing_process",
        "false_stop",
        "failed_result",
        "changed_exit",
        "malformed",
    ],
)
def test_uncertain_or_unmatched_original_writer_blocks_upgrade(original_writer, change):
    root, p, record, result = original_writer
    if change in {"starting", "running"}:
        record["status"] = change
    elif change == "failed":
        record["returncode"] = 1
    elif change == "missing_exit":
        record.pop("returncode")
    elif change == "false_stop":
        result["writer_stopped"] = False
    elif change == "failed_result":
        result["success"] = False
    elif change == "changed_exit":
        result["returncode"] = 1
    (p / "process.json").write_text(json.dumps(record))
    (p / "last-result.json").write_text(json.dumps(result))
    if change == "missing_result":
        (p / "last-result.json").unlink()
    elif change == "missing_process":
        (p / "process.json").unlink()
    elif change == "malformed":
        (p / "process.json").write_text("{")
    with pytest.raises((RuntimeError, ValueError, FileNotFoundError)):
        adoption.writer_inventory(root)


@pytest.mark.parametrize("name", ["../outside", "/outside", "missing"])
def test_unbound_paths_refused(tmp_path, name):
    with pytest.raises(RuntimeError, match="adoption_input_path"):
        adoption.checked_file(tmp_path, name)


def test_symlink_input_refused(tmp_path):
    (tmp_path / "real").write_text("original")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with pytest.raises(RuntimeError, match="adoption_input_path"):
        adoption.checked_file(tmp_path, "link")


@pytest.fixture
def stopping_worker(tmp_path):
    api = object.__new__(adoption.LocalAdoption)
    api.directory = tmp_path
    original = worker()
    original["State"]["ExitCode"] = 0
    original["Mounts"] = mounts("release")
    original["Config"]["Env"] = [
        "CATALOG_DB=selected",
        "RELEASE_TEMPORAL_ADDRESS=idp-temporal-123456abcdef:7233",
    ]
    api.databases = {"aws": "selected"}
    api.original_journal = {"fixture": "123456abcdef"}
    api.review = {"inventory": {"workers": {"release": {"container": original}}}}
    after = deepcopy(original)
    after["State"] = {"Running": False, "OOMKilled": False, "ExitCode": 130}
    calls = []
    api.inspect = lambda identity: deepcopy(original if not calls else after)
    api.run = lambda args, **kwargs: calls.append((args, kwargs))
    return api, original, after, calls


@pytest.mark.parametrize("exit_code", [0, 130])
def test_bound_worker_interrupt_stop_records_actual_terminal_exit(stopping_worker, exit_code):
    api, original, after, calls = stopping_worker
    after["State"]["ExitCode"] = exit_code
    api.stop("release")
    assert calls == [(["docker", "stop", "--signal=SIGINT", "--time", "15", original["Id"]], {"timeout": 30})]
    saved = json.loads((api.directory / "release-stopped.json").read_text())
    assert saved["id"] == original["Id"] and saved["image"] == original["Image"]
    assert saved["requested_signal"] == "SIGINT" and saved["exit_code"] == exit_code and not saved["running"]


@pytest.mark.parametrize(
    "change", ["forced", "term", "error", "activity_fault", "oom", "running", "image", "identity", "boolean"]
)
def test_unexpected_shutdown_result_refuses_progress(stopping_worker, change):
    api, _, after, _ = stopping_worker
    if change in {"forced", "term", "error", "activity_fault", "boolean"}:
        after["State"]["ExitCode"] = {
            "forced": 137,
            "term": 143,
            "error": 1,
            "activity_fault": 47,
            "boolean": False,
        }[change]
    elif change == "oom":
        after["State"]["OOMKilled"] = True
    elif change == "running":
        after["State"]["Running"] = True
    elif change == "image":
        after["Image"] = "replacement"
    elif change == "identity":
        after["Id"] = "replacement"
    with pytest.raises(RuntimeError, match="stop_requires_reconciliation"):
        api.stop("release")
    assert not (api.directory / "release-stopped.json").exists()


@pytest.fixture
def restore_binding(tmp_path, monkeypatch):
    monkeypatch.setattr(adoption, "ROOT", tmp_path)
    folder = tmp_path / "evidence/service-deletions/restore-rehearsals"
    folder.mkdir(parents=True)
    path = folder / "123456abcdef.json"
    images_path = tmp_path / "images.json"
    images_path.write_text("original image report")
    images = {"source_commit": "a" * 40}
    private = tmp_path / ".local/restore-rehearsals/123456abcdef"
    private.mkdir(parents=True)
    catalogs = {}
    for label in ("local", "aws"):
        archive = private / (label + ".dump")
        archive.write_bytes(b"original backup")
        (private / (label + "-original.json")).write_text("{}")
        catalogs[label] = {
            "source_revision": adoption.OLD_REVISION,
            "restored_revision": adoption.OLD_REVISION,
            "upgraded_copy_revision": CATALOG_REVISION,
            "owned_restore_copy_removed": True,
            "original_rows_columns_and_objects_restored": True,
            "original_rows_columns_and_objects_preserved_by_copy_upgrade": True,
            "read_only_probes_leave_copy_unchanged": True,
            "worker_checks": {p: {str(i): True for i in range(10)} for p in ("cloud", "release", "delete")},
            "archive_sha256": adoption.file_hash(archive),
            "archive_bytes": archive.stat().st_size,
        }
    report = {
        "success": True,
        "fixture_id": "123456abcdef",
        "prepared_image_report_sha256": adoption.file_hash(images_path),
        "prepared_image_source_commit": images["source_commit"],
        "prepared_image_report_file": "images.json",
        "input_checksums": {},
        "catalogs": catalogs,
    }

    def save():
        path.write_text(json.dumps(report))

    save()
    return path, images_path, images, report, private, save


def test_matching_restore_and_original_private_archives_bound(restore_binding):
    path, images_path, images, report, _, _ = restore_binding
    actual, bound = adoption.verified_rehearsal(path.relative_to(adoption.ROOT), images_path, images)
    assert actual == report and len(bound) == 5


@pytest.mark.parametrize(
    "change",
    ["archive", "image", "source", "old", "target", "permission", "cleanup", "comparison", "failure"],
)
def test_changed_restore_or_archive_refused(restore_binding, change):
    path, images_path, images, report, private, save = restore_binding
    c = report["catalogs"]["aws"]
    if change == "archive":
        (private / "aws.dump").write_bytes(b"changed")
    elif change == "image":
        images_path.write_text("changed")
    elif change == "source":
        report["prepared_image_source_commit"] = "b" * 40
    elif change == "old":
        c["source_revision"] = "other"
    elif change == "target":
        c["upgraded_copy_revision"] = "other"
    elif change == "permission":
        c["worker_checks"]["cloud"]["0"] = False
    elif change == "cleanup":
        c["owned_restore_copy_removed"] = False
    elif change == "comparison":
        c["original_rows_columns_and_objects_restored"] = False
    elif change == "failure":
        report["success"] = False
    save()
    with pytest.raises(RuntimeError):
        adoption.verified_rehearsal(path.relative_to(adoption.ROOT), images_path, images)


@pytest.fixture
def sql_window(catalog_settings):
    # The caller runs integration suites only on an explicitly disposable server.
    base = catalog_settings
    api = object.__new__(adoption.LocalAdoption)
    api.base = base
    api.databases = {}
    api.connections = {}
    engines = []
    api.require_bound_files = lambda: None
    api.review = {"inventory": {"catalogs": {}}}
    with maintenance_control(base) as control:
        api.control = control
        try:
            for label in ("local", "aws"):
                name = "idp_adoption_test_" + label + "_" + uuid4().hex[:12]
                api.databases[label] = name
                control.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                settings = replace(base, database=name)
                with psycopg.connect(settings.conninfo("admin")) as c:
                    c.execute("CREATE SCHEMA catalog AUTHORIZATION idp_catalog_owner")
                cfg = Config(str(base.root / "alembic.ini"))
                cfg.attributes["settings"] = settings
                command.upgrade(cfg, adoption.OLD_REVISION)
                engine = owner_engine(settings)
                engines.append(engine)
                c = engine.connect()
                api.connections[label] = c
                original, objects = require_quiet(c.connection.driver_connection)
                api.review["inventory"]["catalogs"][label] = {
                    "name": name,
                    "identity": list(database_identity(control, name)),
                    "snapshot": original,
                    "objects": objects,
                }
            yield api
        finally:
            for c in api.connections.values():
                c.close()
            for engine in engines:
                engine.dispose()
            for name in api.databases.values():
                identity = database_identity(control, name)
                if identity is not None:
                    if not identity[2]:
                        from platform_core.catalog_maintenance import set_connections

                        set_connections(control, name, identity, True)
                    control.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.mark.integration
def test_real_two_catalog_upgrade_requires_both_closed_then_preserves_originals(sql_window):
    api = sql_window
    for label in api.databases:
        api.close_admission(label)
    api.closed_gate()
    for label in api.databases:
        api.upgrade(label)
    api.upgraded_gate()
    assert all(not database_identity(api.control, n)[2] for n in api.databases.values())
    for label in api.databases:
        api.open_admission(label)
    assert all(database_identity(api.control, n)[2] for n in api.databases.values())


@pytest.mark.integration
def test_partial_second_migration_failure_keeps_both_closed_without_reversing_first(sql_window, monkeypatch):
    api = sql_window
    for label in api.databases:
        api.close_admission(label)
    api.closed_gate()
    api.upgrade("local")
    execute = op.execute

    def fail(statement, *args, **kwargs):
        execute(statement, *args, **kwargs)
        raise RuntimeError("injected after admission DDL")

    monkeypatch.setattr(op, "execute", fail)
    with pytest.raises(RuntimeError, match="injected after"):
        api.upgrade("aws")
    for label, expected in [("local", CATALOG_REVISION), ("aws", adoption.OLD_REVISION)]:
        raw = api.connections[label].connection.driver_connection
        with raw.transaction():
            assert raw.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] == expected
        assert not database_identity(api.control, api.databases[label])[2]


@pytest.mark.integration
def test_extra_client_blocks_closure_before_mutation(sql_window):
    api = sql_window
    name = api.databases["local"]
    with psycopg.connect(replace(api.base, database=name).conninfo("owner")):
        with pytest.raises(RuntimeError, match="uncoordinated_catalog_session"):
            api.close_admission("local")
    assert database_identity(api.control, name)[2]


@pytest.mark.integration
def test_one_open_catalog_prevents_closed_gate(sql_window):
    api = sql_window
    api.close_admission("local")
    with pytest.raises(RuntimeError, match="admission_not_closed"):
        api.closed_gate()
    assert all(
        require_quiet(c.connection.driver_connection)[0]["revision"] == adoption.OLD_REVISION
        for c in api.connections.values()
    )


@pytest.mark.integration
def test_unexpected_runtime_grant_blocks_opening_gate(sql_window):
    api = sql_window
    for label in api.databases:
        api.close_admission(label)
    api.closed_gate()
    for label in api.databases:
        api.upgrade(label)
    raw = api.connections["aws"].connection.driver_connection
    with raw.transaction():
        raw.execute("GRANT SELECT ON catalog.operator_launch_journals TO idp_catalog_cloud_worker")
    with pytest.raises(RuntimeError, match="runtime_journal_privilege"):
        api.upgraded_gate()
    assert all(not database_identity(api.control, n)[2] for n in api.databases.values())
