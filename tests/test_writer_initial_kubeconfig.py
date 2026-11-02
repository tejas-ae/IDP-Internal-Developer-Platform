"""Accept only the pinned named-profile layout for an explicit initial selection."""

from copy import deepcopy

import pytest
import yaml

from platform_core.runner_contract import Rejected
from platform_core.writer_kubernetes import _original_config

CLUSTER = {
    "arn": "arn:aws:eks:us-east-1:111122223333:cluster/idp-development",
    "endpoint": "https://original.eks.amazonaws.com",
    "certificateAuthority": {"data": "public-ca"},
}


def config(initial=False):
    name = "idp-aws" if initial else CLUSTER["arn"]
    value = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": "idp-aws",
        "clusters": [
            {
                "name": name,
                "cluster": {"server": CLUSTER["endpoint"], "certificate-authority-data": "public-ca"},
            }
        ],
        "contexts": [{"name": "idp-aws", "context": {"cluster": name, "user": "idp-operator"}}],
        "users": [
            {
                "name": "idp-operator",
                "user": {
                    "exec": {
                        "apiVersion": "client.authentication.k8s.io/v1beta1",
                        "command": "aws",
                        "args": [
                            "--region",
                            "us-east-1",
                            "eks",
                            "get-token",
                            "--cluster-name",
                            "idp-development",
                            "--output",
                            "json",
                        ],
                    }
                },
            }
        ],
    }
    if initial:
        value["users"][0]["user"]["exec"]["env"] = [{"name": "AWS_PROFILE", "value": "idp-new"}]
    else:
        value["preferences"] = {}
    return value


@pytest.mark.parametrize("initial", [False, True])
def test_reviewed_initial_profile_retains_exact_server_ca_and_command(initial):
    value = config(initial)
    before = deepcopy(value)
    _original_config(yaml.safe_dump(value), CLUSTER, initial_profile="idp-new")
    assert value == before


def test_historical_default_cannot_adopt_a_named_profile():
    with pytest.raises(Rejected, match="original_configuration"):
        _original_config(yaml.safe_dump(config(True)), CLUSTER)


@pytest.mark.parametrize(
    "fault",
    [
        "profile",
        "extra_env",
        "command",
        "args",
        "cluster_alias",
        "context",
        "server",
        "certificate",
        "extra_context",
        "preferences",
        "user",
    ],
)
def test_initial_profile_does_not_relax_other_configuration(fault):
    value = config(True)
    execute = value["users"][0]["user"]["exec"]
    if fault == "profile":
        execute["env"][0]["value"] = "foreign"
    elif fault == "extra_env":
        execute["env"].append({"name": "AWS_ROLE_ARN", "value": "foreign-role"})
    elif fault == "command":
        execute["command"] = "/tmp/aws"
    elif fault == "args":
        execute["args"] += ["--role-arn", "foreign-role"]
    elif fault == "cluster_alias":
        value["clusters"][0]["name"] = "foreign"
    elif fault == "context":
        value["contexts"][0]["context"]["cluster"] = "foreign"
    elif fault == "server":
        value["clusters"][0]["cluster"]["server"] = "https://foreign.invalid"
    elif fault == "certificate":
        value["clusters"][0]["cluster"]["certificate-authority-data"] = "foreign-ca"
    elif fault == "extra_context":
        value["contexts"].append(deepcopy(value["contexts"][0]))
    elif fault == "preferences":
        value["preferences"] = {}
    else:
        value["users"][0]["name"] = "foreign"
    with pytest.raises(Rejected, match="original_configuration"):
        _original_config(yaml.safe_dump(value), CLUSTER, initial_profile="idp-new")


@pytest.mark.parametrize("profile", ["", True, 1])
def test_initial_profile_must_be_an_explicit_nonempty_name(profile):
    with pytest.raises(Rejected, match="initial_profile"):
        _original_config(yaml.safe_dump(config(True)), CLUSTER, initial_profile=profile)


def retained_alias():
    value = config(True)
    value["clusters"].append(deepcopy(config(False)["clusters"][0]))
    value["contexts"][0]["context"]["cluster"] = CLUSTER["arn"]
    return value


def test_retained_matching_alias_and_selected_arn_require_the_original_initial_profile():
    _original_config(yaml.safe_dump(retained_alias()), CLUSTER, initial_profile="idp-new")


@pytest.mark.parametrize(
    "fault",
    [
        "primary_server",
        "primary_ca",
        "selected_server",
        "selected_ca",
        "alias_name",
        "selected_name",
        "extra_entry",
        "wrong_reference",
        "historical_mode",
    ],
)
def test_retained_alias_cannot_hide_another_server_or_context(fault):
    value = retained_alias()
    if fault == "primary_server":
        value["clusters"][0]["cluster"]["server"] = "https://foreign.invalid"
    elif fault == "primary_ca":
        value["clusters"][0]["cluster"]["certificate-authority-data"] = "foreign-ca"
    elif fault == "selected_server":
        value["clusters"][1]["cluster"]["server"] = "https://foreign.invalid"
    elif fault == "selected_ca":
        value["clusters"][1]["cluster"]["certificate-authority-data"] = "foreign-ca"
    elif fault == "alias_name":
        value["clusters"][0]["name"] = "foreign"
    elif fault == "selected_name":
        value["clusters"][1]["name"] = "foreign"
    elif fault == "extra_entry":
        value["clusters"].append(deepcopy(value["clusters"][1]))
    elif fault == "wrong_reference":
        value["contexts"][0]["context"]["cluster"] = "idp-aws"
    with pytest.raises(Rejected, match="original_configuration"):
        _original_config(
            yaml.safe_dump(value), CLUSTER, initial_profile=None if fault == "historical_mode" else "idp-new"
        )
