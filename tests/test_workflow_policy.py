import pytest
from temporalio.exceptions import ApplicationError

from platform_core.workflow_config import WorkflowSettings
from platform_worker.activities import validate_target


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://169.254.169.254/health/ready",
        "http://localhost:9999/health/ready",
        "http://127.0.0.1:9999/other",
        "http://127.0.0.1:9999/health/ready?token=secret",
        "http://user:password@127.0.0.1:9999/health/ready",
        "https://127.0.0.1:9999/health/ready",
        "http://127.0.0.1/health/ready",
        "http://127.0.0.1:wrong/health/ready",
    ],
)
def test_unapproved_endpoint_is_permanent(endpoint):
    with pytest.raises(ApplicationError) as error:
        validate_target(endpoint)
    assert error.value.non_retryable


def test_approved_local_endpoint():
    assert validate_target("http://127.0.0.1:9999/health/ready") == "http://127.0.0.1:9999/health/ready"


@pytest.mark.parametrize("address", ["cloud.example:7233", "127.0.0.1:99999", "127.0.0.1:wrong"])
def test_remote_temporal_needs_a_new_authenticated_profile(monkeypatch, address):
    monkeypatch.setenv("TEMPORAL_ADDRESS", address)
    with pytest.raises(ValueError):
        WorkflowSettings.load()
