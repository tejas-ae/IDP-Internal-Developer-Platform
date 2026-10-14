import json
from copy import deepcopy

import pytest
from test_foundation_plan import selected

from platform_core.cloud_foundation import (
    ROOT,
    expected_addresses,
    operation_prefix,
    validate_inputs,
    validate_scope,
    validate_storage_repair,
)
from platform_core.cloud_system_network import validate_policy_objects


def objects():
    return json.loads((ROOT / "deploy/aws/system-network.json").read_text())["items"]


def changes():
    return [{"address": address, "actions": ["no-op"]} for address in sorted(expected_addresses())] + [
        {"address": "aws_eks_addon.dns[0]", "actions": ["create"]},
        {"address": "aws_eks_addon.storage[0]", "actions": ["create"]},
    ]


def test_separate_addon_mode_accepts_only_two_additions_to_unchanged_foundation():
    validate_scope(changes(), operation="system-addons")
    validate_inputs(selected() | {"system_addons_enabled": True}, operation="system-addons")


@pytest.mark.parametrize("actions", [["create"], ["update"], ["delete"], ["delete", "create"]])
def test_addon_activation_cannot_mutate_existing_foundation(actions):
    value = changes()
    value[0]["actions"] = actions
    with pytest.raises(ValueError):
        validate_scope(value, operation="system-addons")


@pytest.mark.parametrize("actions", [["update"], ["delete"], ["delete", "create"]])
def test_addon_scope_does_not_approve_replacement_or_deletion(actions):
    value = changes()
    value[-1]["actions"] = actions
    with pytest.raises(ValueError):
        validate_scope(value, operation="system-addons")


def test_another_resource_cannot_be_added_to_addon_plan():
    with pytest.raises(ValueError):
        validate_scope(
            changes() + [{"address": "aws_iam_role.application", "actions": ["create"]}],
            operation="system-addons",
        )


def test_missing_baseline_is_not_an_acceptable_targeted_plan():
    with pytest.raises(ValueError):
        validate_scope(changes()[1:], operation="system-addons")


def test_initial_mode_still_rejects_addon_activation():
    with pytest.raises(ValueError):
        validate_scope(changes())
    with pytest.raises(ValueError):
        validate_inputs(selected() | {"system_addons_enabled": True})
    with pytest.raises(ValueError):
        operation_prefix("arbitrary")


def repair_changes():
    values = changes()
    values[-2]["actions"] = ["no-op"]
    values[-1]["actions"] = ["delete", "create"]
    return values


def test_failed_storage_replacement_has_a_separate_exact_scope():
    validate_scope(repair_changes(), operation="storage-repair")
    validate_storage_repair({"status": "CREATE_FAILED", "addonName": "aws-ebs-csi-driver"})
    with pytest.raises(ValueError):
        validate_scope(repair_changes(), operation="system-addons")


@pytest.mark.parametrize("status", ["ACTIVE", "CREATING", "UPDATING", "DEGRADED", "DELETING"])
def test_repair_cannot_remove_a_healthy_or_running_addon(status):
    with pytest.raises(ValueError):
        validate_storage_repair({"status": status, "addonName": "aws-ebs-csi-driver"})


def test_repair_cannot_replace_dns_or_other_foundation_resources():
    values = repair_changes()
    values[-2]["actions"] = ["delete", "create"]
    with pytest.raises(ValueError):
        validate_scope(values, operation="storage-repair")


def test_expected_policy_objects_are_accepted_but_absence_is_not_activation_proof():
    validate_policy_objects(objects(), objects())
    validate_policy_objects(objects(), [], allow_absent=True)
    with pytest.raises(ValueError):
        validate_policy_objects(objects(), [])


@pytest.mark.parametrize("mutation", ["ownership", "namespace", "traffic", "extra", "duplicate"])
def test_policy_ownership_or_traffic_changes_require_review(mutation):
    policies = deepcopy(objects())
    if mutation == "ownership":
        policies[0]["metadata"]["labels"]["app.kubernetes.io/part-of"] = "other"
    elif mutation == "namespace":
        policies[0]["metadata"]["namespace"] = "default"
    elif mutation == "traffic":
        policies[0]["spec"]["egress"] = [{}]
    elif mutation == "extra":
        added = deepcopy(policies[0])
        added["metadata"]["name"] = "unreviewed-allow"
        policies.append(added)
    else:
        policies.append(deepcopy(policies[0]))
    with pytest.raises(ValueError):
        validate_policy_objects(objects(), policies, allow_absent=True)
