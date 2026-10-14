"""Operator-only registration of a local deployment target, followed by a wake-up signal."""

import argparse
import asyncio
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from temporalio.client import Client

from platform_core.config import Settings
from platform_core.workflow_config import WorkflowSettings
from platform_worker.activities import validate_target


async def register(operation_id: UUID, endpoint: str) -> None:
    endpoint = validate_target(endpoint)
    settings = Settings.load(Path(__file__).resolve().parents[1])
    temporal = WorkflowSettings.load()
    with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as connection:
        operation = connection.execute(
            """SELECT o.service_id, o.generation, o.workflow_id,
            o.workflow_run_id, o.workflow_namespace, o.state FROM catalog.operations o
            JOIN catalog.services s ON s.id = o.service_id
            WHERE o.id = %s AND o.generation = s.generation AND s.desired_state = 'present'
            FOR SHARE OF s, o""",
            (operation_id,),
        ).fetchone()
        if operation is None or operation["state"] != "running" or not operation["workflow_run_id"]:
            raise ValueError("Operation must be current, running, and bound to a workflow")
        if operation["workflow_namespace"] != temporal.namespace:
            raise ValueError("Configured namespace does not match the recorded workflow")
        connection.execute(
            """INSERT INTO catalog.deployment_targets (service_id, generation, endpoint)
            VALUES (%s, %s, %s) ON CONFLICT (service_id, generation) DO UPDATE SET endpoint = EXCLUDED.endpoint""",
            (operation["service_id"], operation["generation"], endpoint),
        )
    client = await Client.connect(temporal.address, namespace=temporal.namespace)
    handle = client.get_workflow_handle(operation["workflow_id"], run_id=operation["workflow_run_id"])
    await handle.signal("deployment_ready")
    print("Target registered and verification requested. Read operation status for the result.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation_id", type=UUID)
    parser.add_argument("endpoint")
    args = parser.parse_args()
    asyncio.run(register(args.operation_id, args.endpoint))


if __name__ == "__main__":
    main()
