"""Run the versioned workflow and activity implementations for the local profile."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from psycopg_pool import ConnectionPool
from temporalio.client import Client
from temporalio.worker import Worker

from platform_core.config import CATALOG_REVISION, Settings
from platform_core.telemetry import configure_logging
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings
from platform_worker.activities import Activities
from platform_worker.workflows import ServiceRequestWorkflowV1


async def run() -> None:
    settings, workflow_settings = Settings.load(), WorkflowSettings.load()
    with (
        ConnectionPool(
            settings.conninfo("worker"), min_size=1, max_size=8, check=ConnectionPool.check_connection
        ) as pool,
        ThreadPoolExecutor(max_workers=8) as executor,
    ):
        pool.wait(timeout=10)
        catalog = WorkflowCatalog(pool)
        catalog.check_revision(CATALOG_REVISION)
        client = await Client.connect(workflow_settings.address, namespace=workflow_settings.namespace)
        activities = Activities(catalog)
        worker = Worker(
            client,
            task_queue=workflow_settings.task_queue,
            workflows=[ServiceRequestWorkflowV1],
            activities=[
                activities.begin,
                activities.prepare,
                activities.wait,
                activities.verify,
                activities.fail,
            ],
            activity_executor=executor,
            max_concurrent_activities=8,
            graceful_shutdown_timeout=timedelta(seconds=5),
        )
        await worker.run()


def main() -> None:
    configure_logging()
    asyncio.run(run())


if __name__ == "__main__":
    main()
