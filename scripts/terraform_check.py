"""Verify infrastructure configuration without AWS credentials or resource creation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    "infra/bootstrap",
    "infra/modules/state-access",
    "infra/foundation",
    "infra/modules/runner-access",
    "infra/service",
    "infra/runner-identity",
    "infra/experiments/repository-recovery",
    "infra/github-oidc",
    "infra/publisher-identity",
    "infra/routing-controller",
    "infra/routing",
    *(str(p.parent.relative_to(ROOT)) for p in sorted((ROOT / "templates").glob("*/main.tf"))),
)


def inputs() -> dict[str, str]:
    paths = {
        p
        for folder in ("infra", "templates")
        for p in (ROOT / folder).rglob("*")
        if p.is_file()
        and ".terraform" not in p.parts
        and (p.name.endswith((".tf", ".tftest.hcl")) or p.name == ".terraform.lock.hcl")
    }
    paths.update(ROOT / p for p in ("scripts/terraform_check.py", "Makefile", ".gitignore"))
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def committed(snapshot: dict[str, str]) -> bool:
    for path, checksum in snapshot.items():
        r = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True, check=False)
        if r.returncode or hashlib.sha256(r.stdout).hexdigest() != checksum:
            return False
    return True


def main(destination: Path | None = None) -> None:
    snapshot = inputs()
    private = ROOT / ".local/terraform" / f"check-{uuid.uuid4().hex}"
    private.mkdir(parents=True, mode=0o700)
    env = dict(os.environ)
    for key in tuple(env):
        if key.startswith(("AWS_", "TF_VAR_", "TF_CLI_ARGS", "TF_LOG")):
            env.pop(key)
    # All folders use the same provider. Without a shared copy each one downloads several hundred megabytes,
    # and a small machine on GitHub has no room left for the images that are built afterwards.
    providers = ROOT / ".local/terraform/providers"
    providers.mkdir(parents=True, exist_ok=True)
    env.update(
        TF_PLUGIN_CACHE_DIR=str(providers),
        AWS_ACCESS_KEY_ID="testing",
        AWS_SECRET_ACCESS_KEY="testing",
        AWS_SESSION_TOKEN="testing",
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        TF_IN_AUTOMATION="true",
    )
    report = {
        "environment": "local Terraform configuration and mock provider tests",
        "started_at": datetime.now(UTC).isoformat(),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_state": "committed" if committed(snapshot) else "working-tree",
        "input_checksums": snapshot,
        "aws_resources_created": 0,
        "live_aws_permissions_verified": False,
        "real_aws_credentials_configured_for_test_processes": False,
        "results": [],
        "success": False,
    }

    def run(args: list[str], name: str) -> str:
        r = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180, check=False)
        (private / f"{name}.log").write_text(r.stdout + r.stderr)
        if r.returncode:
            raise RuntimeError(f"{name} failed; inspect its private log under {private.relative_to(ROOT)}")
        return r.stdout

    try:
        report["terraform_version"] = json.loads(run(["terraform", "version", "-json"], "version"))[
            "terraform_version"
        ]
        for folder in ("infra", "templates"):
            run(["terraform", "fmt", "-check", "-recursive", folder], f"format-{folder}")
        for index, module in enumerate(MODULES):
            prefix = ["terraform", f"-chdir={module}"]
            run(
                prefix + ["init", "-backend=false", "-input=false", "-lockfile=readonly", "-no-color"],
                f"{index}-init",
            )
            run(prefix + ["validate", "-no-color"], f"{index}-validate")
            result = run(prefix + ["test", "-no-color"], f"{index}-tests")
            summary = re.search(r"Success! (\d+) passed, (\d+) failed\.", result)
            if summary is None or int(summary[2]) != 0:
                raise RuntimeError(f"Unrecognized or failed test summary for {module}")
            report["results"].append({"module": module, "passed": int(summary[1]), "failed": int(summary[2])})
        if inputs() != snapshot:
            raise RuntimeError("Terraform inputs changed during verification")
        report["success"] = True
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        destination = destination or ROOT / "evidence/aws-foundations/configuration-check.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"success": True, "results": report["results"], "aws_resources_created": 0}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    main(parser.parse_args().output)
