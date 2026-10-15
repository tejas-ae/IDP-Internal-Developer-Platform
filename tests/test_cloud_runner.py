from copy import deepcopy
from uuid import uuid4

import pytest

from platform_core.cloud_runner import job_result, submit_or_adopt, validate_selected
from platform_core.runner_contract import Rejected, digest
from platform_core.runner_jobs import job_manifest
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_worker.cloud import validate_cloud_target


def selection():
    service, operation = str(uuid4()), str(uuid4())
    approval = {"service_id": service, "operation_id": operation, "generation": 1}
    job, _ = job_manifest(
        "idp-run-" + service.replace("-", ""), "example@sha256:" + "0" * 64, approval, "a" * 64
    )
    ref = ActivityRef(
        OperationRef(operation, 1, "service-" + service + "-generation-1"), str(uuid4()), "cloud-test"
    )
    return {
        "job": job,
        "job_sha256": digest(job),
        "service_id": service,
        "generation": 1,
        "approval_sha256": "a" * 64,
    }, ref


class MemoryApi:
    def __init__(self):
        self.job = None
        self.creates = 0

    def get(self, name):
        return deepcopy(self.job)

    def create(self, job):
        self.creates += 1
        self.job = deepcopy(job)
        self.job["metadata"]["uid"] = "original-job"
        raise RuntimeError("lost_response")


def test_lost_response_and_worker_restart_do_not_create_another_job():
    row, ref = selection()
    job = validate_selected(row, ref)
    api = MemoryApi()
    assert submit_or_adopt(api, job, first_attempt=True) == "original-job"
    assert submit_or_adopt(api, job, first_attempt=False, recorded_uid="original-job") == "original-job"
    assert api.creates == 1
    assert job_result(api.get("ignored"), job, "original-job") == "running"
    assert api.job is not None


def test_missing_attempted_job_requires_reconciliation():
    row, _ = selection()
    api = MemoryApi()
    with pytest.raises(Rejected, match="missing_original"):
        submit_or_adopt(api, row["job"], first_attempt=False)
    assert api.creates == 0


def test_replaced_job_is_not_the_original():
    row, _ = selection()
    api = MemoryApi()
    submit_or_adopt(api, row["job"], first_attempt=True)
    api.job["metadata"]["uid"] = "replacement"
    with pytest.raises(Rejected, match="replaced"):
        submit_or_adopt(api, row["job"], first_attempt=False, recorded_uid="original-job")


@pytest.mark.parametrize("change", ["operation", "generation", "bytes", "approval"])
def test_selection_cannot_move_between_operations(change):
    row, ref = selection()
    if change == "operation":
        ref = ActivityRef(OperationRef(str(uuid4()), 1, ref.operation.workflow_id), ref.run_id, ref.namespace)
    if change == "generation":
        row["generation"] = 2
    if change == "bytes":
        row["job"]["spec"]["parallelism"] = 2
    if change == "approval":
        row["approval_sha256"] = "b" * 64
    with pytest.raises(Rejected):
        validate_selected(row, ref)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/health/ready",
        "http://127.0.0.1/health/ready",
        "http://x.elb.us-west-2.amazonaws.com/health/ready",
        "http://x.elb.us-east-1.amazonaws.com.evil.test/health/ready",
        "http://x.elb.us-east-1.amazonaws.com/health/ready?token=secret",
        "http://x.elb.us-east-1.amazonaws.com:8080/health/ready",
    ],
)
def test_cloud_target_is_not_an_arbitrary_url(url):
    from temporalio.exceptions import ApplicationError

    with pytest.raises(ApplicationError):
        validate_cloud_target(url)


def test_cloud_target_matches_the_generated_region_hostname():
    value = "http://sample-123.us-east-1.elb.amazonaws.com/health/ready"
    assert validate_cloud_target(value) == value
