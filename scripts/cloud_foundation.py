"""Operator preparation and saved-plan review; this command never applies infrastructure."""

import argparse
import json

from platform_core import cloud_foundation

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["prepare", "plan", "show-plan"])
args = parser.parse_args()
print(json.dumps(getattr(cloud_foundation, args.command.replace("-", "_"))(), indent=2))
