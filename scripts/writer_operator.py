"""Check original retained writer prerequisites; no action creation or live holder mode."""

import argparse
import json
from dataclasses import replace

from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT
from platform_core.config import Settings
from platform_core.deletion_inventory import require
from platform_core.writer_operator import RetainedWriterSelection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        required=True,
        help="Read the original local catalog; perform no cloud, action or holder changes",
    )
    parser.add_argument(
        "--preparation",
        choices=["recovery", "initial"],
        default="recovery",
        help="Select the genuine original preparation; no fallback",
    )
    args = parser.parse_args(argv)
    try:
        selected = RetainedWriterSelection(ROOT, preparation=args.preparation)
        settings = replace(Settings.load(ROOT), database=selected.expected["database"])
        require(settings.host == "127.0.0.1", "writer_operator_loopback_catalog_required")
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
            operator = selected.catalog(pool, settings)
            result = operator.inspect()
        print(json.dumps(result, sort_keys=True))
        return 0 if result["current_action_observed"] else 2
    except Exception:
        print(
            json.dumps(
                {
                    "status": "original_catalog_check_unavailable",
                    "runtime_ready": False,
                    "instruction": "Preserve original selectors and histories; resolve locally without creating a replacement action.",
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
