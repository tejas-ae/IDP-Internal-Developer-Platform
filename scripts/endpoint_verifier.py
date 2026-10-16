"""Operator selection, scoped endpoint observation and durable workflow notification."""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID

from psycopg_pool import ConnectionPool
from temporalio.client import Client

from platform_core.application_delivery import application_client
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.endpoint_verification import (
    ApplicationObserver,
    EndpointCatalog,
    notify_completions,
    target_address,
    verify_release,
)
from platform_core.workflow_config import WorkflowSettings


async def notify(catalog, settings):
    temporal = WorkflowSettings.load()
    client = await Client.connect(temporal.address, namespace=temporal.namespace)
    return await notify_completions(catalog, client, settings.database, temporal.namespace)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["select", "verify", "notify"])
    p.add_argument("--operation", type=UUID)
    p.add_argument("--selection", type=Path)
    p.add_argument("--profile", type=Path)
    args = p.parse_args()
    settings = Settings.load(Path(__file__).resolve().parents[1])
    role = "owner" if args.command == "select" else "endpoint_verifier"
    with ConnectionPool(settings.conninfo(role), min_size=1, max_size=1) as pool:
        with pool.connection() as c:
            if c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] != CATALOG_REVISION:
                raise RuntimeError("catalog_upgrade_required")
        catalog = EndpointCatalog(pool)
        if args.command == "notify":
            result = {"delivered_notifications": asyncio.run(notify(catalog, settings))}
        elif args.operation is None:
            p.error("--operation is required for selection and verification")
        elif args.command == "select":
            if args.selection is None or args.selection.stat().st_mode & 0o077:
                raise ValueError("Provide a private endpoint selection file")
            selected = json.loads(args.selection.read_text())
            if set(selected) != {"application_write_id", "profile", "endpoint"}:
                raise ValueError("Invalid endpoint selection fields")
            target_address(selected["endpoint"], selected["profile"])
            with pool.connection() as c:
                c.execute(
                    "SELECT catalog.select_endpoint_verification(%s,%s,%s,%s)",
                    (
                        str(args.operation),
                        str(UUID(selected["application_write_id"])),
                        selected["profile"],
                        selected["endpoint"],
                    ),
                )
            result = {"operation_id": str(args.operation), "selected": True}
        else:
            if args.profile is None:
                p.error("--profile is required for the selected read-only Application identity")
            snapshot = catalog.snapshot(str(args.operation))
            with application_client(args.profile) as client:
                result = verify_release(
                    catalog, str(args.operation), ApplicationObserver(client, snapshot["service_id"])
                )
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
