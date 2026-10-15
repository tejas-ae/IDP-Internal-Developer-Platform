"""Submit approved Jobs once; observers reconnect without deleting writers."""

import json
import subprocess
import time
from copy import deepcopy
from pathlib import Path

from platform_core.cloud_bootstrap import write_private
from platform_core.runner_contract import Rejected, digest
from platform_core.runner_jobs import verify_existing_job


class KubeRunner:
    def __init__(self, prefix, namespace, directory):
        self.prefix = prefix
        self.namespace = namespace
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.submitter = f"system:serviceaccount:{namespace}:submitter"

    def call(self, arguments, label, *, delegated=False, allowed=False):
        prefix = self.prefix + (["--as=" + self.submitter] if delegated else [])
        result = subprocess.run(prefix + arguments, capture_output=True, text=True, timeout=180, check=False)
        write_private(self.directory / (label + ".log"), result.stdout + result.stderr)
        if result.returncode and not allowed:
            raise RuntimeError(label)
        return result

    def get(self, kind, name, *, delegated=False):
        result = self.call(
            ["get", kind, name, "-n", self.namespace, "--ignore-not-found", "-o", "json"],
            "get-" + kind,
            delegated=delegated,
        )
        return json.loads(result.stdout) if result.stdout.strip() else None

    def create(self, objects, label, *, delegated=False, dry_run=False, allowed=False):
        path = self.directory / (label + ".json")
        write_private(path, {"apiVersion": "v1", "kind": "List", "items": objects})
        args = ["create", "-f", str(path), "-o", "json"] + (["--dry-run=server"] if dry_run else [])
        return self.call(args, label, delegated=delegated, allowed=allowed)

    def submit(self, expected, *, discard_response=False):
        name = expected["metadata"]["name"]
        journal = self.directory / (name + "-submission.json")
        previous = json.loads(journal.read_text()) if journal.exists() else None
        selected_digest = digest(expected)
        if previous and previous["expected_digest"] != selected_digest:
            raise Rejected("submission_selection_changed")
        existing = self.get("job", name, delegated=True)
        if existing:
            uid = verify_existing_job(existing, expected)
            if previous and previous.get("uid") and uid != previous["uid"]:
                raise Rejected("original_job_replaced")
            write_private(journal, {"expected_digest": selected_digest, "attempted": True, "uid": uid})
            return {"uid": uid, "adopted": True}
        if previous:
            raise Rejected("original_job_missing_reconcile_before_retry")
        write_private(journal, {"expected_digest": selected_digest, "attempted": True})
        response = self.create([expected], "submit-" + name, delegated=True, allowed=True)
        existing = self.get("job", name, delegated=True)
        if not existing:
            raise RuntimeError("submission_outcome_unknown_no_second_create")
        uid = verify_existing_job(existing, expected)
        write_private(journal, {"expected_digest": selected_digest, "attempted": True, "uid": uid})
        if discard_response or response.returncode:
            return self.submit(expected)
        return {"uid": uid, "adopted": False}

    def observe(self, expected, *, uid, seconds):
        started = time.monotonic()
        while True:
            current = self.get("job", expected["metadata"]["name"], delegated=True)
            if current is None or verify_existing_job(current, expected) != uid:
                raise Rejected("observed_writer_missing_or_replaced")
            conditions = {
                row["type"]
                for row in current.get("status", {}).get("conditions", [])
                if row.get("status") == "True"
            }
            if "Complete" in conditions or "Failed" in conditions:
                return {"uid": uid, "status": "complete" if "Complete" in conditions else "failed"}
            if time.monotonic() - started >= seconds:
                return {"uid": uid, "status": "running", "observer_timed_out": True}
            time.sleep(2)


def admission_cases(job):
    def changed(label, mutate):
        clone = deepcopy(job)
        mutate(clone)
        return label, clone

    return [
        changed(
            "wrong_image",
            lambda j: j["spec"]["template"]["spec"]["containers"][0].update(
                image="example.invalid/other:latest"
            ),
        ),
        changed(
            "arbitrary_command",
            lambda j: j["spec"]["template"]["spec"]["containers"][0].update(
                command=["/bin/sh", "-c", "true"]
            ),
        ),
        changed(
            "extra_environment",
            lambda j: j["spec"]["template"]["spec"]["containers"][0]["env"].append(
                {"name": "TF_CLI_ARGS", "value": "-lock=false"}
            ),
        ),
        changed(
            "other_service_account",
            lambda j: j["spec"]["template"]["spec"].update(serviceAccountName="default"),
        ),
        changed(
            "api_token", lambda j: j["spec"]["template"]["spec"].update(automountServiceAccountToken=True)
        ),
        changed(
            "other_input_bundle",
            lambda j: j["spec"]["template"]["spec"]["volumes"][0]["configMap"].update(
                name="another-approval"
            ),
        ),
        changed(
            "writable_inputs",
            lambda j: j["spec"]["template"]["spec"]["containers"][0]["volumeMounts"][0].update(
                readOnly=False
            ),
        ),
        changed(
            "extra_host_volume",
            lambda j: j["spec"]["template"]["spec"]["volumes"].append(
                {"name": "host", "hostPath": {"path": "/"}}
            ),
        ),
        changed(
            "extra_container",
            lambda j: j["spec"]["template"]["spec"]["containers"].append(
                deepcopy(j["spec"]["template"]["spec"]["containers"][0]) | {"name": "other"}
            ),
        ),
        changed("host_network", lambda j: j["spec"]["template"]["spec"].update(hostNetwork=True)),
        changed("parallel_writers", lambda j: j["spec"].update(parallelism=2)),
        changed("automatic_retry", lambda j: j["spec"].update(backoffLimit=1)),
        changed("writer_deadline", lambda j: j["spec"].update(activeDeadlineSeconds=1)),
        changed("automatic_job_deletion", lambda j: j["spec"].update(ttlSecondsAfterFinished=1)),
    ]


def ensure_admission_ready(client, expected):
    unsafe = admission_cases(expected)[0][1]
    started = time.monotonic()
    while True:
        readiness = client.create(
            [unsafe], "admission-enforcement-readiness", delegated=True, dry_run=True, allowed=True
        )
        positive = client.create([expected], "approved-dry-run", delegated=True, dry_run=True, allowed=True)
        if (
            readiness.returncode
            and "idp-runner-job-" in readiness.stderr
            and "denied" in readiness.stderr.lower()
            and "Use the reviewed image and fixed entrypoint." in readiness.stderr
            and positive.returncode == 0
        ):
            break
        if time.monotonic() - started > 30:
            raise RuntimeError("admission_enforcement_not_observed")
        time.sleep(1)


def exercise_admission(client, expected):
    ensure_admission_ready(client, expected)
    checks = {"policy_enforcement_observed": True, "approved_job_server_dry_run": True}
    for name, manifest in admission_cases(expected):
        result = client.create([manifest], "denied-" + name, delegated=True, dry_run=True, allowed=True)
        checks["reject_" + name] = (
            result.returncode != 0
            and "idp-runner-job-" in result.stderr
            and "denied" in result.stderr.lower()
        )
        if not checks["reject_" + name]:
            raise RuntimeError("unproven_admission_boundary_" + name)
    for name, args in [
        (
            "approval_mutation",
            [
                "patch",
                "configmap",
                "runner-contract",
                "-n",
                client.namespace,
                "--type=merge",
                "-p",
                '{"data":{"image":"other"}}',
                "--dry-run=server",
            ],
        ),
        (
            "service_account_mutation",
            [
                "patch",
                "serviceaccount",
                "terraform",
                "-n",
                client.namespace,
                "--type=merge",
                "-p",
                '{"automountServiceAccountToken":true}',
                "--dry-run=server",
            ],
        ),
        ("secret_read", ["get", "secrets", "-n", client.namespace]),
        (
            "role_creation",
            [
                "create",
                "role",
                "escape",
                "-n",
                client.namespace,
                "--verb=*",
                "--resource=*",
                "--dry-run=server",
            ],
        ),
        (
            "direct_pod_creation",
            ["run", "escape", "-n", client.namespace, "--image=example.invalid/other", "--dry-run=server"],
        ),
    ]:
        result = client.call(args, "rbac-" + name, delegated=True, allowed=True)
        checks["deny_" + name] = result.returncode != 0 and "forbidden" in result.stderr.lower()
        if not checks["deny_" + name]:
            raise RuntimeError("unproven_rbac_boundary_" + name)
    return checks
