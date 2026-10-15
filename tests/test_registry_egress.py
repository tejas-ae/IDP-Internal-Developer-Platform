import json
from copy import deepcopy

import pytest

from platform_core.cloud_foundation import (
    expected_addresses,
    validate_registry_egress,
    validate_scope,
)


def changes():
    return [
        {"address": address, "actions": ["update"] if address == "aws_vpc_endpoint.s3" else ["no-op"]}
        for address in sorted(expected_addresses() | {"aws_eks_addon.dns[0]", "aws_eks_addon.storage[0]"})
    ]


def change():
    old = {"Version": "2012-10-17", "Statement": [{"Sid": name} for name in ["state", "objects", "ecr"]]}
    extra = {
        "Sid": "PublicControllerImageLayers",
        "Effect": "Allow",
        "Principal": "*",
        "Action": ["s3:GetObject"],
        "Resource": [
            "arn:aws:s3:::quayio-production-s3/sha256/*",
            "arn:aws:s3:::docker-images-prod/registry-v2/docker/registry/v2/blobs/sha256/*",
        ],
    }
    return {
        "before": {"id": "vpce-example", "route_table_ids": ["rtb-example"], "policy": json.dumps(old)},
        "after": {
            "id": "vpce-example",
            "route_table_ids": ["rtb-example"],
            "policy": json.dumps(old | {"Statement": old["Statement"] + [extra]}),
        },
    }


def test_only_existing_endpoint_policy_can_change():
    validate_scope(changes(), operation="registry-egress")
    validate_registry_egress(change())


@pytest.mark.parametrize("actions", [["create"], ["delete"], ["delete", "create"], ["no-op"]])
def test_endpoint_must_be_an_in_place_update(actions):
    values = changes()
    next(c for c in values if c["address"] == "aws_vpc_endpoint.s3")["actions"] = actions
    with pytest.raises(ValueError):
        validate_scope(values, operation="registry-egress")


def test_cluster_or_addon_changes_cannot_hide_in_egress_plan():
    for address in ["aws_eks_cluster.main", "aws_eks_addon.storage[0]", "aws_nat_gateway.main"]:
        values = changes()
        next(c for c in values if c["address"] == address)["actions"] = ["update"]
        with pytest.raises(ValueError):
            validate_scope(values, operation="registry-egress")


@pytest.mark.parametrize("mutation", ["route", "identity", "write", "bucket", "existing", "extra", "version"])
def test_policy_review_rejects_broader_access_or_other_endpoint_changes(mutation):
    value = deepcopy(change())
    policy = json.loads(value["after"]["policy"])
    if mutation == "route":
        value["after"]["route_table_ids"] = ["rtb-other"]
    elif mutation == "identity":
        value["after"]["id"] = "vpce-other"
    elif mutation == "write":
        policy["Statement"][-1]["Action"].append("s3:PutObject")
    elif mutation == "bucket":
        policy["Statement"][-1]["Resource"] = ["*"]
    elif mutation == "existing":
        policy["Statement"][0]["Action"] = ["s3:*"]
    elif mutation == "extra":
        policy["Statement"].append(policy["Statement"][-1])
    else:
        policy["Version"] = "2008-10-17"
    value["after"]["policy"] = json.dumps(policy)
    with pytest.raises(ValueError):
        validate_registry_egress(value)
