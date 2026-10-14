from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from platform_core.cloud_bootstrap import ADDRESSES, aws, check_scope, public_record, validate_apply

NOW = datetime(2026, 10, 14, 16, 0, tzinfo=UTC)


def record():
    return {
        "changes": [{"address": address, "actions": ["create"]} for address in sorted(ADDRESSES)],
        "planned_at": NOW.isoformat(),
        "plan_sha256": "selected-plan",
        "private_inputs_sha256": "inputs",
        "input_checksums": {"infra/bootstrap/main.tf": "source"},
        "account_id": "111122223333",
        "region": "us-east-1",
    }


def validate(value=None, **changes):
    arguments = {
        "plan_sha256": "selected-plan",
        "inputs_sha256": "inputs",
        "checksums": {"infra/bootstrap/main.tf": "source"},
        "account": "111122223333",
        "expected_sha256": "selected-plan",
        "now": NOW,
    }
    arguments.update(changes)
    validate_apply(value or record(), **arguments)


def test_exact_selected_plan_can_be_applied():
    validate()


@pytest.mark.parametrize(
    "changes",
    [
        {"plan_sha256": "different-plan"},
        {"expected_sha256": "other-selected-plan"},
        {"inputs_sha256": "changed-inputs"},
        {"checksums": {"infra/bootstrap/main.tf": "changed-source"}},
        {"account": "444455556666"},
        {"now": NOW + timedelta(minutes=31)},
        {"now": NOW - timedelta(minutes=1)},
    ],
)
def test_changed_or_stale_plan_is_rejected(changes):
    with pytest.raises(ValueError):
        validate(**changes)


@pytest.mark.parametrize("actions", [["delete"], ["delete", "create"], ["update"]])
def test_unreviewed_mutation_cannot_enter_bootstrap(actions):
    value = record()
    value["changes"][0]["actions"] = actions
    with pytest.raises(ValueError):
        validate(value)


def test_an_extra_resource_is_rejected():
    value = record()
    value["changes"].append({"address": "aws_iam_role.unrelated", "actions": ["create"]})
    with pytest.raises(ValueError):
        validate(value)


def test_other_region_cannot_be_applied():
    value = record()
    value["region"] = "us-west-2"
    with pytest.raises(ValueError):
        validate(value)


def test_duplicate_address_cannot_replace_a_missing_resource():
    value = record()
    value["changes"][-1] = deepcopy(value["changes"][0])
    with pytest.raises(ValueError):
        check_scope(value["changes"])


def test_private_account_and_input_digest_are_not_in_public_record():
    published = public_record(record())
    assert "account_id" not in published
    assert "private_inputs_sha256" not in published
    assert published["plan_sha256"] == "selected-plan"


@pytest.mark.parametrize("action", ["get-federation-token", "assume-role", "get-session-token"])
def test_credential_issuing_calls_cannot_use_response_logger(action):
    with pytest.raises(ValueError, match="in-memory"):
        aws(["sts", action], name="never-log-credentials")
