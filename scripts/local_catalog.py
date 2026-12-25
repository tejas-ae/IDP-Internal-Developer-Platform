"""Operate the local catalog and verify persistence with an isolated probe."""

import argparse
import hashlib
import json
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from platform_core.local_environment import require_own_project

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = [
    "docker",
    "compose",
    "--project-directory",
    str(ROOT),
    "--env-file",
    str(ROOT / ".env"),
    "-f",
    str(ROOT / "deploy/local/compose.yaml"),
]


def run(args: list[str], *, input_text: str | None = None, timeout: int = 180) -> str:
    result = subprocess.run(
        args,
        cwd=ROOT,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(detail or "The local command failed.")
    return result.stdout.strip()


def settings() -> dict[str, str]:
    values = {}
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def query(sql: str) -> str:
    config = settings()
    return run(
        COMPOSE
        + [
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            config["CATALOG_USER"],
            "-d",
            config["CATALOG_DB"],
            "-v",
            "ON_ERROR_STOP=1",
            "-A",
            "-t",
        ],
        input_text=sql,
        timeout=15,
    )


def wait_ready() -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if query("SELECT 1;") == "1":
                return
        except RuntimeError, subprocess.TimeoutExpired:
            pass
        time.sleep(0.5)
    raise RuntimeError("The catalog did not become ready within 60 seconds.")


def container_id() -> str:
    return run(COMPOSE + ["ps", "-q", "postgres"], timeout=15)


def verify() -> None:
    started = datetime.now(timezone.utc).isoformat()
    result = {
        "started_at": started,
        "environment": "local",
        "sample_count": 1,
        "base_commit": run(["git", "rev-parse", "HEAD"], timeout=15),
        "source_state": "working-tree",
        "input_checksums": {
            path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
            for path in ["deploy/local/compose.yaml", "scripts/local_catalog.py"]
        },
        "manual_effort_minutes": None,
        "manual_effort_note": "Active human effort was not timed; no reduction is claimed.",
        "deployment_time_seconds": None,
        "deployment_note": "Application deployment is not implemented yet.",
        "measurements": {},
        "outcome": "running",
    }
    probe = uuid.uuid4().hex
    output = ROOT / "evidence/local-foundation/local-catalog-check.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        clock = time.monotonic()
        run(COMPOSE + ["up", "-d", "--wait", "--wait-timeout", "60", "postgres"])
        result["measurements"]["catalog_startup_seconds"] = round(time.monotonic() - clock, 3)
        result["postgres_version"] = query("SHOW server_version;")
        result["image"] = json.loads(run(COMPOSE + ["images", "--format", "json"], timeout=15))
        result["manual_interventions_during_check"] = 0

        query(
            "CREATE SCHEMA IF NOT EXISTS foundation_checks;\n"
            "CREATE TABLE IF NOT EXISTS foundation_checks.persistence "
            "(id text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now());\n"
            f"INSERT INTO foundation_checks.persistence (id) VALUES ('{probe}');"
        )

        original = container_id()
        clock = time.monotonic()
        run(COMPOSE + ["restart", "postgres"])
        wait_ready()
        if query(f"SELECT count(*) FROM foundation_checks.persistence WHERE id = '{probe}';") != "1":
            raise RuntimeError("Probe missing after restart")
        result["measurements"]["restart_recovery_seconds"] = round(time.monotonic() - clock, 3)
        result["restart_preserved_record"] = True

        clock = time.monotonic()
        run(COMPOSE + ["up", "-d", "--wait", "--wait-timeout", "60", "--force-recreate", "postgres"])
        replacement = container_id()
        if original == replacement:
            raise RuntimeError("The container was not replaced")
        if query(f"SELECT count(*) FROM foundation_checks.persistence WHERE id = '{probe}';") != "1":
            raise RuntimeError("Probe missing after container replacement")
        result["measurements"]["replacement_recovery_seconds"] = round(time.monotonic() - clock, 3)
        result["replacement_preserved_record"] = True
        result["container_identity_changed"] = True
        query(f"DELETE FROM foundation_checks.persistence WHERE id = '{probe}';")
        result["outcome"] = "passed"
    except Exception as error:
        result["outcome"] = "failed"
        result["error_type"] = type(error).__name__
        raise
    finally:
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        output.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["up", "check", "down"])
    args = parser.parse_args()
    if not (ROOT / ".env").exists() or not (ROOT / ".local/secrets/catalog-password").exists():
        parser.error("Run make configure first.")
    require_own_project(ROOT)
    if args.action == "check":
        verify()
    elif args.action == "up":
        run(COMPOSE + ["up", "-d", "--wait", "--wait-timeout", "60", "postgres"])
        print("Local catalog is ready.")
    else:
        run(COMPOSE + ["down"])
        print("Local containers removed; the named database volume is preserved.")


if __name__ == "__main__":
    main()
