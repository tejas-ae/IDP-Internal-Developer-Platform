"""Replay-safe orchestration. Database and network calls belong in activities."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

from platform_core.workflow_models import ActivityRef, FailureRef, OperationRef

RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=0.5), maximum_interval=timedelta(seconds=2), maximum_attempts=4
)
OPTIONS = {
    "start_to_close_timeout": timedelta(seconds=10),
    "schedule_to_close_timeout": timedelta(seconds=40),
    "retry_policy": RETRY,
}


@workflow.defn(name="ServiceRequestWorkflowV1")
class ServiceRequestWorkflowV1:
    def __init__(self):
        self.deployment_available = False

    @workflow.signal
    def deployment_ready(self) -> None:
        # A signal wakes the verifier; it cannot supply an endpoint or assert success.
        self.deployment_available = True

    @workflow.run
    async def run(self, operation: OperationRef) -> dict:
        info = workflow.info()
        ref = ActivityRef(operation, info.run_id, info.namespace)
        try:
            initial = await workflow.execute_activity("begin_operation_v1", ref, result_type=dict, **OPTIONS)
            if initial["state"] in {"succeeded", "failed", "cancelled"}:
                if initial["state"] == "succeeded":
                    return initial["result"]
                raise ApplicationError("Operation already ended", type="OperationEnded", non_retryable=True)
            await workflow.execute_activity("prepare_request_v1", ref, result_type=dict, **OPTIONS)
            await workflow.execute_activity("wait_for_deployment_v1", ref, result_type=dict, **OPTIONS)
            await workflow.wait_condition(lambda: self.deployment_available)
            verified = await workflow.execute_activity(
                "verify_endpoint_v1", ref, result_type=dict, heartbeat_timeout=timedelta(seconds=2), **OPTIONS
            )
            if verified["state"] != "succeeded":
                raise ApplicationError(
                    "Operation ended without a verified deployment", type="OperationEnded", non_retryable=True
                )
            return verified["result"]
        except ActivityError as error:
            # Record a bounded failure without publishing raw activity errors to developers.
            try:
                codes = {
                    "EndpointIdentityMismatch": "ENDPOINT_IDENTITY_MISMATCH",
                    "InvalidTarget": "INVALID_TARGET",
                    "InvalidObservation": "INVALID_OBSERVATION",
                    "EndpointNotReady": "ENDPOINT_NOT_READY",
                    "TargetNotReady": "TARGET_NOT_READY",
                    "STALE_OPERATION": "STALE_OPERATION",
                    "STALE_RUN": "STALE_RUN",
                }
                cause = error.cause
                code = (
                    codes.get(cause.type, "EXECUTION_FAILED")
                    if isinstance(cause, ApplicationError)
                    else "EXECUTION_FAILED"
                )
                await workflow.execute_activity(
                    "fail_operation_v1", FailureRef(ref, code), result_type=dict, **OPTIONS
                )
            except ActivityError:
                pass  # A stale run has no authority to replace the recorded operation result.
            raise ApplicationError(
                "Request execution failed; inspect correlated operation logs",
                type="RequestExecutionFailed",
                non_retryable=True,
            ) from None
