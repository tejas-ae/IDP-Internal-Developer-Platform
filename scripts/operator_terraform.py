"""Plan/apply an exact operator-owned service identity or isolated recovery fixture."""

import argparse
import json
import os

from platform_core.operator_terraform import PROFILES, apply, paths, plan

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["plan", "apply", "show"])
    parser.add_argument("--profile", choices=sorted(PROFILES), required=True)
    parser.add_argument("--service-id")
    parser.add_argument("--mode", choices=["create", "delete"], default="create")
    parser.add_argument("--inject-failure", action="store_true")
    parser.add_argument("--checksum")
    parser.add_argument("--catalog-db", help="Canonical catalog shared with the deletion controller")
    args = parser.parse_args()
    if args.catalog_db:
        os.environ["OPERATOR_CATALOG_DB"] = args.catalog_db
    if args.command == "plan":
        result = plan(args.profile, args.service_id, args.mode, args.inject_failure)
    elif args.command == "apply":
        if not args.checksum:
            parser.error("apply requires the exact selected --checksum")
        result = apply(args.profile, args.service_id, args.checksum)
    else:
        directory, _ = paths(args.profile, args.service_id)
        result = json.loads((directory / "last-result.json").read_text())
    print(json.dumps(result, indent=2))
    if args.command == "apply" and not result["success"]:
        raise SystemExit(1)
