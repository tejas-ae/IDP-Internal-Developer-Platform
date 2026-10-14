"""Verification-only process faults at committed handoff and activity boundaries."""

import argparse
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from psycopg_pool import ConnectionPool
from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker

from platform_core.config import Settings
from platform_core.telemetry import configure_logging
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings
from platform_core.workflow_models import ActivityRef
from platform_dispatcher.main import Dispatcher
from platform_worker.activities import Activities
from platform_worker.workflows import ServiceRequestWorkflowV1


class PausedActivities(Activities):
    def __init__(self, catalog, marker, boundary):
        super().__init__(catalog)
        self.marker, self.boundary = marker, boundary

    def pause(self, ref, boundary):
        if self.boundary == boundary:
            self.marker.write_text(
                json.dumps({"operation_id": ref.operation.operation_id, "run_id": ref.run_id})
            )
            while True:
                time.sleep(0.25)

    @activity.defn(name="prepare_request_v1")
    def prepare(self, ref: ActivityRef) -> dict:
        answer = super().prepare(ref)
        self.pause(ref, "prepare")
        return answer

    @activity.defn(name="verify_endpoint_v1")
    def verify(self, ref: ActivityRef) -> dict:
        answer = super().verify(ref)
        self.pause(ref, "complete")
        return answer


async def run(args):
    settings, temporal = Settings.load(), WorkflowSettings.load()
    client = await Client.connect(temporal.address, namespace=temporal.namespace)
    role = "dispatcher" if args.role == "dispatcher" else "worker"
    with ConnectionPool(settings.conninfo(role)) as pool:
        catalog = WorkflowCatalog(pool)
        marker = Path(args.marker)
        if role == "dispatcher":
            dispatcher = Dispatcher(catalog, client, replace(temporal, lease_seconds=2), settings.database)

            async def pause(message, run_id):
                marker.write_text(json.dumps({"operation_id": message["operation_id"], "run_id": run_id}))
                while True:
                    await asyncio.sleep(0.25)

            await dispatcher.deliver_once(after_start=pause)
        else:
            activities = PausedActivities(catalog, marker, args.boundary)
            with ThreadPoolExecutor(max_workers=8) as executor:
                await Worker(
                    client,
                    task_queue=temporal.task_queue,
                    workflows=[ServiceRequestWorkflowV1],
                    activities=[
                        activities.begin,
                        activities.prepare,
                        activities.wait,
                        activities.verify,
                        activities.fail,
                    ],
                    activity_executor=executor,
                ).run()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["dispatcher", "worker"])
    parser.add_argument("--marker", required=True)
    parser.add_argument("--boundary", choices=["prepare", "complete"], default="prepare")
    configure_logging()
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
