"""Cloud worker activities: catalog fencing and scoped Kubernetes API access only."""

import asyncio
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
import psycopg
from psycopg_pool import ConnectionPool
from temporalio import activity
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from platform_core.cloud_runner import RunnerApi, job_result, submit_or_adopt, validate_selected
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.runner_contract import Rejected
from platform_core.telemetry import configure_logging
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_models import ActivityRef
from platform_worker.activities import Activities
from platform_worker.cloud_workflow import AwsServiceRequestWorkflowV1


class CloudCatalog(WorkflowCatalog):
    def cloud(self, ref, action, result=None, connection=None):
        arguments = (
            ref.operation.operation_id,
            ref.operation.generation,
            ref.operation.workflow_id,
            ref.run_id,
            ref.namespace,
            action,
            json.dumps(result) if result is not None else None,
        )
        if connection is not None:
            return connection.execute(
                "SELECT catalog.cloud_runner_action(%s,%s,%s,%s,%s,%s,%s::jsonb)", arguments
            ).fetchone()[0]
        with self.pool.connection() as current:
            return self.cloud(ref, action, result, connection=current)


def validate_cloud_target(value):
    url = urlsplit(value)
    if (
        url.scheme not in {"http", "https"}
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path != "/health/ready"
        or not re.fullmatch(
            r"[a-z0-9-]+\.us-east-1\.elb\.amazonaws\.com|[a-z0-9-]+\.elb\.us-east-1\.amazonaws\.com",
            url.hostname or "",
        )
    ):
        raise ApplicationError(
            "Cloud target is outside the approved routing profile", type="InvalidTarget", non_retryable=True
        )
    try:
        if url.port not in {None, 80 if url.scheme == "http" else 443}:
            raise ValueError()
    except ValueError:
        raise ApplicationError(
            "Cloud target port is not approved", type="InvalidTarget", non_retryable=True
        ) from None
    return value


class CloudActivities(Activities):
    def __init__(self, catalog, api):
        super().__init__(catalog)
        self.api = api

    @activity.defn(name="reconcile_aws_repository_v1")
    def reconcile(self, ref: ActivityRef) -> dict:
        self.action(ref, "prepare")
        return self.catalog.cloud(ref, "reconcile")

    @activity.defn(name="provision_aws_repository_v1")
    def provision(self, ref: ActivityRef) -> dict:
        info = activity.info()
        if (info.workflow_id, info.workflow_run_id, info.workflow_namespace) != (
            ref.operation.workflow_id,
            ref.run_id,
            ref.namespace,
        ):
            raise ApplicationError("Activity run is not bound", type="StaleActivity", non_retryable=True)
        activity.heartbeat({"step": "runner_selection"})
        try:
            row = self.catalog.cloud(ref, "snapshot")
            if row["state"] in {"waiting_approval", "provisioned", "reconciliation_required"}:
                return {"state": row["state"]}
            first = self.catalog.cloud(ref, "start")["first_attempt"]
            with self.catalog.pool.connection() as connection:
                # The service row stays locked across this bounded external submission.
                row = self.catalog.cloud(ref, "fence", connection=connection)
                if row["state"] == "provisioned":
                    return {"state": "provisioned"}
                job = validate_selected(row, ref)

                def after_create():
                    if os.environ.get("CLOUD_CHECK_PAUSE_AFTER_CREATE") == "1":
                        print(
                            json.dumps(
                                {
                                    "boundary": "job_created_before_catalog_uid",
                                    "operation_id": ref.operation.operation_id,
                                }
                            ),
                            flush=True,
                        )
                        for _ in range(30):
                            activity.heartbeat({"step": "verification_pause"})
                            time.sleep(1)

                uid = submit_or_adopt(
                    self.api, job, first_attempt=first, recorded_uid=row["job_uid"], after_create=after_create
                )
                self.catalog.cloud(ref, "uid", {"job_uid": uid}, connection=connection)
            deadline = time.monotonic() + 8
            while True:
                activity.heartbeat({"step": "observing_runner"})
                state = job_result(self.api.get(job["metadata"]["name"]), job, uid)
                if state == "provisioned":
                    self.catalog.cloud(ref, "complete", {"job_uid": uid})
                    return {"state": "provisioned", "job_uid": uid}
                if state == "reconciliation_required":
                    self.catalog.cloud(ref, "reconcile")
                    return {"state": state}
                if time.monotonic() >= deadline:
                    return {"state": "running", "job_uid": uid}
                time.sleep(1)
        except Rejected:
            self.catalog.cloud(ref, "reconcile")
            return {"state": "reconciliation_required"}
        except psycopg.Error as error:
            permanent = error.diag.message_primary in {
                "STALE_OPERATION",
                "STALE_RUN",
                "WRONG_EXECUTION_PROFILE",
                "CLOUD_OPERATION_ENDED",
            }
            raise ApplicationError(
                "Catalog runner action unavailable",
                type="StaleCloudRequest" if permanent else "CloudCatalogUnavailable",
                non_retryable=permanent,
            ) from None

    @activity.defn(name="verify_aws_endpoint_v1")
    def verify_cloud(self, ref: ActivityRef) -> dict:
        target = self.action(ref, "target")
        if target["state"] != "running":
            return target
        if target.get("deployment_observation_id"):
            return self.complete_observed(ref, target, "aws")
        if target["endpoint"] is None:
            raise ApplicationError("Cloud deployment is not registered", type="TargetNotReady")
        endpoint = validate_cloud_target(target["endpoint"])
        activity.heartbeat({"step": "verify_cloud_endpoint"})
        with httpx.Client(timeout=3, follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", endpoint) as response:
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 32768:
                        raise ApplicationError(
                            "Response exceeds identity contract",
                            type="InvalidObservation",
                            non_retryable=True,
                        )
                if response.status_code != 200:
                    raise ApplicationError("Deployment is not ready", type="EndpointNotReady")
        expected = {
            "service_id": target["service_id"],
            "generation": ref.operation.generation,
            "status": "ready",
        }
        try:
            observed = json.loads(body)
        except ValueError:
            raise ApplicationError(
                "Response has no deployment identity", type="InvalidObservation", non_retryable=True
            ) from None
        if observed != expected or type(observed.get("generation")) is not int:
            raise ApplicationError(
                "Deployment identity differs", type="EndpointIdentityMismatch", non_retryable=True
            )
        return self.action(
            ref,
            "complete",
            {
                "status": "verified",
                "environment": "aws",
                "service_id": target["service_id"],
                "generation": ref.operation.generation,
                "endpoint": endpoint,
            },
        )


async def run():
    if (
        os.environ.get("AWS_CONFIG_FILE") != "/dev/null"
        or os.environ.get("AWS_SHARED_CREDENTIALS_FILE") != "/dev/null"
        or any(
            os.environ.get(key)
            for key in ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"]
        )
    ):
        raise RuntimeError("Cloud worker must not receive AWS credentials")
    address = os.environ["CLOUD_TEMPORAL_ADDRESS"]
    if not re.fullmatch(r"idp-temporal-[0-9a-f]{12}:7233", address):
        raise RuntimeError("This container profile requires the isolated development Temporal service")
    settings = Settings.load()
    with (
        ConnectionPool(
            settings.conninfo("cloud_worker"), min_size=1, max_size=2, check=ConnectionPool.check_connection
        ) as pool,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        pool.wait(timeout=10)
        catalog = CloudCatalog(pool)
        catalog.check_revision(CATALOG_REVISION)
        activities = CloudActivities(catalog, RunnerApi())
        client = await Client.connect(address, namespace=os.environ["CLOUD_TEMPORAL_NAMESPACE"])
        worker = Worker(
            client,
            task_queue=os.environ["CLOUD_TASK_QUEUE"],
            workflows=[AwsServiceRequestWorkflowV1],
            activities=[
                activities.begin,
                activities.prepare,
                activities.provision,
                activities.reconcile,
                activities.verify_cloud,
            ],
            activity_executor=executor,
            max_concurrent_activities=2,
            graceful_shutdown_timeout=timedelta(seconds=3),
        )
        await worker.run()


if __name__ == "__main__":
    configure_logging()
    asyncio.run(run())
