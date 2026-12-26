"""Fresh read-only publication history; never a permission fence or deletion proof.

The authenticated GitHub reader and owner catalog snapshot are trusted internal
collectors. Complete visible history cannot prevent a later dispatch or rerun.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import canonical_uuid, fresh, validate_snapshot
from platform_core.deletion_inventory import checksum, require

WORKFLOW = ".github/workflows/publish.yml"
TERMINAL = {"success", "failure", "cancelled", "neutral", "skipped", "stale", "timed_out", "action_required"}
MAX_RUNS = 10000
MAX_ATTEMPT_READS = 1000


def decimal(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value)


def positive(value):
    return type(value) is int and decimal(str(value))


def closed(row):
    """The build of a release that was closed. Its image never went online."""
    return isinstance(row, dict) and (row.get("operation_kind"), row.get("operation_state")) == (
        "release",
        "failed",
    )


def came_back(row):
    """An earlier version that was put online again. It has the image of its first release and no run."""
    return isinstance(row, dict) and row.get("version_of") is not None and row.get("run_id") is None


def selected_builds(binding, snapshot, repository_id, now=None):
    """No new selection, binding, migration or runtime grant is performed here."""
    validate_snapshot(binding, snapshot, now)
    require(binding["step"] == "writers_fenced", "publication_closure_wrong_step")
    require(decimal(repository_id), "publication_closure_repository")
    rows = snapshot.get("build_requests")
    require(isinstance(rows, list) and bool(rows), "publication_closure_builds_missing")
    # A release can be closed before GitHub started its build, and then there is no run to wait for. A return
    # to an earlier version has no build at all. Every run that exists is read later anyway.
    earlier = [row for row in rows if came_back(row)]
    rows = [row for row in rows if row not in earlier and (not closed(row) or row.get("run_id") is not None)]
    operations, generations, runs = set(), set(), set()
    for row in rows:
        require(
            isinstance(row, dict)
            and canonical_uuid(row.get("operation_id"))
            and row.get("service_id") == binding["service_id"]
            and type(row.get("generation")) is int
            and 0 < row["generation"] < binding["generation"]
            and row.get("operation_kind") == ("create" if row["generation"] == 1 else "release")
            and row.get("operation_state") in {"succeeded", "failed", "cancelled"}
            and row.get("repository_id") == repository_id
            and isinstance(row.get("source_commit"), str)
            and re.fullmatch(r"[a-f0-9]{40}", row["source_commit"])
            and isinstance(row.get("publisher_principal_sha256"), str)
            and re.fullmatch(r"[a-f0-9]{64}", row["publisher_principal_sha256"])
            and decimal(row.get("run_id"))
            and decimal(row.get("run_attempt")),
            "publication_closure_unbound_or_foreign_build",
        )
        require(
            row["operation_id"] not in operations
            and row["generation"] not in generations
            and row["run_id"] not in runs,
            "publication_closure_duplicate_build",
        )
        operations.add(row["operation_id"])
        generations.add(row["generation"])
        runs.add(row["run_id"])
    known = operations | {row["operation_id"] for row in earlier if row["version_of"] in operations}
    require(
        {snapshot["execution"][k] for k in ("previous_operation_id", "provisioning_operation_id")}.issubset(
            known
        ),
        "publication_closure_prior_build_missing",
    )
    return sorted(deepcopy(rows), key=lambda r: r["generation"])


def workflow_pin(value):
    require(
        isinstance(value, dict)
        and positive(value.get("id"))
        and value.get("path") == WORKFLOW
        and isinstance(value.get("state"), str)
        and bool(value["state"]),
        "publication_closure_workflow_changed",
    )
    return {k: value[k] for k in ("id", "path", "state")}


def run_pin(run, repository_id, workflow_id):
    require(
        isinstance(run, dict)
        and positive(run.get("id"))
        and positive(run.get("run_attempt"))
        and run.get("workflow_id") == workflow_id
        and type(run.get("workflow_id")) is int
        and isinstance(run.get("repository"), dict)
        and isinstance(run.get("head_repository"), dict)
        and positive(run["repository"].get("id"))
        and positive(run["head_repository"].get("id"))
        and str(run["repository"]["id"]) == str(run["head_repository"]["id"]) == repository_id
        and run.get("path") == WORKFLOW
        and isinstance(run.get("head_sha"), str)
        and re.fullmatch(r"[a-f0-9]{40}", run["head_sha"])
        and isinstance(run.get("head_branch"), str)
        and bool(run["head_branch"])
        and run.get("event") == "workflow_dispatch",
        "publication_closure_foreign_or_invalid_run",
    )
    require(
        run.get("status") == "completed" and run.get("conclusion") in TERMINAL,
        "publication_closure_run_not_terminal",
    )
    for key in ("created_at", "updated_at"):
        try:
            valid = datetime.fromisoformat(run[key]).tzinfo is not None
        except KeyError, TypeError, ValueError:
            valid = False
        require(valid, "publication_closure_run_time")
    require(
        datetime.fromisoformat(run["created_at"]) <= datetime.fromisoformat(run["updated_at"]),
        "publication_closure_run_time",
    )
    return {
        k: run[k]
        for k in (
            "id",
            "run_attempt",
            "workflow_id",
            "path",
            "head_sha",
            "head_branch",
            "event",
            "status",
            "conclusion",
            "created_at",
            "updated_at",
        )
    }


def run_map(runs, repository_id, workflow_id):
    require(isinstance(runs, list) and len(runs) <= MAX_RUNS, "publication_closure_run_inventory")
    result = {}
    for run in runs:
        pin = run_pin(run, repository_id, workflow_id)
        require(pin["id"] not in result, "publication_closure_duplicate_run")
        result[pin["id"]] = pin
    return result


# GitHub's list and its view of one attempt can give the same run times that are a second apart.
ENDPOINT_TIMES = {"created_at", "updated_at"}


def same_run_execution(attempt, listed):
    """Compare validated pins across endpoints; times belong to the endpoint that gave them.

    Each endpoint still needs its own exact before/after comparison. Do not use
    a timestamp tolerance or drop source, identity, attempt, status or conclusion.
    """
    return set(attempt) == set(listed) and all(
        attempt[k] == listed[k] for k in listed if k not in ENDPOINT_TIMES
    )


class PublicationRunReader:
    """Use an authenticated read-only GithubReader; fixed unfiltered GET paths.

    All visible publish runs are inspected because the list response does not
    identify service input values. Every attempt is read, including unknown runs.
    Limits refuse incomplete observations rather than treating a cap as closure.
    """

    def __init__(self, reader, repository_id):
        require(
            reader.repository == "tejas-ae/IDP-Internal-Developer-Platform" and decimal(repository_id),
            "publication_closure_reader_scope",
        )
        self.reader, self.repository_id = reader, repository_id

    def inventory(self, workflow_id):
        runs, total = [], None
        for page in range(1, MAX_RUNS // 100 + 1):
            body = self.reader.read(f"actions/workflows/publish.yml/runs?per_page=100&page={page}")
            require(
                isinstance(body, dict)
                and type(body.get("total_count")) is int
                and 0 <= body["total_count"] <= MAX_RUNS
                and isinstance(body.get("workflow_runs"), list)
                and len(body["workflow_runs"]) <= 100,
                "publication_closure_incomplete_inventory",
            )
            if total is None:
                total = body["total_count"]
            require(total == body["total_count"], "publication_closure_inventory_changed")
            runs.extend(body["workflow_runs"])
            require(len(runs) <= total, "publication_closure_incomplete_inventory")
            run_map(runs, self.repository_id, workflow_id)
            if len(runs) == total:
                return runs
            require(len(body["workflow_runs"]) == 100, "publication_closure_incomplete_inventory")
        require(False, "publication_closure_inventory_limit")

    def attempts(self, wanted, workflow_id):
        """Read several attempts at once. One by one, a long history outlasts the freshness limit."""
        with ThreadPoolExecutor(max_workers=8) as pool:
            values = list(
                pool.map(self.reader.read, [f"actions/runs/{run}/attempts/{n}" for run, n in wanted])
            )
        for (run_id, attempt), value in zip(wanted, values, strict=True):
            pin = run_pin(value, self.repository_id, workflow_id)
            require(
                pin["id"] == run_id and pin["run_attempt"] == attempt, "publication_closure_wrong_attempt"
            )
        return values

    def collect(self, binding, snapshot):
        selections = selected_builds(binding, snapshot, self.repository_id)
        started = datetime.now(UTC).isoformat()
        before_workflow = self.reader.read("actions/workflows/publish.yml")
        workflow_id = workflow_pin(before_workflow)["id"]
        before = self.inventory(workflow_id)
        mapped = run_map(before, self.repository_id, workflow_id)
        require(
            sum(r["run_attempt"] for r in mapped.values()) + len(mapped) <= MAX_ATTEMPT_READS,
            "publication_closure_attempt_limit",
        )
        latest = [(run_id, mapped[run_id]["run_attempt"]) for run_id in sorted(mapped)]
        attempts = self.attempts([(run, n) for run, last in latest for n in range(1, last + 1)], workflow_id)
        latest_after = self.attempts(latest, workflow_id)
        after = self.inventory(workflow_id)
        after_workflow = self.reader.read("actions/workflows/publish.yml")
        physical = {
            "binding": deepcopy(binding),
            "repository_id": self.repository_id,
            "selected_builds_sha256": checksum(selections),
            "started_at": started,
            "observed_at": datetime.now(UTC).isoformat(),
            "workflow_before": before_workflow,
            "workflow_after": after_workflow,
            "runs_before": before,
            "attempts": attempts,
            "latest_attempts_after": latest_after,
            "runs_after": after,
        }
        publication_work_preconditions(binding, snapshot, physical, self.repository_id)
        return physical


def publication_work_preconditions(binding, snapshot, physical, repository_id, now=None):
    """Return limited observation names that cannot satisfy the SQL fencing receipt."""
    now = now or datetime.now(UTC)
    selections = selected_builds(binding, snapshot, repository_id, now)
    require(
        isinstance(physical, dict)
        and physical.get("binding") == binding
        and physical.get("repository_id") == repository_id
        and physical.get("selected_builds_sha256") == checksum(selections),
        "publication_closure_selection_changed",
    )
    fresh(physical.get("started_at"), now)
    fresh(physical.get("observed_at"), now)
    require(
        datetime.fromisoformat(physical["started_at"]) <= datetime.fromisoformat(physical["observed_at"]),
        "publication_closure_observation_order",
    )
    workflow = workflow_pin(physical["workflow_before"])
    require(workflow == workflow_pin(physical["workflow_after"]), "publication_closure_workflow_changed")
    before = run_map(physical["runs_before"], repository_id, workflow["id"])
    require(
        before == run_map(physical["runs_after"], repository_id, workflow["id"]),
        "publication_closure_inventory_changed",
    )
    require(
        sum(r["run_attempt"] for r in before.values()) + len(before) <= MAX_ATTEMPT_READS,
        "publication_closure_attempt_limit",
    )
    require(
        isinstance(physical["attempts"], list) and len(physical["attempts"]) <= MAX_ATTEMPT_READS,
        "publication_closure_attempt_inventory",
    )
    attempts = {}
    identity = ("id", "workflow_id", "path", "head_sha", "head_branch", "event")
    for row in physical["attempts"]:
        pin = run_pin(row, repository_id, workflow["id"])
        key = (pin["id"], pin["run_attempt"])
        require(key not in attempts and pin["id"] in before, "publication_closure_unexpected_attempt")
        require(all(pin[k] == before[pin["id"]][k] for k in identity), "publication_closure_attempt_identity")
        attempts[key] = pin
    expected = {(rid, a) for rid, r in before.items() for a in range(1, r["run_attempt"] + 1)}
    require(set(attempts) == expected, "publication_closure_attempt_inventory")
    latest = {rid: attempts[(rid, r["run_attempt"])] for rid, r in before.items()}
    require(
        run_map(physical.get("latest_attempts_after"), repository_id, workflow["id"]) == latest,
        "publication_closure_attempt_endpoint_changed",
    )
    for rid, r in before.items():
        require(same_run_execution(latest[rid], r), "publication_closure_latest_attempt_changed")
    for row in selections:
        pin = attempts.get((int(row["run_id"]), int(row["run_attempt"])))
        # A release is also closed when main moved on and GitHub built another commit than the chosen one.
        require(
            pin is not None and (closed(row) or pin["head_sha"] == row["source_commit"]),
            "publication_closure_selected_run_missing_or_changed",
        )
    return {
        "binding": deepcopy(binding),
        "observed_at": physical["observed_at"],
        "selected_builds": len(selections),
        "visible_publication_runs": len(before),
        "terminal_attempts": len(attempts),
        "observation_sha256": checksum(physical),
        "checks": {
            "catalog_publications_bound_to_original_runs": True,
            "observed_publication_attempts_terminal": True,
            "workflow_inventory_stable_during_collection": True,
        },
    }
