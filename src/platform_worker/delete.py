"""Deletion completion worker: one constrained SQL credential, no infrastructure authority."""

import asyncio
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import psycopg
from psycopg_pool import ConnectionPool
from temporalio import activity
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from platform_core.config import CATALOG_REVISION, Settings
from platform_core.delete_execution import DeleteCatalog
from platform_core.telemetry import configure_logging
from platform_core.workflow_models import ActivityRef
from platform_worker.delete_workflow import AwsServiceDeleteWorkflowV1


class DeleteActivities:
    def __init__(self, catalog):
        self.catalog = catalog

    def action(self, ref, verb):
        try:
            return self.catalog.action(ref, verb)
        except psycopg.Error as error:
            code = error.diag.message_primary or "CATALOG_UNAVAILABLE"
            code = code if re.fullmatch(r"[A-Z_]{1,64}", code) else "CATALOG_UNAVAILABLE"
            raise ApplicationError(
                code,
                type=code,
                non_retryable=code
                in {
                    "WRONG_DELETE_PROFILE",
                    "STALE_RUN",
                    "STALE_DELETE_REFERENCE",
                    "STALE_DELETE_OPERATION",
                },
            ) from None

    @activity.defn(name="begin_aws_deletion_v1")
    def begin(self, ref: ActivityRef) -> dict:
        return self.action(ref, "begin")

    @activity.defn(name="wait_for_aws_deletion_v1")
    def wait(self, ref: ActivityRef) -> dict:
        return self.action(ref, "wait")

    @activity.defn(name="complete_aws_deletion_v1")
    def complete(self, ref: ActivityRef) -> dict:
        answer = self.action(ref, "complete")
        if os.environ.get("DELETE_CHECK_EXIT_AFTER_RESULT") == "1" and answer["state"] == "succeeded":
            # The disposable experiment loses the reply after the tombstone result commits.
            os._exit(47)
        return answer


def worker_profile():
    if (
        os.environ.get("AWS_CONFIG_FILE") != "/dev/null"
        or os.environ.get("AWS_SHARED_CREDENTIALS_FILE") != "/dev/null"
        or any(
            os.environ.get(k)
            for k in [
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
        raise RuntimeError("Deletion worker must not receive cloud or Kubernetes credentials")
    address = os.environ.get("DELETE_TEMPORAL_ADDRESS", "")
    namespace = os.environ.get("DELETE_TEMPORAL_NAMESPACE", "")
    queue = os.environ.get("DELETE_TASK_QUEUE", "")
    if not re.fullmatch(r"idp-temporal-[0-9a-f]{12}:7233", address):
        raise RuntimeError("Deletion worker requires the isolated development Temporal service")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", namespace) or not re.fullmatch(
        r"delete-[a-f0-9]{32}", queue
    ):
        raise RuntimeError("Deletion worker requires its selected namespace and service queue")
    return address, namespace, queue


async def run():
    address, namespace, queue = worker_profile()
    settings = Settings.load()
    with (
        ConnectionPool(
            settings.conninfo("delete_worker"), min_size=1, max_size=2, check=ConnectionPool.check_connection
        ) as pool,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        pool.wait(timeout=10)
        catalog = DeleteCatalog(pool)
        catalog.check_revision(CATALOG_REVISION)
        activities = DeleteActivities(catalog)
        client = await Client.connect(address, namespace=namespace)
        await Worker(
            client,
            task_queue=queue,
            workflows=[AwsServiceDeleteWorkflowV1],
            activities=[activities.begin, activities.wait, activities.complete],
            activity_executor=executor,
            max_concurrent_activities=2,
            graceful_shutdown_timeout=timedelta(seconds=3),
        ).run()


if __name__ == "__main__":
    configure_logging()
    asyncio.run(run())
