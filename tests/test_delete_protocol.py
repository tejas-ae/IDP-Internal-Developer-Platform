import asyncio
from types import SimpleNamespace

import pytest
from temporalio.client import WorkflowExecutionStatus

from platform_core.delete_execution import notify_deletions
from platform_core.workflow_models import execution_protocol
from platform_worker.delete import worker_profile


class Notices:
    def __init__(self):
        self.acked = False
        self.row = {
            "namespace": "selected",
            "operation_id": "op",
            "observation_id": "observation",
            "generation": 2,
            "workflow_id": "workflow",
            "run_id": "original",
            "operation_state": "running",
        }

    def notices(self, namespace, operation=None):
        if operation is None:
            return [] if self.acked else [self.row]
        assert operation == "observation"
        self.acked = True


class Temporal:
    def __init__(self):
        self.status = WorkflowExecutionStatus.RUNNING
        self.signals = []
        self.kind = "AwsServiceDeleteWorkflowV1"
        self.claim = {
            "operation_id": "op",
            "generation": 2,
            "catalog": "catalog",
            "protocol": "service-delete-aws-v1",
        }

    def get_workflow_handle(self, workflow, run_id):
        assert workflow == "workflow" and run_id == "original"
        return self

    async def describe(self, **kwargs):
        return SimpleNamespace(workflow_type=self.kind, run_id="original", memo=self.memo, status=self.status)

    async def memo(self):
        return self.claim

    async def signal(self, name, **kwargs):
        self.signals.append(name)


def test_delete_uses_a_separate_explicit_protocol():
    assert execution_protocol("AwsServiceDeleteWorkflowV1") == "service-delete-aws-v1"


def test_signal_ack_gap_retains_notice_for_same_original_run():
    n, t = Notices(), Temporal()

    async def lost(_):
        raise InterruptedError("controlled-lost-ack")

    with pytest.raises(InterruptedError):
        asyncio.run(notify_deletions(n, t, "catalog", "selected", lost))
    assert not n.acked and t.signals == ["deletion_verified"]
    assert asyncio.run(notify_deletions(n, t, "catalog", "selected")) == 1
    assert t.signals == ["deletion_verified", "deletion_verified"] and n.acked


def test_completed_original_run_recovers_ack_without_another_signal():
    n, t = Notices(), Temporal()
    n.row["operation_state"] = "succeeded"
    t.status = WorkflowExecutionStatus.COMPLETED
    assert asyncio.run(notify_deletions(n, t, "catalog", "selected")) == 1 and not t.signals and n.acked


@pytest.mark.parametrize(
    "status",
    [WorkflowExecutionStatus.FAILED, WorkflowExecutionStatus.CANCELED, WorkflowExecutionStatus.TERMINATED],
)
def test_failed_or_cancelled_workflow_does_not_ack_a_catalog_result(status):
    n, t = Notices(), Temporal()
    t.status = status
    n.row["operation_state"] = "succeeded"
    with pytest.raises(RuntimeError, match="closed_before_catalog_result"):
        asyncio.run(notify_deletions(n, t, "catalog", "selected"))
    assert not n.acked and not t.signals


@pytest.mark.parametrize("fault", ["namespace", "protocol", "catalog", "kind"])
def test_wrong_profile_or_context_cannot_signal_or_ack(fault):
    n, t = Notices(), Temporal()
    if fault == "namespace":
        n.row["namespace"] = "other"
    elif fault == "kind":
        t.kind = "AwsServiceRequestWorkflowV1"
    else:
        t.claim[fault] = "other"
    with pytest.raises(RuntimeError):
        asyncio.run(notify_deletions(n, t, "catalog", "selected"))
    assert not n.acked and not t.signals


@pytest.fixture
def profile(monkeypatch):
    for k in [
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ROLE_ARN",
        "KUBECONFIG",
    ]:
        monkeypatch.delenv(k, raising=False)
    for k, v in {
        "AWS_CONFIG_FILE": "/dev/null",
        "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
        "DELETE_TEMPORAL_ADDRESS": "idp-temporal-0123456789ab:7233",
        "DELETE_TEMPORAL_NAMESPACE": "selected",
        "DELETE_TASK_QUEUE": "delete-" + "a" * 32,
    }.items():
        monkeypatch.setenv(k, v)


def test_deletion_profile_pins_selected_service_queue(profile):
    assert worker_profile() == ("idp-temporal-0123456789ab:7233", "selected", "delete-" + "a" * 32)


@pytest.mark.parametrize(
    "key",
    [
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ROLE_ARN",
        "KUBECONFIG",
    ],
)
def test_deletion_profile_rejects_cloud_or_kubernetes_credentials(profile, monkeypatch, key):
    monkeypatch.setenv(key, "unapproved")
    with pytest.raises(RuntimeError, match="must not receive"):
        worker_profile()


@pytest.mark.parametrize(
    "key,value",
    [
        ("DELETE_TEMPORAL_ADDRESS", "127.0.0.1:7233"),
        ("DELETE_TEMPORAL_NAMESPACE", "other/namespace"),
        ("DELETE_TASK_QUEUE", "release-" + "a" * 32),
        ("AWS_CONFIG_FILE", "/tmp/aws"),
    ],
)
def test_deletion_profile_refuses_another_route_or_credential_file(profile, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError):
        worker_profile()


@pytest.mark.parametrize(
    "workflow,desired,allowed",
    [
        ("AwsServiceDeleteWorkflowV1", "absent", True),
        ("AwsServiceDeleteWorkflowV1", "present", False),
        ("AwsServiceRequestWorkflowV1", "present", True),
        ("AwsServiceRequestWorkflowV1", "absent", False),
        ("AwsServiceReleaseWorkflowV1", "absent", False),
    ],
)
def test_dispatcher_only_routes_absent_intent_to_delete(workflow, desired, allowed):
    from platform_dispatcher.main import Dispatcher

    row = {
        "operation_id": "operation",
        "service_id": "service",
        "generation": 2,
        "workflow_id": "workflow",
        "attempts": 1,
        "workflow_type": workflow,
        "workflow_run_id": None,
        "state": "accepted",
        "service_generation": 2,
        "desired_state": desired,
        "task_queue": "queue",
    }

    class Catalog:
        def claim(self, *args):
            return row

        def acknowledge(self, *args):
            return True

        def reject(self, *args):
            self.rejected = args

    class Client:
        started = False

        async def start_workflow(self, *args, **kwargs):
            self.started = True
            self.memo = kwargs["memo"]
            return self

        async def describe(self, **kwargs):
            async def memo():
                return self.memo

            return SimpleNamespace(workflow_type=workflow, memo=memo, run_id="original")

    catalog, client = Catalog(), Client()
    settings = SimpleNamespace(namespace="selected", task_queue="queue", lease_seconds=10)
    assert asyncio.run(Dispatcher(catalog, client, settings, "catalog").deliver_once())
    assert client.started == allowed
    if not allowed:
        assert catalog.rejected[1:] == ("STALE_REQUEST", True)
