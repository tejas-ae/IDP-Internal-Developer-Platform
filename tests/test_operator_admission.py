# ruff: noqa: F811
"""Real isolated PostgreSQL admission; Terraform and AWS are not invoked."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from test_operator_process import BINDING
from test_workflow_catalog import database  # noqa: F401

from platform_core.operator_admission import OperatorAdmission
from platform_core.runner_contract import Rejected

pytestmark = pytest.mark.integration
COMMAND = [
    "terraform",
    "-chdir=infra/service",
    "apply",
    "-input=false",
    "-lock-timeout=5s",
    "selected.tfplan",
]


def backend(binding=BINDING):
    profile, sid = binding["profile"], binding["service_id"]
    key = f"operator/{profile}/services/{sid}/terraform.tfstate"
    prefix = f"operator-discovery/{profile}/{sid}"
    if profile == "service":
        key, prefix = f"services/{sid}/terraform.tfstate", f"workspace-discovery/services/{sid}"
    elif sid is None:
        key, prefix = f"operator/{profile}/terraform.tfstate", f"operator-discovery/{profile}"
    return {
        "bucket": "idp-state-" + "a" * 20,
        "key": key,
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": prefix,
        "allowed_account_ids": ["111122223333"],
    }


@pytest.fixture
def pool(database):
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=4) as pool:
        yield pool


def start(pool, binding=BINDING, attempt=None):
    return OperatorAdmission(pool, backend(binding), binding, attempt or uuid4().hex, COMMAND)


def history(database):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute(
            "SELECT revision,journal FROM catalog.operator_launch_journals ORDER BY saved_at,revision"
        ).fetchall()


@pytest.mark.parametrize("autocommit", [False, True])
def test_committed_launch_transitions_then_next_attempt(database, autocommit):
    with ConnectionPool(database.conninfo("owner"), kwargs={"autocommit": autocommit}) as pool:
        first = start(pool)
        first.running(100)
        first.finish(0)
        second = start(pool)
        assert second.revision == 4
    rows = history(database)
    assert [r[1]["status"] for r in rows] == ["starting", "running", "completed", "starting"]
    assert [r[0] for r in rows] == [1, 2, 3, 4]


@pytest.mark.parametrize("status", ["starting", "running", "failed"])
@pytest.mark.parametrize("profile", ["service", "identity", "publisher", "routing", "recovery"])
def test_uncertain_or_failed_attempt_blocks_all_same_service_profiles(database, pool, status, profile):
    first = start(pool)
    if status != "starting":
        first.running(101)
    if status == "failed":
        first.finish(47)
    original = history(database)
    with pytest.raises(RaiseException, match="OPERATOR_LAUNCH_RECONCILIATION_REQUIRED"):
        start(pool, {**BINDING, "profile": profile})
    assert history(database) == original
    # Another service and bucket are independent physical scopes.
    start(pool, {**BINDING, "service_id": str(uuid4())})


def test_same_physical_key_cannot_escape_by_changing_account(database, pool):
    start(pool)
    other = backend()
    other["allowed_account_ids"] = ["444455556666"]
    with pytest.raises(RaiseException, match="RECONCILIATION_REQUIRED"):
        OperatorAdmission(pool, other, BINDING, uuid4().hex, COMMAND)


def test_two_connections_admit_exactly_one_launch(database, pool):
    ready = Barrier(2)

    def admit(_):
        ready.wait(timeout=5)
        try:
            return start(pool)
        except RaiseException as error:
            assert "RECONCILIATION_REQUIRED" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(admit, range(2)))
    assert sum(r is not None for r in results) == 1
    assert len(history(database)) == 1


@pytest.mark.parametrize("field", ["binding", "backend", "attempt", "command_sha256"])
def test_running_update_cannot_change_original_selection(database, pool, field):
    first = start(pool)
    changed = deepcopy(first.journal)
    changed.update(status="running", pid=100)
    if field == "binding":
        changed[field]["plan_sha256"] = "f" * 64
    elif field == "backend":
        changed[field]["allowed_account_ids"] = ["444455556666"]
    else:
        changed[field] = "f" * 64 if field == "command_sha256" else "another-attempt"
    with pool.connection() as c, pytest.raises(RaiseException, match="REVISION_CONFLICT"):
        c.execute("SELECT catalog.save_operator_launch(%s,%s)", (first.revision, Jsonb(changed)))
    assert len(history(database)) == 1


@pytest.mark.parametrize(
    "status,pid,code",
    [("completed", 100, 0), ("running", None, None), ("running", True, None), ("failed", 100, 0)],
)
def test_sql_cannot_skip_observed_running_transition(database, pool, status, pid, code):
    first = start(pool)
    journal = {**first.journal, "status": status, "pid": pid, "returncode": code}
    with pool.connection() as c, pytest.raises(RaiseException, match="TRANSITION_REFUSED"):
        c.execute("SELECT catalog.save_operator_launch(%s,%s)", (first.revision, Jsonb(journal)))
    assert len(history(database)) == 1


def test_original_attempt_and_stale_revision_cannot_be_reused(database, pool):
    first = start(pool)
    stale = {**first.journal, "status": "running", "pid": 100}
    first.running(100)
    with pool.connection() as c, pytest.raises(RaiseException, match="REVISION_CONFLICT"):
        c.execute("SELECT catalog.save_operator_launch(%s,%s)", (1, Jsonb(stale)))
    first.finish(0)
    with pytest.raises(RaiseException, match="ATTEMPT_REUSED"):
        start(pool, attempt=first.journal["attempt"])


class LostAcknowledgement:
    def __init__(self, pool, after_commit):
        self.pool, self.after_commit = pool, after_commit

    @contextmanager
    def connection(self):
        with self.pool.connection() as c:
            yield c
            if not self.after_commit:
                raise OSError("injected before connection context returned")
        if self.after_commit:
            raise OSError("injected after commit acknowledgement lost")


@pytest.mark.parametrize("stage", ["starting", "running", "completed"])
@pytest.mark.parametrize("after_commit", [False, True])
def test_commit_uncertainty_never_retries_or_spawns(database, pool, stage, after_commit):
    first = None
    if stage != "starting":
        first = start(pool)
        if stage == "completed":
            first.running(100)
        first.pool = LostAcknowledgement(pool, after_commit)
    with pytest.raises(OSError):
        if stage == "starting":
            start(LostAcknowledgement(pool, after_commit))
        elif stage == "running":
            first.running(100)
        else:
            first.finish(0)
    if first:
        with pytest.raises(Rejected, match="reconciliation_required"):
            first._save(first.journal)
    rows = history(database)
    # The inner transaction committed before the injected connection-context failure.
    assert rows[-1][1]["status"] == stage
    if stage != "completed":
        with pytest.raises(RaiseException, match="RECONCILIATION_REQUIRED"):
            start(pool)


def test_client_exit_preserves_start_intent_without_pid_or_expiry(database, pool):
    payload = {
        "conninfo": database.conninfo("owner"),
        "backend": backend(),
        "binding": BINDING,
        "command": COMMAND,
    }
    script = """import json,os,sys
from psycopg_pool import ConnectionPool
from platform_core.operator_admission import OperatorAdmission
v=json.load(sys.stdin)
with ConnectionPool(v['conninfo']) as pool:
 OperatorAdmission(pool,v['backend'],v['binding'],'original-exited-client',v['command'])
 os._exit(43)
"""
    result = subprocess.run(
        [sys.executable, "-c", script], input=json.dumps(payload), text=True, capture_output=True, timeout=15
    )
    assert result.returncode == 43
    assert history(database)[0][1]["status"] == "starting"
    with pytest.raises(RaiseException, match="RECONCILIATION_REQUIRED"):
        start(pool)


@pytest.mark.parametrize(
    "role",
    [
        "api",
        "dispatcher",
        "worker",
        "cloud_worker",
        "release_worker",
        "delete_worker",
        "delete_verifier",
        "build_verifier",
        "git_publisher",
        "app_publisher",
        "endpoint_verifier",
    ],
)
def test_runtime_roles_cannot_read_or_create_operator_admission(database, role):
    for statement in [
        "SELECT * FROM catalog.operator_launch_journals",
        "SELECT catalog.save_operator_launch(NULL,'{}'::jsonb)",
        "SELECT catalog.operator_launch_key('{}'::jsonb,'{}'::jsonb)",
    ]:
        with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
            c.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM catalog.operator_launch_journals",
        "UPDATE catalog.operator_launch_journals SET revision=3",
        "TRUNCATE catalog.operator_launch_journals",
    ],
)
def test_owner_cannot_erase_or_rewrite_admission_history(database, pool, statement):
    start(pool)
    with psycopg.connect(database.conninfo("owner")) as c, pytest.raises(RaiseException):
        c.execute(statement)
    assert len(history(database)) == 1


@pytest.mark.parametrize("isolation", ["REPEATABLE READ", "SERIALIZABLE"])
def test_stale_transaction_snapshots_refuse_admission(database, pool, isolation):
    first = start(pool)
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="READ_COMMITTED_REQUIRED"),
    ):
        c.execute("SET TRANSACTION ISOLATION LEVEL " + isolation)
        c.execute(
            "SELECT catalog.save_operator_launch(%s,%s)",
            (1, Jsonb({**first.journal, "status": "running", "pid": 1})),
        )
    assert len(history(database)) == 1


@pytest.mark.parametrize("code", [0, 47])
def test_launcher_commits_before_spawn_and_observes_exit_before_completion(
    database, pool, tmp_path, monkeypatch, code
):
    from test_operator_process import Child

    import platform_core.operator_process as process
    import platform_core.operator_terraform as operator

    directory = tmp_path / "operator"
    directory.mkdir()
    child = Child(code)
    calls = []

    def spawn(command, **kwargs):
        assert history(database)[-1][1]["status"] == "starting"
        assert "-lock-timeout=5s" in command and "-lock=false" not in command
        calls.append("spawn")
        return child

    def snapshot(*args):
        status = history(database)[-1][1]["status"]
        assert status == ("starting" if not child.waits else "running")
        calls.append("state")
        return {"state_present": False, "backup_verified": False}

    monkeypatch.setattr(process.subprocess, "Popen", spawn)
    monkeypatch.setattr(operator, "state_snapshot", snapshot)
    result = operator.admitted_apply(
        "service", BINDING["service_id"], directory, tmp_path / "backup", BINDING, backend(), pool
    )
    assert result["success"] is (code == 0)
    assert calls == ["state", "spawn", "state"]
    assert [r[1]["status"] for r in history(database)] == [
        "starting",
        "running",
        "completed" if code == 0 else "failed",
    ]


@pytest.mark.parametrize("profile", ["oidc", "routing-controller"])
def test_shared_profiles_require_null_service_and_never_enable_shared_delete(database, pool, profile):
    binding = {**BINDING, "profile": profile, "service_id": None, "mode": "create"}
    first = start(pool, binding)
    first.running(100)
    first.finish(0)
    with pytest.raises(RaiseException, match="SHARED_SCOPE"):
        start(pool, {**binding, "mode": "delete"})


@pytest.mark.parametrize(
    "field,value",
    [
        ("use_lockfile", False),
        ("encrypt", False),
        ("key", "another-state"),
        ("region", "us-west-2"),
        ("workspace_key_prefix", "other"),
    ],
)
def test_sql_rejects_backend_escape_before_recording_intent(database, pool, field, value):
    changed = {**backend(), field: value}
    with pytest.raises(RaiseException, match="OPERATOR_LAUNCH_BACKEND"):
        OperatorAdmission(pool, changed, BINDING, uuid4().hex, COMMAND)
    assert history(database) == []


def test_catalog_revision_and_owner_are_checked_before_launch(database, pool):
    import platform_core.operator_terraform as operator
    from platform_core.config import CATALOG_REVISION

    identity = operator.catalog_identity(pool, database)
    assert identity["database"] == database.database and identity["oid"] > 0
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.alembic_version SET version_num='catalog_state_reservations'")
    with pytest.raises(Rejected, match="revision_or_owner"):
        operator.catalog_identity(pool, database)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.alembic_version SET version_num=%s", (CATALOG_REVISION,))
    with ConnectionPool(database.conninfo("admin")) as admin:
        with pytest.raises(Rejected, match="revision_or_owner"):
            operator.catalog_identity(admin, database)


class RolledBackTransaction:
    def __init__(self, pool):
        self.pool = pool

    @contextmanager
    def connection(self):
        with self.pool.connection() as c:

            class Connection:
                def execute(self, *args, **kwargs):
                    return c.execute(*args, **kwargs)

                @contextmanager
                def transaction(self):
                    with c.transaction():
                        yield
                        raise OSError("injected before transaction commit")

            yield Connection()


@pytest.mark.parametrize("stage", ["starting", "running", "completed"])
def test_append_and_status_change_roll_back_together(database, pool, stage):
    first = None
    if stage != "starting":
        first = start(pool)
        if stage == "completed":
            first.running(100)
        first.pool = RolledBackTransaction(pool)
    before = history(database)
    with pytest.raises(OSError, match="before transaction commit"):
        if stage == "starting":
            start(RolledBackTransaction(pool))
        elif stage == "running":
            first.running(100)
        else:
            first.finish(0)
    assert history(database) == before
    if first:
        assert first.poisoned
