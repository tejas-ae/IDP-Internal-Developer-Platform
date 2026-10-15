"""Operator-launched desired Git publisher; no AWS authority is needed."""

import argparse
import json
import subprocess
from pathlib import Path
from uuid import UUID

from psycopg_pool import ConnectionPool

from platform_core.config import CATALOG_REVISION, Settings
from platform_core.git_delivery import DeliveryCatalog, GitStore, publish_desired


def main():
    p = argparse.ArgumentParser()
    p.add_argument("operation_id", type=UUID)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    settings = Settings.load(root)
    identity = {}
    for key in ("name", "email"):
        identity[key] = subprocess.check_output(
            ["git", "config", "--get", "user." + key], cwd=root, text=True
        ).strip()
        if not identity[key] or "\n" in identity[key]:
            raise ValueError("Configure the repository commit identity first")
    with ConnectionPool(settings.conninfo("git_publisher"), min_size=1, max_size=1) as pool:
        with pool.connection() as c:
            if c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] != CATALOG_REVISION:
                raise RuntimeError("catalog_upgrade_required")
        catalog = DeliveryCatalog(pool)
        snapshot = catalog.snapshot(str(args.operation_id))
        store = GitStore(root / ".local/git-delivery" / str(args.operation_id), snapshot["branch"])
        receipt = publish_desired(catalog, str(args.operation_id), store, identity)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
