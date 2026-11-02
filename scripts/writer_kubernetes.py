"""Check original operator authentication and TokenReview access; install nothing."""

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path

from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT
from platform_core.config import Settings
from platform_core.deletion_inventory import require
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_operator import RetainedWriterSelection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True, action="store_true")
    parser.add_argument("--aws-executable", required=True, type=Path)
    parser.add_argument("--aws-sha256", required=True)
    parser.add_argument(
        "--kubeconfig-sha256", required=True, help="Reviewed digest of the original private kubeconfig"
    )
    parser.add_argument(
        "--preparation",
        choices=["recovery", "initial"],
        default="recovery",
        help="Select the genuine original preparation; no fallback",
    )
    args = parser.parse_args(argv)
    result = {
        "runtime_ready": False,
        "holder_dispatches": 0,
        "actual_holder_token_reviews": 0,
        "persistent_cluster_resources_changed": 0,
        "shared_teardown": False,
    }
    reads = None
    try:
        selection = RetainedWriterSelection(ROOT, preparation=args.preparation)
        reads = OriginalAwsReads(RetainedAwsIdentity(selection), services=("sts", "eks"))
        with OriginalKubernetesClient(
            reads, args.aws_executable, args.aws_sha256, args.kubeconfig_sha256
        ) as client:
            allowed = client.token_review_access()
            result.update(
                status="operator_and_access_review_checked",
                kubernetes_api_authenticated=True,
                token_review_access_allowed=allowed,
                operator_authentication_cli_invocations=client.authentication_calls,
                python_aws_http_sends=reads.requests,
            )
        settings = replace(Settings.load(ROOT), database=selection.expected["database"])
        require(settings.host == "127.0.0.1", "writer_operator_loopback_catalog_required")
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
            catalog = selection.catalog(pool, settings)
            result["catalog"] = catalog.inspect()
        result["source_sha256"] = {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "scripts/writer_kubernetes.py",
                "src/platform_core/writer_kubernetes.py",
                "src/platform_core/writer_connections.py",
            )
        }
        print(json.dumps(result, sort_keys=True))
        return 0 if allowed and result["catalog"]["current_action_observed"] else 2
    except Exception:
        result["status"] = "original_kubernetes_check_unavailable_no_raw_diagnostics"
        print(json.dumps(result, sort_keys=True))
        return 1
    finally:
        if reads is not None:
            reads.close()


if __name__ == "__main__":
    raise SystemExit(main())
