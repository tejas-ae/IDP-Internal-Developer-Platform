"""Operator preparation; the cloud worker receives no identity or plan-creation authority."""

import hashlib
import json
import subprocess
import uuid

import psycopg
import terraform_job_check as jobs
from psycopg.rows import dict_row

from platform_core.cloud_bootstrap import PRIVATE, ROOT, run, write_private
from platform_core.cloud_system_network import PREFIX, check_policies
from platform_core.operator_terraform import apply, environment, paths, plan
from platform_core.runner_contract import digest
from platform_core.runner_jobs import role_objects
from platform_core.runner_kube import KubeRunner, ensure_admission_ready


def prepare(settings, operation_id, namespace, queue):
    check_policies()
    with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as connection:
        request = connection.execute(
            """SELECT o.*,s.desired_state,s.generation AS current_generation
            FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id
            WHERE o.id=%s FOR UPDATE OF s,o""",
            (operation_id,),
        ).fetchone()
        if (
            request is None
            or request["state"] != "accepted"
            or request["generation"] != request["current_generation"]
            or request["desired_state"] != "present"
            or request["kind"] != "create"
        ):
            raise RuntimeError("prepare_only_a_current_unstarted_create_request")
        connection.execute("SELECT catalog.route_cloud_request(%s,%s,%s)", (operation_id, namespace, queue))
    sid = str(request["service_id"])
    operation_id = str(operation_id)
    directory = PRIVATE / "requests" / operation_id
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    journal_path = directory / "operator.json"
    if journal_path.exists():
        raise RuntimeError("reconcile_existing_request_preparation")
    selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
    image_report = json.loads((ROOT / "evidence/aws-foundations/terraform-runner-image.json").read_text())
    if (
        not image_report.get("image_pushed")
        or image_report.get("repository_removed")
        or image["source_commit"] != image_report["source_commit"]
        or image["image_digest"] != image_report["image_digest"]
        or any(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != checksum
            for name, checksum in image_report["input_checksums"].items()
        )
    ):
        raise RuntimeError("prepare_a_fresh_trusted_runner_image")
    review = plan("identity", sid, "create")
    result = apply("identity", sid, review["plan_sha256"])
    if not result["success"]:
        raise RuntimeError("identity_apply_requires_reconciliation")
    identity_directory, _ = paths("identity", sid)
    contract = json.loads(
        run(
            ["terraform", "-chdir=infra/runner-identity", "output", "-json", "contract"],
            env=environment(identity_directory),
            name="request-identity-contract",
        )
    )
    ns = contract["namespace"]
    fixture = operation_id.replace("-", "")[:12]
    client = KubeRunner(PREFIX, ns, directory)
    if client.get("namespace", ns) is not None:
        raise RuntimeError("existing_request_namespace_requires_reconciliation")
    journal = {
        "service_id": sid,
        "operation_id": operation_id,
        "fixture": fixture,
        "namespace": ns,
        "role_name": contract["role_name"],
        "denied_role": "idp-denied-" + fixture,
        "repository": contract["repository_name"],
        "bucket": selected["state_bucket_name"],
        "state_keys": [contract["state_key"], contract["state_key"] + ".tflock"],
        "directory": str(directory),
        "identity_managed_by_terraform": True,
        "completed": False,
    }
    write_private(journal_path, journal)
    client.create(
        [
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {
                    "name": ns,
                    "labels": {
                        "fixture": fixture,
                        "request-operation": operation_id,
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
        "request-namespace",
    )
    journal["namespace_uid"] = client.get("namespace", ns)["metadata"]["uid"]
    write_private(journal_path, journal)
    network = jobs.identities.network_and_job(
        ns,
        fixture,
        contract,
        selected,
        image,
        journal,
        "services/" + str(uuid.uuid4()) + "/terraform.tfstate",
    )[0]
    client.create([network], "request-network")
    record, raw, backend = jobs.make_plan(
        journal, selected, image, mode="create", generation=request["generation"], operation_id=operation_id
    )
    job, objects = jobs.select_operation(client, record, raw, image, fixture)
    jobs.identities.wait_for_identity_injection(job)
    client.call(["label", "namespace", ns, "idp-runner=controlled"], "request-enable-admission")
    client.create(role_objects(ns), "request-submitter-role")
    ensure_admission_ready(client, job)
    material = directory / "worker"
    material.mkdir(mode=0o700)
    response = subprocess.run(
        PREFIX + ["create", "token", "submitter", "-n", ns, "--duration=15m"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if response.returncode:
        raise RuntimeError("request_token_issue_failed_no_response_logged")
    token = response.stdout.strip()
    configuration = json.loads(
        client.call(
            ["config", "view", "--minify", "--flatten", "--raw", "-o", "json"],
            "request-cluster-configuration",
        ).stdout
    )["clusters"][0]["cluster"]
    write_private(
        material / "runner.json",
        {
            "server": configuration["server"],
            "certificate_authority_data": configuration["certificate-authority-data"],
            "token": token,
            "namespace": ns,
        },
    )
    del token, response
    with psycopg.connect(settings.conninfo("owner")) as connection:
        connection.execute(
            "SELECT catalog.select_runner_job(%s,%s::jsonb,%s,%s,%s)",
            (operation_id, json.dumps(job), digest(job), digest(record), record["expires_at"]),
        )
    journal.update(job=job, backend=backend, admission_objects=objects, material_directory=str(material))
    write_private(journal_path, journal)
    return journal
