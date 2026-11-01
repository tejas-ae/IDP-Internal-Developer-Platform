"""Exercise DNS, pod traffic, metadata denial and disposable encrypted storage on AWS."""

import argparse
import hashlib
import json
import re
import subprocess
import time
import uuid
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_foundation import committed, serialized
from platform_core.cloud_foundation_status import status
from platform_core.cloud_system_network import PREFIX, check_policies

IMAGE = "docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4"
REPORT = ROOT / "evidence/aws-foundations/runtime-check.json"


def selected_image():
    private = json.loads((PRIVATE / "runtime-image.json").read_text())
    account = json.loads((PRIVATE / "foundation.tfvars.json").read_text())["account_id"]
    expected = account + ".dkr.ecr.us-east-1.amazonaws.com/" + private["repository_name"]
    if private["repository_uri"] != expected or not re.fullmatch(
        r"sha256:[a-f0-9]{64}", private["image_digest"]
    ):
        raise RuntimeError("Use the exact private regional fixture image and digest.")
    return expected + "@" + private["image_digest"]


def pod(name, namespace, role, *, storage=None, image=None):
    source = selected_image() if image is None else image
    if not isinstance(source, str) or not re.fullmatch(r"[^@\s]+@sha256:[a-f0-9]{64}", source):
        raise ValueError("Use a verified immutable probe image reference.")
    spec = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": name, "namespace": namespace, "labels": {"role": role}},
        "spec": {
            "automountServiceAccountToken": False,
            "restartPolicy": "Never",
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 10000,
                "runAsGroup": 10000,
                "fsGroup": 10000,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "probe",
                    "image": source,
                    "imagePullPolicy": "IfNotPresent",
                    "command": ["sh", "-c", "sleep 1800"],
                    "resources": {
                        "requests": {"cpu": "10m", "memory": "16Mi"},
                        "limits": {"cpu": "50m", "memory": "32Mi"},
                    },
                    "securityContext": {
                        "allowPrivilegeEscalation": False,
                        "readOnlyRootFilesystem": True,
                        "capabilities": {"drop": ["ALL"]},
                    },
                }
            ],
        },
    }
    if storage:
        spec["spec"]["volumes"] = [{"name": "data", "persistentVolumeClaim": {"claimName": storage}}]
        spec["spec"]["containers"][0]["volumeMounts"] = [{"name": "data", "mountPath": "/data"}]
    if role == "server":
        spec["spec"]["volumes"] = [{"name": "www", "configMap": {"name": "response"}}]
        spec["spec"]["containers"][0]["volumeMounts"] = [
            {"name": "www", "mountPath": "/www", "readOnly": True}
        ]
        spec["spec"]["containers"][0]["command"] = ["httpd", "-f", "-p", "8080", "-h", "/www"]
    return spec


def create(items, name):
    file = PRIVATE / f"{name}.json"
    write_private(file, {"apiVersion": "v1", "kind": "List", "items": items})
    run(PREFIX + ["create", "-f", str(file)], name=name)


def deployment(name, namespace, role, *, storage=None, image=None):
    template = pod(name, namespace, role, storage=storage, image=image)
    labels = template["metadata"]["labels"] | {"probe": name}
    template["spec"]["restartPolicy"] = "Always"
    template["spec"]["terminationGracePeriodSeconds"] = 1
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": name, "namespace": namespace},
        "spec": {
            "replicas": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": {"probe": name}},
            "template": {"metadata": {"labels": labels}, "spec": template["spec"]},
        },
    }


def request(namespace, name, command, label):
    started = time.monotonic()
    result = subprocess.run(
        PREFIX + ["exec", "-n", namespace, "deployment/" + name, "--", *command],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    write_private(PRIVATE / f"{label}.log", result.stdout + result.stderr)
    return result.returncode, result.stdout, result.stderr, time.monotonic() - started


@serialized
def check():
    snapshot = {
        p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        for p in (
            "scripts/cloud_runtime_check.py",
            "src/platform_core/cloud_foundation_status.py",
            "src/platform_core/cloud_system_network.py",
            "deploy/aws/system-network.json",
        )
    }
    revision = committed(snapshot)
    status(operation="system-addons")
    check_policies()
    selected_image()
    token = uuid.uuid4().hex[:12]
    namespace = "idp-check-" + token
    storage_class = namespace
    marker = "idp-proof-" + token
    report = {
        "classification": "Real AWS runtime experiment with disposable fixtures",
        "source_commit": revision,
        "input_checksums": snapshot,
        "fixture_id": token,
        "started_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "source_image": IMAGE,
        "image_registry": "private regional ECR",
        "regional_manifest_digest": json.loads((PRIVATE / "runtime-image.json").read_text())["image_digest"],
        "checks": {},
        "measurements": {},
        "success": False,
        "limits": [
            "Pod replacement proves retained-volume data, not backup restoration or zone recovery.",
            "Probe traffic denial does not establish independent IMDS hop-limit enforcement.",
            "This does not prove service runner IAM boundaries or the full application lifecycle.",
        ],
    }
    created = False
    volume_id = None
    namespace_uid = None
    try:
        create(
            [
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {
                        "name": namespace,
                        "labels": {
                            "app.kubernetes.io/part-of": "idp-check",
                            "fixture": token,
                            "pod-security.kubernetes.io/enforce": "restricted",
                            "pod-security.kubernetes.io/enforce-version": "v1.36",
                        },
                    },
                }
            ],
            "runtime-namespace",
        )
        created = True
        namespace_uid = json.loads(
            run(PREFIX + ["get", "namespace", namespace, "-o", "json"], name="runtime-namespace-owner")
        )["metadata"]["uid"]

        def policy(name, selector, **rules):
            return {
                "apiVersion": "networking.k8s.io/v1",
                "kind": "NetworkPolicy",
                "metadata": {"name": name, "namespace": namespace},
                "spec": {"podSelector": selector, **rules},
            }

        privileged = pod("privilege-check", namespace, "denied")
        privileged["spec"]["containers"][0]["securityContext"]["privileged"] = True
        privileged["spec"]["containers"][0]["securityContext"]["allowPrivilegeEscalation"] = True
        candidate = PRIVATE / "runtime-privileged-dry-run.json"
        write_private(candidate, privileged)
        admission = subprocess.run(
            PREFIX + ["create", "--dry-run=server", "-f", str(candidate)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        write_private(PRIVATE / "runtime-admission.log", admission.stdout + admission.stderr)
        report["checks"]["restricted_namespace_rejects_privileged_pod"] = (
            admission.returncode != 0 and "violates PodSecurity" in admission.stderr
        )
        dns = {
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
            "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
        }
        server = {"podSelector": {"matchLabels": {"role": "server"}}}
        approved = {"podSelector": {"matchLabels": {"role": "approved"}}}
        create(
            [
                policy("default-deny", {}, policyTypes=["Ingress", "Egress"]),
                policy(
                    "dns",
                    {},
                    policyTypes=["Egress"],
                    egress=[
                        {
                            "to": [dns],
                            "ports": [{"protocol": protocol, "port": 53} for protocol in ("TCP", "UDP")],
                        }
                    ],
                ),
                policy(
                    "server",
                    {"matchLabels": {"role": "server"}},
                    policyTypes=["Ingress"],
                    ingress=[{"from": [approved], "ports": [{"protocol": "TCP", "port": 8080}]}],
                ),
                policy(
                    "approved",
                    {"matchLabels": {"role": "approved"}},
                    policyTypes=["Egress"],
                    egress=[{"to": [server], "ports": [{"protocol": "TCP", "port": 8080}]}],
                ),
                {
                    "apiVersion": "v1",
                    "kind": "ConfigMap",
                    "metadata": {"name": "response", "namespace": namespace},
                    "data": {"index.html": marker},
                },
                deployment("server", namespace, "server"),
                deployment("approved", namespace, "approved"),
                deployment("denied", namespace, "denied"),
            ],
            "runtime-network-fixtures",
        )
        run(
            PREFIX
            + ["wait", "-n", namespace, "--for=condition=Available", "deployment", "--all", "--timeout=120s"],
            name="runtime-probes-ready",
        )
        server_ip = json.loads(
            run(
                PREFIX + ["get", "pods", "-l", "probe=server", "-n", namespace, "-o", "json"],
                name="runtime-server",
            )
        )["items"][0]["status"]["podIP"]
        code, output, _, elapsed = request(
            namespace, "approved", ["nslookup", "kubernetes.default.svc.cluster.local"], "runtime-dns"
        )
        report["checks"]["cluster_dns_resolves"] = code == 0 and "172.20.0.1" in output
        report["measurements"]["dns_seconds"] = elapsed
        command = ["wget", "-T", "3", "-q", "-O", "-", f"http://{server_ip}:8080/"]
        code, output, _, elapsed = request(namespace, "approved", command, "runtime-allowed")
        report["checks"]["allowed_http_returns_exact_fixture"] = code == 0 and output.strip() == marker
        report["measurements"]["allowed_http_seconds"] = elapsed
        code, _, error, elapsed = request(namespace, "denied", command, "runtime-denied")
        report["checks"]["unapproved_http_times_out"] = (
            code != 0 and elapsed >= 2.5 and "timed out" in error.lower()
        )
        report["measurements"]["denied_http_seconds"] = elapsed
        code, _, error, elapsed = request(
            namespace,
            "approved",
            ["wget", "-T", "3", "-q", "-O", "-", "http://169.254.169.254/latest/meta-data/"],
            "runtime-metadata-denied",
        )
        report["checks"]["ordinary_probe_metadata_http_times_out"] = (
            code != 0 and elapsed >= 2.5 and "timed out" in error.lower()
        )
        report["measurements"]["metadata_denial_seconds"] = elapsed
        if not all(report["checks"].values()):
            raise RuntimeError("A DNS/network/metadata experiment failed; inspect its private log.")
        started = time.monotonic()
        create(
            [
                {
                    "apiVersion": "storage.k8s.io/v1",
                    "kind": "StorageClass",
                    "metadata": {
                        "name": storage_class,
                        "labels": {"app.kubernetes.io/part-of": "idp-check", "fixture": token},
                    },
                    "provisioner": "ebs.csi.aws.com",
                    "volumeBindingMode": "WaitForFirstConsumer",
                    "reclaimPolicy": "Delete",
                    "parameters": {
                        "type": "gp3",
                        "encrypted": "true",
                        "tagSpecification_1": "Project=idp-check",
                        "tagSpecification_2": "Fixture=" + token,
                    },
                },
                {
                    "apiVersion": "v1",
                    "kind": "PersistentVolumeClaim",
                    "metadata": {"name": "data", "namespace": namespace},
                    "spec": {
                        "accessModes": ["ReadWriteOnce"],
                        "storageClassName": storage_class,
                        "resources": {"requests": {"storage": "1Gi"}},
                    },
                },
                deployment("writer", namespace, "storage", storage="data"),
            ],
            "runtime-storage-fixtures",
        )
        run(
            PREFIX
            + ["wait", "-n", namespace, "--for=condition=Available", "deployment/writer", "--timeout=120s"],
            name="runtime-volume-ready",
        )
        report["measurements"]["volume_provision_and_mount_seconds"] = time.monotonic() - started
        claim = json.loads(
            run(PREFIX + ["get", "pvc", "data", "-n", namespace, "-o", "json"], name="runtime-claim")
        )
        pv = json.loads(
            run(PREFIX + ["get", "pv", claim["spec"]["volumeName"], "-o", "json"], name="runtime-volume")
        )
        volume_id = pv["spec"]["csi"]["volumeHandle"]
        write_private(
            PRIVATE / "runtime-fixture-owner.json",
            {
                "fixture_id": token,
                "namespace": namespace,
                "namespace_uid": namespace_uid,
                "storage_class": storage_class,
                "volume_id": volume_id,
            },
        )
        volume = aws(["ec2", "describe-volumes", "--volume-ids", volume_id], name="runtime-ebs-volume")[
            "Volumes"
        ][0]
        tags = {t["Key"]: t["Value"] for t in volume["Tags"]}
        report["checks"]["one_gib_encrypted_gp3_owned_volume"] = (
            volume["Encrypted"]
            and volume["VolumeType"] == "gp3"
            and volume["Size"] == 1
            and tags.get("Fixture") == token
            and tags.get("Project") == "idp-check"
        )
        code, _, _, _ = request(
            namespace,
            "writer",
            ["sh", "-c", f"printf '%s' '{marker}' > /data/proof.txt; sync"],
            "runtime-write",
        )
        if code:
            raise RuntimeError("The fixture volume write failed.")
        started = time.monotonic()
        run(
            PREFIX
            + [
                "delete",
                "deployment",
                "writer",
                "-n",
                namespace,
                "--cascade=foreground",
                "--wait=true",
                "--timeout=90s",
            ],
            name="runtime-remove-writer",
        )
        create([deployment("reader", namespace, "storage", storage="data")], "runtime-reader")
        run(
            PREFIX
            + ["wait", "-n", namespace, "--for=condition=Available", "deployment/reader", "--timeout=120s"],
            name="runtime-reader-ready",
        )
        code, output, _, _ = request(namespace, "reader", ["cat", "/data/proof.txt"], "runtime-read")
        report["checks"]["data_survives_pod_replacement"] = code == 0 and output == marker
        report["measurements"]["pod_replacement_and_data_check_seconds"] = time.monotonic() - started
    except Exception as failure:
        report["failure_type"] = type(failure).__name__
    finally:
        try:
            if created:
                owner = json.loads(
                    run(PREFIX + ["get", "namespace", namespace, "-o", "json"], name="runtime-cleanup-owner")
                )
                if (
                    owner["metadata"]["uid"] != namespace_uid
                    or owner["metadata"]["labels"].get("fixture") != token
                ):
                    raise RuntimeError("Fixture ownership changed; cleanup stopped.")
                run(
                    PREFIX + ["delete", "namespace", namespace, "--wait=true", "--timeout=120s"],
                    name="runtime-cleanup-namespace",
                )
                existing_class = run(
                    PREFIX + ["get", "storageclass", storage_class, "--ignore-not-found", "-o", "json"],
                    name="runtime-cleanup-class-owner",
                )
                if (
                    existing_class
                    and json.loads(existing_class)["metadata"].get("labels", {}).get("fixture") != token
                ):
                    raise RuntimeError("Storage class ownership changed; cleanup stopped.")
                run(
                    PREFIX + ["delete", "storageclass", storage_class, "--ignore-not-found=true"],
                    name="runtime-cleanup-class",
                )
            if volume_id:
                for _ in range(15):
                    remaining = aws(
                        ["ec2", "describe-volumes", "--filters", f"Name=volume-id,Values={volume_id}"],
                        name="runtime-cleanup-volume",
                    )["Volumes"]
                    if not remaining:
                        break
                    time.sleep(2)
                report["checks"]["fixture_ebs_volume_removed"] = not remaining
            report["checks"]["fixture_namespace_and_class_removed"] = True
        except Exception as failure:
            report["cleanup_failure_type"] = type(failure).__name__
            report["checks"]["fixture_namespace_and_class_removed"] = False
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            len(report["checks"]) == 9 and all(report["checks"].values()) and "failure_type" not in report
        )
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError(
            "AWS runtime experiment needs investigation; its report and private logs are preserved."
        )
    return report


def show():
    report = json.loads(REPORT.read_text())
    return {
        key: report[key]
        for key in (
            "source_commit",
            "fixture_id",
            "started_at",
            "finished_at",
            "region",
            "checks",
            "measurements",
            "success",
            "limits",
        )
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show"])
    args = parser.parse_args()
    print(json.dumps(check() if args.command == "check" else show(), indent=2))
