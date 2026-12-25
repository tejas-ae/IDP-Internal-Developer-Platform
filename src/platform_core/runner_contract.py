"""Validate a selected service plan before a restricted Job may execute it."""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

UUID = r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
SHA = r"[0-9a-f]{64}"
VERSION = "1.15.8"


class Rejected(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def template_digest(root):
    root = Path(root)
    names = ["main.tf", ".terraform.lock.hcl"]
    return digest({name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names})


def validate_approval(record, *, record_sha, plan_bytes, environment, template_sha, source_commit, now=None):
    now = now or datetime.now(UTC)
    required = {
        "version",
        "service_id",
        "operation_id",
        "generation",
        "mode",
        "source_commit",
        "template_sha256",
        "backend",
        "inputs",
        "plan_sha256",
        "approved_at",
        "expires_at",
        "reviewer_principal_id",
        "observation_delay_seconds",
    }
    if set(record) != required or record["version"] != 1:
        raise Rejected("approval_schema")
    if digest(record) != record_sha:
        raise Rejected("approval_checksum")
    if not all(re.fullmatch(UUID, record[key]) for key in ["service_id", "operation_id"]):
        raise Rejected("approval_identity")
    if type(record["generation"]) is not int or record["generation"] < 1:
        raise Rejected("approval_generation")
    if (
        record["mode"] not in {"create", "delete"}
        or not re.fullmatch(r"[0-9a-f]{40}", record["source_commit"])
        or record["source_commit"] != source_commit
    ):
        raise Rejected("approval_source_or_mode")
    if (
        not re.fullmatch(SHA, record["plan_sha256"])
        or hashlib.sha256(plan_bytes).hexdigest() != record["plan_sha256"]
    ):
        raise Rejected("plan_checksum")
    if record["template_sha256"] != template_sha:
        raise Rejected("template_checksum")
    expected_env = {
        "RUNNER_SERVICE_ID": record["service_id"],
        "RUNNER_OPERATION_ID": record["operation_id"],
        "RUNNER_GENERATION": str(record["generation"]),
        "RUNNER_APPROVAL_SHA256": record_sha,
    }
    if any(environment.get(name) != value for name, value in expected_env.items()):
        raise Rejected("approval_environment_binding")
    variables = record["inputs"]
    if (
        set(variables) != {"account_id", "service_id"}
        or not re.fullmatch(r"[0-9]{12}", variables["account_id"])
        or variables["service_id"] != record["service_id"]
    ):
        raise Rejected("input_scope")
    backend = record["backend"]
    if not (
        set(backend)
        == {
            "bucket",
            "key",
            "region",
            "encrypt",
            "use_lockfile",
            "workspace_key_prefix",
            "allowed_account_ids",
        }
        and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", backend["bucket"])
        and backend["key"] == f"services/{record['service_id']}/terraform.tfstate"
        and backend["workspace_key_prefix"] == f"workspace-discovery/services/{record['service_id']}"
        and backend["region"] == "us-east-1"
        and backend["encrypt"] is True
        and backend["use_lockfile"] is True
        and backend["allowed_account_ids"] == [variables["account_id"]]
    ):
        raise Rejected("backend_scope")
    try:
        approved = datetime.fromisoformat(record["approved_at"])
        expires = datetime.fromisoformat(record["expires_at"])
    except ValueError, TypeError:
        raise Rejected("approval_time") from None
    if (
        approved.tzinfo is None
        or expires.tzinfo is None
        or not approved - timedelta(seconds=5) <= now <= expires
        or not timedelta(0) < expires - approved <= timedelta(minutes=30)
    ):
        raise Rejected("approval_expired_or_invalid")
    if (
        not record["reviewer_principal_id"]
        or type(record["observation_delay_seconds"]) is not int
        or record["observation_delay_seconds"] not in {0, 15}
    ):
        raise Rejected("reviewer_or_test_delay")


def validate_plan(plan, record):
    if (
        plan.get("terraform_version") != VERSION
        or plan.get("errored") is True
        or plan.get("complete") is False
    ):
        raise Rejected("plan_version_or_completeness")
    if {name: value["value"] for name, value in plan.get("variables", {}).items()} != record["inputs"]:
        raise Rejected("plan_inputs")
    changes = plan.get("resource_changes", [])
    expected = ["create"] if record["mode"] == "create" else ["delete"]
    if (
        len(changes) != 1
        or changes[0].get("address") != "aws_ecr_repository.service"
        or changes[0]["change"]["actions"] != expected
    ):
        raise Rejected("plan_resource_scope")
    values = changes[0]["change"]["after" if record["mode"] == "create" else "before"]
    if not (
        values["name"] == "idp/services/" + record["service_id"]
        and values["image_tag_mutability"] == "IMMUTABLE"
        and values["force_delete"] is False
        and values["encryption_configuration"][0]["encryption_type"] == "AES256"
        and values["tags"] == {"Project": "idp", "ServiceId": record["service_id"], "ManagedBy": "terraform"}
    ):
        raise Rejected("plan_repository_scope")


def validate_writer_check(record, *, record_sha, environment, source_commit, now=None):
    """Bind one writer check to its Job, image and service. The record cannot select another request."""
    now = now or datetime.now(UTC)
    if not isinstance(record, dict) or set(record) != {
        "version",
        "session",
        "service_id",
        "operation_id",
        "generation",
        "source_commit",
        "account_id",
        "bucket",
        "seconds",
        "created_at",
    }:
        raise Rejected("writer_check_schema")
    if digest(record) != record_sha:
        raise Rejected("writer_check_checksum")
    if not (
        type(record["version"]) is int
        and record["version"] == 1
        and record["session"] in {"held", "new"}
        and all(re.fullmatch(UUID, str(record[key])) for key in ["service_id", "operation_id"])
        and type(record["generation"]) is int
        and record["generation"] > 1
        and record["source_commit"] == source_commit
        and re.fullmatch(r"[0-9]{12}", str(record["account_id"]))
        and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", str(record["bucket"]))
        and type(record["seconds"]) is int
        and 60 <= record["seconds"] <= 1500
    ):
        raise Rejected("writer_check_scope")
    expected = {
        "RUNNER_SERVICE_ID": record["service_id"],
        "RUNNER_OPERATION_ID": record["operation_id"],
        "RUNNER_GENERATION": str(record["generation"]),
        "RUNNER_APPROVAL_SHA256": record_sha,
    }
    if any(environment.get(name) != value for name, value in expected.items()):
        raise Rejected("writer_check_environment")
    try:
        created = datetime.fromisoformat(record["created_at"])
        current = created.tzinfo is not None and timedelta(seconds=-5) <= now - created <= timedelta(
            minutes=30
        )
    except TypeError, ValueError:
        current = False
    if not current:
        raise Rejected("writer_check_expired")
