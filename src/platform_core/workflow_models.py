"""Versioned payloads kept free of database clients and other side effects."""

from dataclasses import dataclass

WORKFLOW_TYPE = "ServiceRequestWorkflowV1"


def execution_protocol(workflow_type: str) -> str:
    protocols = {
        "ServiceRequestWorkflowV1": "service-request-v1",
        "AwsServiceRequestWorkflowV1": "service-request-aws-v1",
        "AwsServiceReleaseWorkflowV1": "service-release-aws-v1",
        "AwsServiceDeleteWorkflowV1": "service-delete-aws-v1",
    }
    if workflow_type not in protocols:
        raise ValueError("Unsupported workflow execution profile")
    return protocols[workflow_type]


@dataclass(frozen=True)
class OperationRef:
    operation_id: str
    generation: int
    workflow_id: str


@dataclass(frozen=True)
class ActivityRef:
    operation: OperationRef
    run_id: str
    namespace: str


@dataclass(frozen=True)
class FailureRef:
    activity: ActivityRef
    error_code: str
