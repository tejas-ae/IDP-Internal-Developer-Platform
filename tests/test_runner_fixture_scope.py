"""Recovery must never expand a disposable fixture into unrelated state or identities."""

from copy import deepcopy

import pytest

from scripts.cloud_probe_image import paths
from scripts.cloud_runner_identity_check import identity_injected, validate_journal


def fixture():
    service = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
    name = "idp-run-" + service.replace("-", "")
    key = "services/" + service + "/terraform.tfstate"
    return {
        "fixture": "012345abcdef",
        "service_id": service,
        "namespace": name,
        "role_name": name,
        "role_arn": "arn:aws:iam::111122223333:role/" + name,
        "boundary_arn": "arn:aws:iam::111122223333:policy/" + name + "-boundary",
        "denied_role": "idp-denied-012345abcdef",
        "repository": "idp/services/" + service,
        "bucket": "idp-state-0123456789ab",
        "state_keys": [
            key,
            key + ".tflock",
            "services/12345678-1234-1234-1234-123456789012/terraform.tfstate",
        ],
    }


SELECTED = {"account_id": "111122223333", "state_bucket_name": "idp-state-0123456789ab"}


def test_exact_fixture_can_be_recovered():
    validate_journal(fixture(), SELECTED)


@pytest.mark.parametrize(
    "field,value",
    [
        ("service_id", "../foundation/development"),
        ("fixture", "*"),
        ("namespace", "kube-system"),
        ("role_name", "idp-development-node"),
        ("role_arn", "arn:aws:iam::444455556666:role/foreign"),
        ("boundary_arn", "arn:aws:iam::111122223333:policy/other"),
        ("denied_role", "administrator"),
        ("repository", "other/project"),
        ("bucket", "another-bucket"),
    ],
)
def test_changed_target_is_rejected(field, value):
    journal = deepcopy(fixture())
    journal[field] = value
    with pytest.raises(ValueError):
        validate_journal(journal, SELECTED)


@pytest.mark.parametrize(
    "replacement", ["foundation/development/terraform.tfstate", "services/*/terraform.tfstate"]
)
def test_other_state_key_cannot_expand_to_shared_or_wildcard(replacement):
    journal = fixture()
    journal["state_keys"][2] = replacement
    with pytest.raises(ValueError):
        validate_journal(journal, SELECTED)


def test_extra_recovery_key_is_rejected():
    journal = fixture()
    journal["state_keys"].append("foundation/development/terraform.tfstate")
    with pytest.raises(ValueError):
        validate_journal(journal, SELECTED)


def test_probe_purposes_cannot_overwrite_each_others_private_selection_or_report():
    runtime = paths("runtime")
    runner = paths("runner")
    assert runtime[0] != runner[0]
    assert runtime[1] != runner[1]
    assert runtime[2] != runner[2]


def test_unreviewed_probe_purpose_is_rejected():
    with pytest.raises(ValueError):
        paths("../other")


@pytest.mark.parametrize(
    "names,expected",
    [
        ([], False),
        (["AWS_DEFAULT_REGION", "AWS_EC2_METADATA_DISABLED"], False),
        (["AWS_CONTAINER_CREDENTIALS_FULL_URI"], False),
        (["AWS_CONTAINER_CREDENTIALS_FULL_URI", "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE"], True),
    ],
)
def test_association_creation_is_not_enough_to_start_the_probe(names, expected):
    pod = {"spec": {"containers": [{"env": [{"name": name} for name in names]}]}}
    assert identity_injected(pod) is expected
