"""Versioned deletion completion consumes admitted absence, with no create or cloud activities."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

from platform_core.workflow_models import ActivityRef, OperationRef

OPTIONS = {
    "start_to_close_timeout": timedelta(seconds=15),
    "retry_policy": RetryPolicy(
        initial_interval=timedelta(seconds=1),
        maximum_interval=timedelta(seconds=3),
        maximum_attempts=4,
    ),
}


@workflow.defn(name="AwsServiceDeleteWorkflowV1")
class AwsServiceDeleteWorkflowV1:
    def __init__(self):
        self.absence_available = False

    @workflow.signal
    def deletion_verified(self):
        self.absence_available = True

    @workflow.run
    async def run(self, operation: OperationRef) -> dict:
        info = workflow.info()
        ref = ActivityRef(operation, info.run_id, info.namespace)
        await workflow.execute_activity("begin_aws_deletion_v1", ref, result_type=dict, **OPTIONS)
        while True:
            await workflow.execute_activity("wait_for_aws_deletion_v1", ref, result_type=dict, **OPTIONS)
            await workflow.wait_condition(lambda: self.absence_available)
            self.absence_available = False
            try:
                result = await workflow.execute_activity(
                    "complete_aws_deletion_v1", ref, result_type=dict, **OPTIONS
                )
            except ActivityError as error:
                if isinstance(error.cause, ApplicationError) and error.cause.non_retryable:
                    raise
                continue
            return result["result"]
