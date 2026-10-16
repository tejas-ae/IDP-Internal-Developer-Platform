import importlib
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from platform_core.deletion_inventory import (
    STATE_ADDRESSES,
    catalog_boundary,
    conditional_delete_options,
    fresh_selection,
    image_inventory,
    object_pin,
    publication_runs,
    repository_pin,
    retained_scope,
    state_resources,
)
from platform_core.runner_contract import Rejected


@pytest.fixture
def journal():
    return {
        **{
            k: str(uuid4())
            for k in ("service_id", "denied_service_id", "operation_id", "create_operation_id")
        },
        "generation": 2,
        "create_verified": True,
        "release_verified": True,
        "completed": False,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"generation": 3},
        {"release_verified": False},
        {"create_verified": False},
        {"completed": True},
        {"dispatch_pending": True},
        {"git_writer_unresolved": True},
        {"service_id": "../other"},
        {"operation_id": 42},
    ],
)
def test_retained_scope_refuses_changed_or_unreconciled_checkpoint(journal, change):
    with pytest.raises(Rejected):
        retained_scope(journal | change)


def test_retained_scope_refuses_auxiliary_alias_and_accepts_original(journal):
    retained_scope(journal)
    with pytest.raises(Rejected, match="auxiliary"):
        retained_scope(journal | {"denied_service_id": journal["service_id"]})


@pytest.fixture
def obj():
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {
            "name": "sample",
            "namespace": "apps",
            "uid": "original",
            "resourceVersion": "10",
            "labels": {"service": "selected"},
        },
        "spec": {"replicas": 1},
    }


@pytest.mark.parametrize(
    "change",
    [
        {"uid": "recreated"},
        {"name": "different"},
        {"namespace": "shared"},
        {"deletionTimestamp": "now"},
        {"resourceVersion": ""},
    ],
)
def test_replaced_missing_or_terminating_object_is_never_selected(obj, change):
    obj["metadata"].update(change)
    with pytest.raises(Rejected, match="incarnation"):
        object_pin(obj, "Deployment", "sample", "apps", "original")


def test_missing_object_is_uncertainty_before_removal():
    with pytest.raises(Rejected, match="missing"):
        object_pin(None, "Deployment", "sample", "apps")


def test_delete_precondition_uses_fresh_version_and_fixed_uid(obj):
    selected = object_pin(obj, "Deployment", "sample", "apps")
    obj["metadata"]["resourceVersion"] = "11"
    obj["status"] = {"readyReplicas": 1}
    options = conditional_delete_options(obj, selected)
    assert options["preconditions"] == {"uid": "original", "resourceVersion": "11"}


@pytest.mark.parametrize("target", ["spec", "labels", "owner", "annotation", "finalizer", "uid"])
def test_delete_readback_refuses_changed_definition_or_incarnation(obj, target):
    pin = object_pin(obj, "Deployment", "sample", "apps")
    if target == "spec":
        obj["spec"]["replicas"] = 2
    elif target == "labels":
        obj["metadata"]["labels"]["service"] = "other"
    elif target == "owner":
        obj["metadata"]["ownerReferences"] = [{"uid": "other"}]
    elif target == "annotation":
        obj["metadata"]["annotations"] = {"another-controller": "true"}
    elif target == "finalizer":
        obj["metadata"]["finalizers"] = ["protect"]
    else:
        obj["metadata"]["uid"] = "new"
    with pytest.raises(Rejected):
        conditional_delete_options(obj, pin)


@pytest.fixture
def state():
    return {
        "version": 4,
        "serial": 12,
        "lineage": "lineage",
        "resources": [
            {
                "mode": "managed",
                "type": "aws_ecr_repository",
                "name": "service",
                "instances": [{"attributes": {"arn": "selected"}}],
            }
        ],
    }


@pytest.mark.parametrize("profile", list(STATE_ADDRESSES))
def test_exact_state_profile_scope_is_required(state, profile):
    state["resources"] = [
        {
            "mode": "managed",
            "type": a.split(".")[0],
            "name": a.split(".")[1],
            "instances": [{"attributes": {"id": a}}],
        }
        for a in STATE_ADDRESSES[profile]
    ]
    assert set(state_resources(state, profile)) == STATE_ADDRESSES[profile]
    state["resources"].append(
        {"mode": "managed", "type": "aws_vpc", "name": "shared", "instances": [{"attributes": {}}]}
    )
    with pytest.raises(Rejected, match="scope"):
        state_resources(state, profile)


@pytest.mark.parametrize(
    "change", ["duplicate", "deposed", "tainted", "module", "indexed", "empty", "missing_lineage"]
)
def test_ambiguous_or_incomplete_state_cannot_select_removal_targets(state, change):
    row = state["resources"][0]
    if change == "duplicate":
        state["resources"].append(deepcopy(row))
    elif change == "deposed":
        row["instances"][0]["deposed"] = "old"
    elif change == "tainted":
        row["instances"][0]["status"] = "tainted"
    elif change == "module":
        row["module"] = "module.shared"
    elif change == "indexed":
        row["instances"][0]["index_key"] = "other"
    elif change == "empty":
        row["instances"] = []
    else:
        state.pop("lineage")
    with pytest.raises(Rejected):
        state_resources(state, "service")


@pytest.mark.parametrize("change", ["untagged", "foreign_tag", "foreign_digest", "duplicate", "page"])
def test_unreconciled_or_partial_image_inventory_is_refused(change):
    digest = "sha256:" + "a" * 64
    response = {"imageDetails": [{"imageDigest": digest, "imageTags": ["build"]}]}
    assert image_inventory(response, {digest: ["build"]}) == {digest: ["build"]}
    if change == "untagged":
        response["imageDetails"][0].pop("imageTags")
    elif change == "foreign_tag":
        response["imageDetails"][0]["imageTags"].append("foreign")
    elif change == "foreign_digest":
        response["imageDetails"].append({"imageDigest": "sha256:" + "b" * 64})
    elif change == "duplicate":
        response["imageDetails"].append(response["imageDetails"][0])
    else:
        response["nextToken"] = "more"
    with pytest.raises(Rejected):
        image_inventory(response, {digest: ["build"]})


def test_same_named_repository_with_new_creation_time_is_refused(journal):
    sid = journal["service_id"]
    repo = {
        "repositoryName": "idp/services/" + sid,
        "repositoryArn": "selected",
        "createdAt": "original",
        "imageTagMutability": "IMMUTABLE",
        "encryptionConfiguration": {"encryptionType": "AES256"},
    }
    tags = [
        {"Key": k, "Value": v}
        for k, v in {"Project": "idp", "ServiceId": sid, "ManagedBy": "terraform"}.items()
    ]
    repository_pin(repo, tags, sid, "selected", "original")
    repo["createdAt"] = "recreated"
    with pytest.raises(Rejected, match="incarnation"):
        repository_pin(repo, tags, sid, "selected", "original")


@pytest.mark.parametrize("change", ["running", "missing", "foreign", "duplicate"])
def test_publication_inventory_requires_recorded_closed_trusted_runs(change):
    run = {
        "id": 1,
        "repository": {"id": 2},
        "head_repository": {"id": 2},
        "path": ".github/workflows/publish.yml",
        "status": "completed",
    }
    publication_runs([run], [1], "2")
    runs = [deepcopy(run)]
    if change == "running":
        runs[0]["status"] = "in_progress"
    elif change == "missing":
        runs = []
    elif change == "foreign":
        runs[0]["head_repository"]["id"] = 3
    else:
        runs.append(run)
    with pytest.raises(Rejected):
        publication_runs(runs, [1], "2")


@pytest.fixture
def rows(journal):
    return {
        "services": [
            {
                "id": journal["service_id"],
                "generation": 2,
                "desired_state": "present",
                "observed_health": "healthy",
            }
        ],
        "operations": [
            {
                "id": op,
                "service_id": journal["service_id"],
                "kind": kind,
                "state": "succeeded",
                "generation": gen,
                "result": {"status": "verified"},
            }
            for op, kind, gen in [
                (journal["create_operation_id"], "create", 1),
                (journal["operation_id"], "release", 2),
            ]
        ],
        **{
            t: []
            for t in (
                "delete_executions",
                "delete_actions",
                "delete_observations",
                "delete_notifications",
                "git_publications",
                "application_writes",
            )
        },
        "runner_selections": [
            {"operation_id": journal["create_operation_id"], "state": "provisioned", "job_uid": "original"}
        ],
    }


@pytest.mark.parametrize(
    "change", ["intent", "generation", "result", "extra_operation", "writer", "activation", "runner"]
)
def test_changed_catalog_boundary_blocks_preparation(journal, rows, change):
    prior = {"status": "verified"}
    catalog_boundary(rows, journal, prior)
    if change == "intent":
        rows["services"][0]["desired_state"] = "absent"
    elif change == "generation":
        rows["services"][0]["generation"] = 3
    elif change == "result":
        rows["operations"][-1]["result"] = {"status": "different"}
    elif change == "extra_operation":
        rows["operations"].append(rows["operations"][-1] | {"generation": 3})
    elif change == "writer":
        rows["application_writes"].append({"service_id": journal["service_id"], "state": "writing"})
    elif change == "activation":
        rows["delete_executions"] = [{"id": "activated"}]
    else:
        rows["runner_selections"][0]["job_uid"] = None
    with pytest.raises(Rejected):
        catalog_boundary(rows, journal, prior)


@pytest.mark.parametrize("seconds", [-6, 121])
def test_saved_selection_cannot_replace_fresh_resource_readbacks(seconds):
    now = datetime.now(UTC)
    with pytest.raises(Rejected, match="fresh_readback"):
        fresh_selection({"finished_at": (now - timedelta(seconds=seconds)).isoformat()}, now)
    fresh_selection({"finished_at": now.isoformat()}, now)


def test_preparation_guard_preserves_existing_evidence_before_any_cloud_read(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("aws_delete_prepare")
    report = tmp_path / "original.json"
    report.write_text(json.dumps({"success": False}))
    monkeypatch.setattr(module, "REPORT", report)
    with pytest.raises(Rejected, match="preserve_original"):
        module.guard()
    assert report.read_text() == '{"success": false}'


@pytest.fixture
def preparation(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("aws_delete_prepare")


def test_publication_inventory_follows_every_page(preparation, monkeypatch, tmp_path):
    def run(i):
        return {
            "id": i,
            "repository": {"id": "2"},
            "head_repository": {"id": "2"},
            "path": ".github/workflows/publish.yml",
            "status": "completed",
        }

    pages = [[run(i) for i in range(1, 101)], [run(101)]]
    calls = []
    monkeypatch.setattr(
        preparation.release.publisher,
        "api",
        lambda path: calls.append(path) or {"total_count": 101, "workflow_runs": pages[len(calls) - 1]},
    )
    (tmp_path / "deploy/ci").mkdir(parents=True)
    (tmp_path / "deploy/ci/trust.json").write_text('{"repository_id":"2"}')
    monkeypatch.setattr(preparation, "ROOT", tmp_path)
    assert preparation.closed_runs({"runs": [1, 101]}, tmp_path) == 101
    assert len(calls) == 2


def test_publication_pages_changing_during_inventory_are_uncertain(preparation, monkeypatch, tmp_path):
    calls = []

    def response(path):
        calls.append(path)
        return {"total_count": 101 if len(calls) == 1 else 102, "workflow_runs": [{}] * 100}

    monkeypatch.setattr(preparation.release.publisher, "api", response)
    with pytest.raises(Rejected, match="inventory_changed"):
        preparation.closed_runs({"runs": []}, tmp_path)


def test_unreconciled_operator_writer_blocks_before_any_state_or_aws_read(
    preparation, monkeypatch, tmp_path, journal
):
    (tmp_path / "process.json").write_text('{"status":"running","pid":123}')
    monkeypatch.setattr(preparation, "paths", lambda *_: (tmp_path, tmp_path))
    monkeypatch.setattr(
        preparation, "state_snapshot", lambda *_: pytest.fail("Must not read before writer reconciliation")
    )
    with pytest.raises(Rejected, match="writer_requires_reconciliation"):
        preparation.states(journal, tmp_path)
