"""Coordinate a local catalog update without replaying external lifecycle activities."""

import asyncio
import hashlib
import json
import os
import subprocess
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest
from temporalio.client import Client

from platform_core.admin import migrate
from platform_core.catalog_maintenance import (
    OLD_REVISION,
    database_identity,
    maintenance_control,
    owner_engine,
    require_quiet,
    require_sessions,
    selected_databases,
    set_connections,
    verify_admission_denial,
)
from platform_core.catalog_objects import catalog_objects, require_original_objects
from platform_core.catalog_snapshot import consistent_catalog, snapshot_catalog
from platform_core.cloud_foundation import committed
from platform_core.config import CATALOG_REVISION, Settings

ROOT = Path(__file__).resolve().parents[1]


def worker_mounts(observed, profile, root, create_operation_id):
    expected = {
        "/app/.local/secrets/catalog-" + profile + "-worker-password": str(
            root / ".local/secrets" / ("catalog-" + profile + "-worker-password")
        )
    }
    if profile == "cloud":
        expected["/run/idp/runner.json"] = str(
            root / ".local/cloud/requests" / create_operation_id / "worker/runner.json"
        )
    mounts = observed["Mounts"]
    if (
        len(mounts) != len(expected)
        or any(
            m["Type"] != "bind" or m["RW"] or expected.get(m["Destination"]) != m["Source"] for m in mounts
        )
        or len({m["Destination"] for m in mounts}) != len(expected)
    ):
        raise RuntimeError("retained_worker_mount_changed")
    return mounts


def validate_worker(observed, expected, profile, database, temporal):
    if not (
        observed["Id"] == expected["Id"]
        and observed["Image"] == expected["Image"]
        and observed["State"]["Running"]
        and observed["HostConfig"]["RestartPolicy"]["Name"] == "no"
        and observed["Config"]["Entrypoint"] == ["python", "-m", "platform_worker." + profile]
        and set(observed["NetworkSettings"]["Networks"]) == {"idp-local_default"}
    ):
        raise RuntimeError("retained_worker_identity_changed")
    env = dict(v.split("=", 1) for v in observed["Config"]["Env"] if "=" in v)
    if any(
        env.get(k)
        for k in (
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
            "AWS_PROFILE",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
            "AWS_ROLE_ARN",
            "KUBECONFIG",
        )
    ):
        raise RuntimeError("retained_worker_has_unexpected_cloud_credentials")
    if (
        env.get("CATALOG_DB") != database
        or env.get(profile.upper() + "_TEMPORAL_ADDRESS") != temporal + ":7233"
    ):
        raise RuntimeError("retained_worker_target_changed")
    if any(k.endswith("_CHECK_EXIT_AFTER_RESULT") or k == "CLOUD_CHECK_PAUSE_AFTER_CREATE" for k in env):
        raise RuntimeError("fault_profile_cannot_be_promoted")
    return env


async def temporal_inventory(address, namespace):
    client = await Client.connect(address, namespace=namespace)
    executions = [w async for w in client.list_workflows(query="ExecutionStatus = 'Running'")]
    if executions:
        raise RuntimeError("running_workflow_blocks_catalog_cutover")
    return client


async def wait_pollers(address, namespace, queue, identity):
    client = await temporal_inventory(address, namespace)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        found = {}
        for kind in (1, 2):
            result = await client.workflow_service.describe_task_queue(
                DescribeTaskQueueRequest(
                    namespace=namespace, task_queue=TaskQueue(name=queue), task_queue_type=kind
                )
            )
            found[str(kind)] = any(p.identity == identity for p in result.pollers)
        if all(found.values()):
            return found
        await asyncio.sleep(0.5)
    raise RuntimeError("compatible_worker_pollers_not_observed")


def cutover():
    current = ROOT / ".local/catalog-cutover/current.json"
    if current.exists():
        raise RuntimeError("existing_cutover_selection_requires_reconciliation")
    base = Settings.load(ROOT)
    original_journal = ROOT / ".local/cloud/aws-release-fixture.json"
    journal_bytes = original_journal.read_bytes()
    journal = json.loads(journal_bytes)
    databases = selected_databases(base, journal)
    inventory_path = ROOT / ".local/catalog-cutover/inventory/containers.json"
    inventory = json.loads(inventory_path.read_text())
    prepared_path = ROOT / "evidence/service-deletions/worker-preparations/e18f68082172.json"
    prepared = json.loads(prepared_path.read_text())
    rehearsal_path = ROOT / "evidence/service-deletions/retained-catalog-restore-check.json"
    rehearsal = json.loads(rehearsal_path.read_text())
    if (
        not prepared.get("success")
        or not rehearsal.get("success")
        or prepared["catalog_revision"] != CATALOG_REVISION
    ):
        raise RuntimeError("verified_restore_and_images_required")
    for source in (prepared, rehearsal):
        for name, digest in source["input_checksums"].items():
            if name in {"src/platform_core/admin.py", "migrations/env.py"}:
                continue
            if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
                raise RuntimeError("rehearsed_source_changed")
    files = [
        str(p.relative_to(ROOT))
        for folder in ["src/platform_core", "src/platform_worker", "migrations"]
        for p in (ROOT / folder).rglob("*.py")
    ]
    files += [
        "scripts/catalog_cutover.py",
        "tests/test_catalog_maintenance.py",
        "tests/test_catalog_cutover.py",
        "pyproject.toml",
        "uv.lock",
        "alembic.ini",
        "deploy/local/compose.yaml",
    ]
    checksums = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in sorted(files)}
    source = committed(checksums)
    fixture = uuid4().hex[:12]
    directory = ROOT / ".local/catalog-cutover" / fixture
    directory.mkdir(mode=0o700)
    report = {
        "classification": "Actual coordinated local retained catalog and two worker update; no AWS lifecycle action",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "prepared_images_report_sha256": hashlib.sha256(prepared_path.read_bytes()).hexdigest(),
        "restore_rehearsal_report_sha256": hashlib.sha256(rehearsal_path.read_bytes()).hexdigest(),
        "catalogs": {},
        "workers": {},
        "success": False,
    }

    def save(name, value):
        p = directory / name
        with p.open("x") as f:
            p.chmod(0o600)
            f.write(value if isinstance(value, str) else json.dumps(value, indent=2, default=str) + "\n")

    def run(args, label, timeout=120):
        result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout)
        save(label + ".log", (result.stdout + result.stderr).decode())
        if result.returncode:
            raise RuntimeError(label + "_failed_inspect_private_log")
        return result.stdout

    def inspect(identity, label):
        return json.loads(run(["docker", "inspect", identity], label))[0]

    original_ids = [c["Id"] for c in inventory]
    if set(run(["docker", "ps", "-q", "--no-trunc"], "current-running-ids").decode().splitlines()) != set(
        original_ids
    ):
        raise RuntimeError("retained_running_container_set_changed")
    before = {c["Id"]: inspect(c["Id"], "before-" + str(i)) for i, c in enumerate(inventory)}
    temporal = "idp-temporal-" + journal["fixture"]
    server = next(c for c in before.values() if c["Name"] == "/" + temporal)
    bindings = server["NetworkSettings"]["Ports"]["7233/tcp"]
    if len(bindings) != 1 or bindings[0]["HostIp"] != "127.0.0.1":
        raise RuntimeError("loopback_temporal_required")
    address = "127.0.0.1:" + bindings[0]["HostPort"]
    workers = {}
    mounted_files = {}
    for profile, oldname in {"cloud": "idp-worker-complete-", "release": "idp-release-recovered-"}.items():
        expected = next(c for c in inventory if c["Name"] == "/" + oldname + journal["fixture"])
        observed = before[expected["Id"]]
        env = validate_worker(observed, expected, profile, databases["aws"], temporal)
        for mount in worker_mounts(observed, profile, ROOT, journal["create_operation_id"]):
            mounted_files[Path(mount["Source"])] = Path(mount["Source"]).read_bytes()
        asyncio.run(temporal_inventory(address, env[profile.upper() + "_TEMPORAL_NAMESPACE"]))
        workers[profile] = (observed, env)
        actual = inspect(prepared["profiles"][profile]["image_id"], profile + "-image")
        if actual["Id"] != prepared["profiles"][profile]["image_id"]:
            raise RuntimeError("prepared_image_changed")
    process_lines = subprocess.check_output(["ps", "-axo", "pid=,command="], text=True)
    candidates = [
        line
        for line in process_lines.splitlines()
        if any(
            s in line
            for s in (
                "platform_api",
                "platform_dispatcher",
                "platform_worker",
                "catalog_admin.py",
                "operator_terraform.py",
                "terraform apply",
            )
        )
    ]
    save("host-processes.json", process_lines)
    if candidates:
        raise RuntimeError("host_writer_process_blocks_cutover")
    save("before.json", before)
    pinned = {p: p.read_bytes() for p in (ROOT / ".local/cloud").glob("*-worker-image.json")}
    compose = [
        "docker",
        "compose",
        "--project-directory",
        str(ROOT),
        "--env-file",
        str(ROOT / ".env"),
        "-f",
        str(ROOT / "deploy/local/compose.yaml"),
        "exec",
        "-T",
        "postgres",
    ]
    engines = {}
    connections = {}
    originals = {}
    identities = {}
    fenced = set()
    control = maintenance_control(base)
    try:
        if not control.execute("SELECT pg_try_advisory_lock(701284021)").fetchone()[0]:
            raise RuntimeError("catalog_maintenance_already_owned")
        for label, name in databases.items():
            selected = replace(base, database=name)
            identity = database_identity(control, name)
            if identity is None or identity[1:] != (base.admin_user, True):
                raise RuntimeError("retained_database_identity_changed")
            identities[label] = identity
            engines[label] = owner_engine(selected)
            connections[label] = engines[label].connect()
            raw = connections[label].connection.driver_connection
            original, objects = require_quiet(raw)
            if original["revision"] != OLD_REVISION:
                raise RuntimeError("retained_revision_changed")
            with consistent_catalog(raw):
                if snapshot_catalog(raw) != original or catalog_objects(raw) != objects:
                    raise RuntimeError("catalog_changed_before_backup")
                snapshot = raw.execute("SELECT pg_export_snapshot()").fetchone()[0]
                archive = directory / (label + ".dump")
                with archive.open("xb") as output:
                    archive.chmod(0o600)
                    result = subprocess.run(
                        compose
                        + ["pg_dump", "-U", base.admin_user, "-d", name, "-Fc", "--snapshot", snapshot],
                        stdout=output,
                        stderr=subprocess.PIPE,
                        timeout=120,
                    )
                    output.flush()
                    os.fsync(output.fileno())
                save(label + "-dump.log", result.stderr.decode())
                if result.returncode or archive.stat().st_size == 0:
                    raise RuntimeError("fresh_cutover_backup_failed")
            originals[label] = (original, objects)
            save(
                label + "-original.json",
                {"database": name, "identity": identity, "snapshot": original, "objects": objects},
            )
            report["catalogs"][label] = {
                "original_revision": original["revision"],
                "original_tables": len(original["tables"]),
                "original_rows": sum(v["rows"] for v in original["tables"].values()),
                "fresh_archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "fresh_archive_bytes": archive.stat().st_size,
                "migration_committed": False,
                "admission_reopened": False,
            }
        for profile, (old, env) in workers.items():
            validate_worker(
                inspect(old["Id"], profile + "-stop-identity"), old, profile, databases["aws"], temporal
            )
            run(["docker", "stop", "--time", "15", old["Id"]], profile + "-stop", 30)
            stopped = inspect(old["Id"], profile + "-stopped")
            if stopped["State"]["Running"] or stopped["State"].get("OOMKilled"):
                raise RuntimeError("old_worker_not_stopped_cleanly")
            report["workers"][profile] = {
                "old_id": old["Id"],
                "old_image": old["Image"],
                "old_stopped": True,
                "new_image": prepared["profiles"][profile]["image_id"],
            }
        save("before-fence-report.json", report)
        for label, name in databases.items():
            raw = connections[label].connection.driver_connection
            expected = {raw.info.backend_pid}
            require_sessions(control, name, expected)
            set_connections(control, name, identities[label], False)
            fenced.add(label)
            require_sessions(control, name, expected)
            if require_quiet(raw) != originals[label]:
                raise RuntimeError("fresh_backup_no_longer_matches")
            # A real new administrator connection must fail while admission is closed.
            try:
                with psycopg.connect(replace(base, database=name).conninfo("admin")):
                    pass
            except psycopg.OperationalError as e:
                report["catalogs"][label]["new_admin_connection_denial"] = verify_admission_denial(
                    e, control, name, identities[label]
                )
                report["catalogs"][label]["new_admin_connection_denied"] = True
            else:
                raise RuntimeError("database_admission_not_closed")
        save("fenced-report.json", report)
        for label, name in databases.items():
            raw = connections[label].connection.driver_connection
            migrate(replace(base, database=name), connection=connections[label])
            report["catalogs"][label]["migration_committed"] = True
            migrate(replace(base, database=name), connection=connections[label])
            original, objects = originals[label]
            with consistent_catalog(raw):
                upgraded = snapshot_catalog(
                    raw,
                    original=original,
                    allowed_new_tables={"state_reservation_journals", "operator_launch_journals"},
                )
                require_original_objects(objects, catalog_objects(raw))
            if (
                upgraded["revision"] != CATALOG_REVISION
                or upgraded["tables"]["state_reservation_journals"]["rows"] != 0
            ):
                raise RuntimeError("migrated_catalog_mismatch")
            report["catalogs"][label].update(
                {
                    "target_revision": upgraded["revision"],
                    "original_rows_columns_objects_unchanged": True,
                    "new_journal_rows": 0,
                    "migration_repeat_passed": True,
                }
            )
        save("migrated-report.json", report)
        for label, name in databases.items():
            set_connections(control, name, (*identities[label][:2], False), True)
            fenced.remove(label)
            report["catalogs"][label]["admission_reopened"] = True
        for profile, (old, env) in workers.items():
            if any(p.read_bytes() != value for p, value in mounted_files.items()):
                raise RuntimeError("retained_runtime_mount_bytes_changed")
            name = "idp-updated-" + profile + "-" + fixture
            args = [
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "--hostname",
                "idp-updated-" + profile + "-" + fixture,
                "--network",
                "idp-local_default",
                "--label",
                "CatalogCutover=" + fixture,
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=128",
                "--memory=1g",
                "--cpus=1",
                "--user",
                str(os.getuid()) + ":" + str(os.getgid()),
                "--tmpfs",
                "/tmp:rw,size=64m,uid=" + str(os.getuid()) + ",gid=" + str(os.getgid()),
            ]
            for mount in worker_mounts(old, profile, ROOT, journal["create_operation_id"]):
                args += [
                    "--mount",
                    "type=bind,source=" + mount["Source"] + ",target=" + mount["Destination"] + ",readonly",
                ]
            keys = [
                "CATALOG_HOST",
                "CATALOG_PORT",
                "CATALOG_DB",
                profile.upper() + "_TEMPORAL_ADDRESS",
                profile.upper() + "_TEMPORAL_NAMESPACE",
                profile.upper() + "_TASK_QUEUE",
            ]
            for key in keys:
                args += ["-e", key + "=" + env[key]]
            new_id = (
                run(args + [prepared["profiles"][profile]["image_id"]], profile + "-start").decode().strip()
            )
            report["workers"][profile]["new_id"] = new_id
            save(profile + "-started-report.json", report)
            pollers = asyncio.run(
                wait_pollers(
                    address,
                    env[profile.upper() + "_TEMPORAL_NAMESPACE"],
                    env[profile.upper() + "_TASK_QUEUE"],
                    "1@idp-updated-" + profile + "-" + fixture,
                )
            )
            new = inspect(new_id, profile + "-ready")
            if new["Image"] != prepared["profiles"][profile]["image_id"] or not new["State"]["Running"]:
                raise RuntimeError("updated_worker_not_running")
            report["workers"][profile].update(
                {
                    "workflow_and_activity_pollers": pollers,
                    "started_at": new["State"]["StartedAt"],
                    "running": True,
                    "namespace_and_queue_preserved": True,
                }
            )
        for label, name in databases.items():
            raw = connections[label].connection.driver_connection
            original, objects = originals[label]
            with consistent_catalog(raw):
                final = snapshot_catalog(
                    raw,
                    original=original,
                    allowed_new_tables={"state_reservation_journals", "operator_launch_journals"},
                )
                require_original_objects(objects, catalog_objects(raw))
            if (
                final["revision"] != CATALOG_REVISION
                or final["tables"]["state_reservation_journals"]["rows"] != 0
            ):
                raise RuntimeError("catalog_changed_after_startup")
        for i, identity in enumerate(original_ids):
            after = inspect(identity, "final-" + str(i))
            old = before[identity]
            if identity in {w[0]["Id"] for w in workers.values()}:
                if after["State"]["Running"]:
                    raise RuntimeError("old_worker_resumed")
            elif (after["Image"], after["State"]["StartedAt"], after["State"]["Running"]) != (
                old["Image"],
                old["State"]["StartedAt"],
                True,
            ):
                raise RuntimeError("unrelated_retained_container_changed")
        if original_journal.read_bytes() != journal_bytes or any(
            p.read_bytes() != raw for p, raw in pinned.items()
        ):
            raise RuntimeError("original_selection_history_changed")
        report.update(
            {
                "success": True,
                "finished_at": datetime.now(UTC).isoformat(),
                "unrelated_running_containers_unchanged": len(original_ids) - 2,
                "old_containers_retained_stopped": 2,
                "original_image_selection_files_unchanged": len(pinned),
                "original_release_journal_unchanged": True,
                "controller_aws_calls": 0,
                "new_lifecycle_request_submitted": False,
                "lifecycle_activities_dispatched_by_controller": False,
                "lifecycle_activity_execution_independently_observed": False,
                "shared_teardown_performed": False,
            }
        )
        save("report.json", report)
        public = ROOT / "evidence/service-deletions/catalog-cutovers"
        public.mkdir(exist_ok=True)
        path = public / (fixture + ".json")
        path.write_text(json.dumps(report, indent=2) + "\n")
        current = ROOT / ".local/catalog-cutover/current.json"
        if current.exists():
            raise RuntimeError("existing_cutover_selection_requires_reconciliation")
        with current.open("x") as f:
            current.chmod(0o600)
            json.dump(
                {
                    "fixture_id": fixture,
                    "source_commit": source,
                    "report": str(path.relative_to(ROOT)),
                    "report_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "workers": report["workers"],
                },
                f,
                indent=2,
            )
            f.write("\n")
        print(
            json.dumps(
                {
                    "fixture_id": fixture,
                    "catalogs_updated": 2,
                    "workers_updated": 2,
                    "workflow_and_activity_pollers_observed": 4,
                    "original_histories_unchanged": True,
                    "success": True,
                }
            )
        )
    except BaseException as e:
        save(
            "failure-report.json",
            {
                "report": report,
                "error_type": type(e).__name__,
                "error": str(e),
                "admission_still_closed": sorted(fenced),
            },
        )
        raise RuntimeError("catalog_cutover_incomplete_inspect_private_report_no_automatic_retry") from None
    finally:
        for c in connections.values():
            c.close()
        for e in engines.values():
            e.dispose()
        control.close()


if __name__ == "__main__":
    cutover()
