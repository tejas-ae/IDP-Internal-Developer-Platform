"""Print sanitized operator checkpoints for the project's state bucket."""

import argparse
import json

from platform_core import cloud_bootstrap

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=("plan", "show-plan", "apply", "status", "state-report", "budget"))
parser.add_argument("--plan-sha256")
args = parser.parse_args()
if args.command == "show-plan":
    result = json.loads((cloud_bootstrap.PRIVATE / "plan-record.json").read_text())
elif args.command == "state-report":
    report = json.loads((cloud_bootstrap.EVIDENCE / "live-state-check.json").read_text())
    selected = (
        "live_storage_configuration",
        "same_state_contender_rejected",
        "other_service_state_denied",
        "shared_foundation_state_denied",
        "own_state_deletion_denied",
        "independent_state_finishes_while_first_is_held",
        "fixture_versions_and_delete_markers_removed",
    )
    result = {
        "checkpoint": "Recorded live experiment; inspect its timestamp and source",
        "source_commit": report["source_commit"],
        "finished_at": report["finished_at"],
        "fixture_service_ids": report["fixture_service_ids"],
        "success": report["success"],
        "checks": {key: report["checks"].get(key) for key in selected},
        "runner_roles_verified": report["runner_roles_verified"],
    }
elif args.command == "apply":
    if not args.plan_sha256:
        parser.error("apply requires the exact --plan-sha256 from the reviewed plan")
    result = cloud_bootstrap.apply(args.plan_sha256)
else:
    result = getattr(cloud_bootstrap, {"budget": "ensure_budget"}.get(args.command, args.command))()
if args.command in ("plan", "show-plan"):
    result = {
        key: result[key]
        for key in (
            "planned_at",
            "review_before",
            "source_commit",
            "plan_sha256",
            "create_count",
            "update_count",
            "delete_count",
            "provider_account_guard_passed",
            "apply_performed",
        )
    }
    result["checkpoint"] = "Recorded planning event, before apply"
print(json.dumps(result, indent=2))
