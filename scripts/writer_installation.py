"""Read original installed objects and query operator access; install nothing."""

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
from platform_core.writer_installation import RetainedHolderInstallation, inspect_installation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_operator import RetainedWriterSelection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True, action="store_true")
    parser.add_argument("--aws-executable", required=True, type=Path)
    parser.add_argument("--aws-sha256", required=True)
    parser.add_argument("--kubeconfig-sha256", required=True)
    parser.add_argument(
        "--preparation",
        choices=["recovery", "initial"],
        default="recovery",
        help="Select the genuine original preparation; no fallback",
    )
    args = parser.parse_args(argv)
    reads = None
    result = {
        "runtime_ready": False,
        "persistent_changes": 0,
        "holder_token_reviews": 0,
        "shared_teardown": False,
    }
    try:
        selection = RetainedWriterSelection(ROOT, preparation=args.preparation)
        installation = RetainedHolderInstallation(selection)
        settings = replace(Settings.load(ROOT), database=selection.expected["database"])
        require(settings.host == "127.0.0.1", "installation_loopback_catalog_required")
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
            catalog = selection.catalog(pool, settings)
            before = catalog.inspect()
            reads = OriginalAwsReads(RetainedAwsIdentity(selection), services=("sts", "eks"))
            with OriginalKubernetesClient(
                reads, args.aws_executable, args.aws_sha256, args.kubeconfig_sha256, installation=installation
            ) as client:
                result["installation"] = inspect_installation(client)
                result["token_review_access_allowed"] = client.token_review_access()
                result["operator_authentication_cli_invocations"] = client.authentication_calls
                result["python_aws_http_sends"] = reads.requests
                result["kubernetes_api_authenticated"] = True
            result["catalog"] = catalog.inspect()
            require(
                all(
                    before[k] == result["catalog"][k]
                    for k in (
                        "original_scope_sha256",
                        "service_generation",
                        "desired_state",
                        "current_action_observed",
                        "deletion_executions",
                        "reserved_actions",
                        "status",
                    )
                ),
                "installation_catalog_changed_during_review",
            )
        result["status"] = "original_installation_and_access_observed"
        result["source_sha256"] = {
            n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest()
            for n in (
                "scripts/writer_installation.py",
                "src/platform_core/writer_installation.py",
                "src/platform_core/writer_kubernetes.py",
                "src/platform_core/writer_connections.py",
                "src/platform_core/runner_jobs.py",
            )
        }
        print(json.dumps(result, sort_keys=True))
        return (
            0
            if result["installation"]["all_original_objects_match"]
            and result["installation"]["observed_configuration_checks_passed"]
            and result["installation"]["all_reviewed_access_allowed"]
            and result["token_review_access_allowed"]
            and result["catalog"]["current_action_observed"]
            else 2
        )
    except Exception:
        print(
            json.dumps(
                {
                    "status": "original_installation_review_unavailable_no_raw_diagnostics",
                    "runtime_ready": False,
                    "persistent_changes": 0,
                    "shared_teardown": False,
                    "instruction": "Preserve original selections and inspect private inputs; create no replacement action or policy.",
                }
            )
        )
        return 1
    finally:
        if reads is not None:
            reads.close()


if __name__ == "__main__":
    raise SystemExit(main())
