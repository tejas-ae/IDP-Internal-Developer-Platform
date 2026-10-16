"""Deliver leased outbox records without holding a transaction across Temporal RPCs."""

import argparse
import asyncio
from datetime import timedelta
from uuid import uuid4

import psycopg
from psycopg_pool import ConnectionPool
from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from platform_core.config import CATALOG_REVISION, Settings
from platform_core.telemetry import configure_logging, event
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings
from platform_core.workflow_models import OperationRef, execution_protocol


class DeliveryConflict(Exception):
    pass


class Dispatcher:
    def __init__(self, catalog: WorkflowCatalog, client: Client, settings: WorkflowSettings, database: str):
        self.catalog, self.client, self.settings, self.database = catalog, client, settings, database

    async def deliver_once(self, after_start=None) -> bool:
        message = await asyncio.to_thread(
            self.catalog.claim,
            str(uuid4()),
            self.settings.namespace,
            self.settings.task_queue,
            self.settings.lease_seconds,
        )
        if message is None:
            return False
        fields = {key: message[key] for key in ["operation_id", "service_id", "workflow_id", "attempts"]}
        event("dispatcher", "delivery_claimed", **fields)
        try:
            try:
                protocol = execution_protocol(message["workflow_type"])
            except ValueError:
                raise DeliveryConflict("UNSUPPORTED_EXECUTION_PROFILE") from None
            expected_memo = {
                "operation_id": message["operation_id"],
                "generation": message["generation"],
                "catalog": self.database,
                "protocol": protocol,
            }
            if message["workflow_run_id"]:
                handle = self.client.get_workflow_handle(
                    message["workflow_id"], run_id=message["workflow_run_id"]
                )
            else:
                if (
                    message["state"] != "accepted"
                    or message["generation"] != message["service_generation"]
                    or message["desired_state"]
                    != ("absent" if message["workflow_type"] == "AwsServiceDeleteWorkflowV1" else "present")
                ):
                    raise DeliveryConflict("STALE_REQUEST")
                ref = OperationRef(message["operation_id"], message["generation"], message["workflow_id"])
                try:
                    handle = await self.client.start_workflow(
                        message["workflow_type"],
                        ref,
                        id=message["workflow_id"],
                        task_queue=message["task_queue"],
                        id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                        id_conflict_policy=WorkflowIDConflictPolicy.FAIL,
                        memo=expected_memo,
                        rpc_timeout=timedelta(seconds=3),
                    )
                except WorkflowAlreadyStartedError:
                    handle = self.client.get_workflow_handle(message["workflow_id"])
            description = await handle.describe(rpc_timeout=timedelta(seconds=3))
            if (
                description.workflow_type != message["workflow_type"]
                or await description.memo() != expected_memo
            ):
                raise DeliveryConflict("WORKFLOW_ID_CONFLICT")
            run_id = description.run_id
            event("dispatcher", "workflow_attached", **fields, run_id=run_id)
            if after_start is not None:
                await after_start(message, run_id)
            acknowledged = await asyncio.to_thread(self.catalog.acknowledge, message, run_id)
            event(
                "dispatcher",
                "delivery_acknowledged" if acknowledged else "delivery_lease_lost",
                **fields,
                run_id=run_id,
            )
        except DeliveryConflict as error:
            code = str(error)
            await asyncio.to_thread(self.catalog.reject, message, code, True)
            event("dispatcher", "delivery_quarantined", **fields, error_code=code)
        except RPCError as error:
            missing = error.status == RPCStatusCode.NOT_FOUND and message["workflow_run_id"] is not None
            code = "WORKFLOW_HISTORY_UNAVAILABLE" if missing else "TEMPORAL_UNAVAILABLE"
            await asyncio.to_thread(self.catalog.reject, message, code, missing)
            event(
                "dispatcher",
                "delivery_quarantined" if missing else "delivery_retry_scheduled",
                **fields,
                error_code=code,
            )
        except psycopg.Error as error:
            permanent = error.diag.message_primary in {"STALE_RUN", "IMMUTABLE_RESULT"}
            code = "RUN_BINDING_CONFLICT" if permanent else "CATALOG_UNAVAILABLE"
            await asyncio.to_thread(self.catalog.reject, message, code, permanent)
            event(
                "dispatcher",
                "delivery_quarantined" if permanent else "delivery_retry_scheduled",
                **fields,
                error_code=code,
            )
        return True


async def run(once: bool) -> None:
    settings, workflow_settings = Settings.load(), WorkflowSettings.load()
    with ConnectionPool(
        settings.conninfo("dispatcher"), min_size=1, max_size=4, check=ConnectionPool.check_connection
    ) as pool:
        pool.wait(timeout=10)
        catalog = WorkflowCatalog(pool)
        catalog.check_revision(CATALOG_REVISION)
        client = await Client.connect(workflow_settings.address, namespace=workflow_settings.namespace)
        dispatcher = Dispatcher(catalog, client, workflow_settings, settings.database)
        while True:
            try:
                delivered = await dispatcher.deliver_once()
            except psycopg.Error:
                event("dispatcher", "catalog_unavailable")
                if once:
                    raise
                await asyncio.sleep(0.5)
                continue
            if once:
                return
            if not delivered:
                await asyncio.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    configure_logging()
    asyncio.run(run(parser.parse_args().once))


if __name__ == "__main__":
    main()
