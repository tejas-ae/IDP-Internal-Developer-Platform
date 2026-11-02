import copy
import hashlib
import json
from dataclasses import replace
from uuid import uuid4

import pytest
from conftest import ROOT

from platform_api.report_artifacts import ReportArtifacts
from platform_api.retained import RetainedBinding, RetainedUnavailable
from platform_core.report_artifacts import DIRECT_REPORTS, artifact_view


def operation_for(report, kind):
    return {
        "id": report["operation_id"],
        "service_id": report["service_id"],
        "generation": report["generation"],
        "workflow_run_id": report["workflow_run_id"],
        "workflow_id": "fixture-" + kind,
        "kind": kind,
        "state": "succeeded",
        "result": report["result_summary"],
    }


@pytest.fixture
def reports():
    values, descriptors = {}, {}
    for key, (path, _, _) in DIRECT_REPORTS.items():
        raw = (ROOT / path).read_bytes()
        values[key] = json.loads(raw)
        descriptors[key] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
        }
    return values, descriptors


@pytest.mark.parametrize("kind,count", [("create", 5), ("release", 12)])
def test_direct_success_has_only_its_actual_report(reports, kind, count):
    values, descriptors = reports
    operation = operation_for(values[kind + "_result"], kind)
    view = artifact_view(operation, values, descriptors, "b" * 40, layout="direct_success")
    assert len(view["records"]) == 1
    record = view["records"][0]
    assert record["id"] == kind + "_result" and record["parent_id"] is None
    assert record["checks"]["passed"] == record["checks"]["expected"] == count
    assert record["href"].endswith(DIRECT_REPORTS[kind + "_result"][0])
    assert record["association"] == "operation_identity"


@pytest.mark.parametrize(
    "marker", ["continuation", "identity_collision_recovery", "reconciliation_required", "failure_type"]
)
def test_direct_mode_cannot_hide_an_existing_recovery_chain(reports, marker):
    values, descriptors = reports
    values["create_result"][marker] = {}
    with pytest.raises(ValueError):
        artifact_view(
            operation_for(values["create_result"], "create"),
            values,
            descriptors,
            "b" * 40,
            layout="direct_success",
        )


@pytest.mark.parametrize(
    "change", ["fixture", "service", "create_id", "failed", "missing", "extra", "result", "run"]
)
def test_direct_bundle_rejects_mixed_or_unverified_records(reports, change):
    values, descriptors = copy.deepcopy(reports)
    operation = operation_for(values["release_result"], "release")
    if change == "fixture":
        values["create_result"]["fixture_id"] = "f" * 12
    elif change == "service":
        values["create_result"]["service_id"] = str(uuid4())
    elif change == "create_id":
        values["release_result"]["create_operation_id"] = str(uuid4())
    elif change == "failed":
        values["create_result"]["success"] = False
    elif change == "missing":
        values.pop("create_result")
    elif change == "extra":
        values["create_initial"] = values["create_result"]
    elif change == "result":
        operation["result"] = {**operation["result"], "image_digest": "sha256:" + "0" * 64}
    elif change == "run":
        operation["workflow_run_id"] = str(uuid4())
    with pytest.raises(ValueError):
        artifact_view(operation, values, descriptors, "b" * 40, layout="direct_success")


def test_default_layout_still_requires_original_failed_recovery_records(reports):
    values, descriptors = reports
    with pytest.raises(KeyError):
        artifact_view(operation_for(values["create_result"], "create"), values, descriptors, "b" * 40)


@pytest.mark.parametrize("kind,other", [("create", "release"), ("release", "create")])
def test_an_unselected_false_pass_invalidates_the_complete_bundle(reports, kind, other):
    values, descriptors = reports
    report = values[other + "_result"]
    report["checks"][next(iter(report["checks"]))] = False
    with pytest.raises(ValueError):
        artifact_view(
            operation_for(values[kind + "_result"], kind),
            values,
            descriptors,
            "b" * 40,
            layout="direct_success",
        )


@pytest.fixture
def bundle(reports, settings, tmp_path):
    values, descriptors = reports
    private = tmp_path / ".local"
    private.mkdir()
    selected = private / "binding.json"
    selected.write_text("{}")
    binding = RetainedBinding(
        replace(settings, root=tmp_path),
        ((selected, hashlib.sha256(selected.read_bytes()).hexdigest()),),
        1,
        "fixture",
    )
    operations = {}
    for kind in ["create", "release"]:
        operation = operation_for(values[kind + "_result"], kind)
        operations[operation["id"]] = {
            k: operation[k] for k in ["service_id", "generation", "kind", "workflow_id", "workflow_run_id"]
        }
    for key, (path, _, _) in DIRECT_REPORTS.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / path).read_bytes())
    manifest = {
        "schema": 2,
        "layout": "direct_success",
        "catalog_binding_sha256": binding.files[0][1],
        "repository_commit": "b" * 40,
        "reports": descriptors,
        "operations": operations,
    }
    path = private / "reports.json"
    path.write_text(json.dumps(manifest))
    return tmp_path, path, binding, values


def test_direct_manifest_reads_both_reports_without_historical_copies(bundle):
    root, path, binding, values = bundle
    reader = ReportArtifacts(root, str(path), binding)
    for kind in ["create", "release"]:
        assert len(reader.read(operation_for(values[kind + "_result"], kind))["records"]) == 1
    assert not (root / "evidence/service-releases").exists()


@pytest.mark.parametrize(
    "change",
    ["layout", "schema", "blob", "extra", "path_escape", "changed_other_report", "manifest", "binding"],
)
def test_direct_manifest_refuses_source_and_binding_drift(bundle, change):
    root, path, binding, values = bundle
    data = json.loads(path.read_text())
    if change in {"layout", "schema", "blob", "extra"}:
        if change == "layout":
            data["layout"] = "arbitrary"
        elif change == "schema":
            data["schema"] = 3
        elif change == "blob":
            data["reports"]["create_result"]["git_blob"] = "0" * 40
        else:
            data["reports"]["create_initial"] = data["reports"]["create_result"]
        path.write_text(json.dumps(data))
        with pytest.raises(RetainedUnavailable):
            ReportArtifacts(root, str(path), binding)
        return
    reader = ReportArtifacts(root, str(path), binding)
    if change == "path_escape":
        source = root / DIRECT_REPORTS["create_result"][0]
        outside = root / "outside.json"
        outside.write_bytes(source.read_bytes())
        source.unlink()
        source.symlink_to(outside)
    elif change == "changed_other_report":
        source = root / DIRECT_REPORTS["release_result"][0]
        source.write_bytes(source.read_bytes() + b"\n")
    elif change == "manifest":
        path.write_text(path.read_text() + "\n")
    else:
        binding.files[0][0].write_text('{"changed":true}')
    with pytest.raises(RetainedUnavailable):
        reader.read(operation_for(values["create_result"], "create"))
