"""Exercise real S3 backends with temporary, exact-key AWS federation sessions."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from platform_core import cloud_bootstrap as bootstrap

ROOT = bootstrap.ROOT


def main() -> None:
    selected = bootstrap.config()
    operator = bootstrap.identity(selected["account_id"])
    if ":user/" not in operator["Arn"]:
        raise RuntimeError("This experiment needs the configured IAM user's federation capability.")
    token = uuid.uuid4().hex
    folder = ROOT / ".local/cloud" / f"state-check-{token}"
    folder.mkdir(mode=0o700)
    fixture_ids = {name: str(uuid.uuid4()) for name in ("a", "b")}
    checksums = bootstrap.input_checksums()
    checksums[str(Path(__file__).resolve().relative_to(ROOT))] = hashlib.sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for path, digest in checksums.items():
        if (
            hashlib.sha256(subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=ROOT)).hexdigest()
            != digest
        ):
            raise RuntimeError("Commit the experiment inputs before recording live evidence.")
    report = {
        "environment": "AWS us-east-1; operator and two restricted federation sessions",
        "source_commit": commit,
        "input_checksums": checksums,
        "started_at": datetime.now(UTC).isoformat(),
        "credential_duration_seconds": 900,
        "credentials_written_to_disk": False,
        "fixture_service_ids": fixture_ids,
        "checks": {},
        "timings_seconds": {},
        "success": False,
        "limitations": [
            "These are federation session policies, not EKS runner roles or permissions boundaries.",
            "The fixtures use Terraform's built-in data resource, not provisioned service infrastructure.",
            "No workflow Job adoption, cancellation, partial cloud apply, or control-plane restore is verified.",
        ],
    }
    processes: dict[str, subprocess.Popen] = {}
    handles = []
    shared_version = None
    shared_key = "foundation/development/terraform.tfstate"
    policy_hashes = {}

    def record(name: str, outcome: bool = True) -> None:
        report["checks"][name] = outcome
        if not outcome:
            raise RuntimeError(f"Live state check failed: {name}")

    def call(
        args: list[str], *, env=None, name: str, allowed=(0,), secret=False
    ) -> subprocess.CompletedProcess:
        r = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=40, check=False)
        if not secret:
            bootstrap.write_private(folder / f"{name}.log", r.stdout + r.stderr)
        if r.returncode not in allowed:
            raise RuntimeError(f"{name} failed; noncredential diagnostics remain private.")
        return r

    def aws(args: list[str], *, env=None, name: str, allowed=(0,), secret=False):
        return call(
            [
                "aws",
                *args,
                "--region",
                "us-east-1",
                "--output",
                "json",
                "--no-cli-pager",
                "--cli-connect-timeout",
                "5",
                "--cli-read-timeout",
                "20",
            ],
            env=env,
            name=name,
            allowed=allowed,
            secret=secret,
        )

    def data(args: list[str], *, env=None, name: str) -> dict:
        r = aws(args, env=env, name=name)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def session(name: str) -> dict[str, str]:
        r = subprocess.run(
            [
                "terraform",
                "-chdir=infra/modules/state-access",
                "console",
                "-no-color",
                "-var=scope=service",
                f"-var=service_id={fixture_ids[name]}",
                f"-var=state_bucket_name={selected['state_bucket_name']}",
            ],
            input="jsonencode(local.policy)\n",
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if r.returncode:
            raise RuntimeError("The committed Terraform state-policy module could not produce its policy.")
        policy = json.loads(r.stdout)
        if len(policy) > 2048:
            raise RuntimeError("State policy exceeds the federation inline-policy limit.")
        policy_hashes[name] = hashlib.sha256(policy.encode()).hexdigest()
        issued = aws(
            [
                "sts",
                "get-federation-token",
                "--name",
                f"idp-state-{name}-{token[:10]}",
                "--duration-seconds",
                "900",
                "--policy",
                policy,
            ],
            name=f"{name}-issue",
            secret=True,
        )
        credentials = json.loads(issued.stdout)["Credentials"]
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("AWS_", "TF_VAR_", "TF_CLI_ARGS", "TF_LOG"))
        }
        env.update(
            AWS_ACCESS_KEY_ID=credentials["AccessKeyId"],
            AWS_SECRET_ACCESS_KEY=credentials["SecretAccessKey"],
            AWS_SESSION_TOKEN=credentials["SessionToken"],
            AWS_SHARED_CREDENTIALS_FILE=os.devnull,
            AWS_CONFIG_FILE=os.devnull,
            AWS_EC2_METADATA_DISABLED="true",
            TF_IN_AUTOMATION="true",
            TF_WORKSPACE="default",
            TF_DATA_DIR=str(folder / name / ".terraform"),
        )
        verified = data(["sts", "get-caller-identity"], env=env, name=f"{name}-identity")
        record(
            f"{name}_federated_identity_matches_account",
            verified["Account"] == selected["account_id"] and ":federated-user/" in verified["Arn"],
        )
        return env

    def key(name: str) -> str:
        return f"services/{fixture_ids[name]}/terraform.tfstate"

    def wait_ready(name: str, limit=25) -> None:
        deadline = time.monotonic() + limit
        while not (folder / name / "ready").exists():
            if processes[name].poll() is not None:
                raise RuntimeError(f"{name} apply exited before its lock checkpoint")
            if time.monotonic() > deadline:
                raise RuntimeError(f"{name} did not reach the lock checkpoint")
            time.sleep(0.2)

    def wait_exit(name: str) -> None:
        (folder / name / "release").touch()
        if processes[name].wait(timeout=35) != 0:
            raise RuntimeError(f"{name} apply failed after release")

    def denied(args: list[str], env: dict, name: str) -> None:
        r = aws(args, env=env, name=name, allowed=tuple(range(256)))
        record(name, r.returncode != 0 and "AccessDenied" in r.stderr)

    def remove_versions(object_key: str) -> int:
        listing = data(
            [
                "s3api",
                "list-object-versions",
                "--bucket",
                selected["state_bucket_name"],
                "--prefix",
                object_key,
            ],
            name="cleanup-list-" + hashlib.sha256(object_key.encode()).hexdigest()[:8],
        )
        removed = 0
        for item in listing.get("Versions", []) + listing.get("DeleteMarkers", []):
            if item["Key"] != object_key:
                continue
            data(
                [
                    "s3api",
                    "delete-object",
                    "--bucket",
                    selected["state_bucket_name"],
                    "--key",
                    object_key,
                    "--version-id",
                    item["VersionId"],
                ],
                name=f"cleanup-{removed}",
            )
            removed += 1
        return removed

    try:
        storage = bootstrap.status()
        record("live_storage_configuration", storage["success"])
        helper = folder / "hold.py"
        bootstrap.write_private(
            helper,
            """import json, sys, time
from pathlib import Path
settings = json.loads(sys.argv[1])
Path(settings['ready']).touch()
deadline = time.monotonic() + 150
while not Path(settings['release']).exists():
    if time.monotonic() > deadline:
        raise SystemExit('Controlled holder timed out')
    time.sleep(0.2)
""",
        )
        envs = {}
        for name in ("a", "b"):
            location = folder / name
            location.mkdir(mode=0o700)
            fixture = {
                "terraform": {
                    "required_version": "= 1.15.8",
                    "backend": {
                        "s3": {
                            "bucket": selected["state_bucket_name"],
                            "region": "us-east-1",
                            "key": key(name),
                            "workspace_key_prefix": f"workspace-discovery/services/{fixture_ids[name]}",
                            "encrypt": True,
                            "use_lockfile": True,
                            "allowed_account_ids": [selected["account_id"]],
                        }
                    },
                },
                "variable": {"receipt_version": {"type": "number", "default": 1}},
                "resource": {
                    "terraform_data": {
                        "receipt": {
                            "input": {"service_id": fixture_ids[name], "version": "${var.receipt_version}"},
                            "provisioner": [
                                {
                                    "local-exec": {
                                        "interpreter": [sys.executable, str(helper)],
                                        "command": json.dumps(
                                            {
                                                "ready": str(location / "ready"),
                                                "release": str(location / "release"),
                                            }
                                        ),
                                    }
                                }
                            ],
                        }
                    }
                },
                "output": {"receipt": {"value": "${terraform_data.receipt.output}"}},
            }
            bootstrap.write_private(location / "main.tf.json", fixture)
            envs[name] = session(name)
            call(
                ["terraform", f"-chdir={location}", "init", "-input=false", "-no-color"],
                env=envs[name],
                name=f"{name}-init",
            )
        report["policy_sha256"] = policy_hashes
        head = aws(
            ["s3api", "head-object", "--bucket", selected["state_bucket_name"], "--key", shared_key],
            name="shared-head",
            allowed=tuple(range(256)),
        )
        if head.returncode:
            if "404" not in head.stderr:
                raise RuntimeError("Could not establish shared-state existence safely")
            placeholder = folder / "shared-empty.tfstate"
            bootstrap.write_private(
                placeholder,
                {
                    "version": 4,
                    "terraform_version": "1.15.8",
                    "serial": 0,
                    "lineage": str(uuid.uuid4()),
                    "outputs": {},
                    "resources": [],
                },
            )
            created = data(
                [
                    "s3api",
                    "put-object",
                    "--bucket",
                    selected["state_bucket_name"],
                    "--key",
                    shared_key,
                    "--body",
                    str(placeholder),
                    "--if-none-match",
                    "*",
                    "--server-side-encryption",
                    "AES256",
                ],
                name="shared-fixture",
            )
            shared_version = created["VersionId"]
        for name in ("a", "b"):
            handle = open(folder / f"{name}-apply.log", "w")
            os.chmod(handle.name, 0o600)
            handles.append(handle)
            processes[name] = subprocess.Popen(
                [
                    "terraform",
                    f"-chdir={folder / name}",
                    "apply",
                    "-input=false",
                    "-auto-approve",
                    "-no-color",
                    "-lock-timeout=2s",
                ],
                cwd=ROOT,
                env=envs[name],
                stdout=handle,
                stderr=subprocess.STDOUT,
            )
            wait_ready(name)
            lock = data(
                [
                    "s3api",
                    "get-object",
                    "--bucket",
                    selected["state_bucket_name"],
                    "--key",
                    key(name) + ".tflock",
                    str(folder / f"{name}-lock.json"),
                ],
                env=envs[name],
                name=f"{name}-own-lock",
            )
            record(f"{name}_own_lock_readable_and_encrypted", lock.get("ServerSideEncryption") == "AES256")
        started = time.monotonic()
        contender = call(
            [
                "terraform",
                f"-chdir={folder / 'a'}",
                "apply",
                "-input=false",
                "-auto-approve",
                "-no-color",
                "-lock-timeout=1s",
            ],
            env=envs["a"],
            name="same-state-contender",
            allowed=tuple(range(256)),
        )
        record(
            "same_state_contender_rejected",
            contender.returncode != 0
            and "Error acquiring the state lock" in contender.stderr + contender.stdout
            and "PreconditionFailed" in contender.stderr + contender.stdout,
        )
        report["timings_seconds"]["contender_rejection"] = round(time.monotonic() - started, 6)
        record("both_independent_writers_remain_active", all(p.poll() is None for p in processes.values()))
        denied(
            [
                "s3api",
                "get-object",
                "--bucket",
                selected["state_bucket_name"],
                "--key",
                key("b"),
                str(folder / "denied-other-state"),
            ],
            envs["a"],
            "other_service_state_denied",
        )
        denied(
            [
                "s3api",
                "get-object",
                "--bucket",
                selected["state_bucket_name"],
                "--key",
                key("b") + ".tflock",
                str(folder / "denied-other-lock"),
            ],
            envs["a"],
            "other_service_lock_denied",
        )
        denied(
            [
                "s3api",
                "get-object",
                "--bucket",
                selected["state_bucket_name"],
                "--key",
                shared_key,
                str(folder / "denied-shared-state"),
            ],
            envs["a"],
            "shared_foundation_state_denied",
        )
        denied(
            ["s3api", "delete-object", "--bucket", selected["state_bucket_name"], "--key", key("a")],
            envs["a"],
            "own_state_deletion_denied",
        )
        denied(
            [
                "s3api",
                "put-bucket-versioning",
                "--bucket",
                selected["state_bucket_name"],
                "--versioning-configuration",
                '{"Status":"Enabled"}',
            ],
            envs["a"],
            "bucket_administration_denied",
        )
        denied(
            ["s3api", "list-objects-v2", "--bucket", selected["state_bucket_name"]],
            envs["a"],
            "unscoped_bucket_listing_denied",
        )
        wait_exit("b")
        record("independent_state_finishes_while_first_is_held", processes["a"].poll() is None)
        started = time.monotonic()
        wait_exit("a")
        report["timings_seconds"]["holder_release_to_completion"] = round(time.monotonic() - started, 6)
        for name in ("a", "b"):
            output = json.loads(
                call(
                    ["terraform", f"-chdir={folder / name}", "output", "-json"],
                    env=envs[name],
                    name=f"{name}-output",
                ).stdout
            )
            record(
                f"{name}_own_state_read_write_completed",
                output["receipt"]["value"] == {"service_id": fixture_ids[name], "version": 1},
            )
            absent = aws(
                [
                    "s3api",
                    "head-object",
                    "--bucket",
                    selected["state_bucket_name"],
                    "--key",
                    key(name) + ".tflock",
                ],
                name=f"{name}-lock-removed",
                allowed=tuple(range(256)),
            )
            record(f"{name}_lock_released", absent.returncode != 0 and "404" in absent.stderr)
        call(
            [
                "terraform",
                f"-chdir={folder / 'a'}",
                "apply",
                "-input=false",
                "-auto-approve",
                "-no-color",
                "-var=receipt_version=2",
            ],
            env=envs["a"],
            name="a-update",
        )
        versions = data(
            [
                "s3api",
                "list-object-versions",
                "--bucket",
                selected["state_bucket_name"],
                "--prefix",
                key("a"),
            ],
            name="a-version-history",
        )
        retained = [v for v in versions["Versions"] if v["Key"] == key("a")]
        report["fixture_state_version_count"] = len(retained)
        saved_values = []
        for index, entry in enumerate(retained):
            snapshot = folder / f"saved-state-{index}.json"
            data(
                [
                    "s3api",
                    "get-object",
                    "--bucket",
                    selected["state_bucket_name"],
                    "--key",
                    key("a"),
                    "--version-id",
                    entry["VersionId"],
                    str(snapshot),
                ],
                name=f"read-state-version-{index}",
            )
            content = json.loads(snapshot.read_text())
            receipt = content.get("outputs", {}).get("receipt", {}).get("value", {})
            saved_values.append(
                {
                    "version": receipt.get("version"),
                    "serial": content.get("serial"),
                    "service_matches": receipt.get("service_id") == fixture_ids["a"],
                    "latest": entry["IsLatest"],
                }
            )
        report["retained_state_receipts"] = saved_values
        record(
            "previous_state_versions_retained",
            len(retained) >= 2
            and {item["version"] for item in saved_values if item["service_matches"]} >= {1, 2}
            and any(item["latest"] and item["version"] == 2 for item in saved_values),
        )
        denied(
            [
                "s3api",
                "get-object",
                "--bucket",
                selected["state_bucket_name"],
                "--key",
                key("a"),
                "--version-id",
                retained[0]["VersionId"],
                str(folder / "denied-historical-state"),
            ],
            envs["a"],
            "historical_state_read_denied_to_service",
        )
        if any(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != d for p, d in checksums.items()):
            raise RuntimeError("Committed inputs changed during the cloud experiment")
        report["success"] = True
    finally:
        cleanup_started = time.monotonic()
        for name, process in processes.items():
            (folder / name / "release").touch()
            if process.poll() is None:
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=10)
        for handle in handles:
            handle.close()
        try:
            removed = sum(
                remove_versions(key(name) + suffix) for name in ("a", "b") for suffix in ("", ".tflock")
            )
            if shared_version is not None:
                data(
                    [
                        "s3api",
                        "delete-object",
                        "--bucket",
                        selected["state_bucket_name"],
                        "--key",
                        shared_key,
                        "--version-id",
                        shared_version,
                    ],
                    name="cleanup-shared-fixture",
                )
                removed += 1
            inventories = [
                data(
                    [
                        "s3api",
                        "list-object-versions",
                        "--bucket",
                        selected["state_bucket_name"],
                        "--prefix",
                        key(name),
                    ],
                    name=f"{name}-final-inventory",
                )
                for name in ("a", "b")
            ]
            clean = all(not item.get("Versions") and not item.get("DeleteMarkers") for item in inventories)
            report["checks"]["fixture_versions_and_delete_markers_removed"] = clean
            report["removed_object_versions_and_markers"] = removed
            report["success"] = report["success"] and clean
        except Exception as error:
            report["success"] = False
            report["cleanup_error_type"] = type(error).__name__
            raise
        finally:
            report["timings_seconds"]["fixture_cleanup"] = round(time.monotonic() - cleanup_started, 6)
            report["finished_at"] = datetime.now(UTC).isoformat()
            report["shared_bucket_retained"] = True
            report["runner_roles_verified"] = False
            destination = ROOT / "evidence/terraform-storage/live-state-check.json"
            destination.write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError("Live state verification did not pass; inspect the recorded result.")
    print(
        json.dumps(
            {
                "success": report["success"],
                "checks": report["checks"],
                "fixture_objects_removed": True,
                "shared_bucket_retained": True,
                "runner_roles_verified": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
