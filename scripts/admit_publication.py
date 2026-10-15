"""Read the selected GitHub attempt and admit its verified image through one DB role."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from psycopg_pool import ConnectionPool

from platform_core.build_admission import BuildCatalog, GithubReader
from platform_core.config import CATALOG_REVISION, Settings

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation_id", type=UUID)
    args = parser.parse_args()
    settings = Settings.load(ROOT)
    trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    with ConnectionPool(settings.conninfo("build_verifier"), min_size=1, max_size=1) as pool:
        with pool.connection() as c:
            if c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] != CATALOG_REVISION:
                raise RuntimeError("catalog_migration_required")
        result, proof = BuildCatalog(pool).verify_and_admit(
            str(args.operation_id), GithubReader(trust["repository"]), trust
        )
    print(
        json.dumps(
            {
                "operation_id": str(args.operation_id),
                "source_commit": proof["source_commit"],
                "run_id": proof["run_id"],
                "run_attempt": proof["run_attempt"],
                "artifact_id": proof["artifact_id"],
                **result,
                "application_deployment_verified": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Build result was not admitted; inspect private diagnostics without printing credentials"
        ) from None
