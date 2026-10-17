"""Display saved operator-writer verification without starting a process or cloud call."""

import json

from platform_core.cloud_bootstrap import ROOT

if __name__ == "__main__":
    report = json.loads((ROOT / "evidence/service-deletions/operator-writer-check.json").read_text())
    print(json.dumps({k: v for k, v in report.items() if k != "input_checksums"}, indent=2))
