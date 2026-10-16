"""Display selected recorded AWS evidence without connection details or a fresh run."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def count(checks):
    return str(sum(value is True for value in checks.values())) + "/" + str(len(checks))


def summary(report, repository):
    completion = report.get("workflow_completion", {})
    result = completion.get("result", {})
    delivery = report.get("aws_delivery", {})
    public = delivery.get("public_routing", report.get("public_routing", {}))
    return {
        "classification": report["classification"],
        "source_commit": report["source_commit"],
        "fixture_id": report["fixture_id"],
        "service_id": report["service_id"],
        "operation_id": report["operation_id"],
        "workflow_run_id": completion.get("workflow_run_id"),
        "started_at": report["started_at"],
        "finished_at": report["finished_at"],
        "result_summary": {
            key: result[key]
            for key in [
                "status",
                "environment",
                "service_id",
                "generation",
                "source_commit",
                "image_digest",
                "git_commit",
                "application_write_id",
                "deployment_observation_id",
            ]
            if key in result
        },
        "repository_terraform_seconds": repository.get("terraform_create_seconds"),
        "accepted_to_repository_recorded_seconds": repository.get("accepted_to_repository_recorded_seconds"),
        "accepted_to_result_seconds": completion.get("accepted_to_result_seconds"),
        "verification_through_history_audit_seconds": completion.get(
            "proof_start_to_workflow_result_seconds"
        ),
        "verification_history_audit_boundary": "Fresh verification start through notification, original result, history export/replay and final catalog readback.",
        "original_run_retained_after_configuration_recovery": report.get("continuation", {}).get(
            "original_workflow_id_and_run_retained", False
        ),
        "original_v1_history_replays": completion.get("original_v1_history_replays", False),
        "recovery_checkpoints_retained": bool(
            report.get("original_failure_file")
            and report.get("publication_checkpoint_file")
            and report.get("cleanup_reconciliation")
        ),
        "grouped_checks": count(report["checks"]),
        "aws_checks": count(delivery.get("checks", {})),
        "public_route_checks": count(public.get("checks", {})),
        "limits": report["limits"],
        "success": report["success"] and len(report["checks"]) == 9 and all(report["checks"].values()),
    }


if __name__ == "__main__":
    directory = ROOT / "evidence/continuous-delivery"
    report = json.loads((directory / "aws-completion-check.json").read_text())
    repository = json.loads((directory / "aws-completion-repository-interval.json").read_text())
    result = summary(report, repository)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["success"] else 1)
