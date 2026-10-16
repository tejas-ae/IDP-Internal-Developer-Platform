"""Dedicated release worker with one database identity and no Kubernetes/AWS credentials."""

import asyncio
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from psycopg_pool import ConnectionPool
from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker

from platform_core.config import CATALOG_REVISION, Settings
from platform_core.release_execution import ReleaseCatalog
from platform_core.telemetry import configure_logging
from platform_core.workflow_models import ActivityRef
from platform_worker.activities import Activities
from platform_worker.release_workflow import AwsServiceReleaseWorkflowV1


class ReleaseActivities(Activities):
    @activity.defn(name="verify_aws_release_v1")
    def verify_release(self, ref: ActivityRef) -> dict:
        target = self.action(ref, "target")
        if target["state"] != "running":
            return target
        answer = self.complete_observed(ref, target, "aws")
        if os.environ.get("RELEASE_CHECK_EXIT_AFTER_RESULT") == "1":
            # The disposable recovery experiment loses the activity reply after durable success.
            os._exit(47)
        return answer


def worker_profile():
    if (
        os.environ.get("AWS_CONFIG_FILE") != "/dev/null"
        or os.environ.get("AWS_SHARED_CREDENTIALS_FILE") != "/dev/null"
        or any(
            os.environ.get(key)
            for key in [
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_SESSION_TOKEN",
                "AWS_PROFILE",
                "AWS_WEB_IDENTITY_TOKEN_FILE",
                "AWS_ROLE_ARN",
                "KUBECONFIG",
            ]
        )
    ):
        raise RuntimeError("Release worker must not receive cloud or Kubernetes credentials")
    address = os.environ["RELEASE_TEMPORAL_ADDRESS"]
    if not re.fullmatch(r"idp-temporal-[0-9a-f]{12}:7233", address):
        raise RuntimeError("Release worker requires the isolated development Temporal service")
    namespace = os.environ.get("RELEASE_TEMPORAL_NAMESPACE", "")
    queue = os.environ.get("RELEASE_TASK_QUEUE", "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", namespace) or not re.fullmatch(
        r"release-[a-f0-9]{32}", queue
    ):
        raise RuntimeError("Release worker requires its selected namespace and service queue")
    return address, namespace, queue


async def run():
    address, namespace, queue = worker_profile()
    settings = Settings.load()
    with (
        ConnectionPool(
            settings.conninfo("release_worker"), min_size=1, max_size=2, check=ConnectionPool.check_connection
        ) as pool,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        pool.wait(timeout=10)
        catalog = ReleaseCatalog(pool)
        catalog.check_revision(CATALOG_REVISION)
        activities = ReleaseActivities(catalog)
        client = await Client.connect(address, namespace=namespace)
        worker = Worker(
            client,
            task_queue=queue,
            workflows=[AwsServiceReleaseWorkflowV1],
            activities=[activities.begin, activities.prepare, activities.wait, activities.verify_release],
            activity_executor=executor,
            max_concurrent_activities=2,
            graceful_shutdown_timeout=timedelta(seconds=3),
        )
        await worker.run()


if __name__ == "__main__":
    configure_logging()
    asyncio.run(run())
