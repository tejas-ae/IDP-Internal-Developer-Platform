"""Prepare an operator foundation plan while keeping identity and connection data private."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, run, write_private

SINGLE_RESOURCES = {
    "aws_vpc.main",
    "aws_default_security_group.closed",
    "aws_internet_gateway.main",
    "aws_route_table.public",
    "aws_route.public_internet",
    "aws_eip.nat",
    "aws_nat_gateway.main",
    "aws_vpc_endpoint.s3",
    "aws_iam_role.cluster",
    "aws_iam_role_policy_attachment.cluster",
    "aws_iam_role.node",
    "aws_cloudwatch_log_group.cluster",
    "aws_eks_cluster.main",
    "aws_eks_access_entry.operator",
    "aws_eks_access_policy_association.operator",
    "aws_launch_template.node",
    "aws_eks_node_group.main",
    "aws_security_group.control_plane",
    "aws_security_group.node",
    "aws_vpc_security_group_ingress_rule.control_plane_from_node",
    "aws_vpc_security_group_ingress_rule.node_self",
    "aws_vpc_security_group_egress_rule.node_self",
    "aws_vpc_security_group_egress_rule.node_https",
    "aws_eks_addon.pod_identity",
    "aws_eks_addon.cni",
    "aws_eks_addon.proxy",
}


def expected_addresses() -> set[str]:
    addresses = set(SINGLE_RESOURCES)
    for resource in (
        "aws_subnet.public",
        "aws_subnet.private",
        "aws_route_table_association.public",
        "aws_route_table.private",
        "aws_route.private_egress",
        "aws_route_table_association.private",
    ):
        addresses.update(f'{resource}["{zone}"]' for zone in ("use1-az1", "use1-az2"))
    for resource in ("aws_iam_role.addon", "aws_iam_role_policy_attachment.addon"):
        addresses.update(f'{resource}["{name}"]' for name in ("cni", "storage"))
    addresses.update(
        f'aws_iam_role_policy_attachment.node["{policy}"]'
        for policy in ("AmazonEKSWorkerNodePolicy", "AmazonEC2ContainerRegistryPullOnly")
    )
    for resource in (
        "aws_vpc_security_group_egress_rule.control_plane_to_node",
        "aws_vpc_security_group_ingress_rule.node_from_control_plane",
    ):
        addresses.update(f'{resource}["{port}"]' for port in ("443", "10250"))
    addresses.update(
        f'aws_vpc_security_group_egress_rule.node_dns["{protocol}"]' for protocol in ("tcp", "udp")
    )
    return addresses


def validate_scope(changes: list[dict]) -> None:
    expected = expected_addresses()
    if {item["address"] for item in changes} != expected or len(changes) != len(expected):
        raise ValueError("The initial foundation plan must contain exactly the reviewed resource addresses.")
    if any(item["actions"] not in (["create"], ["no-op"]) for item in changes):
        raise ValueError("Initial foundation review does not accept updates, replacement or deletion.")


def validate_inputs(selected: dict) -> None:
    if (
        selected["region"] != "us-east-1"
        or selected["vpc_cidr"] != "10.42.0.0/16"
        or selected["zone_ids"] != ["use1-az1", "use1-az2"]
        or selected["kubernetes_version"] != "1.36"
        or selected["system_addons_enabled"] is not False
    ):
        raise ValueError(
            "Use the reviewed initial network/cluster profile; later addon activation needs its own plan."
        )
    prefix = f"arn:aws:iam::{selected['account_id']}:"
    principal = selected["operator_principal_arn"]
    if not principal.startswith((prefix + "user/", prefix + "role/")) or "*" in principal:
        raise ValueError("The operator must be a non-root IAM principal in the expected account.")
    if len(selected["operator_cidrs"]) != 1:
        raise ValueError("The initial profile allows only the current operator's exact public IPv4 address.")
    network = ipaddress.ip_network(selected["operator_cidrs"][0], strict=True)
    if network.version != 4 or network.prefixlen != 32 or not network.network_address.is_global:
        raise ValueError("Operator API access requires a global IPv4 /32, not a broad or private network.")


def validate_backend(backend: dict, selected: dict) -> None:
    expected = {
        "bucket": selected["state_bucket_name"],
        "region": "us-east-1",
        "key": "foundation/development/terraform.tfstate",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": "workspace-discovery/foundation/development",
        "allowed_account_ids": [selected["account_id"]],
    }
    if backend != expected:
        raise ValueError("Use the exact protected foundation state destination and locking settings.")


def validate_selection(
    record: dict,
    *,
    checksum: str,
    inputs_hash: str,
    backend_hash: str,
    checksums: dict,
    account: str,
    principal: str,
    principal_id: str,
    now: datetime,
) -> None:
    validate_scope(record["changes"])
    planned = datetime.fromisoformat(record["planned_at"])
    if planned.tzinfo is None or not timedelta(seconds=-5) <= now - planned <= timedelta(minutes=30):
        raise ValueError("This foundation plan is expired or has an invalid timestamp; plan again.")
    if record["plan_sha256"] != checksum:
        raise ValueError("The selected saved plan bytes do not match.")
    if record["private_inputs_sha256"] != inputs_hash or record["backend_sha256"] != backend_hash:
        raise ValueError("Private inputs or state destination changed; plan again.")
    if record["input_checksums"] != checksums:
        raise ValueError("The reviewed foundation source changed; plan again.")
    if (
        record["account_id"] != account
        or record["operator_principal_arn"] != principal
        or record["operator_principal_id"] != principal_id
        or record["region"] != "us-east-1"
    ):
        raise ValueError("The plan belongs to a different operator or account.")


def public_record(record: dict) -> dict:
    return {
        key: value
        for key, value in record.items()
        if key
        not in {
            "account_id",
            "operator_principal_arn",
            "operator_principal_id",
            "private_inputs_sha256",
            "backend_sha256",
        }
    }


def current_public_cidr() -> str:
    text = run(
        [
            "curl",
            "--ipv4",
            "--fail",
            "--silent",
            "--show-error",
            "--max-time",
            "15",
            "https://checkip.amazonaws.com",
        ],
        name="foundation-operator-address",
    ).strip()
    if len(text) > 64:
        raise RuntimeError("The operator address response is invalid.")
    address = ipaddress.ip_address(text)
    if address.version != 4 or not address.is_global:
        raise RuntimeError(
            "Could not observe the current public IPv4 address; do not widen the API allowlist."
        )
    return str(address) + "/32"


def inputs() -> dict[str, str]:
    paths = [
        path
        for folder in (ROOT / "infra/foundation", ROOT / "infra/modules/state-access")
        for path in folder.rglob("*")
        if path.is_file() and ".terraform" not in path.parts and path.name.endswith((".tf", ".hcl"))
    ]
    paths.extend(
        ROOT / path
        for path in (
            "src/platform_core/cloud_foundation.py",
            "src/platform_core/cloud_bootstrap.py",
            "scripts/cloud_foundation.py",
            "deploy/aws/system-network.json",
            "infra/bootstrap/outputs.tf",
        )
    )
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)
    }


def committed(snapshot: dict[str, str]) -> str:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for path, checksum in snapshot.items():
        if (
            hashlib.sha256(
                subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT)
            ).hexdigest()
            != checksum
        ):
            raise RuntimeError("Commit the reviewed foundation inputs before collecting a plan.")
    return revision


def prepare() -> dict:
    selected = config()
    current = identity(selected["account_id"])
    prereqs = json.loads((ROOT / "evidence/aws-foundations/preflight.json").read_text())
    observed = datetime.fromisoformat(prereqs["observed_at"])
    if not prereqs["success"] or not timedelta(0) <= datetime.now(UTC) - observed <= timedelta(hours=24):
        raise RuntimeError("Refresh the read-only prerequisites before preparing a foundation plan.")
    backend = json.loads(
        run(
            [
                "terraform",
                "-chdir=infra/bootstrap",
                "output",
                "-json",
                "foundation_backend",
            ],
            name="foundation-backend-output",
        )
    )
    validate_backend(backend, selected)
    variables = selected | {
        "vpc_cidr": "10.42.0.0/16",
        "zone_ids": ["use1-az1", "use1-az2"],
        "operator_principal_arn": current["Arn"],
        "operator_cidrs": [current_public_cidr()],
        "kubernetes_version": "1.36",
        "node_ami_release": prereqs["node_ami_release"],
        "addon_versions": prereqs["addon_versions"],
        "system_addons_enabled": False,
    }
    validate_inputs(variables)
    write_private(PRIVATE / "foundation.tfvars.json", variables)
    write_private(PRIVATE / "foundation.s3.tfbackend.json", backend)
    return {
        "private_inputs_prepared": True,
        "region": "us-east-1",
        "operator_api_address_count": 1,
        "system_addons_enabled": False,
        "cloud_resources_created": 0,
    }


def plan() -> dict:
    snapshot = inputs()
    revision = committed(snapshot)
    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    validate_inputs(selected)
    validate_backend(json.loads((PRIVATE / "foundation.s3.tfbackend.json").read_text()), selected)
    current = identity(selected["account_id"])
    if (
        current["Arn"] != selected["operator_principal_arn"]
        or current_public_cidr() not in selected["operator_cidrs"]
    ):
        raise RuntimeError("The operator identity or public address changed; prepare and review again.")
    env = dict(os.environ)
    for key in tuple(env):
        if key.startswith(("TF_VAR_", "TF_CLI_ARGS", "TF_LOG")):
            env.pop(key)
    env["TF_WORKSPACE"] = "default"
    data_dir = PRIVATE / "foundation-data"
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    env["TF_DATA_DIR"] = str(data_dir)
    prefix = ["terraform", "-chdir=infra/foundation"]
    run(
        prefix
        + [
            "init",
            "-input=false",
            "-lockfile=readonly",
            "-no-color",
            "-reconfigure",
            "-backend-config=../../.local/cloud/foundation.s3.tfbackend.json",
        ],
        env=env,
        name="foundation-init",
    )
    started = datetime.now(UTC)
    run(
        prefix
        + [
            "plan",
            "-input=false",
            "-no-color",
            "-detailed-exitcode",
            "-lock-timeout=20s",
            "-var-file=../../.local/cloud/foundation.tfvars.json",
            "-out=../../.local/cloud/foundation.tfplan",
        ],
        env=env,
        name="foundation-plan",
        allowed=(0, 2),
    )
    raw = json.loads(
        run(
            prefix + ["show", "-json", "../../.local/cloud/foundation.tfplan"],
            env=env,
            name="foundation-plan-json",
        )
    )
    managed = [item for item in raw.get("resource_changes", []) if item["mode"] == "managed"]
    changes = [{"address": item["address"], "actions": item["change"]["actions"]} for item in managed]
    validate_scope(changes)
    for key in ("account_id", "operator_principal_arn", "operator_cidrs", "system_addons_enabled"):
        if raw["variables"][key]["value"] != selected[key]:
            raise RuntimeError("The saved plan differs from the selected private inputs.")
    if inputs() != snapshot:
        raise RuntimeError("Source changed during planning.")
    roles = aws(["iam", "list-roles", "--max-items", "10000"], name="foundation-role-inventory")
    if roles.get("NextToken"):
        raise RuntimeError("The role inventory is incomplete.")
    existing_roles = {role["RoleName"] for role in roles["Roles"]}
    if any(
        item["type"] == "aws_iam_role"
        and item["change"]["actions"] == ["create"]
        and item["change"]["after"]["name"] in existing_roles
        for item in managed
    ):
        raise RuntimeError(
            "A planned role name already exists outside the selected state; inspect ownership first."
        )
    clusters = aws(["eks", "list-clusters", "--max-items", "10000"], name="foundation-cluster-inventory")
    if clusters.get("NextToken"):
        raise RuntimeError("The cluster inventory is incomplete.")
    if any(
        item["type"] == "aws_eks_cluster"
        and item["change"]["actions"] == ["create"]
        and item["change"]["after"]["name"] in clusters["clusters"]
        for item in managed
    ):
        raise RuntimeError("The planned cluster name already exists outside the selected state.")
    templates = aws(
        [
            "ec2",
            "describe-launch-templates",
            "--filters",
            "Name=launch-template-name,Values=idp-development-node",
        ],
        name="foundation-template-inventory",
    )
    logs = aws(
        [
            "logs",
            "describe-log-groups",
            "--log-group-name-prefix",
            "/aws/eks/idp-development/cluster",
            "--max-items",
            "10000",
        ],
        name="foundation-log-group-inventory",
    )
    if any(response.get("NextToken") or response.get("nextToken") for response in (templates, logs)):
        raise RuntimeError("The launch template or log group inventory is incomplete.")
    existing_templates = {item["LaunchTemplateName"] for item in templates["LaunchTemplates"]}
    existing_logs = {item["logGroupName"] for item in logs["logGroups"]}
    for item in managed:
        if item["change"]["actions"] != ["create"]:
            continue
        if item["type"] == "aws_launch_template" and item["change"]["after"]["name"] in existing_templates:
            raise RuntimeError("The planned launch template name exists outside the selected state.")
        if item["type"] == "aws_cloudwatch_log_group" and item["change"]["after"]["name"] in existing_logs:
            raise RuntimeError("The planned log group exists outside the selected state.")
    saved = PRIVATE / "foundation.tfplan"
    saved.chmod(0o600)
    record = {
        "classification": "operator foundation plan; no apply performed",
        "planned_at": started.isoformat(),
        "review_before": (started + timedelta(minutes=30)).isoformat(),
        "source_commit": revision,
        "input_checksums": snapshot,
        "private_inputs_sha256": hashlib.sha256(
            (PRIVATE / "foundation.tfvars.json").read_bytes()
        ).hexdigest(),
        "backend_sha256": hashlib.sha256((PRIVATE / "foundation.s3.tfbackend.json").read_bytes()).hexdigest(),
        "account_id": selected["account_id"],
        "operator_principal_arn": current["Arn"],
        "operator_principal_id": current["UserId"],
        "region": selected["region"],
        "plan_sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
        "changes": changes,
        "create_count": sum(c["actions"] == ["create"] for c in changes),
        "update_count": 0,
        "delete_count": 0,
        "provider_account_guard_passed": True,
        "state_destination_checked": True,
        "operator_identity_and_address_checked": True,
        "role_cluster_template_and_log_name_collisions": False,
        "system_addons_enabled": False,
        "apply_performed": False,
        "limits": [
            "A saved plan is not an apply authorization or capacity reservation.",
            "System network policies must exist before enabling CoreDNS/storage.",
            "IAM enforcement, networking, node capacity, workload identity and recovery remain live checks.",
        ],
    }
    write_private(PRIVATE / "foundation-plan-record.json", record)
    (ROOT / "evidence/aws-foundations/foundation-plan-review.json").write_text(
        json.dumps(public_record(record), indent=2) + "\n"
    )
    return public_record(record)


def show_plan() -> dict:
    record = json.loads((PRIVATE / "foundation-plan-record.json").read_text())
    return {
        "recorded_planning_event": True,
        **{
            key: record[key]
            for key in (
                "planned_at",
                "review_before",
                "source_commit",
                "region",
                "plan_sha256",
                "create_count",
                "update_count",
                "delete_count",
                "provider_account_guard_passed",
                "state_destination_checked",
                "operator_identity_and_address_checked",
                "role_cluster_template_and_log_name_collisions",
                "system_addons_enabled",
                "apply_performed",
            )
        },
        "scope": "shared network, EKS, one private worker and system agent identities",
        "live_connectivity_permissions_capacity_verified": False,
    }
