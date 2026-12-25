"""Carry out a service request that comes from a Terraform template.

list                     requests that wait for you
plan  <service>          write a plan and show it, nothing changes
apply <service> --plan-sha256 <checksum>
                         apply exactly that plan, compare the result with the request and record it
refuse <service> --reason "..."
                         close a request that was not started
"""

import argparse
import json

from platform_core.runner_contract import Rejected
from platform_core.template_delivery import apply, owner_pool, plan, refuse, waiting


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["list", "plan", "apply", "refuse"])
    parser.add_argument("service", nargs="?", help="The service ID that the list shows")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--reason")
    args = parser.parse_args()
    if args.command != "list" and not args.service:
        parser.error("name the service")
    if args.command == "list":
        _, pool = owner_pool()
        with pool:
            result = waiting(pool)
    elif args.command == "plan":
        result = plan(args.service)
    elif args.command == "apply":
        if not args.plan_sha256:
            parser.error("apply needs the checksum of the plan that you read")
        result = apply(args.service, args.plan_sha256)
    else:
        result = refuse(args.service, args.reason)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    try:
        main()
    except (Rejected, RuntimeError) as stop:
        raise SystemExit(f"Stopped: {str(stop).replace('_', ' ')}") from None
