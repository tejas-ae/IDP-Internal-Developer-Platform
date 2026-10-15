"""Run only the selected immutable service plan; emit no raw plan, state or provider logs."""

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from contract import VERSION, Rejected, template_digest, validate_approval, validate_plan

CHILD = None


def forward_signal(number, frame):
    if CHILD is not None and CHILD.poll() is None:
        os.killpg(CHILD.pid, signal.SIGINT)


def command(arguments, label):
    global CHILD
    path = Path("/work") / (label + ".log")
    with path.open("wb") as output:
        CHILD = subprocess.Popen(arguments, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        code = CHILD.wait()
    CHILD = None
    if code:
        raise RuntimeError(label)
    return path.read_text()


def execute():
    started = datetime.now(UTC).isoformat()
    result = {"started_at": started, "success": False}
    try:
        record = json.loads(Path("/input/approval.json").read_text())
        plan = Path("/input/approved.tfplan").read_bytes()
        record_sha = os.environ["RUNNER_APPROVAL_SHA256"]

        def validate():
            validate_approval(
                record,
                record_sha=record_sha,
                plan_bytes=plan,
                environment=os.environ,
                template_sha=template_digest("/opt/service"),
                source_commit=json.loads(Path("/opt/runner/build.json").read_text())["source_commit"],
            )

        validate()
        if any(
            os.environ.get(key)
            for key in [
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_SESSION_TOKEN",
                "AWS_PROFILE",
                "TF_CLI_ARGS",
                "TF_CLI_ARGS_apply",
                "LD_PRELOAD",
                "PYTHONPATH",
            ]
        ):
            raise Rejected("unexpected_credential_or_cli_override")
        if (
            os.environ.get("AWS_CONTAINER_CREDENTIALS_FULL_URI") != "http://169.254.170.23/v1/credentials"
            or os.environ.get("AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE")
            != "/var/run/secrets/pods.eks.amazonaws.com/serviceaccount/eks-pod-identity-token"
        ):
            raise Rejected("credential_path")
        if Path("/var/run/secrets/kubernetes.io/serviceaccount/token").exists():
            raise Rejected("unexpected_kubernetes_token")
        os.environ.update(
            TF_CLI_CONFIG_FILE="/opt/runner/terraform.rc",
            TF_DATA_DIR="/work/data",
            TF_WORKSPACE="default",
            TF_IN_AUTOMATION="true",
            AWS_CONFIG_FILE=os.devnull,
            AWS_SHARED_CREDENTIALS_FILE=os.devnull,
            AWS_EC2_METADATA_DISABLED="true",
            AWS_DEFAULT_REGION="us-east-1",
        )
        actor = json.loads(command(["aws", "sts", "get-caller-identity", "--output", "json"], "identity"))
        account = record["inputs"]["account_id"]
        role = "idp-run-" + record["service_id"].replace("-", "")
        if actor["Account"] != account or not actor["Arn"].startswith(
            f"arn:aws:sts::{account}:assumed-role/{role}/"
        ):
            raise Rejected("unexpected_actor")
        for source in Path("/opt/service").iterdir():
            if source.name in {"main.tf", ".terraform.lock.hcl"}:
                shutil.copyfile(source, Path("/work") / source.name)
        Path("/work/backend.json").write_text(json.dumps(record["backend"]))
        Path("/work/approved.tfplan").write_bytes(plan)
        version = json.loads(command(["terraform", "version", "-json"], "version"))
        if version["terraform_version"] != VERSION:
            raise Rejected("terraform_version")
        command(
            [
                "terraform",
                "init",
                "-input=false",
                "-lockfile=readonly",
                "-no-color",
                "-backend-config=/work/backend.json",
            ],
            "init",
        )
        validate_plan(
            json.loads(command(["terraform", "show", "-json", "/work/approved.tfplan"], "plan")), record
        )
        if record["observation_delay_seconds"]:
            time.sleep(record["observation_delay_seconds"])
        validate()
        applying = time.monotonic()
        command(
            ["terraform", "apply", "-input=false", "-no-color", "-lock-timeout=5s", "/work/approved.tfplan"],
            "apply",
        )
        result.update(
            success=True,
            terraform_seconds=time.monotonic() - applying,
            mode=record["mode"],
            plan_sha256=hashlib.sha256(plan).hexdigest(),
            approval_sha256=record_sha,
            generation=record["generation"],
            service_id=record["service_id"],
            operation_id=record["operation_id"],
        )
    except Rejected as failure:
        result.update(stage="input_rejected", reason=str(failure))
    except Exception as failure:
        result.update(stage="execution_failed", reason=type(failure).__name__)
        result["diagnostic_codes"] = sorted(
            {
                code
                for path in Path("/work").glob("*.log")
                for code in re.findall(
                    r"\b(AccessDenied|ExpiredToken|InvalidClientTokenId|RepositoryNotEmptyException|Error acquiring the state lock)\b",
                    path.read_text(errors="replace"),
                )
            }
        )
    result["finished_at"] = datetime.now(UTC).isoformat()
    peak = Path("/sys/fs/cgroup/memory.peak")
    if peak.exists():
        result["container_memory_peak_bytes"] = int(peak.read_text())
    print(json.dumps(result), flush=True)
    return 0 if result["success"] else 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, forward_signal)
    signal.signal(signal.SIGINT, forward_signal)
    raise SystemExit(execute())
