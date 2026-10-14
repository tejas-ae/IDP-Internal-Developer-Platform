from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from platform_core.cloud_foundation import (
    expected_addresses,
    public_record,
    validate_backend,
    validate_inputs,
    validate_scope,
    validate_selection,
)

NOW = datetime(2026, 10, 14, 20, 0, tzinfo=UTC)


def selected():
    return {
        "account_id": "111122223333",
        "region": "us-east-1",
        "vpc_cidr": "10.42.0.0/16",
        "zone_ids": ["use1-az1", "use1-az2"],
        "kubernetes_version": "1.36",
        "system_addons_enabled": False,
        "operator_principal_arn": "arn:aws:iam::111122223333:user/test-operator",
        "operator_cidrs": ["1.1.1.1/32"],
    }


def record():
    return {
        "changes": [{"address": address, "actions": ["create"]} for address in sorted(expected_addresses())],
        "planned_at": NOW.isoformat(),
        "plan_sha256": "plan",
        "private_inputs_sha256": "inputs",
        "backend_sha256": "backend",
        "input_checksums": {"source": "committed"},
        "account_id": "111122223333",
        "operator_principal_arn": selected()["operator_principal_arn"],
        "operator_principal_id": "operator-id",
        "region": "us-east-1",
    }


def validate(value=None, **changes):
    arguments = {
        "checksum": "plan",
        "inputs_hash": "inputs",
        "backend_hash": "backend",
        "checksums": {"source": "committed"},
        "account": "111122223333",
        "principal": selected()["operator_principal_arn"],
        "principal_id": "operator-id",
        "now": NOW,
    } | changes
    validate_selection(value or record(), **arguments)


def test_reviewed_initial_profile_is_accepted():
    validate_inputs(selected())
    validate()


@pytest.mark.parametrize(
    "changes",
    [
        {"checksum": "different-plan"},
        {"inputs_hash": "changed-inputs"},
        {"backend_hash": "other-state"},
        {"checksums": {"source": "changed"}},
        {"account": "444455556666"},
        {"principal": "arn:aws:iam::111122223333:user/another-operator"},
        {"principal_id": "recreated-operator-id"},
        {"now": NOW + timedelta(minutes=31)},
        {"now": NOW - timedelta(minutes=1)},
    ],
)
def test_changed_or_expired_review_is_rejected(changes):
    with pytest.raises(ValueError):
        validate(**changes)


@pytest.mark.parametrize("actions", [["delete"], ["update"], ["delete", "create"]])
def test_mutations_are_not_silently_added_to_initial_plan(actions):
    value = record()
    value["changes"][0]["actions"] = actions
    with pytest.raises(ValueError):
        validate(value)


def test_bootstrap_bucket_cannot_enter_foundation_plan():
    value = record()
    value["changes"].append({"address": "aws_s3_bucket.state", "actions": ["create"]})
    with pytest.raises(ValueError):
        validate(value)


def test_other_region_cannot_be_selected():
    value = record()
    value["region"] = "us-west-2"
    with pytest.raises(ValueError):
        validate(value)


def test_duplicate_address_cannot_hide_a_missing_required_resource():
    value = record()
    value["changes"][-1] = deepcopy(value["changes"][0])
    with pytest.raises(ValueError):
        validate_scope(value["changes"])


@pytest.mark.parametrize(
    "changes",
    [
        {"region": "us-west-2"},
        {"vpc_cidr": "10.43.0.0/16"},
        {"zone_ids": ["use1-az1", "use1-az3"]},
        {"system_addons_enabled": True},
        {"operator_cidrs": ["0.0.0.0/0"]},
        {"operator_cidrs": ["10.42.0.1/32"]},
        {"operator_cidrs": ["1.1.1.0/24"]},
        {"operator_principal_arn": "arn:aws:iam::111122223333:root"},
        {"operator_principal_arn": "arn:aws:iam::444455556666:user/outsider"},
    ],
)
def test_broader_or_different_cloud_profile_requires_another_review(changes):
    with pytest.raises(ValueError):
        validate_inputs(selected() | changes)


def test_public_summary_excludes_private_identity_and_configuration_hashes():
    published = public_record(record())
    assert all(
        key not in published
        for key in (
            "account_id",
            "operator_principal_arn",
            "operator_principal_id",
            "private_inputs_sha256",
            "backend_sha256",
        )
    )
    assert published["plan_sha256"] == "plan"


def backend():
    return {
        "bucket": "idp-state-0123456789ab",
        "region": "us-east-1",
        "key": "foundation/development/terraform.tfstate",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": "workspace-discovery/foundation/development",
        "allowed_account_ids": ["111122223333"],
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"bucket": "another-state-bucket"},
        {"region": "us-west-2"},
        {"key": "services/other/terraform.tfstate"},
        {"encrypt": False},
        {"use_lockfile": False},
        {"workspace_key_prefix": "other-prefix"},
        {"allowed_account_ids": ["444455556666"]},
    ],
)
def test_state_destination_and_backend_controls_cannot_be_changed(changes):
    with pytest.raises(ValueError):
        validate_backend(backend() | changes, selected() | {"state_bucket_name": "idp-state-0123456789ab"})
