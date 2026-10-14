"""Install the owned system network policies or reopen their sanitized receipt."""

import argparse
import json

from platform_core import cloud_system_network

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["install", "show"])
args = parser.parse_args()
print(json.dumps(getattr(cloud_system_network, args.command)(), indent=2))
