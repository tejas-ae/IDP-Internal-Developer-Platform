"""Existing published report fixtures are copied; retained evidence is never edited."""

import copy
import hashlib
import json
from dataclasses import replace
from uuid import uuid4

import pytest
from conftest import OUTSIDER, READER, ROOT

from platform_api.report_artifacts import ReportArtifacts
from platform_api.retained import RetainedBinding, RetainedUnavailable
from platform_core.report_artifacts import REPORTS, artifact_view, check_counts


@pytest.fixture
def reports_fixture():
    reports, descriptors = {}, {}
    for key, (name, _, _) in REPORTS.items():
        raw = (ROOT / "evidence/service-releases" / name).read_bytes()
        reports[key] = json.loads(raw)
        descriptors[key] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(
                b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False
            ).hexdigest(),
        }
    return reports, descriptors


def operation_for(reports, kind="create"):
    report = reports[kind + "_result"]
    return {
        "id": report["operation_id"],
        "service_id": report["service_id"],
        "generation": report["generation"],
        "workflow_run_id": report["workflow_run_id"],
        "workflow_id": f"service-{report['service_id']}-generation-{report['generation']}",
        "kind": kind,
        "state": "succeeded",
        "result": report["result_summary"],
    }


def test_original_create_keeps_both_failures_and_readback_with_distinct_associations(reports_fixture):
    reports, descriptors = reports_fixture
    view = artifact_view(operation_for(reports), reports, descriptors, "b" * 40)
    assert [r["id"] for r in view["records"]] == [
        "create_initial",
        "create_retry",
        "create_readback",
        "create_result",
    ]
    assert [r["association"] for r in view["records"]] == [
        "linked_digest",
        "linked_digest",
        "readback_digest",
        "operation_identity",
    ]
    assert view["records"][0]["checks"] == {
        "passed": 0,
        "failed": 0,
        "recorded": 0,
        "expected": 5,
        "missing": 5,
    }
    assert view["records"][2]["status"] == "historical_readback"
    assert view["records"][2]["started_at"] is None
    assert all("/blob/" + "b" * 40 in r["href"] for r in view["records"])


def test_original_release_has_only_its_own_report_and_single_recovery_sample(reports_fixture):
    reports, descriptors = reports_fixture
    view = artifact_view(operation_for(reports, "release"), reports, descriptors, "b" * 40)
    assert [r["id"] for r in view["records"]] == ["release_result"]
    record = view["records"][0]
    assert record["checks"]["passed"] == record["checks"]["expected"] == 12
    assert record["metrics"] == [
        {
            "key": "replacement_to_result",
            "samples": 1,
            "seconds": reports["release_result"]["recovery"][
                "replacement_launch_through_original_result_seconds"
            ],
        }
    ]


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", str(uuid4())),
        ("service_id", str(uuid4())),
        ("generation", 3),
        ("workflow_run_id", str(uuid4())),
        ("state", "accepted"),
    ],
    ids=["operation", "service", "generation", "workflow-run", "state"],
)
def test_refuses_other_operation_or_outcome(reports_fixture, field, value):
    reports, descriptors = reports_fixture
    operation = operation_for(reports)
    operation[field] = value
    with pytest.raises(ValueError):
        artifact_view(operation, reports, descriptors, "b" * 40)


@pytest.mark.parametrize(
    "broken",
    [
        "initial_digest",
        "retry_digest",
        "readback_digest",
        "readback_service",
        "fixture",
        "reset",
        "result",
        "false_pass",
        "counts",
        "missing_failure",
    ],
)
def test_refuses_broken_association_or_cherry_picked_success(reports_fixture, broken):
    original, descriptors = reports_fixture
    reports = copy.deepcopy(original)
    operation = operation_for(original)
    if broken == "initial_digest":
        reports["create_result"]["continuation"]["original_failed_report_sha256"] = "0" * 64
    elif broken == "retry_digest":
        reports["create_result"]["identity_collision_recovery"]["original_failure_sha256"] = "0" * 64
    elif broken == "readback_digest":
        reports["create_readback"]["failed_report_sha256"] = "0" * 64
    elif broken == "readback_service":
        reports["create_readback"]["service_id"] = str(uuid4())
    elif broken == "fixture":
        reports["create_retry"]["fixture_id"] = "f" * 12
    elif broken == "reset":
        reports["create_result"]["continuation"]["workflow_previously_dispatched_or_reset"] = True
    elif broken == "result":
        reports["create_result"]["result_summary"] = {
            **reports["create_result"]["result_summary"],
            "image_digest": "sha256:" + "0" * 64,
        }
    elif broken == "false_pass":
        reports["create_initial"]["success"] = True
    elif broken == "counts":
        reports["create_initial"]["expected_checks"] = 0
    elif broken == "missing_failure":
        reports.pop("create_initial")
    with pytest.raises((ValueError, KeyError)):
        artifact_view(operation, reports, descriptors, "b" * 40)


def test_summary_does_not_reflect_private_fields_or_arbitrary_prose(reports_fixture):
    reports, descriptors = reports_fixture
    for report in reports.values():
        report.update(secret="private-token", limits=["private-token"], classification="private-token")
        report["result"] = {"credential": "private-token"}
    view = artifact_view(operation_for(reports), reports, descriptors, "b" * 40)
    assert "private-token" not in str(view)
    assert all(
        not {"result", "input_checksums", "checks_raw", "limits", "classification", "secret"} & r.keys()
        for r in view["records"]
    )


@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), -1, True, "15"])
def test_release_metric_refuses_non_measurements(reports_fixture, seconds):
    reports, descriptors = reports_fixture
    reports["release_result"]["recovery"]["replacement_launch_through_original_result_seconds"] = seconds
    with pytest.raises(ValueError):
        artifact_view(operation_for(reports, "release"), reports, descriptors, "b" * 40)


@pytest.mark.parametrize(
    "checks,expected,success",
    [({"x": "true"}, 1, False), ({"x": 1}, 1, False), ({"x": True}, 101, True), ({}, 0, True)],
)
def test_counts_do_not_coerce_success_or_invent_missing_results(checks, expected, success):
    with pytest.raises(ValueError):
        check_counts({"checks": checks, "expected_checks": expected, "success": success})


@pytest.fixture
def bundle(reports_fixture, settings, tmp_path):
    reports, descriptors = reports_fixture
    private = tmp_path / ".local"
    private.mkdir()
    binding_file = private / "binding.json"
    binding_file.write_text("{}")
    binding = RetainedBinding(
        replace(settings, root=tmp_path),
        ((binding_file, hashlib.sha256(binding_file.read_bytes()).hexdigest()),),
        1,
        "fixture",
    )
    folder = tmp_path / "evidence/service-releases"
    folder.mkdir(parents=True)
    for _, (name, _, _) in REPORTS.items():
        (folder / name).write_bytes((ROOT / "evidence/service-releases" / name).read_bytes())
    operation = operation_for(reports)
    manifest = {
        "schema": 1,
        "catalog_binding_sha256": binding.files[0][1],
        "repository_commit": "b" * 40,
        "reports": descriptors,
        "operations": {
            operation["id"]: {
                k: operation[k]
                for k in ["service_id", "generation", "kind", "workflow_id", "workflow_run_id"]
            }
        },
    }
    path = private / "reports.json"
    path.write_text(json.dumps(manifest))
    return ReportArtifacts(tmp_path, str(path), binding), operation, path


def test_manifest_pins_complete_bundle_and_explicit_missing_coverage(bundle):
    reader, operation, _ = bundle
    assert len(reader.read(operation)["records"]) == 4
    assert reader.read({**operation, "id": str(uuid4())})["coverage"] == "unavailable"
    path = reader.root / "evidence/service-releases/aws-create-check.json"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(RetainedUnavailable):
        reader.read(operation)


@pytest.mark.parametrize("change", ["manifest", "binding", "run", "blob", "escape"])
def test_bundle_refuses_changed_selection_or_source(bundle, change, tmp_path):
    reader, operation, path = bundle
    if change == "manifest":
        path.write_text(path.read_text() + "\n")
    elif change == "binding":
        reader.binding.files[0][0].write_text('{"changed":true}')
    elif change == "run":
        operation["workflow_run_id"] = str(uuid4())
    elif change == "blob":
        reader.descriptors["create_initial"]["git_blob"] = "0" * 40
    elif change == "escape":
        source = tmp_path / "evidence/service-releases/aws-create-check.json"
        outside = tmp_path / "outside.json"
        outside.write_bytes(source.read_bytes())
        source.unlink()
        source.symlink_to(outside)
    with pytest.raises(RetainedUnavailable):
        reader.read(operation)


@pytest.mark.integration
def test_artifact_read_requires_membership_and_has_no_write_route(client, headers, token):
    accepted = client.post(
        "/v1/services", headers=headers, json={"name": "artifact-" + uuid4().hex[:12], "team": "demo-team"}
    ).json()
    path = "/v1/operations/" + accepted["operation_id"] + "/artifacts"
    assert client.get(path, headers=headers).json()["coverage"] == "unavailable"
    assert client.get(path, headers={"Authorization": "Bearer " + token(sub=READER)}).status_code == 200
    assert client.get(path, headers={"Authorization": "Bearer " + token(sub=OUTSIDER)}).status_code == 404
    assert (
        client.get(path, headers={"Authorization": "Bearer " + token(scope="platform:write")}).status_code
        == 403
    )
    assert client.get(path).status_code == 401
    assert client.post(path, headers=headers, json={}).status_code == 405
