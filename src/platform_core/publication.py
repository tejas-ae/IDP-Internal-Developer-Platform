"""Constrain publisher authority and verify a build candidate against current intent."""

import json
import re
from uuid import UUID

from platform_core.runner_contract import Rejected

ACTIONS = [
    "ecr:BatchCheckLayerAvailability",
    "ecr:CompleteLayerUpload",
    "ecr:InitiateLayerUpload",
    "ecr:UploadLayerPart",
    "ecr:PutImage",
    "ecr:BatchGetImage",
    "ecr:DescribeImages",
    "ecr:DescribeRepositories",
    "ecr:ListImages",
    "ecr:GetDownloadUrlForLayer",
    "ecr:ListTagsForResource",
]


def comparable_policy(value):
    if isinstance(value, dict):
        return {
            key: sorted([item] if isinstance(item, str) else item)
            if key in {"Action", "NotAction", "Resource", "NotResource"}
            else comparable_policy(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [comparable_policy(item) for item in value]
    return value


def publisher_contract(account, service, subject):
    name = "idp-publish-" + service.replace("-", "")
    repository = "idp/services/" + service
    arn = f"arn:aws:ecr:us-east-1:{account}:repository/{repository}"
    grants = [
        {
            "Sid": "RegistryLogin",
            "Effect": "Allow",
            "Action": ["ecr:GetAuthorizationToken"],
            "Resource": ["*"],
            "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
        },
        {
            "Sid": "PublishOwnImages",
            "Effect": "Allow",
            "Action": ACTIONS,
            "Resource": [arn],
            "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
        },
    ]
    access = {"Version": "2012-10-17", "Statement": grants}
    boundary = {
        "Version": "2012-10-17",
        "Statement": grants
        + [
            {"Sid": "DenyOtherRepositories", "Effect": "Deny", "Action": ACTIONS, "NotResource": [arn]},
            {
                "Sid": "DenyOtherAuthority",
                "Effect": "Deny",
                "NotAction": ACTIONS + ["ecr:GetAuthorizationToken", "sts:GetCallerIdentity"],
                "Resource": ["*"],
            },
        ],
    }
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {
                    "Federated": f"arn:aws:iam::{account}:oidc-provider/token.actions.githubusercontent.com"
                },
                "Action": ["sts:AssumeRoleWithWebIdentity"],
                "Condition": {
                    "StringEquals": {
                        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                        "token.actions.githubusercontent.com:sub": subject,
                    }
                },
            }
        ],
    }
    return {
        "role_name": name,
        "repository_name": repository,
        "repository_arn": arn,
        "trust_json": trust,
        "access_json": access,
        "boundary_json": boundary,
    }


def validate_publisher_contract(actual, account, service, subject):
    expected = publisher_contract(account, service, subject)
    normalized = {key: json.loads(value) if key.endswith("_json") else value for key, value in actual.items()}
    if normalized != expected:
        raise Rejected("publisher_contract_expanded_or_changed")


def build_request(service, operation, generation, source, run_id, attempt):
    try:
        canonical = all(
            isinstance(value, str) and str(UUID(value)) == value for value in (service, operation)
        )
    except ValueError, TypeError, AttributeError:
        canonical = False
    if not canonical:
        raise Rejected("canonical_build_identifiers_required")
    if not isinstance(generation, str) or not re.fullmatch(r"[1-9][0-9]{0,5}", generation):
        raise Rejected("positive_build_generation_required")
    if (
        not isinstance(source, str)
        or not re.fullmatch(r"[0-9a-f]{40}", source)
        or any(not isinstance(v, str) or not re.fullmatch(r"[1-9][0-9]*", v) for v in (run_id, attempt))
    ):
        raise Rejected("exact_build_execution_required")
    return {
        "service_id": service,
        "operation_id": operation,
        "generation": int(generation),
        "source_commit": source,
        "run_id": run_id,
        "run_attempt": attempt,
        "repository_name": "idp/services/" + service,
        "image_tag": f"g{generation}-{source[:12]}-r{run_id}-a{attempt}",
    }


def validate_candidate(request, receipt, run, current, repository_id):
    if (
        current["service_id"] != request["service_id"]
        or current["operation_id"] != request["operation_id"]
        or current["generation"] != request["generation"]
        or current["desired_state"] != "present"
        or current["state"] not in {"accepted", "running"}
    ):
        raise Rejected("stale_publication_candidate")
    if any(receipt.get(key) != value for key, value in request.items()):
        raise Rejected("publication_receipt_binding")
    if (
        not re.fullmatch(r"sha256:[0-9a-f]{64}", receipt.get("image_digest", ""))
        or receipt.get("success") is not True
    ):
        raise Rejected("publication_digest_or_result")
    if not (
        str(run["id"]) == request["run_id"]
        and str(run["run_attempt"]) == request["run_attempt"]
        and run["head_sha"] == request["source_commit"]
        and str(run["repository"]["id"]) == repository_id
        and str(run["head_repository"]["id"]) == repository_id
        and run["head_branch"] == "main"
        and run["path"] == ".github/workflows/publish.yml"
        and run["event"] == "workflow_dispatch"
        and run["status"] == "completed"
        and run["conclusion"] == "success"
    ):
        raise Rejected("untrusted_publication_run")
    return receipt["image_digest"]
