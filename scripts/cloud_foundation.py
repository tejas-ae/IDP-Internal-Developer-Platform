"""Operator foundation commands with an explicit saved-plan checksum for apply."""

import argparse
import json

from platform_core import cloud_foundation

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["prepare", "plan", "show-plan", "apply", "show-apply", "status"])
parser.add_argument("--plan-sha256")
args = parser.parse_args()
if args.command == "apply":
    if not args.plan_sha256:
        parser.error("apply requires --plan-sha256")
    result = cloud_foundation.apply(args.plan_sha256)
elif args.command == "status":
    from platform_core.cloud_foundation_status import status

    result = status()
else:
    result = getattr(cloud_foundation, args.command.replace("-", "_"))()
print(json.dumps(result, indent=2))
