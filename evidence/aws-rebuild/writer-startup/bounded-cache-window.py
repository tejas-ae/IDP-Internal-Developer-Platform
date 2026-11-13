"""One separately approved cache window with bounded update-response waits.

Use a fresh private window directory. Existing windows and unknown replies are
never reopened or rewritten. This driver does not start a holder or workflow.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

if sys.flags.optimize:
    raise RuntimeError("cache_window_requires_assertion_checks")

from botocore.validate import validate_parameters

from platform_core.credential_cache_update import dispatch_cache_update_once
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_mailbox import quiet_http
from platform_core.writer_operator import RetainedWriterSelection, _private_json

LEDGER = Path(os.environ["IDP_WRITER_LEDGER"])
WINDOW_NAME = os.environ["IDP_CACHE_WINDOW"]
assert re.fullmatch(r"writer-[a-z0-9-]{1,80}", WINDOW_NAME)
FOLDER = LEDGER / WINDOW_NAME
RUNTIME = Path(os.environ["IDP_RETAINED_RUNTIME"])
CONNECTION = LEDGER / "writer-connection-preparation-4"
HERE = Path(__file__).resolve()


def stamp():
    return datetime.now(UTC).isoformat()


def args_map(args):
    result = {}
    index = 0
    while index < len(args):
        arg = args[index]
        assert isinstance(arg, str) and arg.startswith("--")
        if "=" in arg:
            key, value = arg.split("=", 1)
        else:
            key = arg
            index += 1
            assert index < len(args)
            value = args[index]
        assert key not in result and isinstance(value, str) and not value.startswith("--")
        result[key] = value
        index += 1
    return result


def send_update(identity, request, operation):
    assert operation in {"apply", "restore"}
    update_client = identity.addon_update_client()
    try:
        return dispatch_cache_update_once(
            update_client, request, FOLDER / (operation + "-request.json"), identity.current
        )
    finally:
        update_client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check", "apply", "restore"))
    operation = parser.parse_args().operation
    review, _ = _private_json(FOLDER / "review.json")
    scope = review["scope"]
    assert review["scope_sha256"] == checksum(scope)
    assert scope["cluster"] == "idp-development" and scope["region"] == "us-east-1"
    assert scope["addon_version"] == "v1.3.10-eksbuild.3"
    assert scope["original_configuration"] in ("", "{}")
    assert json.loads(scope["apply"]["configurationValues"]) == {
        "agent": {"additionalArgs": {"--max-cache-size": "0"}}
    }
    assert scope["restore"]["configurationValues"] == "{}"
    for stage in ("apply", "restore"):
        req = scope[stage]
        assert set(req) == {
            "clusterName",
            "addonName",
            "addonVersion",
            "configurationValues",
            "resolveConflicts",
            "clientRequestToken",
        }
        assert req["clusterName"] == scope["cluster"] and req["addonName"] == "eks-pod-identity-agent"
        assert req["addonVersion"] == scope["addon_version"]
        assert req["resolveConflicts"] == ("PRESERVE" if stage == "apply" else "OVERWRITE")
    (old_container,) = scope["original_daemonset_spec"]["template"]["spec"]["containers"]
    original_args = args_map(old_container["args"])
    assert original_args == {"--port": "80", "--cluster-name": "idp-development", "--probe-port": "2703"}
    assert old_container["image"].endswith(":v0.1.37")
    identity = RetainedAwsIdentity(RetainedWriterSelection(RUNTIME, preparation="initial"))
    quiet_http()
    reads = OriginalAwsReads(identity, services=("sts", "eks"))
    try:
        caller = reads._call("sts", "get_caller_identity")
        assert (
            caller["Account"] == identity.context["account_id"]
            and caller["Arn"] == identity.context["principal_arn"]
        )
        client = reads.clients["eks"]
        assert client.meta.config.retries["total_max_attempts"] == 1
        for stage in ("apply", "restore"):
            validate_parameters(
                scope[stage], client.meta.service_model.operation_model("UpdateAddon").input_shape
            )
        installed, _ = _private_json(CONNECTION / "attachment-inputs.json")
        aws, kubectl = Path(shutil.which("aws")).resolve(), Path(shutil.which("kubectl")).resolve()
        kube = Path(installed["attach_kubeconfig"])
        for path, key in (
            (aws, "aws_binary_sha256"),
            (kubectl, "kubectl_binary_sha256"),
            (kube, "kubeconfig_sha256"),
        ):
            assert hashlib.sha256(path.read_bytes()).hexdigest() == installed[key]
        frozen = identity._credentials.get_frozen_credentials()
        env = {
            "PATH": str(aws.parent) + ":/usr/bin:/bin",
            "AWS_ACCESS_KEY_ID": frozen.access_key,
            "AWS_SECRET_ACCESS_KEY": frozen.secret_key,
            "AWS_CONFIG_FILE": "/dev/null",
            "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
            "AWS_EC2_METADATA_DISABLED": "true",
            "AWS_REGION": "us-east-1",
            "AWS_DEFAULT_REGION": "us-east-1",
            "AWS_STS_REGIONAL_ENDPOINTS": "regional",
            "AWS_ENDPOINT_URL_STS": "https://sts.us-east-1.amazonaws.com",
            "AWS_MAX_ATTEMPTS": "1",
            "AWS_CLI_AUTO_PROMPT": "off",
            "AWS_PAGER": "",
        }

        def observe():
            identity.current()
            addon = client.describe_addon(clusterName=scope["cluster"], addonName="eks-pod-identity-agent")[
                "addon"
            ]
            assert addon["addonArn"] == scope["addon_arn"] and addon["addonVersion"] == scope["addon_version"]
            assert addon["status"] == "ACTIVE" and addon.get("health", {}).get("issues", []) == []
            result = subprocess.run(
                [
                    str(kubectl),
                    "--kubeconfig",
                    str(kube),
                    "--context",
                    "idp-aws",
                    "--cache-dir",
                    str(FOLDER / "kubectl-cache"),
                    "--request-timeout=8s",
                    "get",
                    "daemonset",
                    "eks-pod-identity-agent",
                    "-n",
                    "kube-system",
                    "-o",
                    "json",
                ],
                env=env,
                capture_output=True,
                timeout=15,
                close_fds=True,
            )
            assert result.returncode == 0 and len(result.stdout) <= 1048576, "agent_read_unavailable"
            ds = json.loads(result.stdout)
            assert ds["metadata"]["uid"] == scope["daemonset_uid"]
            assert ds["status"]["observedGeneration"] == ds["metadata"]["generation"]
            assert (
                ds["status"]["desiredNumberScheduled"]
                == ds["status"]["updatedNumberScheduled"]
                == ds["status"]["numberReady"]
                == ds["status"]["numberAvailable"]
                == 1
            )
            normalized = deepcopy(ds["spec"])
            (current,) = normalized["template"]["spec"]["containers"]
            flags = args_map(current["args"])
            current["args"] = deepcopy(old_container["args"])
            assert normalized == scope["original_daemonset_spec"], "unreviewed_agent_spec_change"
            identity.current()
            return addon, ds, flags

        addon, ds, flags = observe()
        before_disabled = operation == "restore"
        assert json.loads(addon.get("configurationValues") or "{}") == (
            json.loads(scope["apply"]["configurationValues"]) if before_disabled else {}
        )
        assert flags == (original_args | {"--max-cache-size": "0"} if before_disabled else original_args)
        if not before_disabled:
            assert ds["metadata"]["generation"] == scope["original_generation"]
        if operation == "check":
            report = {
                "observed_at": stamp(),
                "scope_sha256": review["scope_sha256"],
                "controller_sha256": hashlib.sha256(HERE.read_bytes()).hexdigest(),
                "sdk_requests_validated": 2,
                "native_source_matches": True,
                "original_agent_ready": True,
                "aws_writes": 0,
                "credentials_requested": 0,
                "no_holder_or_identity_changes": True,
            }
            assert not (FOLDER / "preflight.json").exists()
            durable_save(FOLDER / "preflight.json", report)
            print(json.dumps(report))
            return
        approval, _ = _private_json(FOLDER / "approval.json")
        assert approval == {
            "scope_sha256": review["scope_sha256"],
            "controller_sha256": hashlib.sha256(HERE.read_bytes()).hexdigest(),
            "approved_operations": ["apply", "restore"],
            "explicit_owner_approval": True,
        }
        path = FOLDER / "execution.json"
        if operation == "apply":
            assert not path.exists(), "existing_window_must_not_be_replayed"
            record = {"scope_sha256": review["scope_sha256"], "stages": {}}
        else:
            record, _ = _private_json(path)
            assert record["scope_sha256"] == review["scope_sha256"]
            assert record["stages"]["apply"]["result"] == "verified" and "restore" not in record["stages"]
            assert ds["metadata"]["generation"] == record["stages"]["apply"]["generation"]
            assert checksum(ds["spec"]) == record["stages"]["apply"]["daemonset_spec_sha256"]
        assert operation not in record["stages"]
        stage = {
            "request_sha256": checksum(scope[operation]),
            "intent_saved_at": stamp(),
            "send_claimed": False,
        }
        record["stages"][operation] = stage
        durable_save(path, record)
        stage["send_claimed"] = True
        durable_save(path, record)
        # A single SDK attempt. An unavailable reply remains consumed; never retry.
        identity.current()
        result = send_update(identity, scope[operation], operation)
        assert isinstance(result["id"], str) and result["id"]
        stage.update(update_id=result["id"], returned_at=stamp(), result="returned")
        durable_save(path, record)
        identity.current()
        deadline = time.monotonic() + 600
        while True:
            identity.current()
            state = client.describe_update(
                name=scope["cluster"], addonName="eks-pod-identity-agent", updateId=stage["update_id"]
            )["update"]
            assert state["id"] == stage["update_id"]
            if state["status"] == "Successful":
                break
            assert state["status"] == "InProgress" and time.monotonic() < deadline, (
                "rollout_requires_reconciliation"
            )
            time.sleep(5)
        addon, ds, flags = observe()
        wanted = json.loads(scope[operation]["configurationValues"])
        assert json.loads(addon.get("configurationValues") or "{}") == wanted
        assert flags == (original_args | {"--max-cache-size": "0"} if operation == "apply" else original_args)
        stage.update(
            result="verified",
            verified_at=stamp(),
            generation=ds["metadata"]["generation"],
            daemonset_spec_sha256=checksum(ds["spec"]),
        )
        durable_save(path, record)
        print(
            json.dumps(
                {
                    "operation": operation,
                    "result": "verified",
                    "update_id": stage["update_id"],
                    "original_holder_started": False,
                    "iam_changes": 0,
                    "shared_teardown": False,
                }
            )
        )
    finally:
        reads.close()


if __name__ == "__main__":
    main()
