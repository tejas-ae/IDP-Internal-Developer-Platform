"""Read existing original AWS/GitHub connections and retained catalog only."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT
from platform_core.config import Settings
from platform_core.deletion_inventory import require
from platform_core.writer_connections import RetainedAwsIdentity, WriterConnectionPreview
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_operator import RetainedWriterSelection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--source", required=True, help="Expected committed main source")
    parser.add_argument(
        "--gh-executable", required=True, type=Path, help="Reviewed absolute resolved CLI path"
    )
    parser.add_argument("--gh-sha256", required=True, help="Reviewed installed CLI content digest")
    parser.add_argument(
        "--preparation",
        choices=["recovery", "initial"],
        default="recovery",
        help="Select the genuine original preparation; no fallback",
    )
    args = parser.parse_args(argv)
    result = {"runtime_ready": False, "shared_teardown": False}
    preview = None
    try:
        selection = RetainedWriterSelection(ROOT, preparation=args.preparation)
        identity = RetainedAwsIdentity(selection)
        github = PrivateGithubDelivery(args.gh_executable, args.gh_sha256)
        preview = WriterConnectionPreview(identity, github, args.source)
        result["connections"] = preview.inspect()
    except Exception:
        result["connections"] = {"status": "original_client_construction_unavailable", "runtime_ready": False}
    finally:
        if preview is not None:
            preview.close()
    try:
        selection = RetainedWriterSelection(ROOT, preparation=args.preparation)
        settings = replace(Settings.load(ROOT), database=selection.expected["database"])
        require(settings.host == "127.0.0.1", "writer_operator_loopback_catalog_required")
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
            catalog = selection.catalog(pool, settings)
            result["catalog"] = catalog.inspect()
    except Exception:
        result["catalog"] = {"status": "original_catalog_check_unavailable", "runtime_ready": False}
    print(json.dumps(result, sort_keys=True))
    if (
        result["connections"]["status"] != "connection_reads_checked"
        or result["catalog"]["status"] == "original_catalog_check_unavailable"
    ):
        return 1
    return 0 if result["catalog"]["current_action_observed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
