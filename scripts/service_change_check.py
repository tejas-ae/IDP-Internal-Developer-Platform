"""Observe lifecycle acceptance through real local login, CLI, HTTP and PostgreSQL."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from psycopg.errors import InsufficientPrivilege
from psycopg_pool import ConnectionPool

from platform_core.admin import initialize, seed_local
from platform_core.config import Settings
from platform_core.workflow_catalog import WorkflowCatalog

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from catalog_check import cli, login, wait_ready  # noqa: E402

REPORT = ROOT / "evidence/service-changes/request-check.json"
INPUTS = [
    "scripts/service_change_check.py",
    "scripts/catalog_check.py",
    "tests/live_identity.py",
    "src/platform_api/app.py",
    "src/platform_api/auth.py",
    "src/platform_cli/main.py",
    "src/platform_core/catalog.py",
    "src/platform_core/config.py",
    "src/platform_core/admin.py",
    "src/platform_core/workflow_catalog.py",
    "migrations/versions/catalog_lifecycle_requests.py",
    "tests/test_lifecycle_requests.py",
    "tests/test_cli.py",
    "deploy/local/realm.json",
    "pyproject.toml",
    "uv.lock",
]
V1 = ["src/platform_worker/workflows.py", "src/platform_worker/cloud_workflow.py"]
INPUTS += V1 + [
    str(p.relative_to(ROOT))
    for p in sorted((ROOT / "migrations").rglob("*.py"))
    if str(p.relative_to(ROOT)) not in INPUTS
]
SOURCE = "a" * 40


def private_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n")
    path.chmod(0o600)


def check():
    if REPORT.exists():
        raise RuntimeError("A recorded experiment already exists; reopen it instead of overwriting it")
    base = Settings.load(ROOT)
    if base.issuer != "http://127.0.0.1:58080/realms/idp":
        raise ValueError("Only the local demonstration identity provider is supported")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    checksums = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in INPUTS}
    for name, checksum in checksums.items():
        blob = subprocess.check_output(["git", "show", source + ":" + name], cwd=ROOT)
        if hashlib.sha256(blob).hexdigest() != checksum:
            raise RuntimeError("Commit the experiment inputs before running it")
    fixture = uuid4().hex[:12]
    settings = replace(base, database="idp_change_check_" + fixture)
    private = ROOT / ".local/service-changes" / fixture
    private.mkdir(parents=True, mode=0o700)
    journal = {"fixture_id": fixture, "database": settings.database, "database_created": False}
    report = {
        "classification": "Actual local identity-provider login, CLI/HTTP/SQL lifecycle acceptance with synthetic prior deployment success",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "expected_checks": 18,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "service_provisioning_seconds": None,
        "application_deployment_seconds": None,
        "limits": [
            "Prior AWS success and the requested commit are synthetic isolated setup. No image is built, release applied, workflow started or AWS resource removed.",
            "Release/delete requests are durably held with zero dispatch attempts. Their dedicated executors and real subsequent release/deletion remain pending.",
            "Real local provider device login and HTTP/CLI behavior are observed; browser rendering, provider-session revocation and independent learner execution are not assessed.",
            "Intervals cover request response and API restart/replay, not deployment or resource deletion. Only the isolated catalog, owned API process and local session files are removed; shared services remain.",
        ],
    }
    checks = report["checks"]
    process = None
    log = (private / "api.log").open("wb")
    envs = []

    def start_api():
        nonlocal process
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "platform_api.app:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=log,
        )
        journal["api_pid"] = process.pid
        private_write(private / "journal.json", journal)
        wait_ready(process, address)

    def baseline(label):
        accepted = json.loads(
            cli(env, "create", "check-" + label, "--team", "demo-team", "--request-key", str(uuid4()))
        )
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.route_cloud_request(%s,'change-check','held-only')",
                (accepted["operation_id"],),
            )
            c.execute(
                "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s",
                (accepted["operation_id"],),
            )
            c.execute(
                "UPDATE catalog.operations SET state='running' WHERE id=%s", (accepted["operation_id"],)
            )
            c.execute(
                """UPDATE catalog.operations SET state='succeeded',finished_at=clock_timestamp(),
                result='{"status":"synthetic-admission-fixture"}' WHERE id=%s""",
                (accepted["operation_id"],),
            )
            c.execute(
                "UPDATE catalog.services SET observed_health='healthy',observed_at=clock_timestamp() WHERE id=%s",
                (accepted["service_id"],),
            )
            accepted["before"] = c.execute(
                "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (accepted["operation_id"],)
            ).fetchone()[0]
        baselines.append(accepted)
        private_write(private / "synthetic-baselines.json", baselines)
        return accepted

    def command(kind, selected, key, selected_env=None):
        args = [kind, selected["service_id"], "--expected-generation", "1", "--request-key", key]
        if kind == "release":
            args += ["--source-commit", SOURCE]
        return json.loads(cli(selected_env or env, *args))

    def require(name, condition):
        checks[name] = bool(condition)
        if not condition:
            raise RuntimeError(name)

    baselines = []
    try:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
        journal["database_created"] = True
        private_write(private / "journal.json", journal)
        initialize(settings)
        seed_local(settings)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "CATALOG_DB": settings.database,
            "IDP_API_URL": address,
            "IDP_TOKEN_FILE": str(private / "developer-session.json"),
        }
        envs.append(env)
        start_api()
        login(env, "developer")
        require(
            "real_device_login_and_cli_team_read",
            any(t["role"] == "writer" for t in json.loads(cli(env, "teams"))),
        )
        release_service = baseline("release")
        key = str(uuid4())
        started = time.monotonic()
        release = command("release", release_service, key)
        report["release_cli_response_seconds"] = time.monotonic() - started
        report["release"] = {
            k: release[k] for k in ["service_id", "operation_id", "generation", "kind", "dispatch_state"]
        }
        current = json.loads(cli(env, "inspect", release_service["service_id"]))
        require(
            "release_generation_two_held_with_unverified_current_health",
            release["generation"] == 2
            and release["dispatch_state"] == "held"
            and current["observed_health"] == "unknown"
            and current["observed_at"] is None,
        )
        started = time.monotonic()
        process.terminate()
        process.wait(timeout=10)
        start_api()
        replay = command("release", release_service, key)
        report["api_restart_through_cli_replay_seconds"] = time.monotonic() - started
        require(
            "api_restart_recovers_exact_original_acceptance",
            replay["operation_id"] == release["operation_id"] and replay["replayed"],
        )
        inspected = json.loads(cli(env, "operation", release["operation_id"]))
        require(
            "release_source_preserved_without_run_or_dispatch",
            inspected["requested_source_commit"] == SOURCE
            and inspected["delivery_status"] == "held"
            and inspected["delivery_attempts"] == 0
            and inspected["workflow_run_id"] is None,
        )
        cli(
            env,
            "release",
            release_service["service_id"],
            "--expected-generation",
            "1",
            "--request-key",
            str(uuid4()),
            "--source-commit",
            SOURCE,
            expected=1,
            expected_error="409",
        )
        require("stale_generation_rejected", True)
        cli(
            env,
            "release",
            release_service["service_id"],
            "--expected-generation",
            "1",
            "--request-key",
            key,
            "--source-commit",
            "b" * 40,
            expected=1,
            expected_error="409",
        )
        require("same_key_changed_source_rejected", True)
        competing = baseline("compete")
        token = json.loads(Path(env["IDP_TOKEN_FILE"]).read_text())["access_token"]

        def race(kind):
            with httpx.Client(timeout=10, trust_env=False) as client:
                h = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
                path = address + "/v1/services/" + competing["service_id"]
                response = (
                    client.post(
                        path + "/releases",
                        headers=h,
                        json={"expected_generation": 1, "source_commit": SOURCE},
                    )
                    if kind == "release"
                    else client.delete(path, headers=h, params={"expected_generation": 1})
                )
                return {"kind": kind, "http_status": response.status_code}

        with ThreadPoolExecutor(max_workers=2) as threads:
            report["competing_requests"] = list(threads.map(race, ["release", "delete"]))
        require(
            "competing_release_delete_has_one_winner",
            sorted(r["http_status"] for r in report["competing_requests"]) == [202, 409],
        )
        delete_service = baseline("delete")
        delete_key = str(uuid4())
        started = time.monotonic()
        deletion = command("delete", delete_service, delete_key)
        report["delete_cli_response_seconds"] = time.monotonic() - started
        report["delete"] = {
            k: deletion[k] for k in ["service_id", "operation_id", "generation", "kind", "dispatch_state"]
        }
        current = json.loads(cli(env, "inspect", delete_service["service_id"]))
        require(
            "delete_records_absent_intent_without_claiming_removal",
            current["desired_state"] == "absent"
            and current["operation_state"] == "accepted"
            and current["observed_health"] == "unknown"
            and current["observed_at"] is None
            and deletion["dispatch_state"] == "held",
        )
        replay = command("delete", delete_service, delete_key)
        require(
            "delete_replays_after_desired_state_changes",
            replay["operation_id"] == deletion["operation_id"] and replay["replayed"],
        )
        for username, status in [("reader", "403"), ("outsider", "404")]:
            selected_env = {**env, "IDP_TOKEN_FILE": str(private / (username + "-session.json"))}
            envs.append(selected_env)
            login(selected_env, username)
            cli(
                selected_env,
                "delete",
                delete_service["service_id"],
                "--expected-generation",
                "1",
                "--request-key",
                str(uuid4()),
                expected=1,
                expected_error=status,
            )
        require("real_reader_and_other_team_sessions_denied", True)
        rollback = baseline("rollback")
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute("""CREATE FUNCTION catalog.reject_change_handoff() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'CONTROLLED_HANDOFF_FAILURE'; END $$;
                CREATE TRIGGER reject_change_handoff BEFORE INSERT ON catalog.outbox
                FOR EACH ROW EXECUTE FUNCTION catalog.reject_change_handoff();""")
        rollback_key = str(uuid4())
        cli(
            env,
            "delete",
            rollback["service_id"],
            "--expected-generation",
            "1",
            "--request-key",
            rollback_key,
            expected=1,
            expected_error="503",
        )
        with psycopg.connect(settings.conninfo("owner")) as c:
            unchanged = (
                c.execute(
                    "SELECT generation FROM catalog.services WHERE id=%s", (rollback["service_id"],)
                ).fetchone()[0]
                == 1
            )
            no_operation = (
                c.execute(
                    "SELECT count(*) FROM catalog.operations WHERE idempotency_key=%s", (rollback_key,)
                ).fetchone()[0]
                == 0
            )
            c.execute(
                "DROP TRIGGER reject_change_handoff ON catalog.outbox; DROP FUNCTION catalog.reject_change_handoff()"
            )
        require("handoff_failure_rolls_back_generation_and_operation", unchanged and no_operation)
        require(
            "same_key_recovers_after_handoff_repair",
            command("delete", rollback, rollback_key)["generation"] == 2,
        )
        with ConnectionPool(settings.conninfo("dispatcher")) as pool:
            require(
                "dispatcher_cannot_claim_held_changes",
                WorkflowCatalog(pool).claim(str(uuid4()), "change-check", "held-only", 10) is None,
            )
        with psycopg.connect(settings.conninfo("owner")) as c:
            require(
                "every_prior_operation_row_unchanged",
                all(
                    c.execute(
                        "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (b["operation_id"],)
                    ).fetchone()[0]
                    == b["before"]
                    for b in baselines
                ),
            )
            require(
                "all_four_changes_have_one_held_zero_attempt_handoff",
                c.execute(
                    "SELECT count(*) FROM catalog.outbox WHERE dispatch_state='held' AND attempts=0 AND lease_token IS NULL"
                ).fetchone()[0]
                == 4,
            )
            private_write(
                private / "final-catalog.json",
                {
                    "services": c.execute("SELECT jsonb_agg(to_jsonb(s)) FROM catalog.services s").fetchone()[
                        0
                    ],
                    "operations": c.execute(
                        "SELECT jsonb_agg(to_jsonb(o)) FROM catalog.operations o"
                    ).fetchone()[0],
                    "outbox": c.execute("SELECT jsonb_agg(to_jsonb(b)) FROM catalog.outbox b").fetchone()[0],
                },
            )
        with psycopg.connect(settings.conninfo("api")) as c:
            try:
                c.execute("UPDATE catalog.outbox SET dispatch_state='ready'")
            except InsufficientPrivilege:
                require("api_cannot_release_the_execution_hold", True)
            else:
                require("api_cannot_release_the_execution_hold", False)
        require(
            "original_v1_workflow_definitions_unchanged",
            all(
                subprocess.check_output(
                    ["git", "show", "b654b8a4b8a0ccffba90baf53ffefd9f5f52c55d:" + n], cwd=ROOT
                )
                == (ROOT / n).read_bytes()
                for n in V1
            ),
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        (private / "failure.log").write_text(traceback.format_exc())
        (private / "failure.log").chmod(0o600)
        raise
    finally:
        try:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            log.close()
            for selected_env in envs:
                Path(selected_env["IDP_TOKEN_FILE"]).unlink(missing_ok=True)
            if journal["database_created"]:
                with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
                    c.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(settings.database))
                    )
                    absent = (
                        c.execute(
                            "SELECT 1 FROM pg_database WHERE datname=%s", (settings.database,)
                        ).fetchone()
                        is None
                    )
                journal["completed"] = absent and (process is None or process.poll() is not None)
                checks["owned_api_catalog_and_local_sessions_removed"] = journal["completed"] and all(
                    not Path(e["IDP_TOKEN_FILE"]).exists() for e in envs
                )
        except Exception as error:
            report["cleanup_failure_type"] = type(error).__name__
            (private / "cleanup-failure.log").write_text(traceback.format_exc())
            (private / "cleanup-failure.log").chmod(0o600)
            journal["completed"] = False
        finally:
            private_write(private / "journal.json", journal)
            report["finished_at"] = datetime.now(UTC).isoformat()
            report["success"] = (
                len(checks) == report["expected_checks"]
                and all(checks.values())
                and "failure_type" not in report
                and "cleanup_failure_type" not in report
            )
            REPORT.parent.mkdir(parents=True, exist_ok=True)
            REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError("Incomplete lifecycle request verification")
    show()


def show():
    report = json.loads(REPORT.read_text())
    selected = {
        key: report[key]
        for key in [
            "classification",
            "source_commit",
            "fixture_id",
            "started_at",
            "finished_at",
            "release",
            "delete",
            "competing_requests",
            "release_cli_response_seconds",
            "delete_cli_response_seconds",
            "api_restart_through_cli_replay_seconds",
            "limits",
            "success",
        ]
        if key in report
    }
    selected["passing_checks"] = f"{sum(report['checks'].values())}/{report['expected_checks']}"
    print(json.dumps(selected, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "show"])
    check() if parser.parse_args().action == "check" else show()
