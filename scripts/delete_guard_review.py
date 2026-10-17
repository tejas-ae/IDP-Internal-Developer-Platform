"""Display saved guard verification; never connect to a catalog or cloud API."""

import json

from platform_core.cloud_bootstrap import ROOT

if __name__ == "__main__":
    report = json.loads((ROOT / "evidence/service-deletions/deletion-guard-check.json").read_text())
    print(json.dumps({k: v for k, v in report.items() if k != "input_checksums"}, indent=2))
