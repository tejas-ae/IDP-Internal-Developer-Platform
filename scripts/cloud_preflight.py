"""Read regional capacity, compatibility, and network prerequisites without provisioning."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import subprocess
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, write_private

VERSION = "1.36"
ZONES = ["use1-az1", "use1-az2"]
CIDR = "10.42.0.0/16"
NODE = "m7i.large"


def inventory(args: list[str], key: str, name: str) -> list[dict]:
    response = aws(args, name=name)
    if response.get("NextToken"):
        raise RuntimeError(f"{name} is incomplete; do not infer available capacity.")
    return response[key]


def main() -> None:
    snapshot = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in [
            ROOT / "scripts/cloud_preflight.py",
            ROOT / "src/platform_core/cloud_bootstrap.py",
            *sorted((ROOT / "infra/foundation").glob("*.tf")),
        ]
    }
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for path, checksum in snapshot.items():
        saved = subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT)
        if hashlib.sha256(saved).hexdigest() != checksum:
            raise RuntimeError("Commit the selected foundation inputs before collecting this report.")
    selected = config()
    if selected["region"] != "us-east-1":
        raise RuntimeError("The selected foundation profile is restricted to us-east-1.")
    identity(selected["account_id"])
    started = datetime.now(UTC)
    zones = inventory(
        [
            "ec2",
            "describe-availability-zones",
            "--filters",
            "Name=state,Values=available",
            "Name=zone-type,Values=availability-zone",
        ],
        "AvailabilityZones",
        "foundation-zones",
    )
    vpcs = inventory(["ec2", "describe-vpcs"], "Vpcs", "foundation-existing-vpcs")
    subnets = inventory(["ec2", "describe-subnets"], "Subnets", "foundation-existing-subnets")
    addresses = inventory(["ec2", "describe-addresses"], "Addresses", "foundation-existing-addresses")
    nat = inventory(["ec2", "describe-nat-gateways"], "NatGateways", "foundation-existing-nat")
    candidate = ipaddress.ip_network(CIDR)
    overlaps = any(
        candidate.overlaps(ipaddress.ip_network(item["CidrBlock"]))
        for vpc in vpcs
        for item in vpc.get("CidrBlockAssociationSet", [])
        if item.get("CidrBlockState", {}).get("State") == "associated"
    )
    versions = inventory(["eks", "describe-cluster-versions"], "clusterVersions", "foundation-versions")
    version = next((v for v in versions if v["clusterVersion"] == VERSION), {})
    groups = inventory(
        [
            "ec2",
            "describe-instances",
            "--filters",
            "Name=instance-state-name,Values=pending,running",
        ],
        "Reservations",
        "foundation-existing-instances",
    )
    instances = [item for group in groups for item in group["Instances"]]
    instance_types = sorted({item["InstanceType"] for item in instances} | {NODE})
    types = inventory(
        [
            "ec2",
            "describe-instance-types",
            "--instance-types",
            *instance_types,
        ],
        "InstanceTypes",
        "foundation-instance-types",
    )
    cpu = {item["InstanceType"]: item["VCpuInfo"]["DefaultVCpus"] for item in types}
    # This quota excludes accelerator families; count only the documented standard families.
    standard_cpu = sum(
        cpu[item["InstanceType"]]
        for item in instances
        if item["InstanceType"][0].lower() in "acdhimrtz" and item.get("InstanceLifecycle") != "spot"
    )
    zone_by_subnet = {subnet["SubnetId"]: subnet["AvailabilityZoneId"] for subnet in subnets}
    nat_in_primary = sum(
        item["State"] not in {"deleted", "failed"} and zone_by_subnet.get(item["SubnetId"]) == ZONES[0]
        for item in nat
    )
    quotas = []
    for service, code, used, increment in [
        ("ec2", "L-1216C47A", standard_cpu, cpu[NODE] * 2),
        ("ec2", "L-0263D0A3", len(addresses), 1),
        ("vpc", "L-F678F1CE", len(vpcs), 1),
        ("vpc", "L-FE5A380F", nat_in_primary, 1),
    ]:
        quota = aws(
            [
                "service-quotas",
                "get-service-quota",
                "--service-code",
                service,
                "--quota-code",
                code,
            ],
            name=f"foundation-quota-{code}",
        )["Quota"]
        quotas.append(
            {
                "service": service,
                "name": quota["QuotaName"],
                "limit": quota["Value"],
                "observed_use": used,
                "required_additional": increment,
                "sufficient_at_observation": used + increment <= quota["Value"],
            }
        )
    offerings = inventory(
        [
            "ec2",
            "describe-instance-type-offerings",
            "--location-type",
            "availability-zone-id",
            "--filters",
            f"Name=instance-type,Values={NODE}",
            f"Name=location,Values={ZONES[0]}",
        ],
        "InstanceTypeOfferings",
        "foundation-node-offering",
    )
    addons = {}
    for name in ("vpc-cni", "kube-proxy", "coredns", "eks-pod-identity-agent", "aws-ebs-csi-driver"):
        matches = inventory(
            [
                "eks",
                "describe-addon-versions",
                "--addon-name",
                name,
                "--kubernetes-version",
                VERSION,
            ],
            "addons",
            f"foundation-addon-{name}",
        )
        compatible = [
            version["addonVersion"]
            for addon in matches
            for version in addon.get("addonVersions", [])
            if "amd64" in version.get("architecture", [])
            and any(
                c.get("clusterVersion") == VERSION and c.get("defaultVersion")
                for c in version.get("compatibilities", [])
            )
        ]
        if len(compatible) != 1:
            raise RuntimeError(f"The default compatible version of {name} is ambiguous or missing.")
        addons[name] = compatible[0]
    ami = aws(
        [
            "ssm",
            "get-parameter",
            "--name",
            f"/aws/service/eks/optimized-ami/{VERSION}/amazon-linux-2023/x86_64/standard/recommended/release_version",
        ],
        name="foundation-ami-release",
    )["Parameter"]["Value"]
    checks = {
        "selected_zones_available": set(ZONES) <= {z["ZoneId"] for z in zones},
        "selected_zones_supported": "use1-az3" not in ZONES,
        "vpc_range_has_no_observed_regional_overlap": not overlaps,
        "kubernetes_version_in_standard_support": version.get("versionStatus") == "STANDARD_SUPPORT",
        "selected_node_type_offered_in_primary_zone": bool(offerings),
        "sampled_quotas_have_headroom": all(q["sufficient_at_observation"] for q in quotas),
        "compatible_addon_versions_selected": len(addons) == 5,
    }
    report = {
        "classification": "read-only prerequisites; not a capacity reservation or apply approval",
        "source_commit": revision,
        "input_checksums": snapshot,
        "started_at": started.isoformat(),
        "observed_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "kubernetes_version": VERSION,
        "standard_support_ends_at": version.get("endOfStandardSupportDate"),
        "zone_ids": ZONES,
        "vpc_cidr": CIDR,
        "node_type": NODE,
        "node_vcpus": cpu[NODE],
        "node_memory_mib": next(t["MemoryInfo"]["SizeInMiB"] for t in types if t["InstanceType"] == NODE),
        "node_ami_release": ami,
        "addon_versions": addons,
        "quotas": quotas,
        "checks": checks,
        "success": all(checks.values()),
        "aws_resources_created": 0,
        "limits": [
            "Quotas and offerings can change; this does not reserve EC2 capacity.",
            "Quota reads cover standard vCPU, EIP, VPC, and primary-zone NAT only.",
            "Regional VPC overlap does not cover home, VPN, peered, or future networks.",
            "Pod resource capacity, networking, addon behavior, cluster access, and IAM enforcement require live tests.",
        ],
    }
    content = json.dumps(report, indent=2) + "\n"
    (ROOT / "evidence/aws-foundations/preflight.json").write_text(content)
    write_private(
        PRIVATE / "foundation-preflight.json",
        {
            "account_id": selected["account_id"],
            "report_sha256": hashlib.sha256(content.encode()).hexdigest(),
        },
    )
    print(
        json.dumps(
            {
                "success": report["success"],
                "checks": checks,
                "aws_resources_created": 0,
                "kubernetes_version": VERSION,
                "addon_versions": addons,
            },
            indent=2,
        )
    )
    if not report["success"]:
        raise RuntimeError("Foundation prerequisites failed; inspect the sanitized report before planning.")


if __name__ == "__main__":
    main()
