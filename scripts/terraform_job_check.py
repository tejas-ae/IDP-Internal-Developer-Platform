"""Exercise real selected-plan ECR creation/deletion through restricted, recoverable EKS Jobs."""

import argparse
import base64
import hashlib
import json
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cloud_runner_identity_check as identities

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, identity, run, share_provider, write_private
from platform_core.cloud_foundation import committed, serialized, state_snapshot
from platform_core.cloud_system_network import PREFIX, check_policies
from platform_core.runner_contract import digest, template_digest, validate_approval, validate_plan
from platform_core.runner_image import selected_receipt
from platform_core.runner_jobs import admission_objects, job_manifest, role_objects
from platform_core.runner_kube import KubeRunner, ensure_admission_ready, exercise_admission

REPORT = ROOT / "evidence/aws-foundations/terraform-job-check.json"
JOURNAL = PRIVATE / "terraform-job-fixture.json"


def inputs():
    names = [
        "scripts/terraform_job_check.py",
        "scripts/cloud_runner_identity_check.py",
        "src/platform_core/runner_contract.py",
        "src/platform_core/runner_image.py",
        "src/platform_core/runner_jobs.py",
        "src/platform_core/runner_kube.py",
        "src/platform_core/cloud_bootstrap.py",
        "src/platform_core/cloud_foundation.py",
        "src/platform_core/cloud_system_network.py",
        "deploy/aws/system-network.json",
        "infra/service/main.tf",
        "infra/service/.terraform.lock.hcl",
    ]
    names += [
        str(p.relative_to(ROOT))
        for folder in ["runner-access", "state-access"]
        for p in (ROOT / "infra/modules" / folder).glob("*.tf")
    ]
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(names)}


def environment(directory):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("TF_VAR_", "TF_CLI_ARGS", "TF_LOG", "TF_WORKSPACE", "TF_DATA_DIR"))
    }
    env.update(
        TF_DATA_DIR=str(directory / "operator-data"), TF_WORKSPACE="default", AWS_DEFAULT_REGION="us-east-1"
    )
    return share_provider(env, PRIVATE)


def render_contract(selected, directory, service_id):
    values = {
        "account_id": selected["account_id"],
        "cluster_name": "idp-development",
        "state_bucket_name": selected["state_bucket_name"],
        "service_id": service_id,
    }
    path = directory / "identity.tfvars.json"
    write_private(path, values)
    env = environment(directory)
    env.update(
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        TF_DATA_DIR=str(directory / "contract-data"),
    )
    for key in list(env):
        if key.startswith(("AWS_ACCESS_KEY", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE")):
            env.pop(key)
    prefix = ["terraform", "-chdir=infra/modules/runner-access"]
    run(prefix + ["init", "-backend=false", "-input=false", "-no-color"], env=env, name="job-identity-init")
    run(
        prefix
        + [
            "apply",
            "-auto-approve",
            "-input=false",
            "-no-color",
            "-state=" + str(directory / "contract.tfstate"),
            "-var-file=" + str(path),
        ],
        env=env,
        name="job-identity-render",
    )
    return json.loads(
        run(
            prefix + ["output", "-state=" + str(directory / "contract.tfstate"), "-json", "contract"],
            env=env,
            name="job-identity-output",
        )
    )


def repository_absent(name):
    response = aws(["ecr", "describe-repositories"], name="job-repository-inventory")
    if response.get("nextToken"):
        raise RuntimeError("incomplete_repository_inventory")
    return not any(row["repositoryName"] == name for row in response["repositories"])


def make_plan(journal, selected, image, *, mode, generation, delay=0, operation_id=None):
    directory = Path(journal["directory"])
    operation = operation_id or str(uuid.uuid4())
    variables = {"account_id": selected["account_id"], "service_id": journal["service_id"]}
    backend = {
        "bucket": journal["bucket"],
        "key": journal["state_keys"][0],
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": "workspace-discovery/services/" + journal["service_id"],
        "allowed_account_ids": [selected["account_id"]],
    }
    write_private(directory / "backend.json", backend)
    write_private(directory / "service.tfvars.json", variables)
    prefix = ["terraform", "-chdir=infra/service"]
    env = environment(directory)
    run(
        prefix
        + [
            "init",
            "-reconfigure",
            "-input=false",
            "-lockfile=readonly",
            "-no-color",
            "-backend-config=" + str(directory / "backend.json"),
        ],
        env=env,
        name="job-plan-init",
    )
    configured = json.loads((directory / "operator-data/terraform.tfstate").read_text())["backend"]["config"]
    if any(configured.get(key) != value for key, value in backend.items()):
        raise RuntimeError("operator_backend_mismatch")
    saved = directory / (operation + ".tfplan")
    run(
        prefix
        + [
            "plan",
            "-input=false",
            "-no-color",
            "-lock-timeout=5s",
            "-var-file=" + str(directory / "service.tfvars.json"),
            "-out=" + str(saved),
        ]
        + (["-destroy"] if mode == "delete" else []),
        env=env,
        name="job-plan-" + mode,
    )
    raw = saved.read_bytes()
    plan = json.loads(run(prefix + ["show", "-json", str(saved)], env=env, name="job-plan-json-" + mode))
    now = datetime.now(UTC)
    actor = identity(selected["account_id"])
    record = {
        "version": 1,
        "service_id": journal["service_id"],
        "operation_id": operation,
        "generation": generation,
        "mode": mode,
        "source_commit": image["source_commit"],
        "template_sha256": template_digest(ROOT / "infra/service"),
        "backend": backend,
        "inputs": variables,
        "plan_sha256": hashlib.sha256(raw).hexdigest(),
        "approved_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=30)).isoformat(),
        "reviewer_principal_id": actor["UserId"],
        "observation_delay_seconds": delay,
    }
    validate_plan(plan, record)
    validate_approval(
        record,
        record_sha=digest(record),
        plan_bytes=raw,
        environment={
            "RUNNER_SERVICE_ID": journal["service_id"],
            "RUNNER_OPERATION_ID": operation,
            "RUNNER_GENERATION": str(generation),
            "RUNNER_APPROVAL_SHA256": digest(record),
        },
        template_sha=template_digest(ROOT / "infra/service"),
        source_commit=image["source_commit"],
    )
    write_private(directory / (operation + "-approval.json"), record)
    return record, raw, backend


def select_operation(client, record, raw, image, fixture, *, corrupt=False):
    job, parameters = job_manifest(
        client.namespace, image["repository_uri"] + "@" + image["image_digest"], record, digest(record)
    )
    bundle = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": parameters["data"]["bundleName"], "namespace": client.namespace},
        "immutable": True,
        "data": {"approval.json": json.dumps(record)},
        "binaryData": {"approved.tfplan": base64.b64encode(raw + (b"changed" if corrupt else b"")).decode()},
    }
    if len(json.dumps(bundle)) >= 900000:
        raise RuntimeError("approval_bundle_too_large")
    client.create([bundle], "immutable-approval-" + record["operation_id"])
    return job, pin_operation(client, parameters, fixture)


def pin_operation(client, parameters, fixture):
    """Point the namespace's admission rules at one exact Job. Refuse while another Job still runs."""
    existing = client.get("configmap", "runner-contract")
    if existing:
        jobs = json.loads(
            client.call(
                ["get", "jobs", "-n", client.namespace, "-o", "json"], "selection-writer-check"
            ).stdout
        )["items"]
        for current in jobs:
            terminal = any(
                c.get("status") == "True" and c["type"] in {"Complete", "Failed"}
                for c in current.get("status", {}).get("conditions", [])
            )
            if not terminal:
                raise RuntimeError("selection_change_while_writer_active")
        parameters["metadata"]["resourceVersion"] = existing["metadata"]["resourceVersion"]
        path = client.directory / "selected-parameters.json"
        write_private(path, parameters)
        client.call(["replace", "-f", str(path)], "select-next-operation")
    else:
        client.create([parameters], "selected-operation")
    objects = admission_objects(client.namespace, fixture, parameters["data"])
    ready_policies(client, objects)
    return objects


def ready_policies(client, objects):
    for item in objects:
        name = item["metadata"]["name"]
        current = client.get(item["kind"], name)
        if current:
            if current["metadata"].get("labels", {}).get("fixture") != item["metadata"]["labels"]["fixture"]:
                raise RuntimeError("admission_policy_ownership_changed")
            item["metadata"]["resourceVersion"] = current["metadata"]["resourceVersion"]
            path = client.directory / (name + "-selected.json")
            write_private(path, item)
            client.call(["replace", "-f", str(path)], "rotate-selected-admission")
        else:
            client.create([item], "runner-admission-objects")
    for item in objects:
        if item["kind"] != "ValidatingAdmissionPolicy":
            continue
        for _ in range(30):
            policy = json.loads(
                client.call(
                    ["get", "validatingadmissionpolicy", item["metadata"]["name"], "-o", "json"],
                    "runner-policy-ready",
                ).stdout
            )
            if policy.get("status", {}).get("observedGeneration") == policy["metadata"]["generation"]:
                if policy.get("status", {}).get("typeChecking", {}).get("expressionWarnings"):
                    raise RuntimeError("runner_policy_type_warnings")
                break
            time.sleep(1)
        else:
            raise RuntimeError("runner_policy_not_ready")


def result_for(client, job):
    response = client.call(
        ["logs", "-n", client.namespace, "job/" + job["metadata"]["name"]],
        "runner-result-" + job["metadata"]["name"],
    )
    lines = [line for line in response.stdout.splitlines() if line.startswith("{")]
    return json.loads(lines[-1])


def finish_cleanup(journal, client, objects, backend, recovery):
    jobs = json.loads(
        client.call(["get", "jobs", "-n", client.namespace, "-o", "json"], "cleanup-job-inventory").stdout
    )["items"]
    if any(
        not any(
            c.get("status") == "True" and c["type"] in {"Complete", "Failed"}
            for c in j.get("status", {}).get("conditions", [])
        )
        for j in jobs
    ):
        raise RuntimeError("active_writer_cleanup_forbidden")
    if not repository_absent(journal["repository"]):
        raise RuntimeError("repository_not_destroyed_by_runner")
    summary = state_snapshot(backend, recovery, "final")
    if not summary["backup_verified"] or summary["tracked_resource_count"] != 0:
        raise RuntimeError("nonempty_state_cleanup_forbidden")
    for key in journal["state_keys"][:2]:
        for index, version in enumerate(identities.state_versions(journal["bucket"], key)):
            inventory = aws(
                ["s3api", "list-object-versions", "--bucket", journal["bucket"], "--prefix", key],
                name="job-state-marker-inventory",
            )
            if any(
                row["VersionId"] == version["VersionId"] and row["Key"] == key
                for row in inventory.get("DeleteMarkers", [])
            ):
                continue
            destination = recovery / (
                hashlib.sha256(key.encode()).hexdigest()[:8] + "-" + str(index) + ".json"
            )
            write_private(destination, "")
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
                name="job-state-exact-backup",
            )
            data = json.loads(destination.read_text())
            if key.endswith(".tflock"):
                if data.get("Path") != journal["bucket"] + "/" + journal["state_keys"][0]:
                    raise RuntimeError("lock_history_ownership_mismatch")
            elif data.get("version") != 4 or any(
                r.get("type") != "aws_ecr_repository"
                or r.get("name") != "service"
                or any(
                    i.get("attributes", {}).get("name") != journal["repository"]
                    for i in r.get("instances", [])
                )
                for r in data.get("resources", [])
            ):
                raise RuntimeError("state_history_ownership_mismatch")
        versions = identities.state_versions(journal["bucket"], key)
        if versions:
            removed = aws(
                [
                    "s3api",
                    "delete-objects",
                    "--bucket",
                    journal["bucket"],
                    "--delete",
                    json.dumps({"Objects": versions, "Quiet": True}),
                ],
                name="job-fixture-state-remove",
            )
            if removed.get("Errors"):
                raise RuntimeError("fixture_version_cleanup_failed")
    identities.cleanup(journal, journal_path=JOURNAL)
    for item in reversed(objects):
        name = item["metadata"]["name"]
        observed = json.loads(
            client.call(["get", item["kind"], name, "-o", "json"], "cleanup-policy-owner").stdout
        )
        if observed["metadata"].get("labels", {}).get("fixture") != journal["fixture"]:
            raise RuntimeError("policy_ownership_changed")
        client.call(["delete", item["kind"], name], "cleanup-owned-policy")
    return summary


@serialized
def check():
    snapshot = inputs()
    revision = committed(snapshot)
    check_policies()
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("cleanup_complete"):
        raise RuntimeError("reconcile_existing_job_fixture_before_starting_another")
    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
    image_report = selected_receipt(ROOT, image)
    if (
        not image_report.get("image_pushed")
        or image_report.get("repository_removed")
        or any(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != checksum
            for name, checksum in image_report["input_checksums"].items()
        )
    ):
        raise RuntimeError("runner_image_source_changed_or_removed")
    fixture, service_id = uuid.uuid4().hex[:12], str(uuid.uuid4())
    directory = PRIVATE / ("terraform-job-" + fixture)
    directory.mkdir(mode=0o700)
    contract = render_contract(selected, directory, service_id)
    journal = {
        "fixture": fixture,
        "service_id": service_id,
        "namespace": contract["namespace"],
        "role_name": contract["role_name"],
        "role_arn": f"arn:aws:iam::{selected['account_id']}:role/{contract['role_name']}",
        "boundary_arn": f"arn:aws:iam::{selected['account_id']}:policy/{contract['role_name']}-boundary",
        "denied_role": "idp-denied-" + fixture,
        "repository": contract["repository_name"],
        "bucket": selected["state_bucket_name"],
        "state_keys": [
            contract["state_key"],
            contract["state_key"] + ".tflock",
            "services/" + str(uuid.uuid4()) + "/terraform.tfstate",
        ],
        "directory": str(directory),
        "cleanup_complete": False,
    }
    if (
        not repository_absent(journal["repository"])
        or identities.role_if_present(journal["role_name"])
        or identities.kget("namespace", journal["namespace"])
        or any(identities.state_versions(journal["bucket"], key) for key in journal["state_keys"])
    ):
        raise RuntimeError("existing_fixture_target_no_adoption")
    write_private(JOURNAL, journal)
    client = KubeRunner(PREFIX, journal["namespace"], directory)
    objects = []
    recovery = ROOT.parent / ".private-recovery/job-runner" / fixture
    recovery.mkdir(parents=True, mode=0o700)
    report = {
        "classification": "Real EKS selected-plan Terraform repository lifecycle and admission experiment",
        "source_commit": revision,
        "input_checksums": snapshot,
        "runner_source_commit": image["source_commit"],
        "runner_image_digest": image["image_digest"],
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "limits": [
            "The deliberate pre-apply observation delay is excluded from Terraform execution timing.",
            "Operator-approved repository create/delete does not complete the developer service or CI/GitOps lifecycle.",
            "Partial-apply repair and interrupted Terraform writer cancellation remain separate experiments.",
        ],
    }
    try:
        tags = [{"Key": "Project", "Value": "idp-check"}, {"Key": "Fixture", "Value": fixture}]
        aws(
            [
                "iam",
                "create-policy",
                "--policy-name",
                journal["role_name"] + "-boundary",
                "--policy-document",
                contract["boundary_json"],
                "--tags",
                json.dumps(tags),
            ],
            name="job-boundary-create",
        )
        aws(
            [
                "iam",
                "create-role",
                "--role-name",
                journal["role_name"],
                "--assume-role-policy-document",
                contract["trust_json"],
                "--permissions-boundary",
                journal["boundary_arn"],
                "--tags",
                json.dumps(tags),
            ],
            name="job-role-create",
        )
        aws(
            [
                "iam",
                "put-role-policy",
                "--role-name",
                journal["role_name"],
                "--policy-name",
                "ServiceAccess",
                "--policy-document",
                contract["access_json"],
            ],
            name="job-access-attach",
        )
        ns = journal["namespace"]
        client.create(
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
                },
                {
                    "apiVersion": "v1",
                    "kind": "ServiceAccount",
                    "metadata": {"name": "terraform", "namespace": ns},
                    "automountServiceAccountToken": False,
                },
            ],
            "job-namespace",
        )
        journal["namespace_uid"] = client.get("namespace", ns)["metadata"]["uid"]
        write_private(JOURNAL, journal)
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
                journal["role_arn"],
                "--tags",
                json.dumps({"Project": "idp-check", "Fixture": fixture}),
            ],
            name="job-pod-identity",
        )
        network = identities.network_and_job(
            ns, fixture, contract, selected, image, journal, journal["state_keys"][2]
        )[0]
        client.create([network], "job-network")
        bad, raw, backend = make_plan(journal, selected, image, mode="create", generation=1)
        bad_job, objects = select_operation(client, bad, raw, image, fixture, corrupt=True)
        identities.wait_for_identity_injection(bad_job)
        client.call(["label", "namespace", ns, "idp-runner=controlled"], "enable-runner-admission")
        client.create(role_objects(ns), "delegate-job-submission")
        report["checks"].update(exercise_admission(client, bad_job))
        submitted = client.submit(bad_job)
        if client.observe(bad_job, uid=submitted["uid"], seconds=300)["status"] != "failed":
            raise RuntimeError("modified_plan_not_rejected")
        rejected = result_for(client, bad_job)
        report["checks"]["altered_plan_rejected_before_execution"] = (
            rejected.get("reason") == "plan_checksum" and rejected.get("stage") == "input_rejected"
        )
        report["checks"]["altered_plan_created_no_state_or_repository"] = not state_snapshot(
            backend, recovery, "after-rejected-plan"
        )["state_present"] and repository_absent(journal["repository"])
        approved, raw, backend = make_plan(journal, selected, image, mode="create", generation=2, delay=15)
        job, objects = select_operation(client, approved, raw, image, fixture)
        ensure_admission_ready(client, job)
        journal["active_job"] = job
        write_private(JOURNAL, journal)
        submitted = client.submit(job, discard_response=True)
        report["checks"]["lost_response_adopts_original_job"] = submitted["adopted"]
        observer = client.observe(job, uid=submitted["uid"], seconds=0.01)
        report["checks"]["observer_timeout_leaves_job_running"] = observer["status"] == "running"
        again = client.submit(job)
        report["checks"]["retry_keeps_job_uid"] = again["uid"] == submitted["uid"] and again["adopted"]
        if client.observe(job, uid=submitted["uid"], seconds=600)["status"] != "complete":
            raise RuntimeError("approved_create_failed")
        created = result_for(client, job)
        report["checks"]["approved_plan_creates_repository"] = created["success"] and not repository_absent(
            journal["repository"]
        )
        report["create_state"] = state_snapshot(backend, recovery, "after-create")
        report["checks"]["created_state_version_preserved"] = (
            report["create_state"]["backup_verified"]
            and report["create_state"]["tracked_resource_count"] == 1
        )
        approved_delete, raw, backend = make_plan(journal, selected, image, mode="delete", generation=3)
        deleting, objects = select_operation(client, approved_delete, raw, image, fixture)
        ensure_admission_ready(client, deleting)
        journal["active_job"] = deleting
        write_private(JOURNAL, journal)
        submitted = client.submit(deleting)
        if client.observe(deleting, uid=submitted["uid"], seconds=600)["status"] != "complete":
            raise RuntimeError("approved_delete_failed")
        deleted = result_for(client, deleting)
        report["checks"]["approved_plan_deletes_repository"] = deleted["success"] and repository_absent(
            journal["repository"]
        )
        report["delete_state"] = finish_cleanup(journal, client, objects, backend, recovery)
        report["checks"]["owned_fixture_cleanup_and_private_state_backups"] = json.loads(JOURNAL.read_text())[
            "cleanup_complete"
        ]
        report["measurements"] = {
            "create_terraform_seconds": created["terraform_seconds"],
            "delete_terraform_seconds": deleted["terraform_seconds"],
            "create_memory_peak_bytes": created.get("container_memory_peak_bytes"),
            "delete_memory_peak_bytes": deleted.get("container_memory_peak_bytes"),
            "manual_effort_minutes": None,
            "manual_baseline_available": False,
        }
        report["success"] = all(report["checks"].values())
    except Exception as failure:
        report["failure_type"] = type(failure).__name__
        report["failure_step"] = str(failure)
        report["recovery_required"] = not json.loads(JOURNAL.read_text()).get("cleanup_complete")
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError("job_experiment_requires_reconciliation_no_active_job_was_deleted")
    return report


def show():
    report = json.loads(REPORT.read_text())
    checks = report["checks"]
    return {
        "source_commit": report["source_commit"],
        "runner_source_commit": report["runner_source_commit"],
        "fixture_id": report["fixture_id"],
        "started_at": report["started_at"],
        "finished_at": report["finished_at"],
        "passing_checks": f"{sum(value is True for value in checks.values())}/{len(checks)}",
        "verification_groups": {
            "admission_and_rbac": all(
                value
                for key, value in checks.items()
                if key.startswith(("reject_", "deny_", "policy_", "approved_job_"))
            ),
            "altered_plan_rejected": checks.get("altered_plan_rejected_before_execution", False),
            "same_job_after_lost_response": checks.get("lost_response_adopts_original_job", False)
            and checks.get("retry_keeps_job_uid", False),
            "observer_leaves_writer_running": checks.get("observer_timeout_leaves_job_running", False),
            "actual_repository_create_delete": checks.get("approved_plan_creates_repository", False)
            and checks.get("approved_plan_deletes_repository", False),
            "state_backups_and_owned_cleanup": checks.get("created_state_version_preserved", False)
            and checks.get("owned_fixture_cleanup_and_private_state_backups", False),
        },
        "measurements": report.get("measurements", {}),
        "success": report["success"],
        "limits": report["limits"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show"])
    args = parser.parse_args()
    result = check() if args.command == "check" else show()
    result.pop("input_checksums", None)
    print(json.dumps(result, indent=2))
