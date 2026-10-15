"""Operator foundation commands with an explicit saved-plan checksum for apply."""

import argparse
import json

from platform_core import cloud_foundation

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["prepare", "plan", "show-plan", "apply", "show-apply", "status"])
parser.add_argument("--plan-sha256")
parser.add_argument(
    "--operation",
    choices=["initial", "system-addons", "storage-repair", "registry-egress"],
    default="initial",
)
args = parser.parse_args()
if args.command == "apply":
    if not args.plan_sha256:
        parser.error("apply requires --plan-sha256")
    result = cloud_foundation.apply(args.plan_sha256, operation=args.operation)
elif args.command == "status":
    from platform_core.cloud_foundation_status import status

    result = status(operation=args.operation)
elif args.command in {"plan", "show-plan", "show-apply"}:
    result = getattr(cloud_foundation, args.command.replace("-", "_"))(operation=args.operation)
elif args.command == "prepare" and args.operation == "system-addons":
    result = cloud_foundation.prepare_system_addons()
elif args.command == "prepare" and args.operation == "storage-repair":
    result = cloud_foundation.prepare_storage_repair()
elif args.command == "prepare" and args.operation == "registry-egress":
    result = cloud_foundation.prepare_registry_egress()
else:
    result = getattr(cloud_foundation, args.command.replace("-", "_"))()
print(json.dumps(result, indent=2))
