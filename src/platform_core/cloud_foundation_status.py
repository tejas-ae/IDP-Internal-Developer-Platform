"""Observe the owned cluster through a dedicated operator context."""

import json
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, identity, run


def status(operation: str = "initial") -> dict:
    from platform_core.cloud_foundation import (
        committed,
        current_public_cidr,
        inputs,
        operation_prefix,
        validate_inputs,
    )

    prefix_name = operation_prefix(operation)
    selected = json.loads((PRIVATE / f"{prefix_name}.tfvars.json").read_text())
    validate_inputs(selected, operation=operation)
    actor = identity(selected["account_id"])
    if actor["Arn"] != selected["operator_principal_arn"]:
        raise RuntimeError("Observe through the selected foundation operator.")
    if current_public_cidr() not in selected["operator_cidrs"]:
        raise RuntimeError("The operator address changed; do not broaden the cluster allowlist.")
    snapshot = inputs()
    revision = committed(snapshot)
    cluster = aws(["eks", "describe-cluster", "--name", "idp-development"], name="foundation-cluster-status")[
        "cluster"
    ]
    group = aws(
        [
            "eks",
            "describe-nodegroup",
            "--cluster-name",
            "idp-development",
            "--nodegroup-name",
            "idp-development-main",
        ],
        name="foundation-nodegroup-status",
    )["nodegroup"]
    addons = {}
    names = ["vpc-cni", "kube-proxy", "eks-pod-identity-agent"]
    if operation == "system-addons":
        names += ["coredns", "aws-ebs-csi-driver"]
    for name in names:
        addon = aws(
            ["eks", "describe-addon", "--cluster-name", "idp-development", "--addon-name", name],
            name=f"foundation-status-{name}",
        )["addon"]
        addons[name] = {
            "status": addon["status"],
            "version": addon["addonVersion"],
            "health_issue_codes": [h["code"] for h in addon.get("health", {}).get("issues", [])],
        }
    if cluster["status"] != "ACTIVE":
        raise RuntimeError("The cluster is not active yet; inspect private status without another apply.")
    kubeconfig = PRIVATE / "kubeconfig"
    run(
        [
            "aws",
            "eks",
            "update-kubeconfig",
            "--region",
            "us-east-1",
            "--name",
            "idp-development",
            "--alias",
            "idp-aws",
            "--user-alias",
            "idp-operator",
            "--kubeconfig",
            str(kubeconfig),
        ],
        name="foundation-kubeconfig",
    )
    kubeconfig.chmod(0o600)
    prefix = ["kubectl", "--kubeconfig", str(kubeconfig), "--context", "idp-aws", "--request-timeout=20s"]
    nodes = json.loads(run(prefix + ["get", "nodes", "-o", "json"], name="foundation-nodes"))["items"]
    pods = json.loads(
        run(prefix + ["get", "pods", "-n", "kube-system", "-o", "json"], name="foundation-system-pods")
    )["items"]
    ready = sum(
        any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"].get("conditions", []))
        for n in nodes
    )
    allocatable = [
        {key: node["status"]["allocatable"][key] for key in ("cpu", "memory", "pods")} for node in nodes
    ]
    pod_summary = [
        {
            "name": p["metadata"]["name"],
            "ready": any(
                c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", [])
            ),
            "host_network": p["spec"].get("hostNetwork", False),
            "ready_containers": sum(c.get("ready", False) for c in p["status"].get("containerStatuses", [])),
            "container_count": len(p["spec"]["containers"]),
        }
        for p in pods
    ]
    checks = {
        "cluster_active": cluster["status"] == "ACTIVE",
        "nodegroup_active": group["status"] == "ACTIVE",
        "one_ready_worker": len(nodes) == ready == 1,
        "initial_addons_active": all(
            a["status"] == "ACTIVE" and not a["health_issue_codes"] for a in addons.values()
        ),
        "ordinary_addons_still_disabled": not any(
            p["name"].startswith(("coredns-", "ebs-csi-controller-")) for p in pod_summary
        ),
        "no_node_external_ip_reported": not any(
            a["type"] == "ExternalIP" for n in nodes for a in n["status"]["addresses"]
        ),
    }
    if operation == "system-addons":
        from platform_core.cloud_system_network import check_policies

        proof = check_policies()
        checks.pop("ordinary_addons_still_disabled")
        checks["system_pods_ready"] = bool(pod_summary) and all(p["ready"] for p in pod_summary)
        checks["reviewed_versions_running"] = all(
            addons[name]["version"] == selected["addon_versions"][name] for name in names
        )
        checks["dns_and_storage_pods_observed"] = all(
            any(p["name"].startswith(prefix) for p in pod_summary)
            for prefix in ("coredns-", "ebs-csi-controller-", "ebs-csi-node-")
        )
        checks["system_policy_content_verified"] = proof["exact_policy_content_verified"]
    report = {
        "source_commit": revision,
        "input_checksums": snapshot,
        "observed_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "cluster_name": "idp-development",
        "kubernetes_version": cluster["version"],
        "cluster_status": cluster["status"],
        "nodegroup_status": group["status"],
        "node_count": len(nodes),
        "ready_node_count": ready,
        "allocatable": allocatable,
        "addons": addons,
        "system_pods": pod_summary,
        "checks": checks,
        "success": all(checks.values()),
        "limits": [
            "Registration and initial daemon readiness do not prove application capacity, DNS, storage or IAM isolation.",
            "AWS-created infrastructure dependencies still need a separate owned-resource inventory.",
        ],
    }
    (ROOT / f"evidence/aws-foundations/{prefix_name}-status.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    if not report["success"]:
        raise RuntimeError("Cluster readiness checks failed; inspect the sanitized report.")
    return {
        key: report[key]
        for key in (
            "source_commit",
            "observed_at",
            "region",
            "cluster_name",
            "kubernetes_version",
            "cluster_status",
            "nodegroup_status",
            "node_count",
            "ready_node_count",
            "allocatable",
            "checks",
            "success",
        )
    }
