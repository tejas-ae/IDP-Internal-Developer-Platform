"""Install or reopen the retained AWS GitOps bootstrap observation."""

import argparse
import json

from platform_core.cloud_delivery import REPORT, install

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["install", "show"])
    args = parser.parse_args()
    result = install() if args.command == "install" else json.loads(REPORT.read_text())
    print(json.dumps(result, indent=2))
