"""Operator-owned identity and isolated recovery plans; never delegated to service runners."""

import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, identity, run, share_provider, write_private
from platform_core.cloud_foundation import committed, serialized, state_snapshot
from platform_core.cloud_system_network import PREFIX
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.operator_admission import OperatorAdmission
from platform_core.operator_process import OperatorWriter, launch_lock, no_unresolved_writer
from platform_core.publication import validate_publisher_contract
from platform_core.runner_contract import UUID, Rejected, digest
from platform_core.runner_kube import KubeRunner

PROFILES = {
    "identity": "infra/runner-identity",
    "recovery": "infra/experiments/repository-recovery",
    "publisher": "infra/publisher-identity",
    "oidc": "infra/github-oidc",
    "service": "infra/service",
    "routing-controller": "infra/routing-controller",
    "routing": "infra/routing",
}
IDENTITY_ADDRESSES = {
    "aws_iam_policy.boundary",
    "aws_iam_role.runner",
    "aws_iam_role_policy.access",
    "aws_eks_pod_identity_association.runner",
}


def valid_target(profile, service_id):
    return profile in PROFILES and (
        service_id is None
        if profile in {"oidc", "routing-controller"}
        else isinstance(service_id, str) and re.fullmatch(UUID, service_id)
    )


def selected(profile, service_id, inject_failure=False):
    if not valid_target(profile, service_id):
        raise Rejected("operator_profile_or_service")
    if profile != "recovery" and inject_failure:
        raise Rejected("fault_injection_outside_experiment")
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    variables = {"account_id": foundation["account_id"], "service_id": service_id}
    if profile in {"routing", "routing-controller"}:
        from platform_core.routing_contract import parameters

        variables = parameters(profile, service_id, foundation)
    if profile == "oidc":
        variables.pop("service_id")
        variables.update({key: foundation[key] for key in ["owner", "expires_at"]})
    elif profile == "publisher":
        variables.update({key: foundation[key] for key in ["owner", "expires_at"]})
    elif profile == "identity":
        variables.update({key: foundation[key] for key in ["state_bucket_name", "owner", "expires_at"]})
    elif profile == "recovery":
        variables["inject_failure"] = inject_failure
    key = f"operator/{profile}/services/{service_id}/terraform.tfstate"
    if profile == "oidc":
        key = "operator/oidc/terraform.tfstate"
    elif profile == "service":
        key = f"services/{service_id}/terraform.tfstate"
    elif profile == "routing-controller":
        key = "operator/routing-controller/terraform.tfstate"
    backend = {
        "bucket": foundation["state_bucket_name"],
        "key": key,
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": f"operator-discovery/{profile}/{service_id}",
        "allowed_account_ids": [foundation["account_id"]],
    }
    if profile == "service":
        backend["workspace_key_prefix"] = f"workspace-discovery/services/{service_id}"
    elif profile == "oidc":
        backend["workspace_key_prefix"] = "operator-discovery/oidc"
    elif profile == "routing-controller":
        backend["workspace_key_prefix"] = "operator-discovery/routing-controller"
    return variables, backend


def chosen(profile, service_id, inject_failure=False):
    """The selection of a plan, with what only the catalog knows: where the app of a developer answers."""
    variables, backend = selected(profile, service_id, inject_failure)
    if profile == "routing":
        with psycopg.connect(operator_catalog().conninfo("owner")) as c:
            path = c.execute("SELECT catalog.own_app(%s)->>'health_path'", (service_id,)).fetchone()[0]
        variables["health_path"] = path or "/health/ready"
    return variables, backend


def paths(profile, service_id):
    if not valid_target(profile, service_id):
        raise Rejected("operator_profile_or_service")
    directory = PRIVATE / "operator" / profile
    recovery = ROOT.parent / ".private-recovery/operator" / profile
    if service_id is not None:
        directory, recovery = directory / service_id, recovery / service_id
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory, recovery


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
            "src/platform_core/operator_process.py",
            "src/platform_core/operator_admission.py",
            "src/platform_core/config.py",
            "migrations/versions/catalog_operator_launches.py",
            "migrations/versions/catalog_state_handoffs.py",
            "src/platform_core/publication_fence.py",
            "src/platform_core/deletion_inventory.py",
            "src/platform_core/runner_contract.py",
        ]
    ]
    if profile == "publisher":
        files += [ROOT / "src/platform_core/publication.py", ROOT / "deploy/ci/trust.json"]
    if profile in {"routing", "routing-controller"}:
        files += [
            ROOT / "src/platform_core/routing_contract.py",
            ROOT / "src/platform_core/cloud_routing.py",
            ROOT / "deploy/aws/routing-lock.json",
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
    return share_provider(env, PRIVATE)


def operator(account):
    current = identity(account)
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    if current["Arn"] != foundation["operator_principal_arn"]:
        raise Rejected("use_selected_foundation_operator")
    return current


def expected_addresses(changes, expected, mode, partial):
    """A plan names every reviewed resource once. A partial destroy may name fewer, never others."""
    addresses = {row["address"] for row in changes}
    return len(changes) == len(addresses) and (
        addresses <= expected if partial and mode == "delete" else addresses == expected
    )


def validate_plan(plan, profile, variables, mode, partial=False):
    """Accept only the reviewed resources. `partial` accepts what an earlier destroy left behind."""
    if (
        mode not in {"create", "delete"}
        or plan.get("terraform_version") != "1.15.8"
        or plan.get("errored")
        or plan.get("complete") is False
    ):
        raise Rejected("operator_plan_mode_or_version")
    if {k: v["value"] for k, v in plan.get("variables", {}).items()} != variables:
        raise Rejected("operator_plan_variables")
    if profile in {"routing", "routing-controller"}:
        from platform_core.routing_contract import validate

        return validate(plan, profile, variables, mode, partial)
    expected = {
        "identity": IDENTITY_ADDRESSES,
        "publisher": {"aws_iam_policy.boundary", "aws_iam_role.publisher", "aws_iam_role_policy.access"},
        "oidc": {"aws_iam_openid_connect_provider.github"},
        "service": {"aws_ecr_repository.service"},
        "recovery": {"aws_ecr_repository.probe"},
    }[profile]
    changes = plan.get("resource_changes", [])
    if not expected_addresses(changes, expected, mode, partial):
        raise Rejected("operator_plan_addresses")
    if any(row["type"] != row["address"].split(".")[0] for row in changes):
        raise Rejected("operator_resource_type")
    if profile == "oidc":
        if mode != "create":
            raise Rejected("shared_provider_teardown_requires_owner_approval")
        row = changes[0]
        values = row["change"]["after"]
        if not (
            row["change"]["actions"] in [["create"], ["no-op"]]
            and values["url"] == "https://token.actions.githubusercontent.com"
            and values["client_id_list"] == ["sts.amazonaws.com"]
            and values["tags"]
            == {
                "Project": "idp",
                "ManagedBy": "terraform",
                "Owner": variables["owner"],
                "ExpiresAt": variables["expires_at"],
            }
        ):
            raise Rejected("github_provider_scope")
        return [{"address": row["address"], "actions": row["change"]["actions"]}]
    name = ("idp-publish-" if profile == "publisher" else "idp-run-") + variables["service_id"].replace(
        "-", ""
    )
    account = variables["account_id"]
    contract = None
    if profile in {"identity", "publisher"}:
        outputs = (
            plan.get("planned_values", {})
            if mode == "create"
            else plan.get("prior_state", {}).get("values", {})
        ).get("outputs", {})
        contract = outputs["contract"]["value"]
        if profile == "publisher":
            trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
            validate_publisher_contract(
                contract, account, variables["service_id"], trust["subject_prefix"] + ":ref:" + trust["ref"]
            )
        if contract["role_name"] != name or (
            profile == "identity"
            and (
                contract["namespace"] != name
                or contract["state_key"] != f"services/{variables['service_id']}/terraform.tfstate"
            )
        ):
            raise Rejected("operator_identity_contract")
    for row in changes:
        change = row["change"]
        if change["actions"] not in [[mode], ["no-op"]]:
            raise Rejected("operator_unreviewed_update_or_replacement")
        values = change["before" if mode == "delete" else "after"]
        if profile in {"recovery", "service"}:
            prefix = "idp-recovery/" if profile == "recovery" else "idp/services/"
            if not (
                values["name"] == prefix + variables["service_id"]
                and values["image_tag_mutability"] == "IMMUTABLE"
                and values["force_delete"] is False
                and values["encryption_configuration"][0]["encryption_type"] == "AES256"
                and values["tags"]
                == {
                    "Project": "idp-check" if profile == "recovery" else "idp",
                    "ServiceId": variables["service_id"],
                    "ManagedBy": "terraform",
                }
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
                values["name"] == ("ImagePublication" if profile == "publisher" else "ServiceAccess")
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
    if profile in {"routing", "routing-controller"}:
        from platform_core.routing_contract import collisions

        return collisions(profile, variables, changes, directory)
    if profile == "oidc":
        if changes[0]["actions"] == ["create"] and optional_aws(
            [
                "iam",
                "get-open-id-connect-provider",
                "--open-id-connect-provider-arn",
                f"arn:aws:iam::{variables['account_id']}:oidc-provider/token.actions.githubusercontent.com",
            ],
            "NoSuchEntity",
            directory,
        ):
            raise Rejected("existing_github_provider_requires_explicit_reuse")
        return
    if profile in {"recovery", "service"}:
        prefix = "idp-recovery/" if profile == "recovery" else "idp/services/"
        if changes[0]["actions"] == ["create"] and optional_aws(
            ["ecr", "describe-repositories", "--repository-names", prefix + variables["service_id"]],
            "RepositoryNotFoundException",
            directory,
        ):
            raise Rejected("untracked_recovery_repository")
        return
    name = ("idp-publish-" if profile == "publisher" else "idp-run-") + variables["service_id"].replace(
        "-", ""
    )
    actions = {row["address"]: row["actions"] for row in changes}
    for address, args in [
        (
            "aws_iam_role.publisher" if profile == "publisher" else "aws_iam_role.runner",
            ["iam", "get-role", "--role-name", name],
        ),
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
    if profile == "identity" and actions["aws_eks_pod_identity_association.runner"] == ["create"]:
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


def operator_catalog():
    name = os.environ.get("OPERATOR_CATALOG_DB")
    if not name or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name):
        raise Rejected("explicit_operator_catalog_required")
    return replace(Settings.load(ROOT), database=name)


def catalog_identity(pool, settings):
    with pool.connection() as c, c.transaction():
        row = c.execute(
            "SELECT current_database(),current_user,d.oid,a.version_num "
            "FROM pg_database d CROSS JOIN catalog.alembic_version a WHERE d.datname=current_database()"
        ).fetchall()
    if len(row) != 1 or row[0][1] != "idp_catalog_owner" or row[0][3] != CATALOG_REVISION:
        raise Rejected("operator_catalog_revision_or_owner")
    return {"host": settings.host, "port": settings.port, "database": row[0][0], "oid": row[0][2]}


@serialized
def plan(profile, service_id, mode, inject_failure=False, partial=False):
    if profile in {"oidc", "routing-controller"} and mode != "create":
        raise Rejected("shared_provider_teardown_requires_owner_approval")
    variables, backend = chosen(profile, service_id, inject_failure)
    directory, _ = paths(profile, service_id)
    no_unresolved_writer(directory)
    settings = operator_catalog()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        catalog = catalog_identity(pool, settings)
    snapshot = inputs(profile)
    revision = committed(snapshot)
    actor = operator(variables["account_id"])
    if profile in {"identity", "publisher"} and mode == "delete":
        identity_delete_guard(variables, backend, directory)
    if profile == "routing" and mode == "delete":
        from platform_core.routing_contract import deletion_guard

        deletion_guard(service_id)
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
    changes = validate_plan(raw, profile, variables, mode, partial)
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
        "admission_catalog": catalog,
        "input_checksums": snapshot,
        "selection_sha256": digest({"variables": variables, "backend": backend}),
        "plan_sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
        "account_id": actor["Account"],
        "operator_arn": actor["Arn"],
        "operator_id": actor["UserId"],
        "changes": changes,
        **({"partial": True} if partial else {}),
    }
    write_private(directory / "review.json", record)
    return public(record)


def public(record):
    return {
        key: value
        for key, value in record.items()
        if key not in {"account_id", "operator_arn", "operator_id", "selection_sha256", "admission_catalog"}
    }


@serialized
def apply(profile, service_id, checksum, removal=None):
    directory, recovery = paths(profile, service_id)
    no_unresolved_writer(directory)
    record = json.loads((directory / "review.json").read_text())
    if profile in {"oidc", "routing-controller"} and record["mode"] != "create":
        raise Rejected("shared_provider_teardown_requires_owner_approval")
    if record.get("partial") and removal is None:
        raise Rejected("only_a_removal_may_apply_a_partial_destroy")
    stored = json.loads((directory / "variables.json").read_text())
    variables, backend = chosen(profile, service_id, stored.get("inject_failure", False))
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
    if profile in {"identity", "publisher"} and record["mode"] == "delete":
        identity_delete_guard(variables, backend, directory)
    if profile == "routing" and record["mode"] == "delete":
        from platform_core.routing_contract import deletion_guard

        deletion_guard(service_id)
    if record["mode"] == "create":
        check_collisions(profile, variables, record["changes"], directory)
    settings = operator_catalog()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        if record.get("admission_catalog") != catalog_identity(pool, settings):
            raise Rejected("operator_admission_catalog_changed")
        return admitted_apply(profile, service_id, directory, recovery, record, backend, pool, removal)


def admitted_apply(
    profile, service_id, directory, recovery, record, backend, pool, removal=None, folder=None
):
    """Internal launch after source, plan, actor and catalog identity checks."""
    attempt = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    binding = {
        key: record[key]
        for key in ("profile", "service_id", "mode", "source_commit", "plan_sha256", "selection_sha256")
    }
    command = [
        "terraform",
        "-chdir=" + (folder or PROFILES[profile]),
        "apply",
        "-input=false",
        "-no-color",
        "-lock-timeout=5s",
        str(directory / "selected.tfplan"),
    ]
    # Taken before anything is recorded, and inherited by Terraform and its providers.
    with launch_lock(directory) as running:
        admission = OperatorAdmission(pool, backend, binding, attempt, command, removal=removal)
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
        writer = OperatorWriter(directory, attempt, binding)
        with log.open("w") as output:
            child = writer.start(
                command,
                cwd=ROOT,
                env=environment(directory),
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                pass_fds=(running.fileno(),),
            )
            admission.running(child.pid)
            started = time.monotonic()
            try:
                code = writer.wait()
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
        # Never clear an uncertain launch from a finally block or a PID probe.
        admission.finish(code)
        return report
