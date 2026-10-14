"""Read foundation ownership and AWS-managed dependencies without exposing identifiers."""

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, identity, run
from platform_core.cloud_foundation import terraform_environment, validate_backend


def main():
    relative = "scripts/cloud_foundation_inventory.py"
    content = Path(__file__).read_bytes()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if subprocess.check_output(["git", "show", f"{revision}:{relative}"], cwd=ROOT) != content:
        raise RuntimeError("Commit the inventory reader before collecting evidence.")
    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    backend = json.loads((PRIVATE / "foundation.s3.tfbackend.json").read_text())
    validate_backend(backend, selected)
    identity(selected["account_id"])
    network = json.loads(
        run(
            ["terraform", "-chdir=infra/foundation", "output", "-json", "network"],
            env=terraform_environment(),
            name="foundation-inventory-network",
        )
    )
    cluster = aws(
        ["eks", "describe-cluster", "--name", "idp-development"], name="foundation-inventory-cluster"
    )["cluster"]
    group = aws(
        [
            "eks",
            "describe-nodegroup",
            "--cluster-name",
            "idp-development",
            "--nodegroup-name",
            "idp-development-main",
        ],
        name="foundation-inventory-nodegroup",
    )["nodegroup"]
    if cluster["resourcesVpcConfig"]["vpcId"] != network["vpc_id"]:
        raise RuntimeError("The cluster and recorded foundation network do not agree.")
    asg_names = [g["name"] for g in group["resources"]["autoScalingGroups"]]
    asgs = aws(
        ["autoscaling", "describe-auto-scaling-groups", "--auto-scaling-group-names", *asg_names],
        name="foundation-inventory-asg",
    )["AutoScalingGroups"]
    instance_ids = [i["InstanceId"] for g in asgs for i in g["Instances"]]
    if not instance_ids:
        raise RuntimeError("No owned node instance was observed.")
    reservations = aws(
        ["ec2", "describe-instances", "--instance-ids", *instance_ids], name="foundation-inventory-instances"
    )["Reservations"]
    instances = [i for r in reservations for i in r["Instances"]]
    disks = [d for i in instances for d in i["BlockDeviceMappings"]]
    volume_ids = [d["Ebs"]["VolumeId"] for d in disks]
    volumes = aws(
        ["ec2", "describe-volumes", "--volume-ids", *volume_ids], name="foundation-inventory-volumes"
    )["Volumes"]
    profile_names = {i["IamInstanceProfile"]["Arn"].rsplit("/", 1)[1] for i in instances}
    attached_roles = [
        r["Arn"]
        for name in profile_names
        for r in aws(
            ["iam", "get-instance-profile", "--instance-profile-name", name],
            name="foundation-inventory-instance-profile",
        )["InstanceProfile"]["Roles"]
    ]
    interfaces = aws(
        ["ec2", "describe-network-interfaces", "--filters", f"Name=vpc-id,Values={network['vpc_id']}"],
        name="foundation-inventory-interfaces",
    )["NetworkInterfaces"]
    security_groups = aws(
        ["ec2", "describe-security-groups", "--filters", f"Name=vpc-id,Values={network['vpc_id']}"],
        name="foundation-inventory-groups",
    )["SecurityGroups"]
    nat = aws(
        ["ec2", "describe-nat-gateways", "--filter", f"Name=vpc-id,Values={network['vpc_id']}"],
        name="foundation-inventory-nat",
    )["NatGateways"]
    nat_allocation_ids = [a["AllocationId"] for gateway in nat for a in gateway["NatGatewayAddresses"]]
    addresses = aws(
        ["ec2", "describe-addresses", "--allocation-ids", *nat_allocation_ids],
        name="foundation-inventory-addresses",
    )["Addresses"]
    existing_roles = {
        r["RoleName"] for r in json.loads((PRIVATE / "foundation-role-inventory.log").read_text())["Roles"]
    }
    role_response = aws(["iam", "list-roles", "--max-items", "10000"], name="foundation-inventory-roles")
    if role_response.get("NextToken"):
        raise RuntimeError("The role inventory is incomplete.")
    new_service_roles = sorted(
        r["RoleName"]
        for r in role_response["Roles"]
        if r["RoleName"] not in existing_roles and r["Path"].startswith("/aws-service-role/")
    )
    policy_response = aws(
        ["iam", "list-attached-role-policies", "--role-name", "idp-development-node"],
        name="foundation-inventory-node-policies",
    )
    if policy_response.get("IsTruncated"):
        raise RuntimeError("The node policy inventory is incomplete.")
    policies = sorted(p["PolicyName"] for p in policy_response["AttachedPolicies"])
    role_names = {
        "idp-development-cluster",
        "idp-development-node",
        "idp-development-cni",
        "idp-development-storage",
    }
    actual_roles = [r for r in role_response["Roles"] if r["RoleName"] in role_names]
    managed_cluster_sg = cluster["resourcesVpcConfig"]["clusterSecurityGroupId"]
    checks = {
        "one_owned_running_private_instance": len(instances) == 1
        and all(
            i["State"]["Name"] == "running"
            and i["VpcId"] == network["vpc_id"]
            and i["SubnetId"] in network["private_subnet_ids"]
            and not i.get("PublicIpAddress")
            for i in instances
        ),
        "metadata_token_required_and_hop_one": all(
            i["MetadataOptions"]["HttpTokens"] == "required"
            and i["MetadataOptions"]["HttpPutResponseHopLimit"] == 1
            for i in instances
        ),
        "one_encrypted_disposable_thirty_gb_gp3_root": len(volumes) == 1
        and all(v["Encrypted"] and v["VolumeType"] == "gp3" and v["Size"] == 30 for v in volumes)
        and all(d["Ebs"]["DeleteOnTermination"] for d in disks),
        "node_profile_matches_selected_node_role": attached_roles == [group["nodeRole"]],
        "node_has_only_selected_managed_policies": policies
        == ["AmazonEC2ContainerRegistryPullOnly", "AmazonEKSWorkerNodePolicy"],
        "four_distinct_foundation_roles_observed": len(actual_roles) == 4,
        "managed_cluster_security_group_in_inventory": any(
            s["GroupId"] == managed_cluster_sg for s in security_groups
        ),
        "one_available_nat_and_one_allocation": len(nat) == 1
        and nat[0]["State"] == "available"
        and len(addresses) == 1,
    }
    inventory = {
        "instances": len(instances),
        "root_volumes": len(volumes),
        "auto_scaling_groups": len(asgs),
        "node_instance_profiles": len(profile_names),
        "network_interfaces_in_owned_vpc": len(interfaces),
        "security_groups_in_owned_vpc": len(security_groups),
        "nat_gateways": len(nat),
        "elastic_ip_allocations": len(addresses),
        "foundation_roles": len(actual_roles),
        "new_service_linked_role_names": new_service_roles,
    }
    report = {
        "source_commit": revision,
        "input_checksums": {relative: hashlib.sha256(content).hexdigest()},
        "observed_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "inventory": inventory,
        "node_managed_policy_names": policies,
        "checks": checks,
        "success": all(checks.values()),
        "limits": [
            "Inventory/metadata settings do not prove pod credential isolation or effective permission denials.",
            "New service-linked roles are candidates for final review; other workloads can share them.",
            "Recount network interfaces, disks and other dependencies after later workloads and teardown.",
        ],
    }
    (ROOT / "evidence/aws-foundations/foundation-inventory.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                key: report[key]
                for key in ("source_commit", "observed_at", "region", "inventory", "checks", "success")
            },
            indent=2,
        )
    )
    if not report["success"]:
        raise RuntimeError("Foundation ownership checks require investigation.")


if __name__ == "__main__":
    main()
