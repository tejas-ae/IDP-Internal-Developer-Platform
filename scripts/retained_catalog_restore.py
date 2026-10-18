"""Restore two selected retained backups into new local databases; never migrate the sources."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

from platform_core.admin import migrate
from platform_core.catalog_objects import catalog_objects, require_original_objects
from platform_core.catalog_snapshot import consistent_catalog, snapshot_catalog
from platform_core.cloud_foundation import committed
from platform_core.config import CATALOG_REVISION, Settings

ROOT = Path(__file__).resolve().parents[1]
OLD_REVISION = "catalog_state_reservations"
PROFILES = ("cloud", "release", "delete")
RUNTIME = {
    "cloud": ("cloud_worker", "catalog.cloud_runner_action(uuid,bigint,text,text,text,text,jsonb)"),
    "release": ("release_worker", "catalog.release_worker_action(uuid,bigint,text,text,text,text,jsonb)"),
    "delete": ("delete_worker", "catalog.delete_worker_action(uuid,bigint,text,text,text,text)"),
}
PROBE = r"""import json,os,sys
from psycopg_pool import ConnectionPool
from psycopg.errors import InsufficientPrivilege
from platform_core.config import CATALOG_REVISION
from platform_core.workflow_catalog import WorkflowCatalog
with ConnectionPool(min_size=1,max_size=1,kwargs={'host':'postgres','dbname':os.environ['PROBE_DATABASE'],'user':os.environ['PROBE_USER'],'password':os.environ['PROBE_PASSWORD'],'connect_timeout':3,'options':'-c default_transaction_read_only=on -c statement_timeout=3000'}) as pool:
 pool.wait(timeout=10)
 WorkflowCatalog(pool).check_revision(CATALOG_REVISION)
 checks={'target_revision_accepted':True}
 with pool.connection() as c:
  checks['intended_function_granted']=c.execute('SELECT has_function_privilege(current_user,%s,\'EXECUTE\')',(sys.argv[1],)).fetchone()[0]
  checks['operator_trigger_execute_denied']=not c.execute("SELECT has_function_privilege(current_user,'catalog.guard_reservation_operator_launch()','EXECUTE')").fetchone()[0]
 for name,query in [('journal_select','SELECT * FROM catalog.state_reservation_journals'),('lock_context',"SELECT catalog.lock_state_reservation_context('{}','{}')"),('read_journal',"SELECT catalog.read_state_reservation('{}','{}')"),('save_journal',"SELECT catalog.save_state_reservation('{}','{}',0,'{}')"),('operator_select','SELECT * FROM catalog.operator_launch_journals'),('operator_key',"SELECT catalog.operator_launch_key('{}','{}')"),('operator_save',"SELECT catalog.save_operator_launch(NULL,'{}')")]:
  try:
   with pool.connection() as c:c.execute(query)
  except InsufficientPrivilege:checks[name+'_denied']=True
  else:checks[name+'_denied']=False
print(json.dumps({'checks':checks,'success':all(checks.values())}))
"""
REPLAY = r"""import asyncio,importlib,json,sys
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer
profile=sys.argv[1]
module=importlib.import_module('platform_worker.'+profile+'_workflow')
name={'cloud':'AwsServiceRequestWorkflowV1','release':'AwsServiceReleaseWorkflowV1','delete':'AwsServiceDeleteWorkflowV1'}[profile]
history=WorkflowHistory.from_json('saved-compatible-history',sys.stdin.read())
asyncio.run(Replayer(workflows=[getattr(module,name)]).replay_workflow(history))
print(json.dumps({'profile':profile,'events':len(history.events),'replay_passed':True}))
"""


def restore_target(name, fixture, label, sources):
    if not (
        re.fullmatch(r"[a-f0-9]{12}", fixture)
        and label in {"local", "aws"}
        and name == f"idp_restore_{label}_{fixture}"
        and name not in sources
    ):
        raise RuntimeError("unselected_restore_database")


def require_owned_database(observed, expected):
    if observed != expected:
        raise RuntimeError("restore_database_identity_changed")


def read_catalog(settings, **kwargs):
    with psycopg.connect(settings.conninfo("owner")) as c, consistent_catalog(c):
        return snapshot_catalog(c, **kwargs), catalog_objects(c)


def selected_images(path):
    path = Path(path).resolve()
    directory = (ROOT / "evidence/service-deletions/worker-preparations").resolve()
    if path.parent != directory or not re.fullmatch(r"[a-f0-9]{12}\.json", path.name):
        raise RuntimeError("explicit_prepared_report_required")
    report = json.loads(path.read_text())
    if not (
        report.get("success") is True
        and report.get("catalog_revision") == CATALOG_REVISION
        and isinstance(report.get("fixture_id"), str)
        and report["fixture_id"] + ".json" == path.name
        and isinstance(report.get("source_commit"), str)
        and re.fullmatch(r"[a-f0-9]{40}", report["source_commit"])
        and isinstance(report.get("profiles"), dict)
        and set(report["profiles"]) == set(PROFILES)
        and report.get("owned_probe_removed") is True
        and report.get("retained_container_identity_image_start_unchanged") is True
        and report.get("retained_image_selections_unchanged") is True
    ):
        raise RuntimeError("verified_prepared_images_required")
    for profile in PROFILES:
        prepared = report["profiles"][profile]
        if not (
            isinstance(prepared, dict)
            and isinstance(prepared.get("image_id"), str)
            and re.fullmatch(r"sha256:[a-f0-9]{64}", prepared["image_id"])
            and prepared.get("platform") == "linux/amd64"
            and isinstance(prepared.get("offline_checks"), dict)
            and len(prepared["offline_checks"]) == 12
            and all(v is True for v in prepared["offline_checks"].values())
            and prepared.get("revision_cases")
            == [
                {"case": label, "catalog_revision": CATALOG_REVISION, "accepted": label == "target"}
                for label in ["target", "retained", "older", "empty"]
            ]
        ):
            raise RuntimeError("prepared_profile_checks_required")
    if not isinstance(report.get("input_checksums"), dict) or not report["input_checksums"]:
        raise RuntimeError("prepared_worker_source_required")
    for name, digest in report["input_checksums"].items():
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise RuntimeError("prepared_worker_source_path")
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("prepared_worker_source_changed")
    return path, report


def rehearse(images_path):
    base = Settings.load(ROOT)
    if base.host not in {"127.0.0.1", "localhost", "::1"} or base.port != 55432:
        raise RuntimeError("selected_local_catalog_required")
    journal_path = ROOT / ".local/cloud/aws-release-fixture.json"
    journal_bytes = journal_path.read_bytes()
    journal = json.loads(journal_bytes)
    if not (
        journal.get("create_verified")
        and journal.get("release_verified")
        and journal.get("generation") == 2
        and re.fullmatch(r"[a-f0-9]{12}", journal.get("fixture", ""))
        and journal.get("database") == "idp_aws_release_" + journal["fixture"]
    ):
        raise RuntimeError("original_verified_release_catalog_required")
    images_path, images = selected_images(images_path)
    files = [
        "scripts/retained_catalog_restore.py",
        "tests/test_retained_catalog_restore.py",
        "src/platform_core/catalog_objects.py",
        "src/platform_core/catalog_snapshot.py",
        "src/platform_core/admin.py",
        "src/platform_core/config.py",
        "src/platform_core/cloud_foundation.py",
        "src/platform_core/cloud_bootstrap.py",
        "deploy/local/compose.yaml",
        "alembic.ini",
        "pyproject.toml",
        "uv.lock",
    ]
    files += [str(p.relative_to(ROOT)) for p in (ROOT / "migrations").rglob("*.py")]
    checksums = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in sorted(files)}
    source = committed(checksums)
    fixture = uuid4().hex[:12]
    directory = ROOT / ".local/restore-rehearsals" / fixture
    directory.mkdir(mode=0o700)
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

    def save(name, value):
        p = directory / name
        with p.open("x") as f:
            p.chmod(0o600)
            f.write(value if isinstance(value, str) else json.dumps(value, indent=2, default=str) + "\n")

    def run(args, name, *, data=None):
        result = subprocess.run(args, cwd=ROOT, input=data, capture_output=True, timeout=120)
        save(name + ".log", (result.stdout + result.stderr).decode())
        if result.returncode:
            raise RuntimeError(name + " failed; inspect private diagnostics")
        return result.stdout

    selections = {"local": base, "aws": replace(base, database=journal["database"])}
    sources = {s.database for s in selections.values()}
    pinned_paths = [ROOT / ".local/cloud" / (p + "-worker-image.json") for p in PROFILES]
    current = ROOT / ".local/catalog-cutover/current.json"
    if current.exists():
        pinned_paths.append(current)
    pinned = {p: p.read_bytes() for p in pinned_paths}
    ids = run(["docker", "ps", "-q", "--no-trunc"], "retained-ids").decode().splitlines()
    template = '{"id":{{json .Id}},"image":{{json .Image}},"started_at":{{json .State.StartedAt}},"running":{{json .State.Running}}}'
    containers_before = run(["docker", "inspect", "--format", template, *ids], "retained-before")
    report = {
        "classification": "Fresh retained local catalog backups restored and upgraded only in new same-server copies; no retained rollout",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": fixture,
        "prepared_image_report_sha256": hashlib.sha256(images_path.read_bytes()).hexdigest(),
        "prepared_image_report_file": str(images_path.relative_to(ROOT)),
        "prepared_image_source_commit": images["source_commit"],
        "started_at": datetime.now(UTC).isoformat(),
        "catalogs": {},
        "history_replays": {},
        "success": False,
    }
    identities = {}
    originals = {}
    try:
        for label, settings in selections.items():
            with psycopg.connect(settings.conninfo("owner")) as c, consistent_catalog(c):
                original = snapshot_catalog(c)
                objects = catalog_objects(c)
                if original["revision"] != OLD_REVISION:
                    raise RuntimeError("retained_revision_changed")
                exported = c.execute("SELECT pg_export_snapshot()").fetchone()[0]
                archive = directory / (label + ".dump")
                with archive.open("xb") as output:
                    archive.chmod(0o600)
                    result = subprocess.run(
                        compose
                        + [
                            "pg_dump",
                            "-U",
                            base.admin_user,
                            "-d",
                            settings.database,
                            "-Fc",
                            "--snapshot",
                            exported,
                        ],
                        stdout=output,
                        stderr=subprocess.PIPE,
                        timeout=120,
                    )
                    output.flush()
                    os.fsync(output.fileno())
                save(label + "-dump-diagnostics.log", result.stderr.decode())
                if result.returncode or archive.stat().st_size == 0:
                    raise RuntimeError("retained_dump_failed")
            originals[label] = (original, objects)
            save(
                label + "-original.json",
                {"database": settings.database, "snapshot": original, "objects": objects},
            )
            raw = archive.read_bytes()
            listing = run(compose + ["pg_restore", "--list"], label + "-archive-list", data=raw)
            if b"catalog services" not in listing or b"catalog operations" not in listing:
                raise RuntimeError("retained_archive_listing")
            name = f"idp_restore_{label}_{fixture}"
            restore_target(name, fixture, label, sources)
            target = replace(base, database=name)
            comment = "idp-restore:" + fixture + ":" + label
            with psycopg.connect(base.conninfo("admin"), autocommit=True) as admin:
                admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(name)))
                admin.execute(
                    sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(name), sql.Literal(comment))
                )
                identity = admin.execute(
                    "SELECT oid,pg_get_userbyid(datdba),shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
                    (name,),
                ).fetchone()
                if identity[1:] != (base.admin_user, comment):
                    raise RuntimeError("restore_database_creation_identity")
                identities[label] = (target, identity)
            run(
                compose
                + [
                    "pg_restore",
                    "-U",
                    base.admin_user,
                    "-d",
                    name,
                    "--single-transaction",
                    "--exit-on-error",
                ],
                label + "-restore",
                data=raw,
            )
            restored, restored_objects = read_catalog(target)
            if restored != original or restored_objects != objects:
                save(label + "-restore-mismatch.json", {"snapshot": restored, "objects": restored_objects})
                raise RuntimeError("retained_restore_comparison")
            with psycopg.connect(base.conninfo("admin")) as admin:
                require_owned_database(
                    admin.execute(
                        "SELECT oid,pg_get_userbyid(datdba),shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
                        (name,),
                    ).fetchone(),
                    identity,
                )
            restore_target(target.database, fixture, label, sources)
            migrate(target)
            upgraded, upgraded_objects = read_catalog(
                target,
                original=original,
                allowed_new_tables={"state_reservation_journals", "operator_launch_journals"},
            )
            require_original_objects(objects, upgraded_objects)
            if (
                upgraded["revision"] != CATALOG_REVISION
                or upgraded["tables"]["state_reservation_journals"]["rows"]
                != original["tables"]["state_reservation_journals"]["rows"]
                or upgraded["tables"]["operator_launch_journals"]["rows"] != 0
            ):
                raise RuntimeError("restored_target_revision_or_journal")
            probes = {}
            for profile, (role, signature) in RUNTIME.items():
                options = target.database_options(role)
                env_file = directory / (label + "-" + profile + ".env")
                with env_file.open("x") as f:
                    env_file.chmod(0o600)
                    f.write(
                        "PROBE_DATABASE="
                        + name
                        + "\nPROBE_USER="
                        + options["user"]
                        + "\nPROBE_PASSWORD="
                        + options["password"]
                        + "\n"
                    )
                observed = json.loads(
                    run(
                        [
                            "docker",
                            "run",
                            "--rm",
                            "--platform",
                            "linux/amd64",
                            "--network",
                            "idp-local_default",
                            "--read-only",
                            "--cap-drop=ALL",
                            "--security-opt=no-new-privileges",
                            "--pids-limit=64",
                            "--memory=512m",
                            "--tmpfs=/tmp:rw,size=32m,uid=10000,gid=10000",
                            "--env-file",
                            str(env_file),
                            "--entrypoint",
                            "python",
                            images["profiles"][profile]["image_id"],
                            "-c",
                            PROBE,
                            signature,
                        ],
                        label + "-" + profile + "-probe",
                    )
                )
                if not observed["success"] or len(observed["checks"]) != 10:
                    raise RuntimeError("restored_worker_permissions")
                probes[profile] = observed["checks"]
            final, final_objects = read_catalog(
                target,
                original=original,
                allowed_new_tables={"state_reservation_journals", "operator_launch_journals"},
            )
            if final != upgraded or final_objects != upgraded_objects:
                raise RuntimeError("probe_changed_restored_catalog")
            save(label + "-upgraded.json", {"snapshot": upgraded, "objects": upgraded_objects})
            report["catalogs"][label] = {
                "source_revision": original["revision"],
                "restored_revision": restored["revision"],
                "upgraded_copy_revision": upgraded["revision"],
                "archive_sha256": hashlib.sha256(raw).hexdigest(),
                "archive_bytes": len(raw),
                "original_tables": len(original["tables"]),
                "original_columns": sum(len(t["columns"]) for t in original["tables"].values()),
                "original_rows": sum(t["rows"] for t in original["tables"].values()),
                "object_counts": {k: len(v) for k, v in objects.items()},
                "archive_listing_verified": True,
                "original_rows_columns_and_objects_restored": True,
                "original_rows_columns_and_objects_preserved_by_copy_upgrade": True,
                "worker_checks": probes,
                "read_only_probes_leave_copy_unchanged": True,
            }
        histories = {
            "cloud": Path(journal["directory"]) / "create-history.json",
            "release": Path(journal["directory"]) / "release-history.json",
            "delete": ROOT / ".local/delete-execution/abdae8b0bc89/completed-history.json",
        }
        for profile, path in histories.items():
            raw = path.read_bytes()
            observed = json.loads(
                run(
                    [
                        "docker",
                        "run",
                        "--rm",
                        "-i",
                        "--platform",
                        "linux/amd64",
                        "--network",
                        "none",
                        "--read-only",
                        "--cap-drop=ALL",
                        "--security-opt=no-new-privileges",
                        "--memory=512m",
                        "--tmpfs=/tmp:rw,size=32m,uid=10000,gid=10000",
                        "--entrypoint",
                        "python",
                        images["profiles"][profile]["image_id"],
                        "-c",
                        REPLAY,
                        profile,
                    ],
                    profile + "-history-replay",
                    data=raw,
                )
            )
            if observed["profile"] != profile or not observed["replay_passed"]:
                raise RuntimeError("saved_history_replay")
            report["history_replays"][profile] = {
                "history_sha256": hashlib.sha256(raw).hexdigest(),
                "events": observed["events"],
                "replay_passed": True,
                "scope": "saved actual AWS history"
                if profile != "delete"
                else "saved local synthetic-absence completion history",
            }
        for label, settings in selections.items():
            if read_catalog(settings) != originals[label]:
                raise RuntimeError("retained_catalog_changed_during_rehearsal")
        for label, (target, identity) in identities.items():
            restore_target(target.database, fixture, label, sources)
            with psycopg.connect(base.conninfo("admin"), autocommit=True) as admin:
                require_owned_database(
                    admin.execute(
                        "SELECT oid,pg_get_userbyid(datdba),shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
                        (target.database,),
                    ).fetchone(),
                    identity,
                )
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target.database)))
            report["catalogs"][label]["owned_restore_copy_removed"] = True
        report["success"] = True
    finally:
        after = run(["docker", "inspect", "--format", template, *ids], "retained-after")
        report["retained_container_identity_image_start_unchanged"] = after == containers_before
        report["retained_image_selections_unchanged"] = all(p.read_bytes() == pinned[p] for p in pinned_paths)
        report["original_release_journal_unchanged"] = journal_path.read_bytes() == journal_bytes
        report["success"] = (
            report["success"]
            and after == containers_before
            and report["retained_image_selections_unchanged"]
            and report["original_release_journal_unchanged"]
        )
        report["finished_at"] = datetime.now(UTC).isoformat()
        save("report.json", report)
        for p in directory.rglob("*"):
            p.chmod(0o700 if p.is_dir() else 0o600)
    if not report["success"]:
        raise RuntimeError("retained_restore_rehearsal_incomplete")
    report["limits"] = [
        "Restore copies share the retained PostgreSQL 16 server and existing roles; no new-server, role/password recovery or disaster recovery is established.",
        "Runtime probes are read-only revision/grant/denial checks, not live activities or polling consumers. Saved offline history replay does not submit workflows or replay external cloud effects.",
        "Only the generated restore copies are migrated and removed. Retained schema/rows, worker selections and running containers are unchanged; backup archives remain private.",
        "Cloud/release histories are saved actual AWS histories; deletion history is a prior local synthetic-absence fixture, not actual AWS deletion.",
        "No AWS API, registry upload, identity write, native lock handoff or retained cleanup runs. Final shared teardown requires explicit approval; retained resources remain chargeable.",
    ]
    destination = ROOT / "evidence/service-deletions/restore-rehearsals" / (fixture + ".json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as f:
        f.write(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "fixture_id": fixture,
                "retained_catalog_backups": 2,
                "upgraded_copies": 2,
                "worker_checks": 60,
                "saved_history_replays": 3,
                "success": True,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True, help="Explicit freshly prepared image report")
    args = parser.parse_args()
    rehearse(args.images)
