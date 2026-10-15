"""Read the completed fixture's actual absence and preserve final state copies."""

import hashlib
import json
from datetime import UTC, datetime

import psycopg

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_foundation import committed, state_snapshot
from platform_core.cloud_system_network import PREFIX
from platform_core.config import Settings
from platform_core.operator_terraform import optional_aws, selected
from platform_core.runner_kube import KubeRunner


def check():
    names = [
        "scripts/cloud_workflow_cleanup.py",
        "src/platform_core/cloud_bootstrap.py",
        "src/platform_core/cloud_foundation.py",
        "src/platform_core/cloud_system_network.py",
        "src/platform_core/operator_terraform.py",
        "src/platform_core/runner_kube.py",
    ]
    snapshot = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
    revision = committed(snapshot)
    fixture = json.loads((PRIVATE / "cloud-workflow-fixture.json").read_text())
    original = json.loads((ROOT / "evidence/aws-foundations/cloud-workflow-check.json").read_text())
    if not fixture["completed"] or not original["success"] or original["fixture_id"] != fixture["fixture"]:
        raise RuntimeError("cleanup_audit_requires_the_completed_original_fixture")
    path = PRIVATE / "requests" / fixture["operation_id"] / "operator.json"
    request = json.loads(path.read_text())
    sid = fixture["service_id"]
    if request["service_id"] != sid or request["operation_id"] != fixture["operation_id"]:
        raise RuntimeError("cleanup_audit_request_identity_mismatch")
    directory = ROOT.parent / ".private-recovery/workflows" / fixture["fixture"] / "absence"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    api = KubeRunner(PREFIX, request["namespace"], directory)
    variables, identity_backend = selected("identity", sid)
    role = request["role_name"]
    checks = {"completed_original_fixture": True}
    checks["namespace_and_jobs_absent"] = api.get("namespace", request["namespace"]) is None
    checks["all_four_admission_objects_absent"] = len(request["admission_objects"]) == 4 and all(
        api.get(item["kind"], item["metadata"]["name"]) is None for item in request["admission_objects"]
    )
    checks["role_and_boundary_absent"] = (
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
        is None
    )
    associations = aws(
        [
            "eks",
            "list-pod-identity-associations",
            "--cluster-name",
            "idp-development",
            "--namespace",
            request["namespace"],
            "--service-account",
            "terraform",
        ],
        name="cloud-workflow-association-absence",
    )
    checks["association_absent"] = not associations.get("nextToken") and not associations["associations"]
    image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
    for label, repository in [("service", request["repository"]), ("runner_image", image["repository_name"])]:
        checks[label + "_repository_absent"] = (
            optional_aws(
                ["ecr", "describe-repositories", "--repository-names", repository],
                "RepositoryNotFoundException",
                directory,
            )
            is None
        )
    states = {}
    for label, backend in [("service", request["backend"]), ("identity", identity_backend)]:
        states[label] = state_snapshot(backend, directory, label)
        checks[label + "_state_empty_and_backed_up"] = (
            states[label]["state_present"]
            and states[label]["backup_verified"]
            and states[label]["tracked_resource_count"] == 0
        )
        checks[label + "_current_lock_absent"] = (
            optional_aws(
                ["s3api", "head-object", "--bucket", backend["bucket"], "--key", backend["key"] + ".tflock"],
                "404",
                directory,
            )
            is None
        )
    containers = run(
        ["docker", "ps", "-aq", "--filter", "label=Fixture=" + fixture["fixture"]],
        name="cloud-workflow-container-absence",
    )
    checks["owned_local_containers_absent"] = not containers.strip()
    with psycopg.connect(Settings.load(ROOT).conninfo("admin")) as connection:
        checks["isolated_catalog_absent"] = (
            connection.execute(
                "SELECT 1 FROM pg_database WHERE datname=%s", (fixture["database"],)
            ).fetchone()
            is None
        )
    report = {
        "classification": "Independent read-only cloud workflow fixture cleanup audit",
        "source_commit": revision,
        "input_checksums": snapshot,
        "original_source_commit": original["source_commit"],
        "fixture_id": fixture["fixture"],
        "service_id": sid,
        "observed_at": datetime.now(UTC).isoformat(),
        "checks": checks,
        "retained_states": states,
        "success": all(checks.values()),
        "limits": [
            "Empty versioned state and private histories remain for final owned teardown.",
            "Shared EKS, worker, networking and backend remain running and charging.",
            "Absence reads do not establish application delivery, backup restoration or broader capacity.",
        ],
    }
    if report["success"]:
        request.update(completed=True, cleanup_audited_at=report["observed_at"])
        write_private(path, request)
    (ROOT / "evidence/aws-foundations/cloud-workflow-cleanup.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    return report


if __name__ == "__main__":
    report = check()
    print(json.dumps({key: value for key, value in report.items() if key != "input_checksums"}, indent=2))
    raise SystemExit(0 if report["success"] else 1)
