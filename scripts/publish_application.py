"""Reconcile a previously selected Application using only its named read/patch identity."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from psycopg_pool import ConnectionPool

from platform_core.application_delivery import (
    ApplicationApi,
    ApplicationCatalog,
    application_client,
    publish_application,
)
from platform_core.config import CATALOG_REVISION, Settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation_id", type=UUID)
    parser.add_argument("--profile", type=Path, required=True)
    args = parser.parse_args()
    settings = Settings.load(Path(__file__).resolve().parents[1])
    with ConnectionPool(settings.conninfo("app_publisher"), min_size=1, max_size=1) as pool:
        with pool.connection() as c:
            if c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] != CATALOG_REVISION:
                raise RuntimeError("catalog_upgrade_required")
        catalog = ApplicationCatalog(pool)
        selected = catalog.snapshot(str(args.operation_id))
        with application_client(args.profile) as client:
            result = publish_application(
                catalog, str(args.operation_id), ApplicationApi(client, selected["service_id"])
            )
    # The full private observation includes the registry address; keep it in the catalog.
    print(json.dumps({k: result[k] for k in ("id", "operation_id", "service_id", "state")}, indent=2))
    if result["state"] != "applied":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
