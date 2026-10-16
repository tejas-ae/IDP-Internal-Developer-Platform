"""Operator-only selection of one existing Application and its published immutable revision."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from psycopg_pool import ConnectionPool

from platform_core.application_delivery import ApplicationApi, application_client, select_manifest
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.git_delivery import DeliveryCatalog


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation_id", type=UUID)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--registry-context", type=Path, required=True)
    args = parser.parse_args()
    settings = Settings.load(Path(__file__).resolve().parents[1])
    account = json.loads(args.registry_context.read_text())["account_id"]
    operation = str(args.operation_id)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        with pool.connection() as c:
            if c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] != CATALOG_REVISION:
                raise RuntimeError("catalog_upgrade_required")
        snapshot = DeliveryCatalog(pool).snapshot(operation)
        with application_client(args.profile) as client:
            anchor = ApplicationApi(client, snapshot["service_id"]).read()
        uid, manifest = select_manifest(snapshot, account, anchor)
        with pool.connection() as c:
            c.execute(
                "SELECT catalog.select_application(%s,%s,%s::jsonb)", (operation, uid, json.dumps(manifest))
            )
    print(
        json.dumps(
            {
                "operation_id": operation,
                "selected": True,
                "revision": manifest["spec"]["source"]["targetRevision"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
