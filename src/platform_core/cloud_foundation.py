"""Bind operator foundation execution to a reviewed plan and preserve recovery state."""

from __future__ import annotations

import fcntl
import hashlib
import ipaddress
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import wraps
from pathlib import Path

from platform_core.cloud_bootstrap import (
    PRIVATE,
    ROOT,
    aws,
    config,
    identity,
    run,
    share_provider,
    write_private,
)
from platform_core.local_environment import state_backups

# How long an operation waits for the one before it. The longest one, a database, takes about ten minutes.
PATIENCE = 20 * 60


@contextmanager
def operation_lock():
    """One operation at a time in this installation, whoever starts it. The next one waits for its turn.

    It has not read, planned or changed anything before that, so nothing it knows gets old while it waits.
    """
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(PRIVATE / "foundation-operation.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        take_turn(descriptor)
        yield
    finally:
        os.close(descriptor)


def take_turn(descriptor):
    until, said = time.monotonic() + PATIENCE, False
    while True:
        try:
            return fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= until:
                raise RuntimeError(
                    "Another foundation operation is running; reconnect instead of competing."
                ) from None
        if not said:
            print("Waiting until another operation is finished", file=sys.stderr, flush=True)
            said = True
        time.sleep(1)


def serialized(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        with operation_lock():
            return function(*args, **kwargs)

    return guarded


def terraform_environment() -> dict:
    env = dict(os.environ)
    for key in tuple(env):
        if key.startswith(("TF_VAR_", "TF_CLI_ARGS", "TF_LOG")):
            env.pop(key)
    env["TF_WORKSPACE"] = "default"
    data_dir = PRIVATE / "foundation-data"
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    env["TF_DATA_DIR"] = str(data_dir)
    return share_provider(env, PRIVATE)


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


def operation_prefix(operation: str) -> str:
    if operation not in {"initial", "system-addons", "storage-repair", "registry-egress"}:
        raise ValueError("Select the initial foundation or the separate system addon operation.")
    return "foundation" if operation == "initial" else operation


def validate_scope(changes: list[dict], *, operation: str = "initial") -> None:
    operation_prefix(operation)
    expected = expected_addresses()
    addons = {"aws_eks_addon.dns[0]", "aws_eks_addon.storage[0]"}
    if operation != "initial":
        expected |= addons
    if {item["address"] for item in changes} != expected or len(changes) != len(expected):
        raise ValueError("The initial foundation plan must contain exactly the reviewed resource addresses.")
    if operation == "registry-egress":
        if any(
            item["actions"] != (["update"] if item["address"] == "aws_vpc_endpoint.s3" else ["no-op"])
            for item in changes
        ):
            raise ValueError("Registry egress may update only the existing S3 endpoint policy.")
        return
    if operation == "storage-repair":
        if any(
            item["actions"]
            != (["delete", "create"] if item["address"] == "aws_eks_addon.storage[0]" else ["no-op"])
            for item in changes
        ):
            raise ValueError("Storage repair may replace only the confirmed failed EBS addon.")
        return
    if any(item["actions"] not in (["create"], ["no-op"]) for item in changes):
        raise ValueError("Initial foundation review does not accept updates, replacement or deletion.")
    if operation == "system-addons" and any(
        item["address"] not in addons and item["actions"] != ["no-op"] for item in changes
    ):
        raise ValueError("System addon activation cannot change or recreate the existing foundation.")


def validate_inputs(selected: dict, *, operation: str = "initial") -> None:
    operation_prefix(operation)
    if (
        selected["region"] != "us-east-1"
        or selected["vpc_cidr"] != "10.42.0.0/16"
        or selected["zone_ids"] != ["use1-az1", "use1-az2"]
        or selected["kubernetes_version"] != "1.36"
        or selected["system_addons_enabled"] is not (operation != "initial")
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
    validate_scope(record["changes"], operation=record.get("operation", "initial"))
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
            "src/platform_core/cloud_foundation_status.py",
            "src/platform_core/cloud_system_network.py",
            "src/platform_core/cloud_bootstrap.py",
            "scripts/cloud_foundation.py",
            "scripts/cloud_system_network.py",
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


@serialized
def prepare() -> dict:
    selected = config()
    current = identity(selected["account_id"])
    report = (ROOT / "evidence/aws-foundations/preflight.json").read_bytes()
    # The public report omits the account, so a private record ties it to the one that was checked.
    if json.loads((PRIVATE / "foundation-preflight.json").read_text()) != {
        "account_id": selected["account_id"],
        "report_sha256": hashlib.sha256(report).hexdigest(),
    }:
        raise RuntimeError("The prerequisites were read from another account. Run the preflight again.")
    prereqs = json.loads(report)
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


@serialized
def prepare_system_addons() -> dict:
    from platform_core.cloud_system_network import check_policies

    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    validate_inputs(selected)
    proof = check_policies()
    selected["system_addons_enabled"] = True
    validate_inputs(selected, operation="system-addons")
    write_private(PRIVATE / "system-addons.tfvars.json", selected)
    return {"private_inputs_prepared": True, "system_addons_enabled": True, **proof}


def validate_storage_repair(addon: dict) -> None:
    if addon.get("status") != "CREATE_FAILED" or addon.get("addonName") != "aws-ebs-csi-driver":
        raise ValueError("Replacement is restricted to the selected CREATE_FAILED storage addon.")


def validate_registry_egress(change: dict) -> None:
    before, after = change["before"], change["after"]
    if {k: v for k, v in before.items() if k != "policy"} != {
        k: v for k, v in after.items() if k != "policy"
    }:
        raise ValueError("Registry egress cannot change endpoint routing, identity or tags.")
    old, new = json.loads(before["policy"]), json.loads(after["policy"])
    extra = {
        "Sid": "PublicControllerImageLayers",
        "Effect": "Allow",
        "Principal": "*",
        "Action": ["s3:GetObject"],
        "Resource": [
            "arn:aws:s3:::quayio-production-s3/sha256/*",
            "arn:aws:s3:::docker-images-prod/registry-v2/docker/registry/v2/blobs/sha256/*",
        ],
    }
    if len(old.get("Statement", [])) != 3 or new != old | {"Statement": old["Statement"] + [extra]}:
        raise ValueError("Add only the two reviewed public image layer paths; preserve existing access.")


@serialized
def prepare_registry_egress() -> dict:
    from platform_core.cloud_system_network import check_policies

    selected = json.loads((PRIVATE / "system-addons.tfvars.json").read_text())
    validate_inputs(selected, operation="registry-egress")
    proof = check_policies()
    write_private(PRIVATE / "registry-egress.tfvars.json", selected)
    return {"private_inputs_prepared": True, **proof}


def storage_repair_check() -> dict:
    addon = aws(
        ["eks", "describe-addon", "--cluster-name", "idp-development", "--addon-name", "aws-ebs-csi-driver"],
        name="storage-repair-status",
    )["addon"]
    validate_storage_repair(addon)
    return {"storage_addon_status_before_repair": "CREATE_FAILED"}


@serialized
def prepare_storage_repair() -> dict:
    from platform_core.cloud_system_network import check_policies

    selected = json.loads((PRIVATE / "system-addons.tfvars.json").read_text())
    validate_inputs(selected, operation="storage-repair")
    proof = check_policies() | storage_repair_check()
    write_private(PRIVATE / "storage-repair.tfvars.json", selected)
    return {"private_inputs_prepared": True, **proof}


@serialized
def plan(operation: str = "initial") -> dict:
    prefix_name = operation_prefix(operation)
    snapshot = inputs()
    revision = committed(snapshot)
    selected = json.loads((PRIVATE / f"{prefix_name}.tfvars.json").read_text())
    validate_inputs(selected, operation=operation)
    proof = {}
    if operation != "initial":
        from platform_core.cloud_system_network import check_policies

        proof = check_policies()
        if operation == "storage-repair":
            proof |= storage_repair_check()
    validate_backend(json.loads((PRIVATE / "foundation.s3.tfbackend.json").read_text()), selected)
    current = identity(selected["account_id"])
    if (
        current["Arn"] != selected["operator_principal_arn"]
        or current_public_cidr() not in selected["operator_cidrs"]
    ):
        raise RuntimeError("The operator identity or public address changed; prepare and review again.")
    env = terraform_environment()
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
            f"-var-file=../../.local/cloud/{prefix_name}.tfvars.json",
            f"-out=../../.local/cloud/{prefix_name}.tfplan",
        ],
        env=env,
        name="foundation-plan",
        allowed=(0, 2),
    )
    raw = json.loads(
        run(
            prefix + ["show", "-json", f"../../.local/cloud/{prefix_name}.tfplan"],
            env=env,
            name="foundation-plan-json",
        )
    )
    managed = [item for item in raw.get("resource_changes", []) if item["mode"] == "managed"]
    changes = [{"address": item["address"], "actions": item["change"]["actions"]} for item in managed]
    validate_scope(changes, operation=operation)
    if operation == "registry-egress":
        validate_registry_egress(
            next(item["change"] for item in managed if item["address"] == "aws_vpc_endpoint.s3")
        )
        proof["only_reviewed_public_layer_paths_added"] = True
    for key in ("account_id", "operator_principal_arn", "operator_cidrs", "system_addons_enabled"):
        if raw["variables"][key]["value"] != selected[key]:
            raise RuntimeError("The saved plan differs from the selected private inputs.")
    if inputs() != snapshot:
        raise RuntimeError("Source changed during planning.")
    suffix = "" if operation == "initial" else "-system-addons"
    if operation == "system-addons":
        existing_addons = aws(
            ["eks", "list-addons", "--cluster-name", "idp-development"], name="system-addon-inventory"
        )
        if existing_addons.get("nextToken"):
            raise RuntimeError("The addon inventory is incomplete.")
        if any(
            item["type"] == "aws_eks_addon"
            and item["change"]["actions"] == ["create"]
            and item["change"]["after"]["addon_name"] in existing_addons["addons"]
            for item in managed
        ):
            raise RuntimeError("An addon already exists outside the selected state; review ownership first.")
    roles = aws(["iam", "list-roles", "--max-items", "10000"], name="foundation-role-inventory" + suffix)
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
    clusters = aws(
        ["eks", "list-clusters", "--max-items", "10000"], name="foundation-cluster-inventory" + suffix
    )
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
        name="foundation-template-inventory" + suffix,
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
        name="foundation-log-group-inventory" + suffix,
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
    saved = PRIVATE / f"{prefix_name}.tfplan"
    saved.chmod(0o600)
    record = {
        "classification": "operator foundation plan; no apply performed",
        "operation": operation,
        **proof,
        "planned_at": started.isoformat(),
        "review_before": (started + timedelta(minutes=30)).isoformat(),
        "source_commit": revision,
        "input_checksums": snapshot,
        "private_inputs_sha256": hashlib.sha256(
            (PRIVATE / f"{prefix_name}.tfvars.json").read_bytes()
        ).hexdigest(),
        "backend_sha256": hashlib.sha256((PRIVATE / "foundation.s3.tfbackend.json").read_bytes()).hexdigest(),
        "account_id": selected["account_id"],
        "operator_principal_arn": current["Arn"],
        "operator_principal_id": current["UserId"],
        "region": selected["region"],
        "plan_sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
        "changes": changes,
        "create_count": sum("create" in c["actions"] for c in changes),
        "update_count": sum("update" in c["actions"] for c in changes),
        "delete_count": sum("delete" in c["actions"] for c in changes),
        "provider_account_guard_passed": True,
        "state_destination_checked": True,
        "operator_identity_and_address_checked": True,
        "role_cluster_template_and_log_name_collisions": False,
        "system_addons_enabled": selected["system_addons_enabled"],
        "apply_performed": False,
        "limits": [
            "A saved plan is not an apply authorization or capacity reservation.",
            "System network policies must exist before enabling CoreDNS/storage.",
            "IAM enforcement, networking, node capacity, workload identity and recovery remain live checks.",
        ],
    }
    write_private(PRIVATE / f"{prefix_name}-plan-record.json", record)
    (ROOT / f"evidence/aws-foundations/{prefix_name}-plan-review.json").write_text(
        json.dumps(public_record(record), indent=2) + "\n"
    )
    return public_record(record)


def show_plan(operation: str = "initial") -> dict:
    prefix_name = operation_prefix(operation)
    record = json.loads((PRIVATE / f"{prefix_name}-plan-record.json").read_text())
    return {
        "recorded_planning_event": True,
        "operation": operation,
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
        "scope": {
            "initial": "shared network, EKS, one private worker and system agent identities",
            "system-addons": "CoreDNS and EBS CSI; existing foundation unchanged",
            "storage-repair": "Replace CREATE_FAILED EBS CSI; DNS and foundation unchanged",
        }[operation],
        "live_connectivity_permissions_capacity_verified": False,
    }


def state_snapshot(backend: dict, directory: Path, label: str) -> dict:
    """Copy the observed exact S3 version, including a partial apply's state."""
    inventory = aws(
        ["s3api", "list-object-versions", "--bucket", backend["bucket"], "--prefix", backend["key"]],
        name=f"foundation-state-versions-{label}",
    )
    if inventory.get("IsTruncated") or inventory.get("NextToken"):
        raise RuntimeError("The state version inventory is incomplete.")
    versions = [v for v in inventory.get("Versions", []) if v["Key"] == backend["key"]]
    markers = [v for v in inventory.get("DeleteMarkers", []) if v["Key"] == backend["key"]]
    latest = [v for v in versions if v["IsLatest"]]
    if len(latest) > 1 or (latest and any(m["IsLatest"] for m in markers)):
        raise RuntimeError("The state version inventory is inconsistent.")
    write_private(directory / f"{label}-versions.json", {"versions": versions, "delete_markers": markers})
    summary = {
        "state_present": bool(latest),
        "retained_version_count": len(versions),
        "delete_marker_count": len(markers),
        "backup_verified": False,
        "tracked_resource_count": 0,
    }
    if not latest:
        return summary
    version = latest[0]["VersionId"]
    if not version or version == "null":
        raise RuntimeError("The foundation state must have an actual retained S3 version.")
    destination = directory / f"{label}.tfstate"
    write_private(destination, "")
    aws(
        [
            "s3api",
            "get-object",
            "--bucket",
            backend["bucket"],
            "--key",
            backend["key"],
            "--version-id",
            version,
            str(destination),
        ],
        name=f"foundation-state-backup-{label}",
    )
    state = json.loads(destination.read_text())
    managed = [r for r in state.get("resources", []) if r.get("mode") == "managed"]
    summary.update(
        {
            "backup_verified": state.get("version") == 4 and isinstance(state.get("serial"), int),
            "state_serial": state.get("serial"),
            "backup_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "tracked_resource_count": sum(len(r.get("instances", [])) for r in managed),
        }
    )
    if not summary["backup_verified"]:
        raise RuntimeError("The private state backup is not a recognized Terraform state.")
    return summary


def execute_apply(saved: Path, env: dict, directory: Path, *, timeout: float = 5400) -> int:
    log = directory / "apply.log"
    write_private(log, "")
    with log.open("w") as output:
        process = subprocess.Popen(
            [
                "terraform",
                "-chdir=infra/foundation",
                "apply",
                "-input=false",
                "-no-color",
                "-json",
                "-lock-timeout=20s",
                str(saved),
            ],
            cwd=ROOT,
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        started = time.monotonic()
        try:
            write_private(
                PRIVATE / "foundation-process.json",
                {
                    "pid": process.pid,
                    "started_at": datetime.now(UTC).isoformat(),
                    "backup_directory": str(directory),
                    "status": "running",
                },
            )
            while True:
                try:
                    return process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    print(
                        json.dumps(
                            {
                                "foundation_apply_running": True,
                                "elapsed_seconds": round(time.monotonic() - started),
                                "competing_apply_allowed": False,
                            }
                        ),
                        flush=True,
                    )
                    if time.monotonic() - started >= timeout:
                        raise TimeoutError("Foundation apply exceeded its observation limit.")
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
                try:
                    process.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
            write_private(
                PRIVATE / "foundation-process.json",
                {
                    "pid": process.pid,
                    "status": "stopped",
                    "returncode": process.returncode,
                    "backup_directory": str(directory),
                    "finished_at": datetime.now(UTC).isoformat(),
                },
            )


@serialized
def apply(plan_sha256: str, operation: str = "initial") -> dict:
    prefix_name = operation_prefix(operation)
    selected = json.loads((PRIVATE / f"{prefix_name}.tfvars.json").read_text())
    backend = json.loads((PRIVATE / "foundation.s3.tfbackend.json").read_text())
    validate_inputs(selected, operation=operation)
    validate_backend(backend, selected)
    snapshot = inputs()
    committed(snapshot)
    current = identity(selected["account_id"])
    record = json.loads((PRIVATE / f"{prefix_name}-plan-record.json").read_text())
    if record.get("operation", "initial") != operation:
        raise ValueError("The plan belongs to a different foundation operation.")
    saved_bytes = (PRIVATE / f"{prefix_name}.tfplan").read_bytes()
    checksum = hashlib.sha256(saved_bytes).hexdigest()
    if checksum != plan_sha256:
        raise ValueError("Supply the exact checksum selected in the reviewed plan.")
    validate_selection(
        record,
        checksum=checksum,
        inputs_hash=hashlib.sha256((PRIVATE / f"{prefix_name}.tfvars.json").read_bytes()).hexdigest(),
        backend_hash=hashlib.sha256((PRIVATE / "foundation.s3.tfbackend.json").read_bytes()).hexdigest(),
        checksums=snapshot,
        account=current["Account"],
        principal=current["Arn"],
        principal_id=current["UserId"],
        now=datetime.now(UTC),
    )
    if current_public_cidr() not in selected["operator_cidrs"]:
        raise RuntimeError("The operator address changed; prepare and plan again.")
    if operation != "initial":
        from platform_core.cloud_system_network import check_policies

        if check_policies()["system_policy_sha256"] != record["system_policy_sha256"]:
            raise RuntimeError("Reviewed system policy content changed; plan again.")
        if operation == "storage-repair":
            storage_repair_check()
    directory = Path(tempfile.mkdtemp(prefix="foundation-", dir=state_backups()))
    directory.chmod(0o700)
    saved = directory / "reviewed.tfplan"
    saved.write_bytes(saved_bytes)
    saved.chmod(0o600)
    write_private(directory / "selection.json", record)
    env = terraform_environment()
    run(
        [
            "terraform",
            "-chdir=infra/foundation",
            "init",
            "-input=false",
            "-no-color",
            "-lockfile=readonly",
            "-reconfigure",
            "-backend-config=../../.local/cloud/foundation.s3.tfbackend.json",
        ],
        env=env,
        name="foundation-apply-init",
    )
    before = state_snapshot(backend, directory, "before")
    if before["state_present"] and not before["backup_verified"]:
        raise RuntimeError("Existing state must be preserved before applying.")
    started = datetime.now(UTC)
    if started - datetime.fromisoformat(record["planned_at"]) > timedelta(minutes=30):
        raise RuntimeError("The plan expired during preservation; plan again.")
    if inputs() != snapshot:
        raise RuntimeError("Foundation source changed before apply; plan again.")
    receipt = {
        "classification": "real operator foundation apply; Terraform is not transactional",
        "operation": operation,
        "source_commit": record["source_commit"],
        "input_checksums": snapshot,
        "started_at": started.isoformat(),
        "plan_sha256": checksum,
        "region": "us-east-1",
        "before": before,
        "apply_attempted": True,
        "success": False,
        "system_addons_enabled": selected["system_addons_enabled"],
        "node_readiness_verified": False,
        "manual_effort_minutes": None,
        "manual_baseline_available": False,
    }
    try:
        receipt["exit_code"] = execute_apply(saved, env, directory)
    except BaseException as failure:
        receipt["execution_error_type"] = type(failure).__name__
    finally:
        receipt["finished_at"] = datetime.now(UTC).isoformat()
        receipt["elapsed_seconds"] = (datetime.now(UTC) - started).total_seconds()
        try:
            receipt["after"] = state_snapshot(backend, directory, "after")
        except Exception as failure:
            receipt["state_preservation_error_type"] = type(failure).__name__
        receipt["success"] = (
            receipt.get("exit_code") == 0
            and receipt.get("after", {}).get("backup_verified", False)
            and receipt["after"]["tracked_resource_count"]
            == len(expected_addresses()) + (2 if operation != "initial" else 0)
        )
        receipt["recovery_required"] = not receipt["success"]
        write_private(directory / "apply-receipt.json", receipt)
        write_private(
            PRIVATE / f"{prefix_name}-apply-receipt.json", receipt | {"backup_directory": str(directory)}
        )
        (ROOT / f"evidence/aws-foundations/{prefix_name}-apply.json").write_text(
            json.dumps(receipt, indent=2) + "\n"
        )
    if not receipt["success"]:
        raise RuntimeError(
            "Foundation apply did not finish successfully. Inspect preserved state/private logs; "
            "do not start another apply or force-unlock a running operation."
        ) from None
    return receipt


def show_apply(operation: str = "initial") -> dict:
    prefix_name = operation_prefix(operation)
    receipt = json.loads((PRIVATE / f"{prefix_name}-apply-receipt.json").read_text())
    return {
        key: receipt[key]
        for key in (
            "source_commit",
            "started_at",
            "finished_at",
            "plan_sha256",
            "region",
            "elapsed_seconds",
            "success",
            "recovery_required",
            "system_addons_enabled",
            "node_readiness_verified",
        )
    } | {
        "tracked_resource_count": receipt.get("after", {}).get("tracked_resource_count"),
        "private_state_backup_verified": receipt.get("after", {}).get("backup_verified", False),
    }
