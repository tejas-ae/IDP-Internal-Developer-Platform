import asyncio

import pytest
from test_endpoint_protocol import NoticeCatalog, TemporalClient

from platform_core.endpoint_verification import EndpointRejected, notify_completions
from platform_core.workflow_models import execution_protocol
from platform_worker.release import worker_profile


@pytest.mark.parametrize(
    "kind,protocol",
    [
        ("ServiceRequestWorkflowV1", "service-request-v1"),
        ("AwsServiceRequestWorkflowV1", "service-request-aws-v1"),
        ("AwsServiceReleaseWorkflowV1", "service-release-aws-v1"),
    ],
)
def test_execution_protocols_are_explicit(kind, protocol):
    assert execution_protocol(kind) == protocol


def test_unknown_profile_cannot_receive_a_notification():
    catalog = NoticeCatalog()
    catalog.row["workflow_type"] = "AwsServiceDeleteWorkflowV1"
    client = TemporalClient(catalog)
    with pytest.raises(EndpointRejected, match="unsupported_notification_execution_profile"):
        asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture"))
    assert not client.signals and not catalog.acked


def test_release_notifier_requires_its_own_protocol():
    catalog = NoticeCatalog()
    catalog.row["workflow_type"] = "AwsServiceReleaseWorkflowV1"
    client = TemporalClient(catalog)
    with pytest.raises(EndpointRejected, match="notification_workflow_binding_mismatch"):
        asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture"))
    old = client.memo

    async def memo():
        return await old() | {"protocol": "service-release-aws-v1"}

    client.memo = memo
    assert asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture")) == 1
    assert client.signals == ["deployment_ready"]


@pytest.fixture
def clean_profile(monkeypatch):
    for key in [
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ROLE_ARN",
        "KUBECONFIG",
    ]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    monkeypatch.setenv("RELEASE_TEMPORAL_ADDRESS", "idp-temporal-0123456789ab:7233")
    monkeypatch.setenv("RELEASE_TEMPORAL_NAMESPACE", "selected-namespace")
    monkeypatch.setenv("RELEASE_TASK_QUEUE", "release-" + "a" * 32)


def test_release_profile_selects_only_its_service_queue(clean_profile):
    assert worker_profile() == ("idp-temporal-0123456789ab:7233", "selected-namespace", "release-" + "a" * 32)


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
def test_release_profile_rejects_extra_credentials(clean_profile, monkeypatch, key):
    monkeypatch.setenv(key, "unapproved-value")
    with pytest.raises(RuntimeError, match="must not receive"):
        worker_profile()


@pytest.mark.parametrize(
    "key,value",
    [
        ("RELEASE_TEMPORAL_ADDRESS", "127.0.0.1:7233"),
        ("RELEASE_TEMPORAL_NAMESPACE", "namespace/other"),
        ("RELEASE_TASK_QUEUE", "create-queue"),
    ],
)
def test_release_profile_rejects_another_route(clean_profile, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError):
        worker_profile()
