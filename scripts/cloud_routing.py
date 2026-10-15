"""Prepare, install or reopen the restricted AWS target registrar."""

import argparse
import json

from platform_core.cloud_routing import REPORT, install, prepare

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["prepare", "install", "show"])
    args = parser.parse_args()
    result = (
        prepare()
        if args.command == "prepare"
        else install()
        if args.command == "install"
        else json.loads(REPORT.read_text())
    )
    print(json.dumps(result, indent=2))
