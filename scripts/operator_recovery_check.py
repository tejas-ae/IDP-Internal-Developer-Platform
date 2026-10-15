"""Verify Terraform-managed service identity and a real failed-apply recovery fixture."""

import argparse
import hashlib
import json
import uuid
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_foundation import committed
from platform_core.operator_terraform import apply, environment, inputs, optional_aws, paths, plan, selected

REPORT = ROOT / "evidence/aws-foundations/operator-recovery-check.json"
JOURNAL = PRIVATE / "operator-recovery-check.json"


def require(report, name, condition):
    report["checks"][name] = bool(condition)
    if not condition:
        raise RuntimeError("unproven_" + name)


def snapshot():
    result = inputs("identity") | inputs("recovery")
    for name in ["scripts/operator_recovery_check.py", "tests/test_operator_terraform.py"]:
        result[name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    return result


def actual_identity(service_id):
    directory, _ = paths("identity", service_id)
    contract = json.loads(
        run(
            ["terraform", "-chdir=infra/runner-identity", "output", "-json", "contract"],
            env=environment(directory),
            name="operator-identity-output",
        )
    )
    role = aws(["iam", "get-role", "--role-name", contract["role_name"]], name="managed-runner-role")["Role"]
    boundary = role["PermissionsBoundary"]["PermissionsBoundaryArn"]
    policy = aws(["iam", "get-policy", "--policy-arn", boundary], name="managed-runner-boundary")["Policy"]
    document = aws(
        ["iam", "get-policy-version", "--policy-arn", boundary, "--version-id", policy["DefaultVersionId"]],
        name="managed-runner-boundary-document",
    )["PolicyVersion"]["Document"]
    access = aws(
        ["iam", "get-role-policy", "--role-name", role["RoleName"], "--policy-name", "ServiceAccess"],
        name="managed-runner-access",
    )["PolicyDocument"]
    attached = aws(
        ["iam", "list-attached-role-policies", "--role-name", role["RoleName"]],
        name="managed-runner-attached",
    )
    inline = aws(["iam", "list-role-policies", "--role-name", role["RoleName"]], name="managed-runner-inline")
    association = aws(
        [
            "eks",
            "list-pod-identity-associations",
            "--cluster-name",
            "idp-development",
            "--namespace",
            contract["namespace"],
            "--service-account",
            "terraform",
        ],
        name="managed-runner-association",
    )
    if association.get("nextToken") or len(association["associations"]) != 1:
        raise RuntimeError("managed_identity_association_inventory")
    detail = aws(
        [
            "eks",
            "describe-pod-identity-association",
            "--cluster-name",
            "idp-development",
            "--association-id",
            association["associations"][0]["associationId"],
        ],
        name="managed-runner-association-detail",
    )["association"]
    return {
        "actual_trust_matches_contract": role["AssumeRolePolicyDocument"]
        == json.loads(contract["trust_json"]),
        "actual_boundary_matches_contract": document == json.loads(contract["boundary_json"]),
        "actual_access_matches_contract": access == json.loads(contract["access_json"]),
        "no_unexpected_role_policies": not attached.get("IsTruncated")
        and not attached["AttachedPolicies"]
        and not inline.get("IsTruncated")
        and inline["PolicyNames"] == ["ServiceAccess"],
        "actual_association_binds_role_namespace_and_tags": detail["roleArn"] == role["Arn"]
        and detail["namespace"] == contract["namespace"]
        and detail["serviceAccount"] == "terraform"
        and detail.get("disableSessionTags") is False
        and detail.get("tags", {}).get("ServiceId") == service_id,
    }


def check():
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_existing_operator_experiment_before_another")
    checksums = snapshot()
    revision = committed(checksums)
    service_id = str(uuid.uuid4())
    journal = {"service_id": service_id, "completed": False}
    write_private(JOURNAL, journal)
    report = {
        "classification": "Real operator Terraform identity lifecycle and postcondition-failure recovery",
        "source_commit": revision,
        "input_checksums": checksums,
        "service_id": service_id,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "limits": [
            "This is operator execution, not a deliberately interrupted EKS Terraform Job.",
            "The controlled postcondition fails after resource creation with state retained; loss before a state write remains untested.",
            "Operator state histories are retained with private backups; shared infrastructure remains running.",
            "No application endpoint, release or complete service lifecycle is established.",
        ],
    }
    try:
        create = plan("identity", service_id, "create")
        require(
            report,
            "identity_plan_creates_only_four_resources",
            len(create["changes"]) == 4 and all(row["actions"] == ["create"] for row in create["changes"]),
        )
        created = apply("identity", service_id, create["plan_sha256"])
        report["identity_create"] = created
        require(
            report,
            "identity_apply_and_private_state_backup",
            created["success"]
            and created["after_state"]["backup_verified"]
            and created["after_state"]["tracked_resource_count"] == 4,
        )
        for name, condition in actual_identity(service_id).items():
            require(report, name, condition)
        unchanged = plan("identity", service_id, "create")
        require(
            report,
            "identity_replan_has_no_mutations",
            all(row["actions"] == ["no-op"] for row in unchanged["changes"]),
        )
        deleting = plan("identity", service_id, "delete")
        require(
            report,
            "identity_delete_plan_is_exact",
            all(row["actions"] == ["delete"] for row in deleting["changes"]),
        )
        removed = apply("identity", service_id, deleting["plan_sha256"])
        report["identity_delete"] = removed
        require(
            report,
            "identity_delete_preserves_empty_versioned_state",
            removed["success"]
            and removed["after_state"]["backup_verified"]
            and removed["after_state"]["tracked_resource_count"] == 0,
        )
        directory, _ = paths("identity", service_id)
        variables, _ = selected("identity", service_id)
        role = "idp-run-" + service_id.replace("-", "")
        require(
            report,
            "actual_role_and_boundary_absent",
            optional_aws(["iam", "get-role", "--role-name", role], "NoSuchEntity", directory) is None
            and optional_aws(
                [
                    "iam",
                    "get-policy",
                    "--policy-arn",
                    f"arn:aws:iam::{variables['account_id']}:policy/{role}-boundary",
                ],
                "NoSuchEntity",
                directory,
            )
            is None,
        )
        associations = aws(
            [
                "eks",
                "list-pod-identity-associations",
                "--cluster-name",
                "idp-development",
                "--namespace",
                role,
                "--service-account",
                "terraform",
            ],
            name="managed-runner-association-absence",
        )
        require(
            report,
            "actual_association_absent",
            not associations.get("nextToken") and not associations["associations"],
        )

        failing = plan("recovery", service_id, "create", True)
        failed = apply("recovery", service_id, failing["plan_sha256"])
        report["failed_apply"] = failed
        _, recovery = paths("recovery", service_id)
        failed_logs = [p.read_text() for p in recovery.glob("*/apply.log")]
        require(
            report,
            "deliberate_postcondition_is_actual_failure",
            not failed["success"]
            and failed["writer_stopped"]
            and failed["returncode"] == 1
            and any(
                "Deliberate recovery fixture postcondition failed after the AWS result." in value
                for value in failed_logs
            ),
        )
        require(
            report,
            "failed_apply_retains_resource_and_private_backup",
            failed["after_state"]["backup_verified"] and failed["after_state"]["tracked_resource_count"] == 1,
        )
        directory, _ = paths("recovery", service_id)
        args = ["ecr", "describe-repositories", "--repository-names", "idp-recovery/" + service_id]
        existing = optional_aws(args, "RepositoryNotFoundException", directory)
        require(
            report,
            "failed_apply_resource_really_exists",
            existing is not None and len(existing["repositories"]) == 1,
        )
        original = existing["repositories"][0]["repositoryArn"]
        repaired_plan = plan("recovery", service_id, "create", False)
        require(
            report,
            "fresh_recovery_plan_has_no_resource_mutation",
            repaired_plan["plan_sha256"] != failing["plan_sha256"]
            and all(row["actions"] == ["no-op"] for row in repaired_plan["changes"]),
        )
        repaired = apply("recovery", service_id, repaired_plan["plan_sha256"])
        report["recovered_apply"] = repaired
        require(
            report,
            "recovery_succeeds_and_keeps_resource_state",
            repaired["success"]
            and repaired["after_state"]["backup_verified"]
            and repaired["after_state"]["tracked_resource_count"] == 1,
        )
        current = optional_aws(args, "RepositoryNotFoundException", directory)
        require(
            report,
            "recovery_keeps_original_repository",
            current is not None and current["repositories"][0]["repositoryArn"] == original,
        )
        delete = plan("recovery", service_id, "delete")
        removed = apply("recovery", service_id, delete["plan_sha256"])
        report["recovery_delete"] = removed
        require(
            report,
            "fixture_destroy_and_private_empty_state",
            removed["success"]
            and removed["after_state"]["backup_verified"]
            and removed["after_state"]["tracked_resource_count"] == 0,
        )
        require(
            report,
            "actual_recovery_repository_absent",
            optional_aws(args, "RepositoryNotFoundException", directory) is None,
        )
        report["measurements"] = {
            name: report[name]["apply_seconds"]
            for name in [
                "identity_create",
                "identity_delete",
                "failed_apply",
                "recovered_apply",
                "recovery_delete",
            ]
        }
        report["manual_effort_minutes"] = None
        report["manual_baseline_available"] = False
        report["success"] = all(report["checks"].values())
        journal["completed"] = report["success"]
        write_private(JOURNAL, journal)
    except Exception as error:
        report["failure_type"] = type(error).__name__
        report["failure_step"] = str(error)
        report["reconciliation_required"] = True
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show(record=None):
    record = json.loads(REPORT.read_text()) if record is None else record
    return {
        key: record.get(key)
        for key in [
            "source_commit",
            "service_id",
            "started_at",
            "finished_at",
            "success",
            "measurements",
            "limits",
        ]
    } | {
        "passing_checks": f"{sum(v is True for v in record['checks'].values())}/20",
        "verification_groups": {
            "managed_identity": all(
                record["checks"].get(name) is True
                for name in [
                    "identity_plan_creates_only_four_resources",
                    "identity_apply_and_private_state_backup",
                    "actual_trust_matches_contract",
                    "actual_boundary_matches_contract",
                    "actual_access_matches_contract",
                    "no_unexpected_role_policies",
                    "actual_association_binds_role_namespace_and_tags",
                    "identity_replan_has_no_mutations",
                    "identity_delete_plan_is_exact",
                    "identity_delete_preserves_empty_versioned_state",
                    "actual_role_and_boundary_absent",
                    "actual_association_absent",
                ]
            ),
            "failed_resource_and_state_preserved": record["checks"].get(
                "failed_apply_retains_resource_and_private_backup", False
            ),
            "recovery_has_no_resource_mutation": record["checks"].get(
                "fresh_recovery_plan_has_no_resource_mutation", False
            ),
            "original_repository_preserved": record["checks"].get(
                "recovery_keeps_original_repository", False
            ),
            "fixture_repository_removed": record["checks"].get("actual_recovery_repository_absent", False),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show"])
    args = parser.parse_args()
    result = check() if args.command == "check" else show()
    print(
        json.dumps(
            result
            if args.command == "show"
            else {
                key: value
                for key, value in result.items()
                if key
                not in {
                    "input_checksums",
                    "identity_create",
                    "identity_delete",
                    "failed_apply",
                    "recovered_apply",
                    "recovery_delete",
                }
            },
            indent=2,
        )
    )
    if not result["success"]:
        raise SystemExit(1)
