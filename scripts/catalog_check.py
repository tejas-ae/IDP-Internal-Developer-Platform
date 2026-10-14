"""Record real local login, CLI, request durability, and database recovery observations."""

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql

from platform_core.admin import initialize, seed_local
from platform_core.config import Settings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from live_identity import LOCAL_ISSUER, approve_local_device  # noqa: E402


def wait_ready(process: subprocess.Popen, address: str) -> None:
    deadline = time.monotonic() + 15
    with httpx.Client(timeout=1, trust_env=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Verification API exited; inspect the private local log")
            try:
                if client.get(address + "/health/ready").status_code == 200:
                    return
            except httpx.RequestError:
                pass
            time.sleep(0.1)
    raise RuntimeError("Verification API did not become ready")


def cli(env: dict, *args: str, expected: int = 0, expected_error: str | None = None) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "platform_cli.main", *args],
        env=env,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=30,
    )
    if result.returncode != expected:
        raise RuntimeError(f"CLI {args[0]} returned {result.returncode}, expected {expected}")
    if expected_error is not None and expected_error not in result.stderr:
        raise RuntimeError(f"CLI {args[0]} did not report the expected rejection or timeout")
    return result.stdout


def login(env: dict, username: str) -> None:
    process = subprocess.Popen(
        [sys.executable, "-m", "platform_cli.main", "login", "--no-browser"],
        env=env,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        # CLI prints the public verification address before polling. Never persist its codes.
        line = process.stdout.readline().strip()
        if not line.startswith("Open "):
            raise RuntimeError("CLI login did not display a verification address")
        approve_local_device(line.removeprefix("Open "), username, ROOT)
        process.communicate(timeout=30)
        if process.returncode:
            raise RuntimeError("CLI login did not complete")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


def source_checksums() -> dict:
    paths = [
        ROOT / name
        for name in [
            "pyproject.toml",
            "uv.lock",
            ".python-version",
            "alembic.ini",
            ".env.example",
            "Makefile",
        ]
    ]
    for folder in ["src", "tests", "scripts", "migrations", "deploy"]:
        paths.extend(path for path in (ROOT / folder).rglob("*") if path.suffix in {".py", ".json", ".yaml"})
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)
    }


def committed_inputs(checksums: dict) -> bool:
    for path, checksum in checksums.items():
        snapshot = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True)
        if snapshot.returncode or hashlib.sha256(snapshot.stdout).hexdigest() != checksum:
            return False
    return True


def verify() -> None:
    base = Settings.load(ROOT)
    if base.issuer != LOCAL_ISSUER:
        raise ValueError("This verification is restricted to the local demonstration identity provider")
    output = ROOT / "evidence/catalog-api/verification.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    checksums = source_checksums()
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "environment": "local",
        "input_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_state": "committed" if committed_inputs(checksums) else "working-tree",
        "input_checksums": checksums,
        "outcome": "running",
        "checks": {},
        "measurements": {},
        "sample_count": 1,
        "manual_effort_minutes": None,
        "manual_effort_note": "Active human effort was not timed.",
        "service_provisioning_seconds": None,
        "deployment_time_seconds": None,
        "scope_note": "Catalog acceptance only; no workflow, application, or cloud deployment is executed.",
        "login_note": "Real CLI device grant and local provider HTML forms; browser rendering and learner execution are not assessed.",
    }
    name = "idp_check_" + uuid4().hex
    settings = replace(base, database=name)
    private = ROOT / ".local" / name
    private.mkdir(mode=0o700)
    api = None
    database_created = False
    log = None
    try:
        test_report = private / "tests.xml"
        tests = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", f"--junitxml={test_report}"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=120,
        )
        (private / "tests.log").write_text(tests.stdout + tests.stderr)
        if tests.returncode:
            raise RuntimeError("Automated tests failed; inspect the private test log")
        suites = ET.parse(test_report).getroot()
        report["tests"] = {
            key: sum(int(suite.get(key, 0)) for suite in suites.findall("testsuite"))
            for key in ["tests", "failures", "errors", "skipped"]
        }
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        database_created = True
        initialize(settings)
        seed_local(settings)
        with psycopg.connect(settings.conninfo()) as connection:
            report["catalog_version"] = connection.execute("SHOW server_version").fetchone()[0]
        with socket.socket() as available:
            available.bind(("127.0.0.1", 0))
            port = available.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "CATALOG_DB": name,
            "OIDC_ISSUER": LOCAL_ISSUER,
            "OIDC_CLIENT_ID": settings.client_id,
            "IDP_API_URL": address,
            "IDP_TOKEN_FILE": str(private / "developer-session.json"),
        }
        log = (private / "api.log").open("w")

        def start_api():
            return subprocess.Popen(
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

        api = start_api()
        wait_ready(api, address)
        login(env, "developer")
        report["checks"]["real_cli_device_login"] = True
        team_rows = json.loads(cli(env, "teams"))
        if team_rows != [{"slug": "demo-team", "role": "writer"}]:
            raise RuntimeError("Unexpected developer membership")
        key, service_name = str(uuid4()), "sample-" + uuid4().hex[:12]
        clock = time.monotonic()
        accepted = json.loads(cli(env, "create", service_name, "--team", "demo-team", "--request-key", key))
        report["measurements"]["cli_request_acceptance_seconds"] = round(time.monotonic() - clock, 3)
        if accepted["state"] != "accepted" or accepted["replayed"]:
            raise RuntimeError("New request was not durably accepted")
        replay = json.loads(
            cli(env, "create", service_name.upper(), "--team", "demo-team", "--request-key", key)
        )
        if replay["operation_id"] != accepted["operation_id"] or not replay["replayed"]:
            raise RuntimeError("CLI retry did not recover the same operation")
        report["checks"]["cli_create_and_normalized_retry"] = True
        rows = json.loads(cli(env, "list"))
        if accepted["service_id"] not in {row["id"] for row in rows}:
            raise RuntimeError("Accepted service missing from CLI list")
        inspected = json.loads(cli(env, "inspect", accepted["service_id"]))
        if inspected["observed_health"] != "unknown" or inspected["observed_at"] is not None:
            raise RuntimeError("Unprovisioned service was reported as observed")
        cli(env, "operation", accepted["operation_id"])
        cli(
            env,
            "follow",
            accepted["operation_id"],
            "--timeout",
            "1",
            expected=2,
            expected_error="Still pending",
        )
        report["checks"]["cli_list_inspect_operation_and_bounded_follow"] = True
        for username, expected_teams in [("outsider", ["other-team"]), ("reader", ["demo-team"])]:
            restricted = {**env, "IDP_TOKEN_FILE": str(private / f"{username}-session.json")}
            login(restricted, username)
            teams = json.loads(cli(restricted, "teams"))
            if [row["slug"] for row in teams] != expected_teams:
                raise RuntimeError("Unexpected restricted membership")
            cli(
                restricted,
                "create",
                "denied-sample",
                "--team",
                "demo-team",
                expected=1,
                expected_error="API returned 403",
            )
            if username == "outsider":
                cli(
                    restricted,
                    "inspect",
                    accepted["service_id"],
                    expected=1,
                    expected_error="API returned 404",
                )
        report["checks"]["real_login_team_and_reader_isolation"] = True
        clock = time.monotonic()
        api.terminate()
        api.wait(timeout=10)
        api = start_api()
        wait_ready(api, address)
        recovered = json.loads(cli(env, "operation", accepted["operation_id"]))
        if recovered["id"] != accepted["operation_id"] or recovered["state"] != "accepted":
            raise RuntimeError("Operation missing after API process restart")
        report["measurements"]["api_restart_recovery_seconds"] = round(time.monotonic() - clock, 3)
        report["checks"]["api_process_restart_preserves_operation"] = True
        clock = time.monotonic()
        subprocess.run(
            [
                "docker",
                "compose",
                "--project-directory",
                str(ROOT),
                "--env-file",
                str(ROOT / ".env"),
                "-f",
                str(ROOT / "deploy/local/compose.yaml"),
                "restart",
                "postgres",
            ],
            check=True,
            text=True,
            capture_output=True,
            timeout=30,
        )
        wait_ready(api, address)
        recovered = json.loads(cli(env, "operation", accepted["operation_id"]))
        if recovered["state"] != "accepted":
            raise RuntimeError("Operation missing after catalog restart")
        with psycopg.connect(settings.conninfo("owner")) as connection:
            pending = connection.execute(
                "SELECT count(*) FROM catalog.outbox WHERE operation_id = %s AND delivered_at IS NULL",
                (accepted["operation_id"],),
            ).fetchone()[0]
            if pending != 1:
                raise RuntimeError("Pending workflow handoff missing or duplicated")
        report["measurements"]["catalog_restart_recovery_seconds"] = round(time.monotonic() - clock, 3)
        report["checks"]["catalog_restart_preserves_operation_and_pending_handoff"] = True
        if source_checksums() != report["input_checksums"]:
            raise RuntimeError("Verification inputs changed during execution; run the check again")
        report["checks"]["source_unchanged_during_check"] = True
        report["outcome"] = "passed"
    except Exception as error:
        report["outcome"] = "failed"
        report["error_type"] = type(error).__name__
        raise
    finally:
        cleanup_errors = []
        report["test_database_removed"] = False
        try:
            if api is not None and api.poll() is None:
                api.terminate()
                try:
                    api.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    api.kill()
                    api.wait(timeout=5)
            if log is not None:
                log.close()
        except Exception as error:
            cleanup_errors.append(type(error).__name__)
        try:
            if database_created:
                with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
                    connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
                report["test_database_removed"] = True
        except Exception as error:
            cleanup_errors.append(type(error).__name__)
        try:
            for session in private.glob("*-session.json"):
                session.unlink()
        except Exception as error:
            cleanup_errors.append(type(error).__name__)
        if cleanup_errors:
            report["outcome"] = "failed"
            report["cleanup_errors"] = cleanup_errors
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        output.write_text(json.dumps(report, indent=2) + "\n")
        if cleanup_errors:
            raise RuntimeError("Verification cleanup failed; inspect the report and private local logs")
    print(f"Verified catalog and CLI. Sanitized evidence: {output.relative_to(ROOT)}")


if __name__ == "__main__":
    verify()
