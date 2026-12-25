"""Review a new retained adoption window; execute only an explicitly approved review.

This controller never retries an interrupted window, reuses the consumed updater,
restarts old images after migration, or performs cloud/resource cleanup.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import subprocess
from contextlib import ExitStack
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg

from platform_core.admin import migrate
from platform_core.catalog_maintenance import (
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
from platform_core.catalog_snapshot import NEW_TABLES, consistent_catalog, snapshot_catalog
from platform_core.cloud_foundation import committed, operation_lock
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.operator_process import no_unresolved_writer
from platform_core.publication_fence import durable_save
from scripts.catalog_cutover import temporal_inventory, validate_worker, wait_pollers, worker_mounts
from scripts.retained_catalog_restore import RUNTIME, selected_images

ROOT = Path(__file__).resolve().parents[1]
OLD_REVISION = "catalog_state_reservations"
PROFILES = ("cloud", "release")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_file(root, name):
    path = root / name
    if Path(name).is_absolute() or ".." in Path(name).parts or path.is_symlink():
        raise RuntimeError("adoption_input_path")
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise RuntimeError("adoption_input_path")
    return path


def source_inputs():
    names = [
        str(p.relative_to(ROOT))
        for folder in ("src/platform_core", "migrations")
        for p in (ROOT / folder).rglob("*.py")
    ]
    names += [
        "scripts/catalog_adoption.py",
        "scripts/catalog_cutover.py",
        "scripts/retained_catalog_restore.py",
        "tests/test_catalog_adoption.py",
        "alembic.ini",
        "deploy/local/compose.yaml",
        "pyproject.toml",
        "uv.lock",
    ]
    return {n: file_hash(checked_file(ROOT, n)) for n in sorted(names)}


def writer_inventory(root):
    """Inspect original local records without converting them into new SQL journals."""
    folder = root / ".local/cloud/operator"
    if not folder.is_dir() or folder.is_symlink():
        raise RuntimeError("original_operator_inventory_required")
    result = {}
    directories = {p.parent for p in folder.rglob("*.json")}
    for directory in sorted(directories):
        for path in directory.glob("*.json"):
            checked_file(root, str(path.relative_to(root)))
            result[str(path.relative_to(root))] = file_hash(path)
        process = directory / "process.json"
        if process.exists():
            no_unresolved_writer(directory)
            record = json.loads(process.read_text())
            last = json.loads((directory / "last-result.json").read_text())
            if not (
                record.get("returncode") == 0
                and last.get("returncode") == 0
                and last.get("writer_stopped") is True
                and last.get("success") is True
            ):
                raise RuntimeError("original_operator_result_requires_reconciliation")
        elif (directory / "last-result.json").exists():
            raise RuntimeError("original_operator_process_record_missing")
    if not result:
        raise RuntimeError("original_operator_inventory_required")
    return result


def verified_rehearsal(path, images_path, images):
    path = checked_file(ROOT, str(path))
    if path.parent != ROOT / "evidence/service-deletions/restore-rehearsals":
        raise RuntimeError("explicit_restore_rehearsal_required")
    r = json.loads(path.read_text())
    if not (
        re.fullmatch(r"[a-f0-9]{12}\.json", path.name)
        and r.get("success") is True
        and r.get("fixture_id") + ".json" == path.name
        and r.get("prepared_image_report_sha256") == file_hash(images_path)
        and r.get("prepared_image_source_commit") == images["source_commit"]
        and r.get("prepared_image_report_file") == str(images_path.relative_to(ROOT))
        and set(r.get("catalogs", {})) == {"local", "aws"}
    ):
        raise RuntimeError("matching_restore_rehearsal_required")
    for n, h in r["input_checksums"].items():
        if file_hash(checked_file(ROOT, n)) != h:
            raise RuntimeError("rehearsed_source_changed")
    private = ROOT / ".local/restore-rehearsals" / r["fixture_id"]
    bound = {str(path.relative_to(ROOT)): file_hash(path)}
    for label, c in r["catalogs"].items():
        if not (
            c["source_revision"] == c["restored_revision"] == OLD_REVISION
            and c["upgraded_copy_revision"] == CATALOG_REVISION
            and c["owned_restore_copy_removed"] is True
            and c["original_rows_columns_and_objects_restored"] is True
            and c["original_rows_columns_and_objects_preserved_by_copy_upgrade"] is True
            and c["read_only_probes_leave_copy_unchanged"] is True
            and set(c["worker_checks"]) == {"cloud", "release", "delete"}
            and all(len(v) == 10 and all(x is True for x in v.values()) for v in c["worker_checks"].values())
        ):
            raise RuntimeError("incomplete_restore_rehearsal")
        archive = checked_file(ROOT, str((private / (label + ".dump")).relative_to(ROOT)))
        if file_hash(archive) != c["archive_sha256"] or archive.stat().st_size != c["archive_bytes"]:
            raise RuntimeError("rehearsed_archive_changed")
        original = checked_file(ROOT, str((private / (label + "-original.json")).relative_to(ROOT)))
        bound[str(archive.relative_to(ROOT))] = file_hash(archive)
        bound[str(original.relative_to(ROOT))] = file_hash(original)
    return r, bound


def validate_review(review, approval, now):
    if digest(review) != approval or review.get("schema") != 1:
        raise RuntimeError("exact_adoption_review_required")
    age = now - datetime.fromisoformat(review["created_at"])
    if not timedelta(0) <= age <= timedelta(minutes=30):
        raise RuntimeError("adoption_review_expired")
    if review["old_revision"] != OLD_REVISION or review["target_revision"] != CATALOG_REVISION:
        raise RuntimeError("adoption_revision_changed")
    if review["canonical_catalog"] != review["inventory"]["databases"]["aws"]:
        raise RuntimeError("canonical_aws_catalog_required")
    if not re.fullmatch(r"[a-f0-9]{12}", review["window_id"]):
        raise RuntimeError("adoption_window_identifier")


def execute_window(api, save):
    """Single attempt. Persist dispatch before every effect; failure leaves gates as observed."""
    journal = {"schema": 1, "review_sha256": api.review_sha256, "steps": [], "success": False}
    save(journal)

    def step(name, call):
        entry = {"name": name, "status": "dispatched"}
        journal["steps"].append(entry)
        save(journal)
        call()
        entry["status"] = "returned"
        save(journal)

    # All preflight failures occur before stopping a worker or closing admission.
    step("preflight", api.preflight)
    step("fresh_backups", api.backup)
    for profile in PROFILES:
        step("stop_" + profile, lambda p=profile: api.stop(p))
    for label in ("local", "aws"):
        step("close_" + label, lambda k=label: api.close_admission(k))
    step("verify_both_closed_and_quiet", api.closed_gate)
    for label in ("local", "aws"):
        step("migrate_" + label, lambda k=label: api.upgrade(k))
    step("verify_both_upgraded", api.upgraded_gate)
    for label in ("local", "aws"):
        step("open_" + label, lambda k=label: api.open_admission(k))
    for profile in PROFILES:
        step("start_" + profile, lambda p=profile: api.start(p))
    step("final_readback", api.final_readback)
    step("publish_current_selection", api.publish)
    journal["success"] = True
    save(journal)
    return journal


class LocalAdoption:
    def __init__(self, root, directory, images_path, rehearsal_path):
        self.root, self.directory = root, directory
        self.base = Settings.load(root)
        self.images_path, self.images = selected_images(images_path)
        self.rehearsal, self.bound = verified_rehearsal(rehearsal_path, self.images_path, self.images)
        committed({n: h for n, h in self.bound.items() if n.startswith("evidence/")})
        committed({str(self.images_path.relative_to(root)): file_hash(self.images_path)})
        self.journal_path = root / ".local/cloud/aws-release-fixture.json"
        self.selection_path = root / ".local/catalog-cutover/current.json"
        self.original_journal = json.loads(self.journal_path.read_text())
        self.databases = selected_databases(self.base, self.original_journal)
        self.stack = ExitStack()
        self.connections, self.engines, self.new_workers = {}, {}, {}
        self.review_sha256 = None

    def __enter__(self):
        self.control = self.stack.enter_context(maintenance_control(self.base))
        if not self.control.execute("SELECT pg_try_advisory_lock(701284021)").fetchone()[0]:
            self.stack.close()
            raise RuntimeError("catalog_maintenance_already_owned")
        return self

    def __exit__(self, *exc):
        self.stack.close()

    def run(self, args, *, data=None, timeout=120):
        r = subprocess.run(args, cwd=self.root, input=data, capture_output=True, timeout=timeout)
        name = "command-" + uuid4().hex + ".log"
        path = self.directory / name
        with path.open("xb") as out:
            out.write(r.stdout + r.stderr)
        path.chmod(0o600)
        if r.returncode:
            raise RuntimeError("adoption_command_failed_inspect_private_log")
        return r.stdout

    def inspect(self, identity):
        values = json.loads(self.run(["docker", "inspect", identity]))
        if len(values) != 1:
            raise RuntimeError("single_adoption_container_required")
        return values[0]

    def collect(self):
        selection = json.loads(self.selection_path.read_text())
        receipt = checked_file(self.root, selection["report"])
        if file_hash(receipt) != selection["report_sha256"] or not json.loads(receipt.read_text())["success"]:
            raise RuntimeError("current_selection_receipt_changed")
        ids = self.run(["docker", "ps", "-q", "--no-trunc"]).decode().splitlines()
        all_containers = {i: self.inspect(i) for i in sorted(ids)}
        temporal = "idp-temporal-" + self.original_journal["fixture"]
        server = next(c for c in all_containers.values() if c["Name"] == "/" + temporal)
        ports = server["NetworkSettings"]["Ports"]["7233/tcp"]
        if len(ports) != 1 or ports[0]["HostIp"] != "127.0.0.1":
            raise RuntimeError("loopback_temporal_required")
        self.address = "127.0.0.1:" + ports[0]["HostPort"]
        workers, files = {}, dict(self.bound)
        for path in [self.journal_path, self.selection_path, receipt, self.images_path]:
            files[str(path.relative_to(self.root))] = file_hash(path)
        for path in (self.root / ".local/cloud").glob("*-worker-image.json"):
            files[str(path.relative_to(self.root))] = file_hash(path)
        for profile in PROFILES:
            expected = selection["workers"][profile]
            observed = all_containers.get(expected["new_id"])
            if observed is None or observed["State"]["StartedAt"] != expected["started_at"]:
                raise RuntimeError("current_worker_start_changed")
            env = validate_worker(
                observed,
                {"Id": expected["new_id"], "Image": expected["new_image"]},
                profile,
                self.databases["aws"],
                temporal,
            )
            if env.get("CATALOG_HOST") != "postgres" or env.get("CATALOG_PORT") != "5432":
                raise RuntimeError("current_worker_catalog_endpoint_changed")
            mounts = worker_mounts(observed, profile, self.root, self.original_journal["create_operation_id"])
            for mount in mounts:
                path = checked_file(self.root, str(Path(mount["Source"]).relative_to(self.root)))
                files[str(path.relative_to(self.root))] = file_hash(path)
            asyncio.run(temporal_inventory(self.address, env[profile.upper() + "_TEMPORAL_NAMESPACE"]))
            image = self.inspect(self.images["profiles"][profile]["image_id"])
            if image["Id"] != self.images["profiles"][profile]["image_id"]:
                raise RuntimeError("prepared_image_identity_changed")
            workers[profile] = {
                "container": observed,
                "env": env,
                "mounts": mounts,
                "target_image": image["Id"],
            }
        processes = subprocess.check_output(["ps", "-axo", "pid=,command="], text=True)
        if any(
            any(
                token in line
                for token in (
                    "platform_api",
                    "platform_dispatcher",
                    "platform_worker",
                    "catalog_admin.py",
                    "operator_terraform.py",
                    "terraform apply",
                    "terraform destroy",
                )
            )
            for line in processes.splitlines()
        ):
            raise RuntimeError("host_writer_process_blocks_adoption")
        files.update(writer_inventory(self.root))
        catalogs = {}
        for label, name in self.databases.items():
            identity = database_identity(self.control, name)
            if identity is None or identity[1:] != (self.base.admin_user, True):
                raise RuntimeError("current_catalog_identity_changed")
            with psycopg.connect(replace(self.base, database=name).conninfo("owner")) as c:
                original, objects = require_quiet(c)
            if original["revision"] != OLD_REVISION or "operator_launch_journals" in original["tables"]:
                raise RuntimeError("current_catalog_revision_changed")
            prior = json.loads(
                (
                    self.root
                    / ".local/restore-rehearsals"
                    / self.rehearsal["fixture_id"]
                    / (label + "-original.json")
                ).read_text()
            )
            if original != prior["snapshot"] or objects != prior["objects"]:
                raise RuntimeError("retained_catalog_changed_since_rehearsal")
            catalogs[label] = {
                "name": name,
                "identity": list(identity),
                "snapshot": original,
                "objects": objects,
            }
        # Store stable identities/configuration; health timestamps and transient PIDs are not review inputs.
        stable = {
            i: {"image": c["Image"], "started_at": c["State"]["StartedAt"]} for i, c in all_containers.items()
        }
        for w in workers.values():
            w["container"] = {
                k: w["container"][k] for k in ("Id", "Image", "Name", "Config", "HostConfig", "Mounts")
            }
        return {
            "executor": {"uid": os.getuid(), "gid": os.getgid(), "workspace": str(self.root)},
            "databases": self.databases,
            "catalogs": catalogs,
            "workers": workers,
            "running_containers": stable,
            "bound_files": files,
            "operator_process_records": len(
                list((self.root / ".local/cloud/operator").rglob("process.json"))
            ),
        }

    def preflight(self):
        if self.collect() != self.review["inventory"]:
            raise RuntimeError("adoption_review_inventory_changed")
        for label, name in self.databases.items():
            engine = owner_engine(replace(self.base, database=name))
            self.engines[label] = engine
            self.stack.callback(engine.dispose)
            connection = self.stack.enter_context(engine.connect())
            self.connections[label] = connection

    def compose(self):
        return [
            "docker",
            "compose",
            "--project-directory",
            str(self.root),
            "--env-file",
            str(self.root / ".env"),
            "-f",
            str(self.root / "deploy/local/compose.yaml"),
            "exec",
            "-T",
            "postgres",
        ]

    def backup(self):
        self.archives = {}
        for label, name in self.databases.items():
            raw = self.connections[label].connection.driver_connection
            selected = self.review["inventory"]["catalogs"][label]
            with consistent_catalog(raw):
                if (
                    snapshot_catalog(raw) != selected["snapshot"]
                    or catalog_objects(raw) != selected["objects"]
                ):
                    raise RuntimeError("catalog_changed_before_adoption_backup")
                exported = raw.execute("SELECT pg_export_snapshot()").fetchone()[0]
                path = self.directory / (label + ".dump")
                with path.open("xb") as output:
                    path.chmod(0o600)
                    result = subprocess.run(
                        self.compose()
                        + ["pg_dump", "-U", self.base.admin_user, "-d", name, "-Fc", "--snapshot", exported],
                        stdout=output,
                        stderr=subprocess.PIPE,
                        timeout=120,
                    )
                    output.flush()
                    os.fsync(output.fileno())
                if result.returncode or not path.stat().st_size:
                    raise RuntimeError("fresh_adoption_backup_failed")
            listing = self.run(self.compose() + ["pg_restore", "--list"], data=path.read_bytes())
            if b"catalog services" not in listing or b"catalog operations" not in listing:
                raise RuntimeError("fresh_adoption_archive_listing")
            self.archives[label] = {"sha256": file_hash(path), "bytes": path.stat().st_size}
        durable_save(self.directory / "archives.json", self.archives)

    def stop(self, profile):
        w = self.review["inventory"]["workers"][profile]
        old = w["container"]
        current = self.inspect(old["Id"])
        validate_worker(
            current, old, profile, self.databases["aws"], "idp-temporal-" + self.original_journal["fixture"]
        )
        if current["Config"] != old["Config"] or current["Mounts"] != old["Mounts"]:
            raise RuntimeError("current_worker_configuration_changed")
        # asyncio installs a SIGINT handler; these PID-1 profiles do not handle SIGTERM.
        # KeyboardInterrupt exits 130 after cancellation; it is not an activity success.
        self.run(["docker", "stop", "--signal=SIGINT", "--time", "15", old["Id"]], timeout=30)
        after = self.inspect(old["Id"])
        if (
            after["Id"] != old["Id"]
            or after["Image"] != old["Image"]
            or after["State"]["Running"]
            or after["State"].get("OOMKilled")
            or type(after["State"]["ExitCode"]) is not int
            or after["State"]["ExitCode"] not in {0, 130}
        ):
            raise RuntimeError("current_worker_stop_requires_reconciliation")
        durable_save(
            self.directory / (profile + "-stopped.json"),
            {
                "id": after["Id"],
                "image": after["Image"],
                "requested_signal": "SIGINT",
                "exit_code": after["State"]["ExitCode"],
                "running": False,
                "oom_killed": False,
                "observed_at": datetime.now(UTC).isoformat(),
            },
        )

    def close_admission(self, label):
        c = self.review["inventory"]["catalogs"][label]
        require_sessions(
            self.control, c["name"], {self.connections[label].connection.driver_connection.info.backend_pid}
        )
        set_connections(self.control, c["name"], tuple(c["identity"]), False)

    def closed_gate(self):
        for label, name in self.databases.items():
            selected = self.review["inventory"]["catalogs"][label]
            raw = self.connections[label].connection.driver_connection
            if database_identity(self.control, name) != (*selected["identity"][:2], False):
                raise RuntimeError("adoption_admission_not_closed")
            require_sessions(self.control, name, {raw.info.backend_pid})
            if require_quiet(raw) != (selected["snapshot"], selected["objects"]):
                raise RuntimeError("adoption_backup_no_longer_matches")
            try:
                with psycopg.connect(replace(self.base, database=name).conninfo("admin")):
                    pass
            except psycopg.OperationalError as e:
                verify_admission_denial(e, self.control, name, tuple(selected["identity"]))
            else:
                raise RuntimeError("adoption_new_connection_not_denied")
        self.require_bound_files()

    def require_bound_files(self):
        for n, h in self.review["inventory"]["bound_files"].items():
            if file_hash(checked_file(self.root, n)) != h:
                raise RuntimeError("adoption_bound_file_changed")
        if writer_inventory(self.root) != {
            k: v
            for k, v in self.review["inventory"]["bound_files"].items()
            if k.startswith(".local/cloud/operator/")
        }:
            raise RuntimeError("adoption_operator_inventory_changed")

    def upgrade(self, label):
        self.closed_gate_if_unmigrated(label)
        settings = replace(self.base, database=self.databases[label])
        migrate(settings, connection=self.connections[label])
        migrate(settings, connection=self.connections[label])

    def closed_gate_if_unmigrated(self, label):
        name = self.databases[label]
        expected = self.review["inventory"]["catalogs"][label]
        raw = self.connections[label].connection.driver_connection
        if database_identity(self.control, name) != (*expected["identity"][:2], False):
            raise RuntimeError("adoption_migration_admission_changed")
        require_sessions(self.control, name, {raw.info.backend_pid})
        if require_quiet(raw) != (expected["snapshot"], expected["objects"]):
            raise RuntimeError("adoption_migration_source_changed")

    def upgraded_gate(self):
        for label in self.databases:
            selected = self.review["inventory"]["catalogs"][label]
            raw = self.connections[label].connection.driver_connection
            with consistent_catalog(raw):
                observed = snapshot_catalog(raw, original=selected["snapshot"], allowed_new_tables=NEW_TABLES)
                require_original_objects(selected["objects"], catalog_objects(raw))
                if (
                    observed["revision"] != CATALOG_REVISION
                    or observed["tables"]["operator_launch_journals"]["rows"] != 0
                ):
                    raise RuntimeError("adoption_upgraded_catalog_mismatch")
                for role, signature in RUNTIME.values():
                    user = self.base.database_options(role)["user"]
                    if not raw.execute(
                        "SELECT has_function_privilege(%s,%s,'EXECUTE')", (user, signature)
                    ).fetchone()[0]:
                        raise RuntimeError("adoption_runtime_function_grant_changed")
                    for table in sorted(NEW_TABLES):
                        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                            if raw.execute(
                                "SELECT has_table_privilege(%s,%s,%s)", (user, "catalog." + table, privilege)
                            ).fetchone()[0]:
                                raise RuntimeError("adoption_runtime_journal_privilege")
                    for function in (
                        "catalog.operator_launch_key(jsonb,jsonb)",
                        "catalog.save_operator_launch(bigint,jsonb)",
                        "catalog.guard_reservation_operator_launch()",
                        "catalog.begin_terraform(uuid,text,text,text)",
                        "catalog.finish_terraform(uuid,text,jsonb)",
                        "catalog.refuse_terraform(uuid,text)",
                    ):
                        if raw.execute(
                            "SELECT has_function_privilege(%s,%s,'EXECUTE')", (user, function)
                        ).fetchone()[0]:
                            raise RuntimeError("adoption_runtime_operator_privilege")
        self.require_bound_files()

    def open_admission(self, label):
        c = self.review["inventory"]["catalogs"][label]
        set_connections(self.control, c["name"], (*c["identity"][:2], False), True)

    def start(self, profile):
        self.require_bound_files()
        w = self.review["inventory"]["workers"][profile]
        env = w["env"]
        name = "idp-adopted-" + profile + "-" + self.review["window_id"]
        args = [
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "--hostname",
            name,
            "--network",
            "idp-local_default",
            "--label",
            "CatalogAdoption=" + self.review["window_id"],
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=128",
            "--memory=1g",
            "--cpus=1",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--tmpfs",
            f"/tmp:rw,size=64m,uid={os.getuid()},gid={os.getgid()}",
        ]
        for m in w["mounts"]:
            args += ["--mount", f"type=bind,source={m['Source']},target={m['Destination']},readonly"]
        for key in (
            "CATALOG_HOST",
            "CATALOG_PORT",
            "CATALOG_DB",
            profile.upper() + "_TEMPORAL_ADDRESS",
            profile.upper() + "_TEMPORAL_NAMESPACE",
            profile.upper() + "_TASK_QUEUE",
        ):
            args += ["-e", key + "=" + env[key]]
        identity = self.run(args + [w["target_image"]]).decode().strip()
        # Persist the actual ID immediately; an uncertain run remains dispatched in the ledger.
        durable_save(
            self.directory / (profile + "-created.json"), {"id": identity, "image": w["target_image"]}
        )
        pollers = asyncio.run(
            wait_pollers(
                self.address,
                env[profile.upper() + "_TEMPORAL_NAMESPACE"],
                env[profile.upper() + "_TASK_QUEUE"],
                "1@" + name,
            )
        )
        observed = self.inspect(identity)
        validate_worker(
            observed,
            {"Id": identity, "Image": w["target_image"]},
            profile,
            self.databases["aws"],
            "idp-temporal-" + self.original_journal["fixture"],
        )
        worker_mounts(observed, profile, self.root, self.original_journal["create_operation_id"])
        self.new_workers[profile] = {
            "old_id": w["container"]["Id"],
            "old_image": w["container"]["Image"],
            "new_id": identity,
            "new_image": w["target_image"],
            "started_at": observed["State"]["StartedAt"],
            "running": True,
            "workflow_and_activity_pollers": pollers,
        }

    def final_readback(self):
        self.upgraded_gate()
        inventory = self.review["inventory"]
        old_ids = {w["container"]["Id"] for w in inventory["workers"].values()}
        actual = set(self.run(["docker", "ps", "-q", "--no-trunc"]).decode().splitlines())
        expected = set(inventory["running_containers"]) - old_ids | {
            w["new_id"] for w in self.new_workers.values()
        }
        if actual != expected:
            raise RuntimeError("adoption_running_container_set_changed")
        for identity, before in inventory["running_containers"].items():
            c = self.inspect(identity)
            if (
                c["Image"] != before["image"]
                or c["State"]["StartedAt"] != before["started_at"]
                or c["State"]["Running"] != (identity not in old_ids)
            ):
                raise RuntimeError("adoption_original_container_changed")
        for label, name in self.databases.items():
            if database_identity(self.control, name) != tuple(inventory["catalogs"][label]["identity"]):
                raise RuntimeError("adoption_admission_not_reopened")

    def publish(self):
        self.require_bound_files()
        receipt = {
            "success": True,
            "window_id": self.review["window_id"],
            "review_sha256": self.review_sha256,
            "source_commit": self.review["source_commit"],
            "input_checksums": self.review["input_checksums"],
            "workers": self.new_workers,
            "target_revision": CATALOG_REVISION,
            "canonical_catalog": self.review["canonical_catalog"],
            "archives": self.archives,
            "shared_teardown": False,
            "aws_calls_by_controller": 0,
        }
        path = self.directory / "completed.json"
        durable_save(path, receipt)
        durable_save(self.directory / "previous-selection.json", json.loads(self.selection_path.read_text()))
        durable_save(
            self.selection_path,
            {
                "fixture_id": self.review["window_id"],
                "source_commit": self.review["source_commit"],
                "report": str(path.relative_to(self.root)),
                "report_sha256": file_hash(path),
                "workers": self.new_workers,
            },
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "execute"))
    parser.add_argument("--images", required=True)
    parser.add_argument("--rehearsal", required=True)
    parser.add_argument("--review")
    parser.add_argument("--approve-review")
    args = parser.parse_args()
    if args.action == "execute" and (not args.review or not args.approve_review):
        parser.error("execute requires the exact reviewed file and approved review digest")
    os.umask(0o077)
    with operation_lock():
        inputs = source_inputs()
        source = committed(inputs)
        if args.action == "review":
            window = uuid4().hex[:12]
            directory = ROOT / ".local/catalog-adoption" / window
        else:
            path = checked_file(ROOT, args.review)
            review = json.loads(path.read_text())
            validate_review(review, args.approve_review, datetime.now(UTC))
            if review["input_checksums"] != inputs:
                raise RuntimeError("reviewed_adoption_source_changed")
            directory = ROOT / ".local/catalog-adoption" / review["window_id"]
            if path != directory / "review.json" or (directory / "execution.json").exists():
                raise RuntimeError("adoption_already_attempted_or_review_path_changed")
        directory.mkdir(mode=0o700, parents=True, exist_ok=args.action == "execute")
        with LocalAdoption(ROOT, directory, args.images, args.rehearsal) as api:
            if args.action == "review":
                inventory = api.collect()
                review = {
                    "schema": 1,
                    "window_id": window,
                    "created_at": datetime.now(UTC).isoformat(),
                    "source_commit": source,
                    "input_checksums": inputs,
                    "old_revision": OLD_REVISION,
                    "target_revision": CATALOG_REVISION,
                    "canonical_catalog": inventory["databases"]["aws"],
                    "inventory": inventory,
                }
                durable_save(directory / "review.json", review)
                print(
                    json.dumps(
                        {
                            "window_id": window,
                            "review_sha256": digest(review),
                            "catalogs": 2,
                            "workers": 2,
                            "operator_records": inventory["operator_process_records"],
                            "mutations_performed": False,
                        }
                    )
                )
            else:
                api.review, api.review_sha256 = review, args.approve_review
                execute_window(api, lambda j: durable_save(directory / "execution.json", j))
                print(
                    json.dumps({"window_id": review["window_id"], "success": True, "shared_teardown": False})
                )


if __name__ == "__main__":
    main()
