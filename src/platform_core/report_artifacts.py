"""Small report summaries with explicit identity and digest relationships."""

import math
import re
from datetime import UTC, datetime

SOURCE_REPOSITORY = "https://github.com/tejas-ae/IDP-Internal-Developer-Platform"
REPORTS = {
    "create_initial": ("aws-create-check.json", "Initial create checkpoint", "checkpoint_stopped"),
    "create_retry": (
        "aws-create-recovery-check.json",
        "Create continuation checkpoint",
        "checkpoint_stopped",
    ),
    "create_readback": (
        "aws-create-identity-readback.json",
        "Earlier absence readback",
        "historical_readback",
    ),
    "create_result": ("aws-create-identity-recovery-check.json", "Recorded create verification", "verified"),
    "release_result": ("aws-release-check.json", "Recorded release verification", "verified"),
}
DIRECT_REPORTS = {
    "create_result": (
        "evidence/aws-rebuild/service-create/verification.json",
        "Recorded create verification",
        "verified",
    ),
    "release_result": (
        "evidence/aws-rebuild/service-release/verification.json",
        "Recorded release verification",
        "verified",
    ),
}


def require(value, message="Report correspondence unavailable"):
    if not value:
        raise ValueError(message)


def date(value):
    require(isinstance(value, str) and len(value) <= 40)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None)
    return value


def commit(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value))
    return value


def check_counts(report):
    checks = report["checks"]
    require(isinstance(checks, dict) and len(checks) <= 100 and all(type(v) is bool for v in checks.values()))
    expected = report.get("expected_checks", len(checks))
    require(type(expected) is int and len(checks) <= expected <= 100)
    if report["success"] is True:
        require(expected > 0 and len(checks) == expected and all(checks.values()))
    return {
        "passed": sum(checks.values()),
        "failed": sum(not v for v in checks.values()),
        "recorded": len(checks),
        "expected": expected,
        "missing": expected - len(checks),
    }


def unavailable_artifacts(operation):
    return {
        "operation_id": str(operation["id"]),
        "service_id": str(operation["service_id"]),
        "generation": operation["generation"],
        "observed_at": datetime.now(UTC),
        "coverage": "unavailable",
        "records": [],
    }


def artifact_view(operation, reports, descriptors, repository_commit, *, layout="recovery"):
    repository_commit = commit(repository_commit)
    require(layout in {"recovery", "direct_success"})
    if layout == "direct_success":
        require(set(reports) == set(descriptors) == set(DIRECT_REPORTS))
        create, release = reports["create_result"], reports["release_result"]
        require(create["success"] is True and release["success"] is True)
        require(type(create["generation"]) is int and type(release["generation"]) is int)
        require(create["generation"] == 1 and release["generation"] == 2)
        require(check_counts(create)["expected"] == 5 and check_counts(release)["expected"] == 12)
        require(create["fixture_id"] == release["fixture_id"])
        require(create["service_id"] == release["service_id"])
        require(create["operation_id"] == create["create_operation_id"] == release["create_operation_id"])
        require(
            not {"continuation", "identity_collision_recovery", "reconciliation_required", "failure_type"}
            & create.keys()
        )
    kind = operation["kind"]
    require(kind in {"create", "release"})
    anchor_id = kind + "_result"
    anchor = reports[anchor_id]
    require(anchor["success"] is True and operation["state"] == "succeeded")
    require(
        all(
            str(anchor[key]) == str(operation[target])
            for key, target in [
                ("operation_id", "id"),
                ("service_id", "service_id"),
                ("generation", "generation"),
                ("workflow_run_id", "workflow_run_id"),
            ]
        )
    )
    require(anchor["generation"] == (1 if kind == "create" else 2))
    fixture = anchor["fixture_id"]
    require(isinstance(fixture, str) and re.fullmatch(r"[a-f0-9]{12}", fixture))
    result = anchor["result_summary"]
    require(result["status"] == "verified" and result["environment"] == "aws")
    require(
        str(result["service_id"]) == str(operation["service_id"])
        and result["generation"] == operation["generation"]
    )
    require(result["source_commit"] == anchor["source_commit"])
    recorded_result = operation.get("result")
    require(isinstance(recorded_result, dict))
    require(
        all(
            result[key] == recorded_result.get(key) for key in ["source_commit", "git_commit", "image_digest"]
        )
    )
    selected = [anchor_id]
    if kind == "create" and layout == "recovery":
        initial, retry, readback = (reports[k] for k in ["create_initial", "create_retry", "create_readback"])
        require(all(report["fixture_id"] == fixture for report in [initial, retry, readback]))
        require(initial["success"] is False and retry["success"] is False and readback["success"] is True)
        require(initial["failure_type"] == "RuntimeError" and retry["failure_type"] == "TimeoutExpired")
        require(initial["reconciliation_required"] is True and retry["reconciliation_required"] is True)
        for report in [retry, anchor]:
            continuation = report["continuation"]
            require(continuation["original_failed_report"] == REPORTS["create_initial"][0])
            require(continuation["original_failed_report_sha256"] == descriptors["create_initial"]["sha256"])
            require(continuation["original_request_source_commit"] == initial["source_commit"])
            require(continuation["original_accepted_request_and_temporal_store_retained"] is True)
            require(continuation["workflow_previously_dispatched_or_reset"] is False)
        recovery = anchor["identity_collision_recovery"]
        require(recovery["original_failure_file"] == REPORTS["create_retry"][0])
        require(recovery["original_failure_sha256"] == descriptors["create_retry"]["sha256"])
        require(recovery["same_original_request_and_server_retained"] is True)
        require(recovery["no_workflow_previously_dispatched_or_reset"] is True)
        require(readback["failed_report_sha256"] == descriptors["create_retry"]["sha256"])
        require(str(readback["service_id"]) == str(operation["service_id"]))
        require(readback["source_commit"] == anchor["source_commit"] == retry["source_commit"])
        require(readback["checks"] == recovery["absence_checks"])
        selected = ["create_initial", "create_retry", "create_readback", anchor_id]
    elif kind == "release":
        require(anchor["recovery"]["workflow_run_id"] == operation["workflow_run_id"])
    records = []
    for key in selected:
        report = reports[key]
        counts = check_counts(report)
        require(counts["expected"] == (12 if key == "release_result" else 5))
        if layout == "direct_success":
            path, title, status = DIRECT_REPORTS[key]
        else:
            name, title, status = REPORTS[key]
            path = "evidence/service-releases/" + name
        parent = (
            "create_retry"
            if key == "create_readback"
            else anchor_id
            if key in {"create_initial", "create_retry"}
            else None
        )
        association = (
            "readback_digest"
            if key == "create_readback"
            else "linked_digest"
            if parent
            else "operation_identity"
        )
        started = date(report["started_at"]) if "started_at" in report else None
        finished = date(report["finished_at"]) if "finished_at" in report else None
        if started and finished:
            require(
                datetime.fromisoformat(started.replace("Z", "+00:00"))
                <= datetime.fromisoformat(finished.replace("Z", "+00:00"))
            )
        recorded = date(report["recorded_at"]) if key == "create_readback" else finished
        metrics = []
        if key == "release_result":
            seconds = report["recovery"].get("replacement_launch_through_original_result_seconds")
            require(type(seconds) in {float, int} and math.isfinite(seconds) and 0 <= seconds <= 2_678_400)
            metrics.append({"key": "replacement_to_result", "seconds": seconds, "samples": 1})
        records.append(
            {
                "id": key,
                "title": title,
                "status": status,
                "association": association,
                "parent_id": parent,
                "started_at": started,
                "finished_at": finished,
                "recorded_at": recorded,
                "checks": counts,
                "source_commit": commit(report["source_commit"]),
                "sha256": descriptors[key]["sha256"],
                "href": f"{SOURCE_REPOSITORY}/blob/{repository_commit}/{path}",
                "metrics": metrics,
            }
        )
    return {
        "operation_id": str(operation["id"]),
        "service_id": str(operation["service_id"]),
        "generation": operation["generation"],
        "observed_at": datetime.now(UTC),
        "coverage": "reviewed_reports",
        "layout": layout,
        "repository_commit": repository_commit,
        "records": records,
    }
