"""Install and verify the exact reviewed system policies on the owned AWS cluster."""

import hashlib
import json
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, identity, run
from platform_core.cloud_foundation import committed, current_public_cidr, serialized, validate_inputs

MANIFEST = ROOT / "deploy/aws/system-network.json"
PREFIX = [
    "kubectl",
    "--kubeconfig",
    str(PRIVATE / "kubeconfig"),
    "--context",
    "idp-aws",
    "--request-timeout=20s",
]


def sources() -> dict:
    return {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        for path in (
            "src/platform_core/cloud_system_network.py",
            "scripts/cloud_system_network.py",
            "deploy/aws/system-network.json",
        )
    }


def validate_policy_objects(
    expected: list[dict], observed: list[dict], *, allow_absent: bool = False
) -> None:
    names = {p["metadata"]["name"] for p in expected}
    actual = {p["metadata"]["name"]: p for p in observed}
    if len(actual) != len(observed) or set(actual) - names:
        raise ValueError("Unreviewed system network policies require ownership/traffic review first.")
    if not allow_absent and set(actual) != names:
        raise ValueError("All three reviewed system policies must exist before addon activation.")
    for policy in expected:
        name = policy["metadata"]["name"]
        if name not in actual:
            continue
        existing = actual[name]
        if (
            existing["metadata"].get("namespace") != "kube-system"
            or existing["metadata"].get("labels", {}).get("app.kubernetes.io/part-of") != "idp"
            or existing["spec"] != policy["spec"]
        ):
            raise ValueError("An existing system policy has different ownership or traffic rules.")


def connection() -> list[dict]:
    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    validate_inputs(selected)
    current = identity(selected["account_id"])
    if (
        current["Arn"] != selected["operator_principal_arn"]
        or current_public_cidr() not in selected["operator_cidrs"]
    ):
        raise RuntimeError("Use the selected operator identity and exact address.")
    cluster = aws(["eks", "describe-cluster", "--name", "idp-development"], name="system-network-cluster")[
        "cluster"
    ]
    kubeconfig = json.loads(
        run(PREFIX + ["config", "view", "--minify", "--raw", "-o", "json"], name="system-network-context")
    )
    connection = kubeconfig["clusters"][0]["cluster"]
    if (
        cluster["status"] != "ACTIVE"
        or kubeconfig["current-context"] != "idp-aws"
        or connection["server"] != cluster["endpoint"]
        or connection["certificate-authority-data"] != cluster["certificateAuthority"]["data"]
        or cluster["kubernetesNetworkConfig"]["serviceIpv4Cidr"] != "172.20.0.0/16"
    ):
        raise RuntimeError("The dedicated context does not match the selected active AWS cluster/profile.")
    return json.loads(MANIFEST.read_text())["items"]


def observed() -> list[dict]:
    return json.loads(
        run(
            PREFIX + ["get", "networkpolicies", "-n", "kube-system", "-o", "json"],
            name="system-network-observed",
        )
    )["items"]


def check_policies() -> dict:
    expected = connection()
    validate_policy_objects(expected, observed())
    return {
        "system_policy_count": len(expected),
        "exact_policy_content_verified": True,
        "dedicated_cluster_context_verified": True,
        "system_policy_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
    }


@serialized
def install() -> dict:
    snapshot = sources()
    revision = committed(snapshot)
    expected = connection()
    validate_policy_objects(expected, observed(), allow_absent=True)
    args = PREFIX + ["apply", "--server-side", "--field-manager=idp-system-bootstrap", "-f", str(MANIFEST)]
    run(args + ["--dry-run=server"], name="system-network-dry-run")
    if sources() != snapshot:
        raise RuntimeError("System policy source changed during review.")
    started = datetime.now(UTC)
    run(args, name="system-network-install")
    proof = check_policies()
    report = {
        "classification": "Real AWS system policy installation; presence is not enforcement proof",
        "source_commit": revision,
        "input_checksums": snapshot,
        "started_at": started.isoformat(),
        "observed_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "cluster_name": "idp-development",
        "namespace": "kube-system",
        **proof,
        "server_dry_run_passed": True,
        "success": True,
        "pod_traffic_enforcement_verified": False,
        "limits": [
            "Live allowed/denied pod traffic and credential requests remain separate experiments.",
            "Host-network/privileged system agents remain within the trusted operator boundary.",
        ],
    }
    (ROOT / "evidence/aws-foundations/system-network-install.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    return report


def show() -> dict:
    report = json.loads((ROOT / "evidence/aws-foundations/system-network-install.json").read_text())
    return {
        key: report[key]
        for key in (
            "source_commit",
            "observed_at",
            "region",
            "cluster_name",
            "namespace",
            "system_policy_count",
            "exact_policy_content_verified",
            "dedicated_cluster_context_verified",
            "server_dry_run_passed",
            "pod_traffic_enforcement_verified",
            "success",
        )
    }
