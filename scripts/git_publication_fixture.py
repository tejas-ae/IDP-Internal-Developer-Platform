"""Exercise actual GitHub Git recovery inside an admitted disposable build fixture."""

import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.errors import RaiseException
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT, write_private
from platform_core.git_delivery import DeliveryCatalog, GitStore, publish_desired


def check_git(settings, journal, journal_path, api):
    started = datetime.now(UTC)
    operation = journal["operation_id"]
    branch = "delivery-check-" + journal["fixture"]
    cache = ROOT / ".local/git-delivery" / operation
    journal["git_branch"] = branch
    journal["git_creation_pending"] = True
    write_private(journal_path, journal)
    api("git/refs", "POST", {"ref": "refs/heads/" + branch, "sha": journal["source_commit"]})
    journal.pop("git_creation_pending")
    journal["git_branch_created"] = True
    journal["git_writer_unresolved"] = True
    write_private(journal_path, journal)
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("SELECT catalog.select_git_target(%s,%s)", (operation, branch))
    child = """import os,subprocess
from pathlib import Path
from psycopg_pool import ConnectionPool
from platform_core.config import Settings
from platform_core.git_delivery import DeliveryCatalog,GitStore,publish_desired
root=Path.cwd();operation=os.environ['IDP_CHECK_OPERATION']
identity={k:subprocess.check_output(['git','config','--get','user.'+k],text=True).strip() for k in ['name','email']}
store=GitStore(root/'.local/git-delivery'/operation,os.environ['IDP_CHECK_BRANCH'])
original=store.publish
def accepted_then_exit(publication):
    original(publication)
    os._exit(74)
store.publish=accepted_then_exit
with ConnectionPool(Settings.load(root).conninfo('git_publisher'),min_size=1,max_size=1) as pool:
    publish_desired(DeliveryCatalog(pool),operation,store,identity)
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_"))} | {
        "CATALOG_DB": settings.database,
        "IDP_CHECK_OPERATION": operation,
        "IDP_CHECK_BRANCH": branch,
    }
    lost = subprocess.run(
        [str(ROOT / ".venv/bin/python"), "-c", child],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    write_private(Path(journal["directory"]) / "git-writer-lost-reply.log", lost.stdout + lost.stderr)
    if lost.returncode != 74:
        raise RuntimeError("git_fault_writer_requires_observation")
    checks = {"writer_exited_after_push_before_catalog_ack": True}
    with ConnectionPool(settings.conninfo("git_publisher"), min_size=1, max_size=1) as pool:
        catalog = DeliveryCatalog(pool)
        publication = catalog.snapshot(operation)["publication"]
        if publication is None:
            raise RuntimeError("git_reservation_missing_after_writer_exit")
        journal["git_candidate"] = publication["candidate_commit"]
        write_private(journal_path, journal)
        remote = api("git/ref/heads/" + branch)["object"]["sha"]
        checks["github_accepted_original_candidate"] = remote == publication["candidate_commit"]
        checks["catalog_gate_survives_writer_exit"] = publication["state"] == "writing"
        denials = {}
        for name, statement in {
            "generation": "UPDATE catalog.services SET generation=2",
            "deletion": "UPDATE catalog.services SET desired_state='absent'",
            "completion": "UPDATE catalog.operations SET state='succeeded',finished_at=clock_timestamp()",
        }.items():
            try:
                with psycopg.connect(settings.conninfo("owner")) as c:
                    if name == "completion":
                        c.execute("UPDATE catalog.operations SET state='running'")
                    c.execute(statement)
            except RaiseException as e:
                denials[name] = e.diag.message_primary == "GIT_WRITER_UNRESOLVED"
            else:
                denials[name] = False
        checks["unknown_writer_blocks_new_generation_deletion_and_completion"] = all(denials.values())
        identity = {
            k: subprocess.check_output(["git", "config", "--get", "user." + k], cwd=ROOT, text=True).strip()
            for k in ("name", "email")
        }
        store = GitStore(cache, branch)

        # If recovery attempts another write the fixture fails, even an idempotent push.
        def unexpected_write(_):
            raise RuntimeError("recovery_attempted_another_git_write")

        store.publish = unexpected_write
        recovery_start = time.monotonic()
        recovered = publish_desired(catalog, operation, store, identity)
        recovery_seconds = time.monotonic() - recovery_start
        replay = publish_desired(catalog, operation, store, identity)
        checks["recovery_adopts_same_commit_without_another_write"] = (
            recovered["state"] == "published" and recovered["candidate_commit"] == remote
        )
        checks["duplicate_delivery_returns_same_durable_result"] = recovered == replay
        compare = api("compare/" + journal["source_commit"] + "..." + remote)
        checks["one_commit_changes_only_the_selected_service"] = (
            compare["total_commits"] == 1
            and len(compare["commits"]) == 1
            and {f["filename"] for f in compare["files"]}
            == {
                f"services/{journal['service_id']}/{name}"
                for name in [
                    "service-account.json",
                    "service.json",
                    "deployment.json",
                    "kustomization.json",
                    "release.json",
                ]
            }
        )
    with psycopg.connect(settings.conninfo("owner")) as c:
        counts = c.execute(
            "SELECT (SELECT count(*) FROM catalog.git_publications),(SELECT count(*) FROM catalog.deployment_outbox WHERE state='published'),(SELECT count(*) FROM catalog.operations WHERE state='accepted')"
        ).fetchone()
    checks["one_published_handoff_application_still_unconfirmed"] = counts == (1, 1, 1)
    observation = {
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "branch": branch,
        "expected_commit": publication["expected_commit"],
        "candidate_commit": remote,
        "bundle_sha256": publication["bundle_sha256"],
        "checks": checks,
        "intent_denials": denials,
        "recovery_observation_seconds": recovery_seconds,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "application_deployed": False,
    }
    write_private(Path(journal["directory"]) / "git-observation.json", observation)
    if not all(checks.values()):
        raise RuntimeError("git_fixture_recovery_checks_failed")
    journal["git_writer_unresolved"] = False
    write_private(journal_path, journal)
    return observation


def remove_git(journal, api):
    if journal.get("git_creation_pending") or journal.get("git_writer_unresolved"):
        raise RuntimeError("reconcile_original_git_writer_before_fixture_cleanup")
    if not journal.get("git_branch_created"):
        return
    branch, candidate = journal["git_branch"], journal["git_candidate"]
    if api("git/ref/heads/" + branch)["object"]["sha"] != candidate:
        raise RuntimeError("git_fixture_branch_has_new_work_preserve_it")
    result = subprocess.run(
        [
            "git",
            "push",
            "origin",
            "--delete",
            branch,
            "--force-with-lease=refs/heads/" + branch + ":" + candidate,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    write_private(Path(journal["directory"]) / "git-branch-cleanup.log", result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError("git_fixture_branch_cleanup_requires_observation")
    journal["git_branch_removed"] = True
