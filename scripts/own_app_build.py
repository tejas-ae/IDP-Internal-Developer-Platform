"""Let GitHub build and start the app of a developer, and record in the catalog what came of it.

At this point nothing exists in the cloud. A build that fails therefore costs nothing: the developer reads
the reason in the portal, corrects the app, and the next commit is built.
"""

import json
import re
import subprocess
import time
from datetime import UTC, datetime, timedelta

import publisher_check as publisher
from psycopg.rows import dict_row

from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.own_app import REPORT, artifact, build_report
from platform_core.runner_contract import Rejected

WAIT_SECONDS = 1500
# A build that was started and gave no result is not started again at once. Each one costs minutes on GitHub.
PAUSE_SECONDS = 3600
STARTED = {}
# GitHub keeps the tested image for a day. An older one has to be built again.
KEPT = timedelta(hours=20)
UNFINISHED = "The build on GitHub did not end properly."


class NotAccepted(RuntimeError):
    """The app was not accepted. The text is for its developer."""


def last_build(pool, operation_id):
    with pool.connection() as connection, connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(
            "SELECT app_commit AS commit,run_id,reason,built_at FROM catalog.app_builds "
            "WHERE operation_id=%s ORDER BY built_at DESC LIMIT 1",
            (operation_id,),
        ).fetchone()


def still_there(build, commit):
    """Whether this commit was already accepted for this request, and its image can still be published."""
    return (
        build is not None
        and build["reason"] is None
        and build["commit"] == commit
        and datetime.now(UTC) - build["built_at"] < KEPT
    )


def dispatch(request, inputs, commit):
    """Start the job. It gets no secret, so starting it twice would only cost minutes."""
    values = {key: str(value) for key, value in inputs.items()} | {
        "internet": "true" if inputs["internet"] else "false",
        "database": "true" if request.get("database") else "false",
        "service_id": request["service_id"],
        "operation_id": request["operation_id"],
        "generation": str(request["generation"]),
        "commit": commit,
    }
    said = publisher.gh(["workflow", "run", "build-app.yml", "--ref", "main", "--json"], values)
    found = re.search(r"/actions/runs/([0-9]+)", said)
    if not found:
        raise RuntimeError("github_did_not_say_which_run_it_started")
    return int(found[1])


def finished(run_id, wait=time.sleep):
    end = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < end:
        run = publisher.api(f"actions/runs/{run_id}")
        if run["status"] == "completed":
            return run
        wait(5)
    raise RuntimeError("the_build_on_github_is_still_running")


def report_of(run, wanted):
    """The report of this run, or None if GitHub ended it before there was one."""
    trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    try:
        inventory = publisher.api(f"actions/runs/{run['id']}/artifacts?per_page=100")
        record = artifact(inventory, run, REPORT, 100_000)
        data = publisher.api(f"actions/artifacts/{record['id']}/zip", binary=True)
        return build_report(run, record, data, wanted, trust["repository_id"])
    except Rejected:
        return None


def paused(operation_id, commit):
    """Whether this commit was started a short while ago and nobody knows what came of it."""
    return time.monotonic() - STARTED.get((operation_id, commit), -PAUSE_SECONDS) < PAUSE_SECONDS


def build(pool, request, inputs, commit):
    """Build one commit and see it answer. What came of it is recorded, whether it is good or bad."""
    run_id = dispatch(request, inputs, commit)
    STARTED[(request["operation_id"], commit)] = time.monotonic()
    run = finished(run_id)
    report = report_of(
        run,
        {
            "service_id": request["service_id"],
            "operation_id": request["operation_id"],
            "generation": request["generation"],
            "repository": inputs["repository"],
            "app_commit": commit,
            "database": bool(request.get("database")),
        },
    ) or {"passed": False, "reason": UNFINISHED}
    write_private(PRIVATE / "app-builds" / f"{run['id']}.json", report)
    with pool.connection() as connection:
        connection.execute(
            "SELECT catalog.record_app_build(%s,%s,%s,%s,%s,%s)",
            (
                request["operation_id"],
                str(run["id"]),
                commit,
                run["head_sha"],
                report.get("image_config_digest") if report["passed"] else None,
                None if report["passed"] else report["reason"],
            ),
        )
    del STARTED[(request["operation_id"], commit)]
    if not report["passed"]:
        raise NotAccepted(report["reason"])
    return str(run["id"])


# What GitHub or this machine can get wrong while a build is started or watched.
PROBLEMS = (RuntimeError, subprocess.SubprocessError, OSError)
