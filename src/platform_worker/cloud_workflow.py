"""Separate cloud workflow type; local V1 histories keep their original definition."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

from platform_core.workflow_models import ActivityRef, OperationRef

OPTIONS = {
    "start_to_close_timeout": timedelta(seconds=30),
    "heartbeat_timeout": timedelta(seconds=12),
    "retry_policy": RetryPolicy(
        initial_interval=timedelta(seconds=1), maximum_interval=timedelta(seconds=3), maximum_attempts=4
    ),
}


@workflow.defn(name="AwsServiceRequestWorkflowV1")
class AwsServiceRequestWorkflowV1:
    def __init__(self):
        self.runner_wakeup = False
        self.deployment_available = False

    @workflow.signal
    def runner_ready(self):
        self.runner_wakeup = True

    @workflow.signal
    def deployment_ready(self):
        self.deployment_available = True

    @workflow.run
    async def run(self, operation: OperationRef) -> dict:
        info = workflow.info()
        ref = ActivityRef(operation, info.run_id, info.namespace)
        basic = {key: value for key, value in OPTIONS.items() if key != "heartbeat_timeout"}
        await workflow.execute_activity("begin_operation_v1", ref, result_type=dict, **basic)
        await workflow.execute_activity("prepare_request_v1", ref, result_type=dict, **basic)
        while True:
            try:
                result = await workflow.execute_activity(
                    "provision_aws_repository_v1", ref, result_type=dict, **OPTIONS
                )
            except ActivityError:
                await workflow.execute_activity("reconcile_aws_repository_v1", ref, result_type=dict, **basic)
                result = {"state": "reconciliation_required"}
            if result["state"] == "provisioned":
                break
            if result["state"] in {"waiting_approval", "reconciliation_required"}:
                await workflow.wait_condition(lambda: self.runner_wakeup)
                self.runner_wakeup = False
            else:
                await workflow.sleep(timedelta(seconds=2))
        await workflow.wait_condition(lambda: self.deployment_available)
        verified = await workflow.execute_activity("verify_aws_endpoint_v1", ref, result_type=dict, **OPTIONS)
        return verified["result"]
