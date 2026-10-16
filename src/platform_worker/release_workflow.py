"""A release waits for its selected deployment proof and never provisions a repository."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

from platform_core.workflow_models import ActivityRef, OperationRef

OPTIONS = {
    "start_to_close_timeout": timedelta(seconds=15),
    "retry_policy": RetryPolicy(
        initial_interval=timedelta(seconds=1), maximum_interval=timedelta(seconds=3), maximum_attempts=4
    ),
}


@workflow.defn(name="AwsServiceReleaseWorkflowV1")
class AwsServiceReleaseWorkflowV1:
    def __init__(self):
        self.deployment_available = False

    @workflow.signal
    def deployment_ready(self):
        self.deployment_available = True

    @workflow.run
    async def run(self, operation: OperationRef) -> dict:
        info = workflow.info()
        ref = ActivityRef(operation, info.run_id, info.namespace)
        await workflow.execute_activity("begin_operation_v1", ref, result_type=dict, **OPTIONS)
        await workflow.execute_activity("prepare_request_v1", ref, result_type=dict, **OPTIONS)
        while True:
            await workflow.execute_activity("wait_for_deployment_v1", ref, result_type=dict, **OPTIONS)
            await workflow.wait_condition(lambda: self.deployment_available)
            self.deployment_available = False
            try:
                answer = await workflow.execute_activity(
                    "verify_aws_release_v1", ref, result_type=dict, **OPTIONS
                )
            except ActivityError as error:
                if isinstance(error.cause, ApplicationError) and error.cause.non_retryable:
                    raise
                # A stale proof needs a new observation, not another repository or workflow.
                continue
            return answer["result"]
