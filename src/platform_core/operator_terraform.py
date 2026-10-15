"""Operator-owned identity and isolated recovery plans; never delegated to service runners."""

import hashlib
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime, timedelta

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, identity, run, write_private
from platform_core.cloud_foundation import committed, serialized, state_snapshot
from platform_core.cloud_system_network import PREFIX
from platform_core.runner_contract import UUID, Rejected, digest
from platform_core.runner_kube import KubeRunner

PROFILES = {
    "identity": "infra/runner-identity",
    "recovery": "infra/experiments/repository-recovery",
}
IDENTITY_ADDRESSES = {
    "aws_iam_policy.boundary",
    "aws_iam_role.runner",
    "aws_iam_role_policy.access",
    "aws_eks_pod_identity_association.runner",
}


def selected(profile, service_id, inject_failure=False):
    if profile not in PROFILES or not re.fullmatch(UUID, service_id):
        raise Rejected("operator_profile_or_service")
    if profile != "recovery" and inject_failure:
        raise Rejected("fault_injection_outside_experiment")
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    variables = {"account_id": foundation["account_id"], "service_id": service_id}
    if profile == "identity":
        variables.update({key: foundation[key] for key in ["state_bucket_name", "owner", "expires_at"]})
    else:
        variables["inject_failure"] = inject_failure
    key = f"operator/{profile}/services/{service_id}/terraform.tfstate"
    backend = {
        "bucket": foundation["state_bucket_name"],
        "key": key,
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": f"operator-discovery/{profile}/{service_id}",
        "allowed_account_ids": [foundation["account_id"]],
    }
    return variables, backend


def paths(profile, service_id):
    if profile not in PROFILES or not re.fullmatch(UUID, service_id):
        raise Rejected("operator_profile_or_service")
    directory = PRIVATE / "operator" / profile / service_id
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory, ROOT.parent / ".private-recovery/operator" / profile / service_id


def inputs(profile):
    folders = [PROFILES[profile]]
    if profile == "identity":
        folders += ["infra/modules/runner-access", "infra/modules/state-access"]
    files = [
        p
        for folder in folders
        for p in (ROOT / folder).glob("*")
        if p.is_file() and (p.suffix == ".tf" or p.name == ".terraform.lock.hcl")
    ]
    files += [
        ROOT / name
        for name in [
            "src/platform_core/operator_terraform.py",
            "scripts/operator_terraform.py",
            "src/platform_core/cloud_bootstrap.py",
            "src/platform_core/cloud_foundation.py",
        ]
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def environment(directory):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(
            ("TF_VAR_", "TF_CLI_ARGS", "TF_LOG", "TF_DATA_DIR", "TF_WORKSPACE", "AWS_ENDPOINT_URL")
        )
    }
    env.update(
        TF_DATA_DIR=str(directory / "data"),
        TF_WORKSPACE="default",
        AWS_DEFAULT_REGION="us-east-1",
        TF_IN_AUTOMATION="true",
    )
    return env


def operator(account):
    current = identity(account)
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    if current["Arn"] != foundation["operator_principal_arn"]:
        raise Rejected("use_selected_foundation_operator")
    return current


def no_unresolved_writer(directory):
    path = directory / "process.json"
    if path.exists() and json.loads(path.read_text())["status"] != "stopped":
        raise Rejected("original_operator_writer_requires_reconciliation")


def validate_plan(plan, profile, variables, mode):
    if (
        mode not in {"create", "delete"}
        or plan.get("terraform_version") != "1.15.8"
        or plan.get("errored")
        or plan.get("complete") is False
    ):
        raise Rejected("operator_plan_mode_or_version")
    if {k: v["value"] for k, v in plan.get("variables", {}).items()} != variables:
        raise Rejected("operator_plan_variables")
    expected = IDENTITY_ADDRESSES if profile == "identity" else {"aws_ecr_repository.probe"}
    changes = plan.get("resource_changes", [])
    if len(changes) != len(expected) or {row["address"] for row in changes} != expected:
        raise Rejected("operator_plan_addresses")
    name = "idp-run-" + variables["service_id"].replace("-", "")
    account = variables["account_id"]
    contract = None
    if profile == "identity":
        outputs = (
            plan.get("planned_values", {})
            if mode == "create"
            else plan.get("prior_state", {}).get("values", {})
        ).get("outputs", {})
        contract = outputs["contract"]["value"]
        if (
            contract["role_name"] != name
            or contract["namespace"] != name
            or contract["state_key"] != f"services/{variables['service_id']}/terraform.tfstate"
        ):
            raise Rejected("operator_identity_contract")
    for row in changes:
        change = row["change"]
        if change["actions"] not in [[mode], ["no-op"]]:
            raise Rejected("operator_unreviewed_update_or_replacement")
        values = change["before" if mode == "delete" else "after"]
        if profile == "recovery":
            if not (
                values["name"] == "idp-recovery/" + variables["service_id"]
                and values["image_tag_mutability"] == "IMMUTABLE"
                and values["force_delete"] is False
                and values["encryption_configuration"][0]["encryption_type"] == "AES256"
                and values["tags"]
                == {"Project": "idp-check", "ServiceId": variables["service_id"], "ManagedBy": "terraform"}
            ):
                raise Rejected("recovery_repository_scope")
            continue
        kind = row["type"]
        if kind in {"aws_iam_policy", "aws_iam_role", "aws_eks_pod_identity_association"} and values[
            "tags"
        ] != {
            "Project": "idp",
            "ServiceId": variables["service_id"],
            "ManagedBy": "terraform",
            "Owner": variables["owner"],
            "ExpiresAt": variables["expires_at"],
        }:
            raise Rejected("operator_identity_ownership")
        if kind == "aws_iam_policy":
            okay = values["name"] == name + "-boundary" and json.loads(values["policy"]) == json.loads(
                contract["boundary_json"]
            )
        elif kind == "aws_iam_role":
            boundary = f"arn:aws:iam::{account}:policy/{name}-boundary"
            okay = (
                values["name"] == name
                and values["max_session_duration"] == 3600
                and values["force_detach_policies"] is False
                and json.loads(values["assume_role_policy"]) == json.loads(contract["trust_json"])
                and (
                    values.get("permissions_boundary") == boundary
                    or (
                        mode == "create"
                        and change.get("after_unknown", {}).get("permissions_boundary") is True
                    )
                )
            )
        elif kind == "aws_iam_role_policy":
            okay = (
                values["name"] == "ServiceAccess"
                and values["role"] == name
                and json.loads(values["policy"]) == json.loads(contract["access_json"])
            )
        else:
            arn = f"arn:aws:iam::{account}:role/{name}"
            okay = (
                values["cluster_name"] == "idp-development"
                and values["namespace"] == name
                and values["service_account"] == "terraform"
                and values["disable_session_tags"] is False
                and not values.get("target_role_arn")
                and not values.get("policy")
                and (
                    values.get("role_arn") == arn
                    or (mode == "create" and change.get("after_unknown", {}).get("role_arn") is True)
                )
            )
        if not okay:
            raise Rejected("operator_identity_resource_scope")
    return [{"address": row["address"], "actions": row["change"]["actions"]} for row in changes]


def validate_selection(record, *, checksum, selection_hash, snapshot, actor, mode, now):
    planned = datetime.fromisoformat(record["planned_at"])
    if planned.tzinfo is None or not timedelta(seconds=-5) <= now - planned <= timedelta(minutes=30):
        raise Rejected("operator_plan_expired")
    if (
        checksum != record["plan_sha256"]
        or selection_hash != record["selection_sha256"]
        or snapshot != record["input_checksums"]
        or mode != record["mode"]
    ):
        raise Rejected("operator_plan_selection_changed")
    if (
        actor["Account"] != record["account_id"]
        or actor["Arn"] != record["operator_arn"]
        or actor["UserId"] != record["operator_id"]
    ):
        raise Rejected("operator_plan_actor_changed")


def optional_aws(args, absence, directory):
    response = subprocess.run(
        ["aws", *args, "--region", "us-east-1", "--output", "json", "--no-cli-pager"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    write_private(directory / "ownership-read.log", response.stdout + response.stderr)
    if response.returncode == 0:
        return json.loads(response.stdout)
    if absence in response.stderr:
        return None
    raise RuntimeError("operator_ownership_read_failed")


def check_collisions(profile, variables, changes, directory):
    if profile == "recovery":
        if changes[0]["actions"] == ["create"] and optional_aws(
            ["ecr", "describe-repositories", "--repository-names", "idp-recovery/" + variables["service_id"]],
            "RepositoryNotFoundException",
            directory,
        ):
            raise Rejected("untracked_recovery_repository")
        return
    name = "idp-run-" + variables["service_id"].replace("-", "")
    actions = {row["address"]: row["actions"] for row in changes}
    for address, args in [
        ("aws_iam_role.runner", ["iam", "get-role", "--role-name", name]),
        (
            "aws_iam_policy.boundary",
            [
                "iam",
                "get-policy",
                "--policy-arn",
                f"arn:aws:iam::{variables['account_id']}:policy/{name}-boundary",
            ],
        ),
    ]:
        if actions[address] == ["create"] and optional_aws(args, "NoSuchEntity", directory):
            raise Rejected("untracked_service_identity")
    if actions["aws_eks_pod_identity_association.runner"] == ["create"]:
        response = aws(
            [
                "eks",
                "list-pod-identity-associations",
                "--cluster-name",
                "idp-development",
                "--namespace",
                name,
                "--service-account",
                "terraform",
            ],
            name="operator-association-collision",
        )
        if response.get("nextToken") or response["associations"]:
            raise Rejected("untracked_or_incomplete_association")


def identity_delete_guard(variables, backend, directory):
    name = "idp-run-" + variables["service_id"].replace("-", "")
    client = KubeRunner(PREFIX, name, directory)
    if client.get("namespace", name) is not None:
        raise Rejected("remove_service_workloads_before_identity")
    if optional_aws(
        ["ecr", "describe-repositories", "--repository-names", "idp/services/" + variables["service_id"]],
        "RepositoryNotFoundException",
        directory,
    ):
        raise Rejected("remove_service_repository_before_identity")
    own = dict(backend, key=f"services/{variables['service_id']}/terraform.tfstate")
    state = state_snapshot(own, directory, "service-before-identity-delete")
    if state["state_present"] and (not state["backup_verified"] or state["tracked_resource_count"]):
        raise Rejected("reconcile_service_state_before_identity_delete")


@serialized
def plan(profile, service_id, mode, inject_failure=False):
    variables, backend = selected(profile, service_id, inject_failure)
    directory, _ = paths(profile, service_id)
    no_unresolved_writer(directory)
    snapshot = inputs(profile)
    revision = committed(snapshot)
    actor = operator(variables["account_id"])
    if profile == "identity" and mode == "delete":
        identity_delete_guard(variables, backend, directory)
    write_private(directory / "variables.json", variables)
    write_private(directory / "backend.json", backend)
    prefix = ["terraform", "-chdir=" + PROFILES[profile]]
    env = environment(directory)
    run(
        prefix
        + [
            "init",
            "-reconfigure",
            "-input=false",
            "-lockfile=readonly",
            "-no-color",
            "-backend-config=" + str(directory / "backend.json"),
        ],
        env=env,
        name="operator-plan-init",
    )
    actual = json.loads((directory / "data/terraform.tfstate").read_text())["backend"]["config"]
    if any(actual.get(key) != value for key, value in backend.items()):
        raise Rejected("operator_backend_mismatch")
    started = datetime.now(UTC)
    saved = directory / "selected.tfplan"
    run(
        prefix
        + [
            "plan",
            "-input=false",
            "-no-color",
            "-lock-timeout=5s",
            "-var-file=" + str(directory / "variables.json"),
            "-out=" + str(saved),
        ]
        + (["-destroy"] if mode == "delete" else []),
        env=env,
        name="operator-saved-plan",
    )
    saved.chmod(0o600)
    raw = json.loads(run(prefix + ["show", "-json", str(saved)], env=env, name="operator-plan-inspection"))
    changes = validate_plan(raw, profile, variables, mode)
    if mode == "create":
        check_collisions(profile, variables, changes, directory)
    if snapshot != inputs(profile):
        raise Rejected("operator_source_changed_during_plan")
    record = {
        "profile": profile,
        "service_id": service_id,
        "mode": mode,
        "planned_at": started.isoformat(),
        "review_before": (started + timedelta(minutes=30)).isoformat(),
        "source_commit": revision,
        "input_checksums": snapshot,
        "selection_sha256": digest({"variables": variables, "backend": backend}),
        "plan_sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
        "account_id": actor["Account"],
        "operator_arn": actor["Arn"],
        "operator_id": actor["UserId"],
        "changes": changes,
    }
    write_private(directory / "review.json", record)
    return public(record)


def public(record):
    return {
        key: value
        for key, value in record.items()
        if key not in {"account_id", "operator_arn", "operator_id", "selection_sha256"}
    }


@serialized
def apply(profile, service_id, checksum):
    directory, recovery = paths(profile, service_id)
    no_unresolved_writer(directory)
    record = json.loads((directory / "review.json").read_text())
    stored = json.loads((directory / "variables.json").read_text())
    variables, backend = selected(profile, service_id, stored.get("inject_failure", False))
    if stored != variables or json.loads((directory / "backend.json").read_text()) != backend:
        raise Rejected("operator_private_selection_changed")
    raw = (directory / "selected.tfplan").read_bytes()
    snapshot = inputs(profile)
    committed(snapshot)
    validate_selection(
        record,
        checksum=hashlib.sha256(raw).hexdigest(),
        selection_hash=digest({"variables": variables, "backend": backend}),
        snapshot=snapshot,
        actor=operator(variables["account_id"]),
        mode=record["mode"],
        now=datetime.now(UTC),
    )
    if (
        checksum != record["plan_sha256"]
        or record["profile"] != profile
        or record["service_id"] != service_id
    ):
        raise Rejected("operator_explicit_selection_mismatch")
    if profile == "identity" and record["mode"] == "delete":
        identity_delete_guard(variables, backend, directory)
    if record["mode"] == "create":
        check_collisions(profile, variables, record["changes"], directory)
    attempt = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup = recovery / attempt
    backup.mkdir(parents=True, mode=0o700)
    before = state_snapshot(backend, backup, "before")
    if before["state_present"] and not before["backup_verified"]:
        raise Rejected("operator_initial_backup_failed")
    report = {
        **public(record),
        "started_at": datetime.now(UTC).isoformat(),
        "before_state": before,
        "success": False,
        "writer_stopped": False,
        "state_history_deleted": False,
    }
    log = backup / "apply.log"
    write_private(log, "")
    with log.open("w") as output:
        child = subprocess.Popen(
            [
                "terraform",
                "-chdir=" + PROFILES[profile],
                "apply",
                "-input=false",
                "-no-color",
                "-lock-timeout=5s",
                str(directory / "selected.tfplan"),
            ],
            cwd=ROOT,
            env=environment(directory),
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        write_private(directory / "process.json", {"pid": child.pid, "status": "running", "attempt": attempt})
        started = time.monotonic()
        try:
            code = child.wait()
            write_private(
                directory / "process.json",
                {"pid": child.pid, "status": "stopped", "returncode": code, "attempt": attempt},
            )
            report.update(
                success=code == 0,
                writer_stopped=True,
                returncode=code,
                apply_seconds=time.monotonic() - started,
            )
        finally:
            # An interrupted observer leaves the original process and journal for reconciliation.
            if child.poll() is not None:
                report["after_state"] = state_snapshot(backend, backup, "after")
            report["finished_at"] = datetime.now(UTC).isoformat()
            write_private(directory / "last-result.json", report)
            write_private(backup / "result.json", report)
    return report
