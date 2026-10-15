from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from platform_core.runner_contract import Rejected, digest, validate_approval, validate_plan
from platform_core.runner_jobs import admission_objects, job_manifest, verify_existing_job
from platform_core.runner_kube import KubeRunner

NOW = datetime(2026, 10, 14, 20, tzinfo=UTC)
SERVICE = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
OPERATION = "12345678-1234-1234-1234-123456789012"


def approval():
    import hashlib

    return {
        "version": 1,
        "service_id": SERVICE,
        "operation_id": OPERATION,
        "generation": 1,
        "mode": "create",
        "source_commit": "a" * 40,
        "template_sha256": "b" * 64,
        "backend": {
            "bucket": "idp-state-0123456789ab",
            "key": f"services/{SERVICE}/terraform.tfstate",
            "region": "us-east-1",
            "encrypt": True,
            "use_lockfile": True,
            "workspace_key_prefix": f"workspace-discovery/services/{SERVICE}",
            "allowed_account_ids": ["111122223333"],
        },
        "inputs": {"account_id": "111122223333", "service_id": SERVICE},
        "plan_sha256": hashlib.sha256(b"selected-plan").hexdigest(),
        "approved_at": NOW.isoformat(),
        "expires_at": (NOW + timedelta(minutes=30)).isoformat(),
        "reviewer_principal_id": "test-reviewer",
        "observation_delay_seconds": 0,
    }


def validate(record, **overrides):
    selected = {
        "record_sha": digest(record),
        "plan_bytes": b"selected-plan",
        "environment": {
            "RUNNER_SERVICE_ID": SERVICE,
            "RUNNER_OPERATION_ID": OPERATION,
            "RUNNER_GENERATION": "1",
            "RUNNER_APPROVAL_SHA256": digest(record),
        },
        "template_sha": "b" * 64,
        "source_commit": "a" * 40,
        "now": NOW,
    }
    selected.update(overrides)
    validate_approval(record, **selected)


def test_current_selected_plan_is_valid():
    validate(approval())


@pytest.mark.parametrize(
    "override",
    [
        {"record_sha": "0" * 64},
        {"plan_bytes": b"altered"},
        {"template_sha": "c" * 64},
        {"source_commit": "d" * 40},
        {"now": NOW + timedelta(minutes=31)},
        {"now": NOW - timedelta(minutes=1)},
        {"environment": {}},
    ],
)
def test_changed_or_expired_selection_is_rejected(override):
    with pytest.raises(Rejected):
        validate(approval(), **override)


@pytest.mark.parametrize(
    "field,value",
    [
        ("key", "foundation/development/terraform.tfstate"),
        ("encrypt", False),
        ("use_lockfile", False),
        ("region", "us-west-2"),
        ("allowed_account_ids", ["444455556666"]),
    ],
)
def test_backend_cannot_escape_or_disable_protection(field, value):
    record = approval()
    record["backend"][field] = value
    with pytest.raises(Rejected):
        validate(record)


def plan():
    values = {
        "name": "idp/services/" + SERVICE,
        "image_tag_mutability": "IMMUTABLE",
        "force_delete": False,
        "encryption_configuration": [{"encryption_type": "AES256"}],
        "tags": {"Project": "idp", "ServiceId": SERVICE, "ManagedBy": "terraform"},
    }
    return {
        "terraform_version": "1.15.8",
        "variables": {key: {"value": value} for key, value in approval()["inputs"].items()},
        "resource_changes": [
            {"address": "aws_ecr_repository.service", "change": {"actions": ["create"], "after": values}}
        ],
    }


def test_only_reviewed_resource_and_action_are_supported():
    validate_plan(plan(), approval())
    changed = plan()
    changed["resource_changes"][0]["change"]["actions"] = ["update"]
    with pytest.raises(Rejected):
        validate_plan(changed, approval())
    changed = plan()
    changed["resource_changes"].append(deepcopy(changed["resource_changes"][0]))
    with pytest.raises(Rejected):
        validate_plan(changed, approval())


def test_live_job_defaults_are_accepted_without_adopting_a_different_job():
    expected, _ = job_manifest("idp-run-test", "example@sha256:" + "0" * 64, approval(), digest(approval()))
    observed = deepcopy(expected)
    observed["metadata"]["uid"] = "real-uid"
    observed["spec"]["template"]["spec"]["containers"][0]["terminationMessagePath"] = "/dev/termination-log"
    assert verify_existing_job(observed, expected) == "real-uid"
    observed["spec"]["template"]["spec"]["containers"][0]["image"] = "another-image"
    with pytest.raises(Rejected):
        verify_existing_job(observed, expected)


@pytest.mark.parametrize("field", ["activeDeadlineSeconds", "ttlSecondsAfterFinished"])
def test_adoption_rejects_automatic_writer_deletion(field):
    expected, _ = job_manifest("idp-run-test", "example@sha256:" + "0" * 64, approval(), digest(approval()))
    observed = deepcopy(expected)
    observed["metadata"]["uid"] = "real-uid"
    observed["spec"][field] = 1
    with pytest.raises(Rejected):
        verify_existing_job(observed, expected)


class MemoryClient(KubeRunner):
    def __init__(self, directory):
        super().__init__([], "idp-run-test", directory)
        self.job = None
        self.creates = 0

    def get(self, kind, name, *, delegated=False):
        return deepcopy(self.job)

    def create(self, objects, label, **kwargs):
        from types import SimpleNamespace

        self.creates += 1
        self.job = deepcopy(objects[0])
        self.job["metadata"]["uid"] = "original-job"
        return SimpleNamespace(returncode=0)


def test_lost_acknowledgment_adopts_without_second_creation(tmp_path):
    client = MemoryClient(tmp_path)
    job, _ = job_manifest("idp-run-test", "example@sha256:" + "0" * 64, approval(), digest(approval()))
    submitted = client.submit(job, discard_response=True)
    assert submitted == {"uid": "original-job", "adopted": True}
    assert client.creates == 1
    observed = client.observe(job, uid=submitted["uid"], seconds=0)
    assert observed["status"] == "running" and observed["observer_timed_out"] is True
    assert client.job is not None and client.creates == 1


def test_missing_original_job_requires_reconciliation(tmp_path):
    client = MemoryClient(tmp_path)
    job, _ = job_manifest("idp-run-test", "example@sha256:" + "0" * 64, approval(), digest(approval()))
    client.submit(job)
    client.job = None
    with pytest.raises(Rejected, match="original_job_missing"):
        client.submit(job)
    assert client.creates == 1


def test_replacement_job_cannot_be_adopted_as_original(tmp_path):
    client = MemoryClient(tmp_path)
    job, _ = job_manifest("idp-run-test", "example@sha256:" + "0" * 64, approval(), digest(approval()))
    client.submit(job)
    client.job["metadata"]["uid"] = "different-job"
    with pytest.raises(Rejected, match="original_job_replaced"):
        client.submit(job)


def test_admission_uses_operator_selected_values_without_parameter_lookup():
    import json

    _, selected = job_manifest("idp-run-test", "example@sha256:" + "0" * 64, approval(), digest(approval()))
    objects = admission_objects("idp-run-test", "fixture", selected["data"])
    for item in objects:
        assert item["spec"].get("failurePolicy", "Fail") == "Fail"
        assert "paramKind" not in item["spec"] and "paramRef" not in item["spec"]
        if item["kind"] == "ValidatingAdmissionPolicy":
            bound = item["spec"]["variables"][0]
            assert json.loads(bound["expression"]) == selected["data"]
    with pytest.raises(Rejected, match="admission_namespace_mismatch"):
        admission_objects("other", "fixture", selected["data"])
