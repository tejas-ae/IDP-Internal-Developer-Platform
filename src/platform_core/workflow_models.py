"""Versioned payloads kept free of database clients and other side effects."""

from dataclasses import dataclass

WORKFLOW_TYPE = "ServiceRequestWorkflowV1"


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
