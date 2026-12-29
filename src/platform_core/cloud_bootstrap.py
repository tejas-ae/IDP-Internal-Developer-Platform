"""Operator-only bootstrap with exact saved-plan checks and private AWS outputs."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from platform_core.local_environment import select_profile, state_backups

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / ".local/cloud"
EVIDENCE = ROOT / "evidence/terraform-storage"
ADDRESSES = frozenset(
    {
        "aws_s3_bucket.state",
        "aws_s3_bucket_ownership_controls.state",
        "aws_s3_bucket_public_access_block.state",
        "aws_s3_bucket_versioning.state",
        "aws_s3_bucket_server_side_encryption_configuration.state",
        "aws_s3_bucket_policy.state",
    }
)


def write_private(path: Path, data: dict | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    content = data if isinstance(data, str) else json.dumps(data, indent=2) + "\n"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as output:
        output.write(content)
    path.chmod(0o600)


def share_provider(env: dict, private: Path) -> dict:
    """Let every run of Terraform link to one copy of the provider.

    Each run has a data folder of its own, so that nothing gets mixed up. The provider in it is always the
    same one. A copy for each folder takes 0.8 GB and another download, and a web service needs five of them.
    Terraform compares the shared copy with the checksum in the lock file before it uses it. Two runs may not
    fill it at the same moment, which the operation lock already prevents.
    """
    providers = private / "providers"
    providers.mkdir(parents=True, exist_ok=True, mode=0o700)
    env["TF_PLUGIN_CACHE_DIR"] = str(providers)
    return env


def signed_in_run(args: list[str], *, wait=time.sleep, **options):
    """Run a program that uses the operator's login, and start it again if only the login was in the way.

    The login is renewed every quarter of an hour. Programs that start in the same moment all renew it, and
    AWS refuses some of them. Such a program ends before it has sent its own request. Starting it again is
    therefore safe, also for a change.
    """
    for pause in (1, 2, 4):
        result = subprocess.run(args, **options)
        said = (
            result.stderr
            if isinstance(result.stderr, str)
            else (result.stderr or b"").decode(errors="replace")
        )
        if not result.returncode or "CreateOAuth2Token" not in said:
            return result
        wait(pause)
    return subprocess.run(args, **options)


def run(args: list[str], *, env: dict | None = None, name: str, allowed: tuple = (0,)) -> str:
    result = signed_in_run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180, check=False)
    write_private(PRIVATE / f"{name}.log", result.stdout + result.stderr)
    if result.returncode not in allowed:
        raise RuntimeError(f"{name} failed; inspect its private log. No raw AWS output is displayed.")
    return result.stdout


def aws(args: list[str], *, name: str) -> dict:
    if args[0] == "sts" and args[1] != "get-caller-identity":
        raise ValueError("Credential-issuing calls must use an in-memory client without response logging.")
    select_profile(ROOT)
    output = run(["aws", *args, "--region", "us-east-1", "--output", "json", "--no-cli-pager"], name=name)
    return json.loads(output) if output.strip() else {}


def config() -> dict:
    return json.loads((PRIVATE / "bootstrap.tfvars.json").read_text())


def identity(expected_account: str) -> dict:
    current = aws(["sts", "get-caller-identity"], name="operator-identity")
    if current["Account"] != expected_account or current["Arn"].endswith(":root"):
        raise RuntimeError("Use a non-root operator in the selected account.")
    return current


def check_local_state(selected: dict) -> None:
    """Refuse bootstrap state left by another environment before Terraform reads it."""
    path = ROOT / ".local/terraform/bootstrap.tfstate"
    if not path.exists():
        return
    buckets = {
        instance["attributes"].get("bucket")
        for resource in json.loads(path.read_text()).get("resources", [])
        if resource["mode"] == "managed"
        for instance in resource["instances"]
    }
    if buckets - {selected["state_bucket_name"]}:
        raise RuntimeError("This bootstrap state belongs to another environment. Use a new checkout.")


def input_checksums() -> dict[str, str]:
    paths = []
    for folder in (ROOT / "infra/bootstrap", ROOT / "infra/modules/state-access"):
        paths.extend(
            p
            for p in folder.rglob("*")
            if p.is_file() and ".terraform" not in p.parts and p.name.endswith((".tf", ".hcl"))
        )
    paths.extend((ROOT / "src/platform_core/cloud_bootstrap.py", ROOT / "scripts/cloud_bootstrap.py"))
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def check_scope(changes: list[dict]) -> None:
    if {item["address"] for item in changes} != ADDRESSES or len(changes) != len(ADDRESSES):
        raise ValueError("The bootstrap plan must contain only the six selected storage resources.")
    if any(item["actions"] not in (["create"], ["no-op"]) for item in changes):
        raise ValueError("Bootstrap only accepts initial creation or an unchanged resource.")


def validate_apply(
    record: dict,
    *,
    plan_sha256: str,
    inputs_sha256: str,
    checksums: dict,
    account: str,
    expected_sha256: str,
    now: datetime,
) -> None:
    check_scope(record["changes"])
    created = datetime.fromisoformat(record["planned_at"])
    if created.tzinfo is None or not timedelta(seconds=-5) <= now - created <= timedelta(minutes=30):
        raise ValueError("The saved plan is expired or has an invalid timestamp; plan again.")
    if plan_sha256 != record["plan_sha256"] or plan_sha256 != expected_sha256:
        raise ValueError("The selected saved-plan checksum does not match.")
    if inputs_sha256 != record["private_inputs_sha256"] or checksums != record["input_checksums"]:
        raise ValueError("Infrastructure source or private inputs changed; plan again.")
    if account != record["account_id"] or record["region"] != "us-east-1":
        raise ValueError("The plan belongs to a different account or region.")


def public_record(record: dict) -> dict:
    return {key: value for key, value in record.items() if key not in {"account_id", "private_inputs_sha256"}}


def plan() -> dict:
    selected = config()
    if selected["region"] != "us-east-1":
        raise RuntimeError("This bootstrap profile is restricted to the selected us-east-1 region.")
    identity(selected["account_id"])
    check_local_state(selected)
    checksums = input_checksums()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for path, checksum in checksums.items():
        content = subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT)
        if hashlib.sha256(content).hexdigest() != checksum:
            raise RuntimeError("Commit the reviewed bootstrap inputs before creating a plan.")
    prefix = ["terraform", "-chdir=infra/bootstrap"]
    run(prefix + ["init", "-input=false", "-lockfile=readonly", "-no-color"], name="bootstrap-init")
    started = datetime.now(UTC)
    run(
        prefix
        + [
            "plan",
            "-input=false",
            "-no-color",
            "-detailed-exitcode",
            "-lock-timeout=20s",
            "-var-file=../../.local/cloud/bootstrap.tfvars.json",
            "-out=../../.local/cloud/bootstrap.tfplan",
        ],
        name="bootstrap-plan",
        allowed=(0, 2),
    )
    raw = json.loads(
        run(prefix + ["show", "-json", "../../.local/cloud/bootstrap.tfplan"], name="bootstrap-show")
    )
    changes = [{"address": r["address"], "actions": r["change"]["actions"]} for r in raw["resource_changes"]]
    check_scope(changes)
    if raw["variables"]["account_id"]["value"] != selected["account_id"]:
        raise RuntimeError("The plan's account does not match the selected operator account.")
    if input_checksums() != checksums:
        raise RuntimeError("Bootstrap source changed during planning.")
    saved = PRIVATE / "bootstrap.tfplan"
    saved.chmod(0o600)
    record = {
        "classification": "operator plan; apply authorization comes from the task scope and explicit checksum",
        "planned_at": started.isoformat(),
        "review_before": (started + timedelta(minutes=30)).isoformat(),
        "source_commit": revision,
        "input_checksums": checksums,
        "private_inputs_sha256": hashlib.sha256((PRIVATE / "bootstrap.tfvars.json").read_bytes()).hexdigest(),
        "account_id": selected["account_id"],
        "region": selected["region"],
        "plan_sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
        "changes": changes,
        "create_count": sum(c["actions"] == ["create"] for c in changes),
        "update_count": 0,
        "delete_count": 0,
        "provider_account_guard_passed": True,
        "apply_performed": False,
    }
    write_private(PRIVATE / "plan-record.json", record)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "bootstrap-plan-review.json").write_text(json.dumps(public_record(record), indent=2) + "\n")
    return public_record(record)


def backup_state() -> Path | None:
    source = ROOT / ".local/terraform/bootstrap.tfstate"
    if not source.exists():
        return None
    destination = state_backups() / config()["state_bucket_name"]
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    snapshot = destination / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.tfstate"
    shutil.copyfile(source, snapshot)
    snapshot.chmod(0o600)
    return snapshot


def apply(expected_sha256: str) -> dict:
    record = json.loads((PRIVATE / "plan-record.json").read_text())
    current = identity(config()["account_id"])
    check_local_state(config())
    validate_apply(
        record,
        plan_sha256=hashlib.sha256((PRIVATE / "bootstrap.tfplan").read_bytes()).hexdigest(),
        inputs_sha256=hashlib.sha256((PRIVATE / "bootstrap.tfvars.json").read_bytes()).hexdigest(),
        checksums=input_checksums(),
        account=current["Account"],
        expected_sha256=expected_sha256,
        now=datetime.now(UTC),
    )
    backup_state()
    started = datetime.now(UTC)
    completed = False
    failure = None
    try:
        run(
            [
                "terraform",
                "-chdir=infra/bootstrap",
                "apply",
                "-input=false",
                "-no-color",
                "-lock-timeout=20s",
                "../../.local/cloud/bootstrap.tfplan",
            ],
            name="bootstrap-apply",
        )
        completed = True
    except Exception as error:
        failure = error
    finally:
        snapshot = backup_state()
        state = ROOT / ".local/terraform/bootstrap.tfstate"
        if state.exists():
            state.chmod(0o600)
    report = {
        "environment": "AWS us-east-1 operator bootstrap",
        "source_commit": record["source_commit"],
        "input_checksums": record["input_checksums"],
        "plan_sha256": record["plan_sha256"],
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "apply_seconds": (datetime.now(UTC) - started).total_seconds(),
        "planned_actions": record["changes"],
        "apply_completed": completed,
        "state_backup_outside_checkout": snapshot is not None,
        "scope": "state storage only; no EKS, workers, NAT, load balancer, or service infrastructure",
    }
    (EVIDENCE / "bootstrap-apply.json").write_text(json.dumps(report, indent=2) + "\n")
    if failure is not None:
        raise failure
    if snapshot is None:
        raise RuntimeError("Bootstrap completed but a private state backup could not be verified.")
    return report


def status() -> dict:
    selected = config()
    identity(selected["account_id"])
    bucket = ["--bucket", selected["state_bucket_name"]]
    versioning = aws(["s3api", "get-bucket-versioning", *bucket], name="storage-versioning")
    encryption = aws(["s3api", "get-bucket-encryption", *bucket], name="storage-encryption")
    access = aws(["s3api", "get-public-access-block", *bucket], name="storage-public-access")
    ownership = aws(["s3api", "get-bucket-ownership-controls", *bucket], name="storage-ownership")
    policy = json.loads(aws(["s3api", "get-bucket-policy", *bucket], name="storage-policy")["Policy"])
    checks = {
        "versioning_enabled": versioning.get("Status") == "Enabled",
        "aes256_encryption": encryption["ServerSideEncryptionConfiguration"]["Rules"][0][
            "ApplyServerSideEncryptionByDefault"
        ]["SSEAlgorithm"]
        == "AES256",
        "all_public_access_blocks_enabled": all(access["PublicAccessBlockConfiguration"].values()),
        "owner_enforced": ownership["OwnershipControls"]["Rules"][0]["ObjectOwnership"]
        == "BucketOwnerEnforced",
        "non_tls_denied": any(
            s.get("Effect") == "Deny"
            and s.get("Principal") == "*"
            and s.get("Action") == "s3:*"
            and s.get("Condition", {}).get("Bool", {}).get("aws:SecureTransport") == "false"
            and set(s.get("Resource", []))
            == {
                f"arn:aws:s3:::{selected['state_bucket_name']}",
                f"arn:aws:s3:::{selected['state_bucket_name']}/*",
            }
            for s in policy["Statement"]
        ),
        "bucket_policy_has_no_allow_statements": all(s.get("Effect") == "Deny" for s in policy["Statement"]),
    }
    report = {
        "observed_at": datetime.now(UTC).isoformat(),
        "region": selected["region"],
        "checks": checks,
        "success": all(checks.values()),
        "bucket_count": 1,
    }
    (EVIDENCE / "storage-status.json").write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError("Live storage configuration did not meet the expected controls.")
    return report


def validate_budget(observed: dict, *, billing_view: dict | None = None, account: str | None = None) -> str:
    """Accept only the account-wide unblended daily gross-cost profile."""
    if not (
        observed.get("BudgetType") == "COST"
        and observed.get("TimeUnit") == "DAILY"
        and Decimal(observed.get("BudgetLimit", {}).get("Amount", "0")) == 8
        and observed.get("BudgetLimit", {}).get("Unit") == "USD"
        and not observed.get("PlannedBudgetLimits")
        and not observed.get("AutoAdjustData")
    ):
        raise ValueError("The budget must use the selected fixed daily account-wide USD limit.")

    if observed.get("BillingViewArn") and not (
        billing_view is not None
        and account is not None
        and billing_view.get("arn") == observed["BillingViewArn"]
        and billing_view.get("billingViewType") == "PRIMARY"
        and billing_view.get("ownerAccountId") == account
        and billing_view.get("healthStatus", {}).get("statusCode", "HEALTHY") == "HEALTHY"
    ):
        raise ValueError("The referenced billing view must be the selected account's healthy primary view.")

    if "FilterExpression" in observed or "Metrics" in observed:
        expression = observed.get("FilterExpression", {})
        negation = expression.get("Not", {})
        dimensions = negation.get("Dimensions", {})
        if not (
            observed.get("Metrics") in (["UnblendedCost"], ["UNBLENDED_COST"])
            and set(expression) == {"Not"}
            and set(negation) == {"Dimensions"}
            and set(dimensions) <= {"Key", "Values", "MatchOptions"}
            and dimensions.get("Key") == "RECORD_TYPE"
            and sorted(dimensions.get("Values", [])) == ["Credit", "Refund"]
            and dimensions.get("MatchOptions", ["EQUALS"]) == ["EQUALS"]
        ):
            raise ValueError("The budget must exclude only credits/refunds and use unblended cost.")
        # DescribeBudget can also return the deprecated fields. Reject contradictions.
        if observed.get("CostFilters") or (
            "CostTypes" in observed and not _legacy_gross_cost(observed["CostTypes"])
        ):
            raise ValueError("Legacy and current budget settings disagree.")
        return "FilterExpression/Metrics"

    if observed.get("CostFilters") or not _legacy_gross_cost(observed.get("CostTypes", {})):
        raise ValueError(
            "The budget must explicitly exclude credits and refunds without narrowing its scope."
        )
    return "CostTypes/CostFilters"


def _legacy_gross_cost(cost_types: dict) -> bool:
    return (
        cost_types.get("IncludeCredit") is False
        and cost_types.get("IncludeRefund") is False
        and not cost_types.get("UseBlended", False)
        and not cost_types.get("UseAmortized", False)
        and all(
            cost_types.get(key, True) is True
            for key in (
                "IncludeTax",
                "IncludeSupport",
                "IncludeDiscount",
                "IncludeOtherSubscription",
                "IncludeRecurring",
                "IncludeSubscription",
                "IncludeUpfront",
            )
        )
    )


def budget_alerts(account: str, name: str) -> dict:
    response = aws(
        ["budgets", "describe-notifications-for-budget", "--account-id", account, "--budget-name", name],
        name="budget-notifications",
    )
    if response.get("NextToken"):
        raise RuntimeError("The notification inventory is incomplete.")
    alerts = []
    for index, notification in enumerate(response.get("Notifications", [])):
        subscribers = aws(
            [
                "budgets",
                "describe-subscribers-for-notification",
                "--account-id",
                account,
                "--budget-name",
                name,
                "--notification",
                json.dumps(notification),
            ],
            name=f"budget-subscribers-{index}",
        )
        if subscribers.get("NextToken"):
            raise RuntimeError("The subscriber inventory is incomplete.")
        alerts.append(
            {
                key: notification.get(key, "PERCENTAGE" if key == "ThresholdType" else None)
                for key in ("NotificationType", "ComparisonOperator", "Threshold", "ThresholdType")
            }
            | {
                "threshold_type_explicit": "ThresholdType" in notification,
                "email_recipient_count": sum(
                    recipient.get("SubscriptionType") == "EMAIL" and bool(recipient.get("Address"))
                    for recipient in subscribers.get("Subscribers", [])
                ),
            }
        )
    configured = (
        len(alerts) == 3
        and sorted(a["Threshold"] for a in alerts if a["Threshold"] is not None) == [50, 80, 100]
        and all(
            a["NotificationType"] == "ACTUAL"
            and a["ComparisonOperator"] == "GREATER_THAN"
            and a["ThresholdType"] == "PERCENTAGE"
            and a["email_recipient_count"] > 0
            for a in alerts
        )
    )
    return {
        "notification_count": len(alerts),
        "alerts": sorted(alerts, key=lambda a: a["Threshold"] or 0),
        "alert_configuration_verified": configured,
        "email_confirmation_verified": False,
        "alert_delivery_verified": False,
        "confirmation_note": "Subscriber presence does not prove email activation or notification delivery.",
    }


def ensure_budget() -> dict:
    selected = config()
    identity(selected["account_id"])
    name = "idp-daily-gross-" + selected["state_bucket_name"].removeprefix("idp-state-")[:8]
    existing = aws(
        ["budgets", "describe-budgets", "--account-id", selected["account_id"]], name="budgets-list"
    )
    if existing.get("NextToken"):
        raise RuntimeError(
            "Budget listing is incomplete; inspect the account before creating another budget."
        )
    matches = [b for b in existing["Budgets"] if b["BudgetName"] == name]
    if not matches:
        proposed = {
            "BudgetName": name,
            "BudgetType": "COST",
            "TimeUnit": "DAILY",
            "BudgetLimit": {"Amount": "8", "Unit": "USD"},
            "Metrics": ["UnblendedCost"],
            "FilterExpression": {
                "Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}
            },
        }
        aws(
            [
                "budgets",
                "create-budget",
                "--account-id",
                selected["account_id"],
                "--budget",
                json.dumps(proposed),
            ],
            name="budget-create",
        )
        write_private(
            PRIVATE / "budget-receipt.json",
            {"name": name, "account_id": selected["account_id"], "created_at": datetime.now(UTC).isoformat()},
        )
    observed = aws(
        ["budgets", "describe-budget", "--account-id", selected["account_id"], "--budget-name", name],
        name="budget-read",
    )["Budget"]
    billing_view = None
    if observed.get("BillingViewArn"):
        billing_view = aws(
            ["billing", "get-billing-view", "--arn", observed["BillingViewArn"]], name="budget-billing-view"
        )["billingView"]
    representation = validate_budget(observed, billing_view=billing_view, account=selected["account_id"])
    result = {
        "budget_name": name,
        "daily_limit_usd": 8,
        "credits_excluded": True,
        "refunds_excluded": True,
        "scope": "account-wide gross cost; includes unrelated projects",
        "automatic_shutdown": False,
        "settings_representation": representation,
        "primary_account_billing_view_verified": billing_view is not None,
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "input_checksums": {
            path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
            for path in ("src/platform_core/cloud_bootstrap.py", "scripts/cloud_bootstrap.py")
        },
        **budget_alerts(selected["account_id"], name),
        "observed_at": datetime.now(UTC).isoformat(),
    }
    destination = ROOT / "evidence/aws-foundations/budget-status.json"
    destination.write_text(json.dumps(result, indent=2) + "\n")
    return result
