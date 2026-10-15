"""Prove a service identity inside EKS using bounded, disposable permission fixtures."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_foundation import committed, operation_lock, serialized
from platform_core.cloud_system_network import PREFIX, check_policies

REPORT = ROOT / "evidence/aws-foundations/runner-identity-check.json"
JOURNAL = PRIVATE / "runner-identity-fixture.json"
LABELS = {
    "kubernetes_api_token_absent",
    "pod_identity_token_injected",
    "exact_pod_identity_role",
    "own_state_round_trip",
    "own_workspace_discovery",
    "own_lock_create_delete",
    "other_service_state_read",
    "shared_state_read",
    "own_state_delete",
    "broad_bucket_listing",
    "repository_without_tags",
    "repository_wrong_owner",
    "other_repository_create",
    "own_repository_create_read",
    "other_repository_read",
    "remove_ownership_tag",
    "image_layer_upload",
    "iam_read_own_role",
    "iam_role_creation",
    "remove_own_boundary",
    "assume_node_role",
    "own_repository_delete",
}


def inputs():
    names = [
        "scripts/cloud_runner_identity_check.py",
        "scripts/cloud_probe_image.py",
        "deploy/aws/runner-permission-probe.sh",
        "src/platform_core/cloud_bootstrap.py",
        "src/platform_core/cloud_system_network.py",
        "src/platform_core/cloud_foundation.py",
        "deploy/aws/system-network.json",
    ]
    names += [
        str(p.relative_to(ROOT))
        for folder in ["runner-access", "state-access"]
        for p in (ROOT / "infra/modules" / folder).rglob("*.tf")
        if ".terraform" not in p.parts
    ]
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(names)}


def kget(kind, name, namespace=None):
    args = PREFIX + ["get", kind, name, "--ignore-not-found", "-o", "json"]
    if namespace:
        args += ["-n", namespace]
    result = run(args, name="runner-fixture-read")
    return json.loads(result) if result.strip() else None


def create(items):
    path = PRIVATE / "runner-identity-objects.json"
    write_private(path, {"apiVersion": "v1", "kind": "List", "items": items})
    run(PREFIX + ["create", "-f", str(path)], name="runner-fixture-create")


def identity_injected(pod):
    names = {env["name"] for container in pod["spec"]["containers"] for env in container.get("env", [])}
    return {"AWS_CONTAINER_CREDENTIALS_FULL_URI", "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE"} <= names


def wait_for_identity_injection(job):
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "identity-admission-check", "namespace": job["metadata"]["namespace"]},
        "spec": job["spec"]["template"]["spec"],
    }
    path = PRIVATE / "runner-admission-input.json"
    write_private(path, pod)
    started = time.monotonic()
    while time.monotonic() - started < 90:
        observed_pod = json.loads(
            run(
                PREFIX + ["create", "--dry-run=server", "-f", str(path), "-o", "json"],
                name="runner-identity-admission",
            )
        )
        if identity_injected(observed_pod):
            return time.monotonic() - started
        time.sleep(3)
    raise RuntimeError("Pod Identity injection did not become visible before the bounded setup deadline.")


def state_versions(bucket, key):
    response = aws(
        ["s3api", "list-object-versions", "--bucket", bucket, "--prefix", key], name="runner-state-versions"
    )
    if response.get("IsTruncated"):
        raise RuntimeError("Fixture version inventory was truncated.")
    return [
        {"Key": row["Key"], "VersionId": row["VersionId"]}
        for category in ["Versions", "DeleteMarkers"]
        for row in response.get(category, [])
        if row["Key"] == key
    ]


def role_if_present(name):
    result = subprocess.run(
        ["aws", "iam", "get-role", "--role-name", name, "--output", "json", "--no-cli-pager"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    write_private(PRIVATE / "runner-role-observation.log", result.stdout + result.stderr)
    if result.returncode:
        if "NoSuchEntity" in result.stderr:
            return None
        raise RuntimeError("Could not establish the fixture role's existence.")
    return json.loads(result.stdout)["Role"]


def owned(tags, fixture):
    return {tag["Key"]: tag["Value"] for tag in tags}.get("Project") == "idp-check" and {
        tag["Key"]: tag["Value"] for tag in tags
    }.get("Fixture") == fixture


def policy_if_present(arn):
    response = subprocess.run(
        ["aws", "iam", "get-policy", "--policy-arn", arn, "--output", "json"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    write_private(PRIVATE / "runner-boundary-observation.log", response.stdout + response.stderr)
    if response.returncode == 0:
        return json.loads(response.stdout)["Policy"]
    if "NoSuchEntity" in response.stderr:
        return None
    raise RuntimeError("Could not establish boundary ownership or absence.")


def cleanup(journal, *, journal_path=JOURNAL):
    validate_journal(journal, json.loads((PRIVATE / "foundation.tfvars.json").read_text()))
    namespace = kget("namespace", journal["namespace"])
    if namespace:
        labels = namespace["metadata"].get("labels", {})
        if labels.get("fixture") != journal["fixture"] or (
            journal.get("namespace_uid") and namespace["metadata"]["uid"] != journal["namespace_uid"]
        ):
            raise RuntimeError("Namespace ownership changed; cleanup stopped.")
        run(
            PREFIX + ["delete", "namespace", journal["namespace"], "--wait=true", "--timeout=120s"],
            name="runner-namespace-delete",
        )
    associations = aws(
        [
            "eks",
            "list-pod-identity-associations",
            "--cluster-name",
            "idp-development",
            "--namespace",
            journal["namespace"],
            "--service-account",
            "terraform",
        ],
        name="runner-association-inventory",
    )
    if associations.get("nextToken"):
        raise RuntimeError("Association inventory was truncated.")
    for association in associations["associations"]:
        detail = aws(
            [
                "eks",
                "describe-pod-identity-association",
                "--cluster-name",
                "idp-development",
                "--association-id",
                association["associationId"],
            ],
            name="runner-association-owner",
        )["association"]
        if (
            detail["roleArn"] != journal["role_arn"]
            or detail.get("tags", {}).get("Fixture") != journal["fixture"]
        ):
            raise RuntimeError("Association ownership changed; cleanup stopped.")
        aws(
            [
                "eks",
                "delete-pod-identity-association",
                "--cluster-name",
                "idp-development",
                "--association-id",
                association["associationId"],
            ],
            name="runner-association-delete",
        )
    repositories = aws(["ecr", "describe-repositories"], name="runner-repository-inventory")
    if repositories.get("nextToken"):
        raise RuntimeError("Repository inventory was truncated.")
    for repository in repositories["repositories"]:
        if repository["repositoryName"] not in {journal["repository"], journal["repository"] + "-other"}:
            continue
        tags = aws(
            ["ecr", "list-tags-for-resource", "--resource-arn", repository["repositoryArn"]],
            name="runner-repository-owner",
        )["tags"]
        actual = {tag["Key"]: tag["Value"] for tag in tags}
        if actual.get("ServiceId") != journal["service_id"]:
            raise RuntimeError("Repository ownership changed; cleanup stopped.")
        aws(
            ["ecr", "delete-repository", "--repository-name", repository["repositoryName"], "--force"],
            name="runner-repository-delete",
        )
    for name in [journal["denied_role"], journal["role_name"]]:
        role = role_if_present(name)
        if not role:
            continue
        if not owned(role.get("Tags", []), journal["fixture"]):
            raise RuntimeError("Role ownership changed; cleanup stopped.")
        if (
            role.get("PermissionsBoundary")
            and role["PermissionsBoundary"]["PermissionsBoundaryArn"] != journal["boundary_arn"]
        ):
            raise RuntimeError("Unexpected role boundary; cleanup stopped.")
        policies = aws(["iam", "list-role-policies", "--role-name", name], name="runner-inline-policies")
        if policies.get("IsTruncated") or set(policies["PolicyNames"]) - {"ServiceAccess", "BoundaryProbe"}:
            raise RuntimeError("Unexpected role policy; cleanup stopped.")
        for policy in policies["PolicyNames"]:
            aws(
                ["iam", "delete-role-policy", "--role-name", name, "--policy-name", policy],
                name="runner-inline-delete",
            )
        if role.get("PermissionsBoundary"):
            if role["PermissionsBoundary"]["PermissionsBoundaryArn"] != journal["boundary_arn"]:
                raise RuntimeError("Unexpected role boundary; cleanup stopped.")
            aws(
                ["iam", "delete-role-permissions-boundary", "--role-name", name],
                name="runner-boundary-detach",
            )
        aws(["iam", "delete-role", "--role-name", name], name="runner-role-delete")
    policy = policy_if_present(journal["boundary_arn"])
    if policy:
        tags = aws(["iam", "list-policy-tags", "--policy-arn", policy["Arn"]], name="runner-boundary-tags")
        if tags.get("IsTruncated") or not owned(tags.get("Tags", []), journal["fixture"]):
            raise RuntimeError("Boundary ownership changed; cleanup stopped.")
        aws(["iam", "delete-policy", "--policy-arn", policy["Arn"]], name="runner-boundary-delete")
    for key in journal["state_keys"]:
        versions = state_versions(journal["bucket"], key)
        if versions:
            for version in versions:
                if any(
                    row["Key"] == key and row["VersionId"] == version["VersionId"]
                    for row in aws(
                        ["s3api", "list-object-versions", "--bucket", journal["bucket"], "--prefix", key],
                        name="runner-delete-marker-check",
                    ).get("DeleteMarkers", [])
                ):
                    continue
                destination = PRIVATE / "runner-fixture-marker.json"
                aws(
                    [
                        "s3api",
                        "get-object",
                        "--bucket",
                        journal["bucket"],
                        "--key",
                        key,
                        "--version-id",
                        version["VersionId"],
                        str(destination),
                    ],
                    name="runner-marker-ownership",
                )
                if json.loads(destination.read_text()) != {"fixture": journal["fixture"]}:
                    raise RuntimeError("A state version is not the fixture marker; cleanup stopped.")
            response = aws(
                [
                    "s3api",
                    "delete-objects",
                    "--bucket",
                    journal["bucket"],
                    "--delete",
                    json.dumps({"Objects": versions, "Quiet": True}),
                ],
                name="runner-state-cleanup",
            )
            if response.get("Errors"):
                raise RuntimeError("Exact fixture version removal failed.")
        if state_versions(journal["bucket"], key):
            raise RuntimeError("Fixture versions remain after cleanup.")
    if kget("namespace", journal["namespace"]):
        raise RuntimeError("The fixture namespace remains.")
    if role_if_present(journal["role_name"]) or role_if_present(journal["denied_role"]):
        raise RuntimeError("An owned fixture role remains.")
    if policy_if_present(journal["boundary_arn"]):
        raise RuntimeError("The owned boundary policy remains.")
    remaining_associations = aws(
        [
            "eks",
            "list-pod-identity-associations",
            "--cluster-name",
            "idp-development",
            "--namespace",
            journal["namespace"],
            "--service-account",
            "terraform",
        ],
        name="runner-association-absence",
    )
    if remaining_associations.get("nextToken") or remaining_associations["associations"]:
        raise RuntimeError("An identity association remains or its inventory is incomplete.")
    remaining_repos = aws(["ecr", "describe-repositories"], name="runner-repository-absence")
    if remaining_repos.get("nextToken") or any(
        row["repositoryName"] in {journal["repository"], journal["repository"] + "-other"}
        for row in remaining_repos["repositories"]
    ):
        raise RuntimeError("A fixture repository remains or its inventory is incomplete.")
    journal["cleanup_complete"] = True
    write_private(journal_path, journal)


def validate_journal(journal, selected):
    service_id = journal["service_id"]
    if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", service_id) or not re.fullmatch(
        r"[0-9a-f]{12}", journal["fixture"]
    ):
        raise ValueError("Invalid fixture identity.")
    expected = "idp-run-" + service_id.replace("-", "")
    own_key = f"services/{service_id}/terraform.tfstate"
    keys = journal["state_keys"]
    if not (
        journal["namespace"] == journal["role_name"] == expected
        and journal["role_arn"] == f"arn:aws:iam::{selected['account_id']}:role/{expected}"
        and journal["boundary_arn"] == f"arn:aws:iam::{selected['account_id']}:policy/{expected}-boundary"
        and journal["denied_role"] == "idp-denied-" + journal["fixture"]
        and journal["repository"] == "idp/services/" + service_id
        and journal["bucket"] == selected["state_bucket_name"]
        and len(keys) == 3
        and keys[:2] == [own_key, own_key + ".tflock"]
        and re.fullmatch(r"services/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/terraform\.tfstate", keys[2])
        and keys[2] != own_key
    ):
        raise ValueError("Fixture recovery targets do not match the selected service and account.")


@serialized
def check():
    snapshot = inputs()
    revision = committed(snapshot)
    check_policies()
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("cleanup_complete"):
        raise RuntimeError("Recover the earlier fixture before starting another identity experiment.")
    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    image = json.loads((PRIVATE / "runner-image.json").read_text())
    expected_uri = selected["account_id"] + ".dkr.ecr.us-east-1.amazonaws.com/" + image["repository_name"]
    if image["repository_uri"] != expected_uri or not re.fullmatch(
        r"sha256:[a-f0-9]{64}", image["image_digest"]
    ):
        raise RuntimeError("Use the reviewed regional runner probe image.")
    service_id, other_id = str(uuid.uuid4()), str(uuid.uuid4())
    fixture = uuid.uuid4().hex[:12]
    module = ROOT / "infra/modules/runner-access"
    directory = PRIVATE / ("runner-contract-" + fixture)
    directory.mkdir(mode=0o700)
    variables = {
        "account_id": selected["account_id"],
        "cluster_name": "idp-development",
        "state_bucket_name": selected["state_bucket_name"],
        "service_id": service_id,
    }
    write_private(directory / "inputs.tfvars.json", variables)
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("AWS_", "TF_VAR_", "TF_CLI_ARGS", "TF_LOG", "TF_WORKSPACE"))
    }
    env.update(
        TF_DATA_DIR=str(directory / "data"),
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
    )
    prefix = ["terraform", "-chdir=" + str(module)]
    run(
        prefix + ["init", "-backend=false", "-input=false", "-no-color"], env=env, name="runner-contract-init"
    )
    run(
        prefix
        + [
            "apply",
            "-auto-approve",
            "-input=false",
            "-no-color",
            "-state=" + str(directory / "contract.tfstate"),
            "-var-file=" + str(directory / "inputs.tfvars.json"),
        ],
        env=env,
        name="runner-contract-render",
    )
    contract = json.loads(
        run(
            prefix + ["output", "-state=" + str(directory / "contract.tfstate"), "-json", "contract"],
            env=env,
            name="runner-contract-output",
        )
    )
    if inputs() != snapshot:
        raise RuntimeError("Reviewed source changed while rendering permissions.")
    role_arn = f"arn:aws:iam::{selected['account_id']}:role/{contract['role_name']}"
    boundary_arn = f"arn:aws:iam::{selected['account_id']}:policy/{contract['role_name']}-boundary"
    other_key = "services/" + other_id + "/terraform.tfstate"
    journal = {
        "fixture": fixture,
        "service_id": service_id,
        "namespace": contract["namespace"],
        "role_name": contract["role_name"],
        "role_arn": role_arn,
        "boundary_arn": boundary_arn,
        "denied_role": "idp-denied-" + fixture,
        "repository": contract["repository_name"],
        "bucket": selected["state_bucket_name"],
        "state_keys": [contract["state_key"], contract["state_key"] + ".tflock", other_key],
        "cleanup_complete": False,
    }
    for key in journal["state_keys"]:
        if state_versions(journal["bucket"], key):
            raise RuntimeError("Fixture state key already has version history; no fixture was started.")
    if role_if_present(journal["role_name"]) or kget("namespace", journal["namespace"]):
        raise RuntimeError("Fixture identity already exists; no adoption is allowed.")
    write_private(JOURNAL, journal)
    report = {
        "classification": "Real EKS Pod Identity and permissions-boundary experiment; not Terraform Job execution",
        "source_commit": revision,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "service_id": service_id,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "limits": [
            "This bounded permission probe has a deadline; Terraform apply must use separate writer/adoption controls.",
            "IAM simulation is recorded separately from actual API denials; PassRole has no standalone API call.",
            "Operator-owned identity setup does not prove delegated Job admission or the complete service lifecycle.",
        ],
    }
    tags = [{"Key": "Project", "Value": "idp-check"}, {"Key": "Fixture", "Value": fixture}]
    try:
        aws(
            [
                "iam",
                "create-policy",
                "--policy-name",
                contract["role_name"] + "-boundary",
                "--policy-document",
                contract["boundary_json"],
                "--tags",
                json.dumps(tags),
            ],
            name="runner-boundary-create",
        )
        aws(
            [
                "iam",
                "create-role",
                "--role-name",
                contract["role_name"],
                "--assume-role-policy-document",
                contract["trust_json"],
                "--permissions-boundary",
                boundary_arn,
                "--max-session-duration",
                "3600",
                "--tags",
                json.dumps(tags),
            ],
            name="runner-role-create",
        )
        aws(
            [
                "iam",
                "put-role-policy",
                "--role-name",
                contract["role_name"],
                "--policy-name",
                "ServiceAccess",
                "--policy-document",
                contract["access_json"],
            ],
            name="runner-access-attach",
        )
        extra_allow = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": ["s3:GetObject"],
                    "Resource": f"arn:aws:s3:::{journal['bucket']}/{other_key}",
                },
                {"Effect": "Allow", "Action": ["iam:GetRole"], "Resource": role_arn},
                {
                    "Effect": "Allow",
                    "Action": ["ecr:DescribeRepositories"],
                    "Resource": image["repository_arn"],
                },
            ],
        }
        aws(
            [
                "iam",
                "put-role-policy",
                "--role-name",
                contract["role_name"],
                "--policy-name",
                "BoundaryProbe",
                "--policy-document",
                json.dumps(extra_allow),
            ],
            name="runner-extra-fixture-allow",
        )
        readback = role_if_present(contract["role_name"])
        report["checks"]["boundary_attached"] = (
            readback["PermissionsBoundary"]["PermissionsBoundaryArn"] == boundary_arn
        )
        simulated = aws(
            [
                "iam",
                "simulate-principal-policy",
                "--policy-source-arn",
                role_arn,
                "--action-names",
                "iam:PassRole",
                "iam:CreateRole",
                "iam:PutRolePolicy",
                "iam:DeleteRolePermissionsBoundary",
                "sts:AssumeRole",
                "--resource-arns",
                f"arn:aws:iam::{selected['account_id']}:role/idp-development-node",
            ],
            name="runner-escalation-simulation",
        )
        report["simulation"] = [
            {
                "action": row["EvalActionName"],
                "decision": row["EvalDecision"],
                "allowed_by_boundary": row.get("PermissionsBoundaryDecisionDetail", {}).get(
                    "AllowedByPermissionsBoundary"
                ),
            }
            for row in simulated["EvaluationResults"]
        ]
        report["checks"]["simulated_escalation_explicitly_denied"] = len(report["simulation"]) == 5 and all(
            row["decision"] == "explicitDeny" for row in report["simulation"]
        )
        marker = directory / "sentinel.json"
        write_private(marker, {"fixture": fixture})
        aws(
            ["s3api", "put-object", "--bucket", journal["bucket"], "--key", other_key, "--body", str(marker)],
            name="runner-other-state-sentinel",
        )
        ns = contract["namespace"]
        create(
            [
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {
                        "name": ns,
                        "labels": {
                            "fixture": fixture,
                            "pod-security.kubernetes.io/enforce": "restricted",
                            "pod-security.kubernetes.io/enforce-version": "v1.36",
                        },
                    },
                }
            ]
        )
        journal["namespace_uid"] = kget("namespace", ns)["metadata"]["uid"]
        write_private(JOURNAL, journal)
        create(
            [
                {
                    "apiVersion": "v1",
                    "kind": "ServiceAccount",
                    "metadata": {"name": "terraform", "namespace": ns},
                    "automountServiceAccountToken": False,
                }
            ]
        )
        aws(
            [
                "eks",
                "create-pod-identity-association",
                "--cluster-name",
                "idp-development",
                "--namespace",
                ns,
                "--service-account",
                "terraform",
                "--role-arn",
                role_arn,
                "--tags",
                json.dumps({"Project": "idp-check", "Fixture": fixture}),
            ],
            name="runner-pod-identity-associate",
        )
        objects = network_and_job(ns, fixture, contract, selected, image, journal, other_key)
        create(objects[:-1])
        injection_seconds = wait_for_identity_injection(objects[-1])
        create(objects[-1:])
        started = time.monotonic()
        while time.monotonic() - started < 150:
            observed_job = kget("job", "permissions", ns)
            if observed_job and observed_job.get("status", {}).get("succeeded") == 1:
                break
            if observed_job and observed_job.get("status", {}).get("failed", 0):
                raise RuntimeError("The permission probe failed; collect private diagnostics before cleanup.")
            time.sleep(2)
        else:
            raise RuntimeError("The permission probe observation window expired.")
        output = run(PREFIX + ["logs", "-n", ns, "job/permissions"], name="runner-job-output")
        observed = re.findall(r"^PASS ([a-z_]+)$", output, re.M)
        if len(observed) != len(LABELS) or set(observed) != LABELS:
            raise RuntimeError("The permission probe did not produce the complete expected result set.")
        report["checks"].update({label: True for label in sorted(LABELS)})
        report["measurements"] = {
            "identity_injection_observation_seconds": injection_seconds,
            "job_observation_seconds": time.monotonic() - started,
            "manual_effort_minutes": None,
            "manual_baseline_available": False,
        }
    except Exception as failure:
        report["failure_type"] = type(failure).__name__
        if kget("namespace", contract["namespace"]):
            for command, name in [
                (["get", "pods", "-o", "json"], "runner-failed-pods"),
                (["get", "events", "-o", "json"], "runner-failed-events"),
                (["logs", "job/permissions"], "runner-failed-output"),
            ]:
                try:
                    run(PREFIX + ["-n", contract["namespace"], *command], name=name)
                except RuntimeError, subprocess.TimeoutExpired:
                    pass
    finally:
        try:
            cleanup(journal)
            report["checks"]["owned_identity_and_fixture_cleanup"] = True
        except Exception as failure:
            report["cleanup_failure_type"] = type(failure).__name__
            report["checks"]["owned_identity_and_fixture_cleanup"] = False
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            len(report["checks"]) == len(LABELS) + 3
            and all(report["checks"].values())
            and "failure_type" not in report
        )
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError(
            "The identity experiment needs investigation; report/private recovery journal preserved."
        )
    return report


def network_and_job(ns, fixture, contract, selected, image, journal, other_key):
    policy = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "probe-egress", "namespace": ns},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [],
            "egress": [
                {
                    "to": [
                        {
                            "namespaceSelector": {
                                "matchLabels": {"kubernetes.io/metadata.name": "kube-system"}
                            },
                            "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
                        }
                    ],
                    "ports": [{"protocol": protocol, "port": 53} for protocol in ["TCP", "UDP"]],
                },
                {
                    "to": [{"ipBlock": {"cidr": "169.254.170.23/32"}}],
                    "ports": [{"protocol": "TCP", "port": 80}],
                },
                {
                    "to": [
                        {
                            "ipBlock": {
                                "cidr": "0.0.0.0/0",
                                "except": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16"],
                            }
                        }
                    ],
                    "ports": [{"protocol": "TCP", "port": 443}],
                },
            ],
        },
    }
    values = {
        "ACCOUNT": selected["account_id"],
        "ROLE_NAME": contract["role_name"],
        "FIXTURE": fixture,
        "SERVICE_ID": journal["service_id"],
        "STATE_BUCKET": journal["bucket"],
        "STATE_KEY": contract["state_key"],
        "DISCOVERY_PREFIX": contract["workspace_key_prefix"],
        "OTHER_STATE_KEY": other_key,
        "REPOSITORY": contract["repository_name"],
        "REPOSITORY_ARN": contract["repository_arn"],
        "OTHER_REPOSITORY": image["repository_name"],
        "DENIED_ROLE": journal["denied_role"],
        "NODE_ROLE_ARN": f"arn:aws:iam::{selected['account_id']}:role/idp-development-node",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_EC2_METADATA_DISABLED": "true",
        "HOME": "/tmp",
    }
    configmap = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": "probe", "namespace": ns},
        "immutable": True,
        "data": {
            "probe.sh": (ROOT / "deploy/aws/runner-permission-probe.sh").read_text(),
            "trust.json": contract["trust_json"],
        },
    }
    job = {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {"name": "permissions", "namespace": ns},
        "spec": {
            "backoffLimit": 0,
            "activeDeadlineSeconds": 360,
            "template": {
                "metadata": {"labels": {"fixture": fixture}},
                "spec": {
                    "serviceAccountName": "terraform",
                    "automountServiceAccountToken": False,
                    "restartPolicy": "Never",
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": 10000,
                        "runAsGroup": 10000,
                        "fsGroup": 10000,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "volumes": [
                        {"name": "input", "configMap": {"name": "probe"}},
                        {"name": "tmp", "emptyDir": {"sizeLimit": "64Mi"}},
                    ],
                    "containers": [
                        {
                            "name": "probe",
                            "image": image["repository_uri"] + "@" + image["image_digest"],
                            "command": ["/bin/sh", "/input/probe.sh"],
                            "env": [{"name": key, "value": value} for key, value in values.items()],
                            "resources": {
                                "requests": {"cpu": "50m", "memory": "128Mi"},
                                "limits": {"cpu": "250m", "memory": "256Mi"},
                            },
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "volumeMounts": [
                                {"name": "input", "mountPath": "/input", "readOnly": True},
                                {"name": "tmp", "mountPath": "/tmp"},
                            ],
                        }
                    ],
                },
            },
        },
    }
    return [policy, configmap, job]


def review():
    report = json.loads(REPORT.read_text())
    checks = report["checks"]
    groups = {
        "pod_identity_and_no_kubernetes_token": [
            "pod_identity_token_injected",
            "exact_pod_identity_role",
            "kubernetes_api_token_absent",
        ],
        "own_state_and_lock_work": [
            "own_state_round_trip",
            "own_workspace_discovery",
            "own_lock_create_delete",
        ],
        "other_and_shared_state_denied": [
            "other_service_state_read",
            "shared_state_read",
            "own_state_delete",
            "broad_bucket_listing",
        ],
        "repository_ownership_and_separate_publisher": [
            "repository_without_tags",
            "repository_wrong_owner",
            "other_repository_create",
            "own_repository_create_read",
            "other_repository_read",
            "remove_ownership_tag",
            "image_layer_upload",
            "own_repository_delete",
        ],
        "iam_and_role_assumption_denied": [
            "iam_read_own_role",
            "iam_role_creation",
            "remove_own_boundary",
            "assume_node_role",
        ],
        "attached_boundary_and_simulated_escalation": [
            "boundary_attached",
            "simulated_escalation_explicitly_denied",
        ],
        "owned_fixture_cleanup": ["owned_identity_and_fixture_cleanup"],
    }
    return {
        "source_commit": report["source_commit"],
        "fixture_id": report["fixture_id"],
        "started_at": report["started_at"],
        "finished_at": report["finished_at"],
        "passed_checks": sum(value is True for value in checks.values()),
        "expected_checks": len(LABELS) + 3,
        "verified": {name: all(checks.get(key) is True for key in keys) for name, keys in groups.items()},
        "iam_simulation": {row["action"]: row["decision"] for row in report.get("simulation", [])},
        "success": report["success"],
        "limits": report["limits"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show", "cleanup"])
    args = parser.parse_args()
    if args.command == "check":
        result = check()
    elif args.command == "show":
        result = review()
    else:
        check_policies()
        with operation_lock():
            cleanup(json.loads(JOURNAL.read_text()))
        result = {"owned_fixture_cleanup": True}
    print(json.dumps(result, indent=2))
