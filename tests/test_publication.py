import json
from copy import deepcopy
from pathlib import Path

import pytest

from platform_core.operator_terraform import validate_plan
from platform_core.publication import (
    build_request,
    publisher_contract,
    validate_candidate,
    validate_publisher_contract,
)
from platform_core.runner_contract import Rejected

SERVICE = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
OP = "1635cc94-a605-4319-b284-a1be60be43aa"
SOURCE = "a" * 40
ACCOUNT = "111122223333"
TRUST = json.loads((Path(__file__).resolve().parents[1] / "deploy/ci/trust.json").read_text())
SUBJECT = TRUST["subject_prefix"] + ":ref:refs/heads/main"


def candidate():
    request = build_request(SERVICE, OP, "1", SOURCE, "123", "1")
    receipt = request | {"success": True, "image_digest": "sha256:" + "b" * 64}
    run = {
        "id": 123,
        "run_attempt": 1,
        "head_sha": SOURCE,
        "repository": {"id": int(TRUST["repository_id"])},
        "head_repository": {"id": int(TRUST["repository_id"])},
        "head_branch": "main",
        "path": ".github/workflows/publish.yml",
        "event": "workflow_dispatch",
        "status": "completed",
        "conclusion": "success",
    }
    current = {
        "service_id": SERVICE,
        "operation_id": OP,
        "generation": 1,
        "desired_state": "present",
        "state": "accepted",
    }
    return request, receipt, run, current


def test_exact_candidate_is_a_digest_not_application_success():
    request, receipt, run, current = candidate()
    assert (
        validate_candidate(request, receipt, run, current, TRUST["repository_id"]) == receipt["image_digest"]
    )
    assert current["state"] == "accepted"


@pytest.mark.parametrize(
    "field,value",
    [
        ("generation", 2),
        ("desired_state", "absent"),
        ("state", "cancelled"),
        ("operation_id", SERVICE),
        ("service_id", OP),
    ],
)
def test_stale_intent_blocks_candidate(field, value):
    request, receipt, run, current = candidate()
    current[field] = value
    with pytest.raises(Rejected, match="stale_publication"):
        validate_candidate(request, receipt, run, current, TRUST["repository_id"])


@pytest.mark.parametrize("field", list(candidate()[0]))
def test_changed_receipt_binding_rejected(field):
    request, receipt, run, current = candidate()
    receipt[field] = "changed"
    with pytest.raises(Rejected):
        validate_candidate(request, receipt, run, current, TRUST["repository_id"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("head_sha", "b" * 40),
        ("run_attempt", 2),
        ("event", "pull_request"),
        ("head_branch", "another"),
        ("path", ".github/workflows/verify.yml"),
        ("conclusion", "failure"),
        ("status", "in_progress"),
    ],
)
def test_other_execution_cannot_supply_result(field, value):
    request, receipt, run, current = candidate()
    run[field] = value
    with pytest.raises(Rejected):
        validate_candidate(request, receipt, run, current, TRUST["repository_id"])


@pytest.mark.parametrize("field,value", [("image_digest", "latest"), ("success", False)])
def test_digest_or_success_required(field, value):
    request, receipt, run, current = candidate()
    receipt[field] = value
    with pytest.raises(Rejected):
        validate_candidate(request, receipt, run, current, TRUST["repository_id"])


@pytest.mark.parametrize(
    "service,generation",
    [("..", "1"), (SERVICE.upper(), "1"), (SERVICE, "0"), (SERVICE, True), (SERVICE, "1;echo")],
)
def test_request_input_rejection(service, generation):
    with pytest.raises(Rejected):
        build_request(service, OP, generation, SOURCE, "123", "1")


def test_publisher_contract_exact():
    contract = publisher_contract(ACCOUNT, SERVICE, SUBJECT)
    actual = {k: json.dumps(v) if k.endswith("_json") else v for k, v in contract.items()}
    validate_publisher_contract(actual, ACCOUNT, SERVICE, SUBJECT)


@pytest.mark.parametrize("change", ["trust", "login", "repository", "deletion", "extra_field"])
def test_publisher_scope_cannot_expand(change):
    contract = publisher_contract(ACCOUNT, SERVICE, SUBJECT)
    if change == "trust":
        contract["trust_json"]["Statement"][0]["Condition"]["StringEquals"][
            "token.actions.githubusercontent.com:sub"
        ] = "*"
    if change == "login":
        contract["access_json"]["Statement"][0]["Action"] = ["ecr:*"]
    if change == "repository":
        contract["boundary_json"]["Statement"][2]["NotResource"] = ["*"]
    if change == "deletion":
        contract["boundary_json"]["Statement"][3]["NotAction"].append("ecr:DeleteRepository")
    if change == "extra_field":
        contract["other"] = "extra"
    actual = {k: json.dumps(v) if k.endswith("_json") else v for k, v in contract.items()}
    with pytest.raises(Rejected):
        validate_publisher_contract(actual, ACCOUNT, SERVICE, SUBJECT)


def provider_plan():
    variables = {"account_id": ACCOUNT, "owner": "test-owner", "expires_at": "2026-10-20T00:00:00Z"}
    values = {
        "url": "https://token.actions.githubusercontent.com",
        "client_id_list": ["sts.amazonaws.com"],
        "tags": {
            "Project": "idp",
            "ManagedBy": "terraform",
            "Owner": variables["owner"],
            "ExpiresAt": variables["expires_at"],
        },
    }
    row = {
        "address": "aws_iam_openid_connect_provider.github",
        "type": "aws_iam_openid_connect_provider",
        "change": {"actions": ["create"], "after": values},
    }
    return {
        "terraform_version": "1.15.8",
        "variables": {k: {"value": v} for k, v in variables.items()},
        "resource_changes": [row],
    }, variables


def test_exact_shared_provider_and_no_automatic_teardown():
    p, v = provider_plan()
    assert validate_plan(p, "oidc", v, "create")
    with pytest.raises(Rejected, match="teardown_requires_owner"):
        validate_plan(p, "oidc", v, "delete")


@pytest.mark.parametrize("field,value", [("url", "https://another.example"), ("client_id_list", ["*"])])
def test_provider_scope_rejected(field, value):
    p, v = provider_plan()
    p["resource_changes"][0]["change"]["after"][field] = value
    with pytest.raises(Rejected):
        validate_plan(p, "oidc", v, "create")


def publisher_plan(mode="create"):
    variables = {
        "account_id": ACCOUNT,
        "service_id": SERVICE,
        "owner": "test-owner",
        "expires_at": "2026-10-20T00:00:00Z",
    }
    contract = publisher_contract(ACCOUNT, SERVICE, SUBJECT)
    contract = {k: json.dumps(v) if k.endswith("_json") else v for k, v in contract.items()}
    tags = {
        "Project": "idp",
        "ServiceId": SERVICE,
        "ManagedBy": "terraform",
        "Owner": variables["owner"],
        "ExpiresAt": variables["expires_at"],
    }
    name = contract["role_name"]
    values = [
        (
            "aws_iam_policy.boundary",
            {"name": name + "-boundary", "policy": contract["boundary_json"], "tags": tags},
        ),
        (
            "aws_iam_role.publisher",
            {
                "name": name,
                "assume_role_policy": contract["trust_json"],
                "permissions_boundary": f"arn:aws:iam::{ACCOUNT}:policy/{name}-boundary",
                "max_session_duration": 3600,
                "force_detach_policies": False,
                "tags": tags,
            },
        ),
        (
            "aws_iam_role_policy.access",
            {"name": "ImagePublication", "role": name, "policy": contract["access_json"]},
        ),
    ]
    rows = [
        {
            "address": a,
            "type": a.split(".")[0],
            "change": {"actions": [mode], "after" if mode == "create" else "before": v},
        }
        for a, v in values
    ]
    p = {
        "terraform_version": "1.15.8",
        "variables": {k: {"value": v} for k, v in variables.items()},
        "resource_changes": rows,
    }
    if mode == "create":
        p["planned_values"] = {"outputs": {"contract": {"value": contract}}}
    else:
        p["prior_state"] = {"values": {"outputs": {"contract": {"value": contract}}}}
    return p, variables


@pytest.mark.parametrize("mode", ["create", "delete"])
def test_exact_publisher_plans(mode):
    p, v = publisher_plan(mode)
    assert len(validate_plan(p, "publisher", v, mode)) == 3


def test_a_removal_may_destroy_a_role_that_already_lost_its_access_policy():
    p, v = publisher_plan("delete")
    del p["resource_changes"][2]
    with pytest.raises(Rejected, match="operator_plan_addresses"):
        validate_plan(p, "publisher", v, "delete")
    assert len(validate_plan(p, "publisher", v, "delete", partial=True)) == 2
    p["resource_changes"][1]["change"]["before"]["name"] = "another"
    with pytest.raises(Rejected, match="operator_identity_resource_scope"):
        validate_plan(p, "publisher", v, "delete", partial=True)


@pytest.mark.parametrize(
    "change", ["wrong_boundary", "no_boundary", "extra_policy", "wrong_trust", "replacement"]
)
def test_publisher_plan_scope_rejected(change):
    p, v = publisher_plan()
    role = p["resource_changes"][1]["change"]
    if change == "wrong_boundary":
        role["after"]["permissions_boundary"] = "another"
    if change == "no_boundary":
        role["after"]["permissions_boundary"] = None
    if change == "extra_policy":
        p["resource_changes"].append(deepcopy(p["resource_changes"][2]))
    if change == "wrong_trust":
        role["after"]["assume_role_policy"] = "{}"
    if change == "replacement":
        role["actions"] = ["delete", "create"]
    with pytest.raises(Rejected):
        validate_plan(p, "publisher", v, "create")


def test_aws_single_action_string_matches_the_same_action_list():
    from platform_core.publication import comparable_policy

    assert comparable_policy(
        {"Statement": [{"Action": "sts:AssumeRoleWithWebIdentity", "Resource": "one"}]}
    ) == comparable_policy(
        {"Statement": [{"Action": ["sts:AssumeRoleWithWebIdentity"], "Resource": ["one"]}]}
    )


def test_policy_normalization_does_not_accept_expanded_actions():
    from platform_core.publication import comparable_policy

    assert comparable_policy({"Action": "ecr:*"}) != comparable_policy({"Action": ["ecr:PutImage"]})
