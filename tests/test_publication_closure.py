# ruff: noqa: F811
"""Simulated GitHub responses; no live publisher or credential fence is established."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_delete_guard import case  # noqa: F401

from platform_core.build_admission import GithubReader
from platform_core.deletion_inventory import checksum
from platform_core.publication_closure import (
    WORKFLOW,
    PublicationRunReader,
    publication_work_preconditions,
)
from platform_core.runner_contract import Rejected

REPOSITORY = "1417915690"


def build_rows(binding, snapshot):
    return [
        {
            "service_id": binding["service_id"],
            "operation_id": snapshot["execution"][key],
            "generation": generation,
            "repository_id": REPOSITORY,
            "source_commit": chr(96 + generation) * 40,
            "publisher_principal_sha256": "d" * 64,
            "run_id": str(100 + generation),
            "run_attempt": "1",
            "operation_kind": "create" if generation == 1 else "release",
            "operation_state": "succeeded",
        }
        for generation, key in [(1, "provisioning_operation_id"), (2, "previous_operation_id")]
    ]


def run_for(row, workflow_id=55):
    stamp = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    return {
        "id": int(row["run_id"]),
        "run_attempt": int(row["run_attempt"]),
        "workflow_id": workflow_id,
        "repository": {"id": int(row["repository_id"])},
        "head_repository": {"id": int(row["repository_id"])},
        "path": WORKFLOW,
        "head_sha": row["source_commit"],
        "head_branch": "main",
        "event": "workflow_dispatch",
        "status": "completed",
        "conclusion": "success",
        "created_at": stamp,
        "updated_at": stamp,
    }


class Reader:
    repository = "tejas-ae/IDP-Internal-Developer-Platform"

    def __init__(self, rows):
        self.runs = [run_for(row) for row in rows]
        self.attempts = {(r["id"], r["run_attempt"]): deepcopy(r) for r in self.runs}
        self.workflow = {"id": 55, "path": WORKFLOW, "state": "active"}
        self.calls, self.responses = [], {}

    def read(self, path):
        self.calls.append(path)
        if path in self.responses:
            value = self.responses[path]
            return value() if callable(value) else deepcopy(value)
        if path == "actions/workflows/publish.yml":
            return deepcopy(self.workflow)
        if "/attempts/" in path:
            parts = path.split("/")
            return deepcopy(self.attempts[(int(parts[2]), int(parts[4]))])
        page = int(path.rsplit("=", 1)[-1])
        return {
            "total_count": len(self.runs),
            "workflow_runs": deepcopy(self.runs[(page - 1) * 100 : page * 100]),
        }


@pytest.fixture
def closure(case):
    binding, snapshot, *_ = case
    snapshot["build_requests"] = build_rows(binding, snapshot)
    reader = Reader(snapshot["build_requests"])
    observer = PublicationRunReader(reader, REPOSITORY)
    return binding, snapshot, reader, observer


def collect(closure):
    binding, snapshot, _, observer = closure
    return observer.collect(binding, snapshot)


def check(closure, physical):
    return publication_work_preconditions(closure[0], closure[1], physical, REPOSITORY)


@pytest.mark.parametrize("run", [None, "103"])
def test_a_closed_release_is_no_obstacle(closure, monkeypatch, run):
    """GitHub never started its build, or it built another commit because main had moved on."""
    binding, snapshot, reader, _ = closure
    # Whether the rest of the snapshot fits has its own tests.
    monkeypatch.setattr("platform_core.publication_closure.validate_snapshot", lambda *_: None)
    # It came between the version that runs and the deletion.
    binding["generation"] += 1
    row = snapshot["build_requests"][1] | {
        "operation_id": str(uuid4()),
        "generation": binding["generation"] - 1,
        "source_commit": "c" * 40,
        "run_id": run,
        "operation_state": "failed",
    }
    snapshot["build_requests"].append(row)
    if run:
        reader.runs.append(run_for(row) | {"head_sha": "e" * 40})
        reader.attempts[(103, 1)] = deepcopy(reader.runs[-1])
    assert collect(closure)["binding"] == binding
    # The same differences in a release that went online are never accepted.
    row["operation_state"] = "succeeded"
    with pytest.raises(Rejected, match="unbound_or_foreign_build|missing_or_changed"):
        collect(closure)


def test_an_earlier_version_that_came_back_has_no_run_of_its_own(closure, monkeypatch):
    binding, snapshot, reader, _ = closure
    monkeypatch.setattr("platform_core.publication_closure.validate_snapshot", lambda *_: None)
    binding["generation"] += 1
    first, second = snapshot["build_requests"]
    row = second | {"operation_id": str(uuid4()), "generation": 3, "run_id": None, "run_attempt": None}
    row |= {"version_of": first["operation_id"], "source_commit": first["source_commit"]}
    snapshot["build_requests"].append(row)
    # This is the version that runs now, and the deletion starts from it.
    snapshot["execution"]["previous_operation_id"] = row["operation_id"]
    assert collect(closure)["binding"] == binding and len(reader.runs) == 2
    # Its first release has to be one of the builds that were checked.
    row["version_of"] = str(uuid4())
    with pytest.raises(Rejected, match="prior_build_missing"):
        collect(closure)
    del row["version_of"]
    with pytest.raises(Rejected, match="unbound_or_foreign_build"):
        collect(closure)


def test_original_builds_are_read_without_mutation_and_result_is_not_full_fencing(closure):
    binding, snapshot, reader, _ = closure
    original = deepcopy((binding, snapshot))
    physical = collect(closure)
    result = check(closure, physical)
    assert result["selected_builds"] == result["visible_publication_runs"] == result["terminal_attempts"] == 2
    assert (binding, snapshot) == original
    assert len(reader.calls) == 8
    assert reader.calls.count("actions/workflows/publish.yml/runs?per_page=100&page=1") == 2
    assert "publication_runs_closed" not in result["checks"]
    assert result["observation_sha256"] == checksum(physical)


def test_all_attempts_and_unrecorded_runs_are_observed_including_failed_and_denied_refs(closure):
    _, _, reader, _ = closure
    reader.runs[0]["run_attempt"] = 2
    reader.attempts[(101, 2)] = deepcopy(reader.runs[0])
    reader.attempts[(101, 1)]["conclusion"] = "failure"
    unknown = deepcopy(reader.runs[1])
    unknown.update(id=999, head_branch="denied-ref", conclusion="cancelled")
    reader.runs.append(unknown)
    reader.attempts[(999, 1)] = deepcopy(unknown)
    result = check(closure, collect(closure))
    assert result["visible_publication_runs"] == 3 and result["terminal_attempts"] == 4
    assert "actions/runs/101/attempts/1" in reader.calls and "actions/runs/101/attempts/2" in reader.calls


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", None),
        ("run_attempt", None),
        ("run_id", "../other"),
        ("operation_state", "running"),
        ("operation_kind", "delete"),
        ("generation", True),
        ("generation", 3),
        ("source_commit", "bad"),
        ("repository_id", "999"),
        ("publisher_principal_sha256", "bad"),
        ("service_id", "foreign"),
    ],
)
def test_unbound_foreign_or_unsettled_catalog_rows_refuse_before_api(closure, field, value):
    _, snapshot, reader, _ = closure
    snapshot["build_requests"][0][field] = value
    with pytest.raises(Rejected):
        collect(closure)
    assert reader.calls == []


@pytest.mark.parametrize("fault", ["missing", "empty", "duplicate", "prior_missing", "same_run"])
def test_selected_build_inventory_must_cover_prior_operations_without_duplicates(closure, fault):
    _, snapshot, reader, _ = closure
    if fault == "missing":
        snapshot.pop("build_requests")
    elif fault == "empty":
        snapshot["build_requests"] = []
    elif fault == "duplicate":
        snapshot["build_requests"].append(deepcopy(snapshot["build_requests"][0]))
    elif fault == "prior_missing":
        snapshot["build_requests"].pop()
    else:
        snapshot["build_requests"][1]["run_id"] = snapshot["build_requests"][0]["run_id"]
    with pytest.raises(Rejected):
        collect(closure)
    assert reader.calls == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("status", "queued"),
        ("status", "in_progress"),
        ("status", "waiting"),
        ("conclusion", None),
        ("conclusion", "unknown"),
        ("path", ".github/workflows/verify.yml"),
        ("workflow_id", True),
        ("workflow_id", 99),
        ("repository", {"id": 5}),
        ("head_repository", {"id": 5}),
        ("event", "pull_request"),
        ("head_sha", "bad"),
        ("run_attempt", True),
        ("created_at", "bad"),
        ("updated_at", "2020-01-01T00:00:00Z"),
    ],
)
def test_nonterminal_foreign_or_invalid_visible_runs_refuse(closure, field, value):
    reader = closure[2]
    reader.runs[0][field] = value
    with pytest.raises(Rejected):
        collect(closure)


@pytest.mark.parametrize(
    "fault",
    [
        "active_old_attempt",
        "missing_attempt",
        "different_sha",
        "wrong_attempt",
        "wrong_run",
        "different_repo",
        "latest_changed",
    ],
)
def test_every_original_attempt_must_match_identity_and_be_terminal(closure, fault):
    reader = closure[2]
    reader.runs[0]["run_attempt"] = 2
    reader.attempts[(101, 2)] = deepcopy(reader.runs[0])
    old = reader.attempts[(101, 1)]
    if fault == "active_old_attempt":
        old["status"] = "in_progress"
    elif fault == "missing_attempt":
        reader.responses["actions/runs/101/attempts/1"] = {}
    elif fault == "different_sha":
        old["head_sha"] = "f" * 40
    elif fault == "wrong_attempt":
        old["run_attempt"] = 2
    elif fault == "wrong_run":
        old["id"] = 999
    elif fault == "different_repo":
        old["repository"]["id"] = 5
    else:
        reader.attempts[(101, 2)]["conclusion"] = "failure"
    with pytest.raises(Rejected):
        collect(closure)


@pytest.mark.parametrize("fault", ["added", "missing", "same_count_replaced", "rerun", "updated", "workflow"])
def test_collection_refuses_any_change_between_inventory_passes(closure, fault):
    reader = closure[2]
    original = reader.read
    calls = 0

    def read(path):
        nonlocal calls
        if path.endswith("page=1"):
            calls += 1
            if calls == 2:
                if fault == "added":
                    reader.runs.append({**deepcopy(reader.runs[0]), "id": 999})
                elif fault == "missing":
                    reader.runs.pop()
                elif fault == "same_count_replaced":
                    reader.runs[0]["id"] = 999
                elif fault == "rerun":
                    reader.runs[0]["run_attempt"] += 1
                elif fault == "updated":
                    reader.runs[0]["updated_at"] = datetime.now(UTC).isoformat()
                else:
                    reader.workflow["state"] = "disabled_manually"
        return original(path)

    reader.read = read
    with pytest.raises(Rejected):
        collect(closure)


@pytest.mark.parametrize(
    "body",
    [
        {"total_count": True, "workflow_runs": []},
        {"total_count": 10001, "workflow_runs": []},
        {"total_count": 3, "workflow_runs": []},
        {"total_count": 0, "workflow_runs": [{}]},
        {"total_count": 2, "workflow_runs": None},
        {},
    ],
)
def test_incomplete_or_malformed_pages_are_never_treated_as_closure(closure, body):
    reader = closure[2]
    reader.responses["actions/workflows/publish.yml/runs?per_page=100&page=1"] = body
    with pytest.raises(Rejected):
        collect(closure)


def test_pagination_reads_every_page_twice_without_search_filters(closure):
    reader = closure[2]
    template = deepcopy(reader.runs[0])
    for n in range(200, 299):
        row = {**deepcopy(template), "id": n}
        reader.runs.append(row)
        reader.attempts[(n, 1)] = deepcopy(row)
    result = check(closure, collect(closure))
    assert result["visible_publication_runs"] == result["terminal_attempts"] == 101
    assert reader.calls.count("actions/workflows/publish.yml/runs?per_page=100&page=2") == 2
    assert all("status=" not in p and "branch=" not in p and "event=" not in p for p in reader.calls)


@pytest.mark.parametrize("fault", ["duplicate", "count_change", "early_end"])
def test_pagination_detects_repetition_changing_count_and_short_pages(closure, fault):
    reader = closure[2]
    template = deepcopy(reader.runs[0])
    reader.runs = [{**deepcopy(template), "id": n} for n in range(1, 102)]
    page = {"total_count": 101, "workflow_runs": [deepcopy(reader.runs[0])]}
    if fault == "count_change":
        page["total_count"] = 100
    if fault == "early_end":
        page["workflow_runs"] = []
    reader.responses["actions/workflows/publish.yml/runs?per_page=100&page=2"] = page
    with pytest.raises(Rejected):
        collect(closure)


def test_attempt_budget_refuses_without_skipping_history(closure):
    reader = closure[2]
    reader.runs[0]["run_attempt"] = 1001
    with pytest.raises(Rejected, match="attempt_limit"):
        collect(closure)
    assert not any("/attempts/" in p for p in reader.calls)


@pytest.mark.parametrize(
    "fault",
    [
        "attempt_missing",
        "attempt_duplicate",
        "attempt_extra",
        "selection_hash",
        "foreign_binding",
        "stale",
        "future",
        "reversed",
        "selected_sha",
        "selected_attempt",
    ],
)
def test_saved_or_changed_observations_cannot_be_reused_as_fresh_proof(closure, fault):
    physical = collect(closure)
    if fault == "attempt_missing":
        physical["attempts"].pop()
    elif fault == "attempt_duplicate":
        physical["attempts"].append(deepcopy(physical["attempts"][0]))
    elif fault == "attempt_extra":
        physical["attempts"].append({**deepcopy(physical["attempts"][0]), "id": 999})
    elif fault == "selection_hash":
        physical["selected_builds_sha256"] = "0" * 64
    elif fault == "foreign_binding":
        physical["binding"]["action_id"] = "foreign"
    elif fault == "stale":
        physical["started_at"] = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    elif fault == "future":
        physical["observed_at"] = (datetime.now(UTC) + timedelta(seconds=6)).isoformat()
    elif fault == "reversed":
        physical["started_at"] = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    elif fault == "selected_sha":
        closure[1]["build_requests"][0]["source_commit"] = "f" * 40
        physical["selected_builds_sha256"] = checksum(closure[1]["build_requests"])
    else:
        closure[1]["build_requests"][0]["run_attempt"] = "9"
        physical["selected_builds_sha256"] = checksum(closure[1]["build_requests"])
    with pytest.raises(Rejected):
        check(closure, physical)


def test_read_failure_is_not_retried_or_converted_to_empty_history(closure):
    reader = closure[2]

    def failed():
        raise TimeoutError("simulated GitHub timeout")

    reader.responses["actions/runs/101/attempts/1"] = failed
    with pytest.raises(TimeoutError):
        collect(closure)
    assert reader.calls.count("actions/runs/101/attempts/1") == 1


def test_wrong_reader_scope_is_refused():
    with pytest.raises(Rejected):
        PublicationRunReader(SimpleNamespace(repository="other/repo"), REPOSITORY)


def test_production_github_adapter_uses_get_only_and_drops_aws_environment(closure, monkeypatch):
    binding, snapshot, reader, _ = closure
    wire = []
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-only-not-a-key")
    monkeypatch.setenv("GH_HOST", "foreign.invalid")

    def command(args, **kwargs):
        assert args[:4] == ["gh", "api", "--method", "GET"]
        assert args[5:] == ["--hostname", "github.com"]
        assert not any(k.startswith(("AWS_", "TF_")) for k in kwargs["env"])
        prefix = "repos/tejas-ae/IDP-Internal-Developer-Platform/"
        assert args[4].startswith(prefix)
        wire.append(args[4])
        return SimpleNamespace(returncode=0, stdout=json.dumps(reader.read(args[4][len(prefix) :])).encode())

    monkeypatch.setattr("platform_core.build_admission.subprocess.run", command)
    production = GithubReader(reader.repository)
    result = PublicationRunReader(production, REPOSITORY).collect(binding, snapshot)
    assert check(closure, result)["terminal_attempts"] == 2 and len(wire) == 8


@pytest.mark.parametrize("later", [("updated_at",), ("created_at", "updated_at")])
def test_endpoint_local_times_do_not_change_execution_identity(closure, later):
    """GitHub gave the creation of one run as 01:47:33 in its list and as 01:47:34 for its attempt."""
    reader = closure[2]
    for value in reader.attempts.values():
        for key in later:
            value[key] = (datetime.fromisoformat(value[key]) + timedelta(seconds=1)).isoformat()
    physical = collect(closure)
    assert all(physical["attempts"][0][key] != physical["runs_before"][0][key] for key in later)
    assert physical["latest_attempts_after"][0] == physical["attempts"][0]
    assert check(closure, physical)["terminal_attempts"] == 2


def test_latest_attempt_readbacks_count_against_the_existing_read_budget(closure):
    reader = closure[2]
    reader.runs[0]["run_attempt"] = 999
    with pytest.raises(Rejected, match="attempt_limit"):
        collect(closure)
    assert not any("/attempts/" in p for p in reader.calls)


@pytest.mark.parametrize(
    "field,value",
    [
        ("updated_at", None),
        ("created_at", "2026-01-01T00:00:00+00:00"),
        ("conclusion", "failure"),
        ("head_sha", "f" * 40),
        ("run_attempt", 2),
    ],
)
def test_latest_attempt_endpoint_must_remain_stable(closure, field, value):
    reader = closure[2]
    path = "actions/runs/101/attempts/1"
    reads = 0
    original = deepcopy(reader.attempts[(101, 1)])

    def response():
        nonlocal reads
        reads += 1
        result = deepcopy(original)
        if reads == 2:
            result[field] = (
                value
                if value is not None
                else (datetime.fromisoformat(result[field]) + timedelta(seconds=1)).isoformat()
            )
        return result

    reader.responses[path] = response
    with pytest.raises(Rejected):
        collect(closure)
    assert reads == 2


@pytest.mark.parametrize(
    "fault", ["missing_field", "missing_run", "duplicate_run", "wrong_attempt", "changed_timestamp"]
)
def test_saved_observation_requires_complete_endpoint_specific_readback(closure, fault):
    physical = collect(closure)
    if fault == "missing_field":
        physical.pop("latest_attempts_after")
    elif fault == "missing_run":
        physical["latest_attempts_after"].pop()
    elif fault == "duplicate_run":
        physical["latest_attempts_after"].append(deepcopy(physical["latest_attempts_after"][0]))
    elif fault == "wrong_attempt":
        physical["latest_attempts_after"][0]["run_attempt"] = 2
    else:
        physical["latest_attempts_after"][0]["updated_at"] = datetime.now(UTC).isoformat()
    with pytest.raises(Rejected):
        check(closure, physical)
