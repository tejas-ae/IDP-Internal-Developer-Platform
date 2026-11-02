"""Read original publisher/runner selections without creating or starting anything."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT
from platform_core.config import Settings
from platform_core.deletion_inventory import require
from platform_core.runner_contract import Rejected
from platform_core.writer_connections import RetainedAwsIdentity
from platform_core.writer_operator import RetainedWriterSelection
from platform_core.writer_sources import OriginalWriterResources, WriterResourceFailure


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True, action="store_true")
    parser.add_argument("--aws-executable", required=True, type=Path)
    parser.add_argument("--aws-sha256", required=True)
    parser.add_argument(
        "--preparation",
        choices=["recovery", "initial"],
        default="recovery",
        help="Select the genuine original preparation; no fallback",
    )
    args = parser.parse_args(argv)
    stage = "original_catalog"
    try:
        selection = RetainedWriterSelection(ROOT, preparation=args.preparation)
        settings = replace(Settings.load(ROOT), database=selection.expected["database"])
        require(settings.host == "127.0.0.1", "writer_sources_loopback_catalog")
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
            catalog = selection.catalog(pool, settings)
            observed = catalog.inspect()
            if not observed["current_action_observed"]:
                print(json.dumps({"catalog": observed, "runtime_ready": False}))
                return 2
            stage = "original_identity"
            identity = RetainedAwsIdentity(selection)
            resources = OriginalWriterResources(identity, catalog, args.aws_executable, args.aws_sha256)
            stage = "current_resource_selection"
            selected = resources.select()
            result = {
                "status": "original_resource_selections_checked",
                "classification": "Actual original identity/resource reads; no running holder or permission proof",
                "observed_at": catalog.clock().isoformat(),
                "resource_selections_sha256": resources.selected_sha256,
                "identity_state_sha256": selected["runner"]["state_sha256"],
                "identity_state_version_selected": True,
                "original_publisher_ownership_matches": True,
                "runner_role_state_and_association_match": True,
                "cli_commands": resources.commands,
                "cli_internal_http_count_observed": False,
                "catalog_writes": 0,
                "policy_writes": 0,
                "grants_issued": 0,
                "secrets_created": 0,
                "holders_started": 0,
                "proofs_admitted": 0,
                "runtime_ready": False,
                "shared_teardown": False,
            }
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as error:
        reason = str(error) if isinstance(error, (Rejected, WriterResourceFailure)) else "read_unavailable"
        print(
            json.dumps(
                {
                    "status": "original_resource_selection_unavailable",
                    "stage": stage,
                    "reason": reason,
                    "runtime_ready": False,
                    "shared_teardown": False,
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
