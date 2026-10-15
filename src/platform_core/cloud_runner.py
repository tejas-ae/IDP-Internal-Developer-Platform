"""Submit a selected Job using only a short-lived namespace service-account token."""

import base64
import json
import re
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from platform_core.runner_contract import Rejected, digest
from platform_core.runner_jobs import verify_existing_job


class RunnerApi:
    def __init__(self, path="/run/idp/runner.json"):
        credentials = json.loads(Path(path).read_text())
        server = urlsplit(credentials["server"])
        if (
            server.scheme != "https"
            or server.username
            or server.password
            or server.query
            or server.fragment
            or server.path
        ):
            raise Rejected("invalid_runner_api_origin")
        self.namespace = credentials["namespace"]
        if not re.fullmatch(r"idp-run-[0-9a-f]{32}", self.namespace):
            raise Rejected("invalid_runner_namespace")
        context = ssl.create_default_context(
            cadata=base64.b64decode(credentials["certificate_authority_data"], validate=True).decode()
        )
        self.client = httpx.Client(
            base_url=credentials["server"],
            verify=context,
            headers={"Authorization": "Bearer " + credentials["token"]},
            timeout=5,
            follow_redirects=False,
            trust_env=False,
        )
        self.path = "/apis/batch/v1/namespaces/" + self.namespace + "/jobs"

    def get(self, name):
        if not re.fullmatch(r"run-[0-9a-f]{32}", name):
            raise Rejected("invalid_runner_job_name")
        response = self.client.get(self.path + "/" + name)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RuntimeError("runner_read_unavailable")
        return response.json()

    def create(self, job):
        if job["metadata"]["namespace"] != self.namespace:
            raise Rejected("runner_namespace_mismatch")
        response = self.client.post(self.path, json=job)
        if response.status_code not in {201, 409}:
            raise RuntimeError("runner_submission_outcome_requires_observation")


def validate_selected(row, ref):
    job = row["job"]
    if digest(job) != row["job_sha256"]:
        raise Rejected("selected_job_changed")
    if (
        job["metadata"]["name"] != "run-" + ref.operation.operation_id.replace("-", "")
        or job["metadata"]["namespace"] != "idp-run-" + row["service_id"].replace("-", "")
        or row["generation"] != ref.operation.generation
    ):
        raise Rejected("selected_job_operation_changed")
    environment = {
        item["name"]: item.get("value") for item in job["spec"]["template"]["spec"]["containers"][0]["env"]
    }
    if any(
        environment.get(key) != value
        for key, value in {
            "RUNNER_SERVICE_ID": row["service_id"],
            "RUNNER_OPERATION_ID": ref.operation.operation_id,
            "RUNNER_GENERATION": str(ref.operation.generation),
            "RUNNER_APPROVAL_SHA256": row["approval_sha256"],
        }.items()
    ):
        raise Rejected("selected_job_approval_binding")
    return job


def submit_or_adopt(api, job, *, first_attempt, recorded_uid=None, after_create=None):
    observed = api.get(job["metadata"]["name"])
    if observed is None:
        if not first_attempt or recorded_uid:
            raise Rejected("missing_original_requires_reconciliation")
        try:
            api.create(job)
        except RuntimeError, httpx.TransportError:
            # The create may have reached the API. Never issue a second create here.
            pass
        if after_create is not None:
            after_create()
        observed = api.get(job["metadata"]["name"])
    if observed is None:
        raise Rejected("unknown_submission_requires_reconciliation")
    uid = verify_existing_job(observed, job)
    if recorded_uid is not None and uid != recorded_uid:
        raise Rejected("original_runner_job_replaced")
    return uid


def job_result(observed, job, uid):
    if observed is None or verify_existing_job(observed, job) != uid:
        raise Rejected("original_runner_job_missing_or_replaced")
    conditions = {
        row["type"] for row in observed.get("status", {}).get("conditions", []) if row.get("status") == "True"
    }
    if "Failed" in conditions:
        return "reconciliation_required"
    return "provisioned" if "Complete" in conditions else "running"
