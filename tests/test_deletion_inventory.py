import importlib
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from platform_core.cloud_routing import application_network
from platform_core.deletion_inventory import (
    STATE_ADDRESSES,
    catalog_boundary,
    conditional_delete_options,
    fresh_selection,
    image_inventory,
    network_policy_pin,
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
        {"generation": 0},
        {"generation": True},
        {"generation": "3"},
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
    retained_scope(journal | {"generation": 12})
    with pytest.raises(Rejected, match="auxiliary"):
        retained_scope(journal | {"denied_service_id": journal["service_id"]})


def created_only(journal):
    """The journal of a service from the portal that was never released again."""
    kept = {k: v for k, v in journal.items() if k != "release_verified"}
    return kept | {"generation": 1, "operation_id": journal["create_operation_id"]}


def test_a_verified_creation_is_enough(journal):
    retained_scope(created_only(journal))
    for wrong in ({"create_verified": False}, {"operation_id": journal["operation_id"]}):
        with pytest.raises(Rejected):
            retained_scope(created_only(journal) | wrong)
    with pytest.raises(Rejected, match="prior_operations"):
        retained_scope(journal | {"operation_id": journal["create_operation_id"]})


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


def test_the_notes_of_a_controller_are_not_a_change(obj):
    """The load balancer controller renews its checkpoint while nobody touches anything."""
    obj["metadata"]["annotations"] = {
        "elbv2.k8s.aws/checkpoint": "first",
        "elbv2.k8s.aws/checkpoint-timestamp": "1798223474",
        "idp.local/owner": "platform",
    }
    pin = object_pin(obj, "Deployment", "sample", "apps")
    obj["metadata"]["annotations"] |= {
        "elbv2.k8s.aws/checkpoint": "second",
        "elbv2.k8s.aws/checkpoint-timestamp": "1798227074",
    }
    assert conditional_delete_options(obj, pin)["preconditions"]["uid"] == "original"
    obj["metadata"]["annotations"]["idp.local/owner"] = "somebody"
    with pytest.raises(Rejected, match="definition_changed"):
        conditional_delete_options(obj, pin)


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
        rows["delete_executions"] = [{"service_id": journal["service_id"]}]
    else:
        rows["runner_selections"][0]["job_uid"] = None
    with pytest.raises(Rejected):
        catalog_boundary(rows, journal, prior)


def asked(rows, journal, generation, state="accepted"):
    """The developer has requested the removal in the portal."""
    service = rows["services"][0]
    # The same three changes that catalog.accept_service_change makes.
    service |= {"generation": generation, "desired_state": "absent", "observed_health": "unknown"}
    request = {"id": str(uuid4()), "service_id": journal["service_id"], "kind": "delete", "state": state}
    rows["operations"].append(request | {"generation": generation, "result": None})


@pytest.mark.parametrize("requested", [False, True])
def test_a_service_from_the_portal_fits_before_and_after_the_request(journal, rows, requested):
    prior, journal = {"status": "verified"}, created_only(journal)
    del rows["operations"][-1]
    rows["services"][0]["generation"] = 1
    # Another service was removed earlier. That is no obstacle.
    rows["delete_executions"] = [{"service_id": str(uuid4())}]
    if requested:
        asked(rows, journal, 2)
    assert catalog_boundary(rows, journal, prior)["job_uid"] == "original"


def test_a_removal_that_already_runs_is_not_prepared_again(journal, rows):
    asked(rows, journal, 3)
    catalog_boundary(rows, journal, {"status": "verified"})
    rows["operations"][-1]["state"] = "running"
    with pytest.raises(Rejected, match="intent_changed"):
        catalog_boundary(rows, journal, {"status": "verified"})


def test_every_release_counts_and_a_closed_one_changes_nothing(journal, rows):
    """Generation 3 failed before it changed anything, 4 runs now, and 5 failed again."""
    result = {"status": "verified", "generation": 4}
    for n, state in ((3, "failed"), (4, "succeeded"), (5, "failed")):
        release = {"id": str(uuid4()), "service_id": journal["service_id"], "kind": "release"}
        outcome = result if n == 4 else {"status": "unchanged"}
        rows["operations"].append(release | {"generation": n, "state": state, "result": outcome})
    rows["services"][0]["generation"] = 5
    running = journal | {"operation_id": rows["operations"][3]["id"], "generation": 4}
    retained_scope(running)
    assert catalog_boundary(rows, running, result)["job_uid"] == "original"
    asked(rows, running, 6)
    assert catalog_boundary(rows, running, result)["job_uid"] == "original"
    # The records have to describe the version that runs, and every request has to be finished.
    with pytest.raises(Rejected, match="previous_result_changed"):
        catalog_boundary(rows, running | {"operation_id": journal["operation_id"], "generation": 2}, result)
    for change in ({"state": "running"}, {"state": "cancelled"}, {"kind": "delete"}, {"generation": 2}):
        changed = deepcopy(rows)
        changed["operations"][2] |= change
        with pytest.raises(Rejected, match="operations_changed"):
            catalog_boundary(changed, running, result)


def test_the_image_of_a_closed_release_is_known_by_its_build():
    """Generation 3 was closed after its build 78 had pushed an image. The catalog bound that build to it."""
    ours, left = "sha256:" + "1" * 64, "sha256:" + "2" * 64
    verified, closed = {ours: ["g2-" + "a" * 12 + "-r77-a1"]}, {(3, "78")}

    def inventory(*tags, known=closed):
        images = [{"imageDigest": ours, "imageTags": verified[ours]}]
        images += [{"imageDigest": left, "imageTags": list(tags)}] if tags else []
        return image_inventory({"imageDetails": images}, verified, known)

    tag = "g3-" + "b" * 12 + "-r78-a1"
    assert inventory() == verified and inventory(tag) == verified | {left: [tag]}
    for unknown in (("latest",), (tag, "latest"), (tag.replace("r78", "r79"),), (tag.replace("g3", "g4"),)):
        with pytest.raises(Rejected, match="unreconciled_images"):
            inventory(*unknown)
    with pytest.raises(Rejected, match="unreconciled_images"):
        inventory(tag, known=frozenset())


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


def test_only_the_first_service_has_a_second_repository(preparation, monkeypatch, tmp_path, journal):
    read = []

    def snapshot(backend, directory, label):
        read.append((label, backend["key"]))
        (directory / (label + ".tfstate")).write_text("{}")
        return {"state_present": True, "backup_verified": True}

    monkeypatch.setattr(preparation, "paths", lambda *_: (tmp_path, tmp_path))
    monkeypatch.setattr(preparation, "selected", lambda profile, sid: ({}, {"key": sid, "bucket": "b"}))
    monkeypatch.setattr(preparation, "state_snapshot", snapshot)
    monkeypatch.setattr(preparation, "state_resources", lambda state, label: {})
    monkeypatch.setattr(preparation, "aws", lambda *_, **__: {})
    four = {"service", "publisher", "identity", "routing"}
    assert set(preparation.states(journal, tmp_path, auxiliary=False)[1]) == four
    assert {sid for _, sid in read} == {journal["service_id"]}
    assert set(preparation.states(journal, tmp_path)[1]) == four | {"auxiliary"}
    assert ("auxiliary", journal["denied_service_id"]) in read


def test_each_service_from_the_portal_has_its_own_journal_and_preparation(
    preparation, monkeypatch, tmp_path, journal
):
    monkeypatch.setattr(preparation, "PRIVATE", tmp_path)
    service = journal["service_id"]
    for wrong in (service, "../" + service, service.upper()):
        with pytest.raises((Rejected, ValueError)):
            preparation.saved_preparation(wrong)
    folder = tmp_path / "services" / service
    folder.mkdir(parents=True)
    (folder / "journal.json").write_text(json.dumps(journal))
    with pytest.raises(Rejected, match="run_the_removal_preparation_first"):
        preparation.saved_preparation(service)
    (folder / "removal-preparation.json").write_text(json.dumps({"directory": str(folder / "second")}))
    assert preparation.saved_preparation(service) == (journal, folder / "second")


def test_the_newest_inventory_of_the_first_service_counts(preparation, monkeypatch, tmp_path, journal):
    monkeypatch.setattr(preparation.release, "JOURNAL", tmp_path / "service.json")
    (tmp_path / "service.json").write_text(json.dumps(journal))
    for name in ("JOURNAL", "RECOVERY_JOURNAL", "FRESH_JOURNAL"):
        record = tmp_path / (name + "-record.json")
        monkeypatch.setattr(preparation, name, record)
        record.write_text(json.dumps({"directory": "/" + name}))
        assert preparation.saved_preparation() == (journal, Path("/" + name))
    assert preparation.numbered(tmp_path, "kept").name == "kept-1"
    (tmp_path / "kept-1").mkdir()
    assert preparation.numbered(tmp_path, "kept").name == "kept-2"


@pytest.fixture
def network_policy(journal):
    expected = application_network(journal["service_id"], {"public_subnet_cidrs": ["192.0.2.0/24"]})
    current = deepcopy(expected)
    current["metadata"].update(uid="original-network", resourceVersion="11")
    current["spec"].pop("egress")
    return current, expected


def test_network_pin_accepts_the_real_manifest_owner_selector_and_omitted_empty_rules(network_policy):
    current, expected = network_policy
    assert "idp.local/service-id" not in current["metadata"]["labels"]
    assert network_policy_pin(current, expected)["uid"] == "original-network"


@pytest.mark.parametrize("change", ["owner", "selector", "ingress", "policy_types", "extra_spec"])
def test_network_pin_refuses_changed_authority_or_traffic(network_policy, change):
    current, expected = network_policy
    if change == "owner":
        current["metadata"]["labels"]["idp.local/owner"] = "other"
    elif change == "selector":
        current["spec"]["podSelector"]["matchLabels"]["idp.local/service-id"] = "other"
    elif change == "ingress":
        current["spec"]["ingress"] = [{}]
    elif change == "policy_types":
        current["spec"]["policyTypes"] = ["Ingress"]
    else:
        current["spec"]["unknown"] = "extra"
    with pytest.raises(Rejected, match="network_owner_or_spec"):
        network_policy_pin(current, expected)


@pytest.mark.parametrize("change", ["effects", "advanced", "scope", "new_report", "trace"])
def test_fresh_reobservation_refuses_unrelated_or_advanced_failed_attempts(
    preparation, monkeypatch, tmp_path, journal, change
):
    journal["fixture"] = "fixture"
    paths = {
        name: tmp_path / (name + ".json")
        for name in ["REPORT", "JOURNAL", "RECOVERY_REPORT", "RECOVERY_JOURNAL"]
    }
    for name, path in paths.items():
        monkeypatch.setattr(preparation, name, path)
    release_journal = tmp_path / "release.json"
    release_journal.write_text(json.dumps(journal))
    release_report = tmp_path / "release-report.json"
    release_report.write_text('{"success":true}')
    monkeypatch.setattr(preparation.release, "JOURNAL", release_journal)
    monkeypatch.setattr(preparation.release, "RELEASE_REPORT", release_report)
    failed = {
        "success": False,
        "failure_type": "Rejected",
        "checks": dict.fromkeys(preparation.INITIAL_CHECKS, True),
        "deletion_request_created": False,
        "external_removal_performed": False,
        "publisher_fenced": False,
        "source_commit": "a" * 40,
        "service_id": journal["service_id"],
        "previous_operation_id": journal["operation_id"],
    }
    paths["REPORT"].write_text(json.dumps(failed))
    paths["JOURNAL"].write_text(
        json.dumps({"fixture_id": "fixture", "source_commit": "a" * 40, "directory": str(tmp_path)})
    )
    trace = tmp_path / "failure.log"
    trace.write_text("Rejected: delete_preparation_network_owner\n")
    assert preparation.guard(True) == journal
    if change == "effects":
        failed["publisher_fenced"] = True
    elif change == "advanced":
        failed["checks"]["later"] = True
    elif change == "scope":
        failed["service_id"] = str(uuid4())
    elif change == "new_report":
        paths["RECOVERY_REPORT"].write_text("{}")
    else:
        trace.write_text("Rejected: some_other_refusal\n")
    paths["REPORT"].write_text(json.dumps(failed))
    with pytest.raises(Rejected):
        preparation.guard(True)
