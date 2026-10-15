"""Exercise admission against the isolated local API; no AWS credential or workload use."""

import hashlib
import json
import subprocess
import time
import uuid
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import PRIVATE, ROOT
from platform_core.runner_jobs import admission_objects, job_manifest, role_objects
from platform_core.runner_kube import KubeRunner, exercise_admission


def check():
    fixture = uuid.uuid4().hex[:12]
    namespace = "idp-admission-" + fixture
    prefix = ["kubectl", "--kubeconfig", str(ROOT / ".local/kubeconfig"), "--context", "kind-idp-local"]
    client = KubeRunner(prefix, namespace, PRIVATE / ("admission-local-" + fixture))
    source_names = [
        "src/platform_core/runner_jobs.py",
        "src/platform_core/runner_kube.py",
        "scripts/runner_admission_check.py",
    ]
    report = {
        "classification": "Real local Kubernetes API admission/RBAC check; no AWS enforcement or workload execution",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "input_checksums": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in source_names
        },
        "started_at": datetime.now(UTC).isoformat(),
        "fixture_id": fixture,
        "checks": {},
        "success": False,
    }
    approval = {"operation_id": str(uuid.uuid4()), "service_id": str(uuid.uuid4()), "generation": 1}
    expected, contract = job_manifest(
        namespace, "example.invalid/runner@sha256:" + "0" * 64, approval, "a" * 64
    )
    objects = admission_objects(namespace, fixture, contract["data"])
    try:
        client.create(
            [
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {
                        "name": namespace,
                        "labels": {"fixture": fixture, "idp-runner": "controlled"},
                    },
                }
            ],
            "namespace",
        )
        client.create([contract, *role_objects(namespace)], "parameters-and-roles")
        client.create(objects, "admission-policies")
        for _ in range(20):
            response = client.call(
                ["get", "validatingadmissionpolicies", "idp-runner-job-" + fixture, "-o", "json"],
                "policy-status",
            )
            policy = json.loads(response.stdout)
            if policy.get("status", {}).get("observedGeneration") == policy["metadata"]["generation"]:
                if policy.get("status", {}).get("typeChecking", {}).get("expressionWarnings"):
                    raise RuntimeError("admission_policy_type_warnings")
                break
            time.sleep(1)
        else:
            raise RuntimeError("admission_policy_not_observed")
        report["checks"].update(exercise_admission(client, expected))
        report["success"] = all(report["checks"].values())
    except Exception as failure:
        report["failure_type"] = type(failure).__name__
        report["failure_step"] = str(failure)
    finally:
        client.call(
            ["delete", "namespace", namespace, "--ignore-not-found=true", "--wait=true", "--timeout=60s"],
            "namespace-cleanup",
        )
        for item in reversed(objects):
            client.call(
                ["delete", item["kind"], item["metadata"]["name"], "--ignore-not-found=true"],
                "policy-cleanup",
            )
        report["checks"]["owned_namespace_and_policies_removed"] = True
        report["finished_at"] = datetime.now(UTC).isoformat()
        (ROOT / "evidence/aws-foundations/runner-admission-local.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )
    print(json.dumps({key: value for key, value in report.items() if key != "input_checksums"}, indent=2))
    if not report["success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    check()
