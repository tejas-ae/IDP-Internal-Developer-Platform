# ruff: noqa: F401, F811
"""Real retained creation files; all cluster observations are simulated."""

from copy import deepcopy
from uuid import uuid4

import pytest
from test_holder_creation import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    issuer_case,
    pod_case,
    policy_case,
    present,
    publication_case,
    remote_case,
)
from test_holder_creation import setup as creation_case

from platform_core.holder_image_revision import HolderImageRevision
from platform_core.runner_contract import Rejected
from platform_core.writer_pod import RunnerHolderPod


@pytest.fixture
def setup(creation_case):
    s = creation_case
    repo = "111122223333.dkr.ecr.us-east-1.amazonaws.com/idp/holders/" + s["plan"].binding["action_id"]
    s["plan"] = RunnerHolderPod(s["plan"].catalog, repo + "@sha256:" + "a" * 64)
    s["pod"]["spec"]["containers"][0]["image"] = s["plan"].image
    objects = s["s"]["objects"]
    observed = dict(
        namespace=objects["namespace"],
        service_account=objects["service_account"],
        pod=s["pod"],
        issuer=s["a"]["contexts"]["runner"]["issuer"],
        secret=None,
    )
    from platform_core.deletion_inventory import object_pin

    s["plan"].select(
        **{k: v for k, v in observed.items() if k != "secret"},
        reviewed_pod_pin=object_pin(s["pod"], "Pod", s["plan"].name, s["plan"].namespace),
    )
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        journal.claim_send("pod", body)
        journal.acknowledge("pod", body, s["pod"])
        s.update(journal=journal, observations=observed, image=repo + "@sha256:" + "b" * 64)
        yield s


def revision(s, **changes):
    observations = deepcopy(s["observations"])
    observations.update(changes)
    return HolderImageRevision(s["journal"], s["image"], **observations)


def updated(s):
    observations = deepcopy(s["observations"])
    observations["pod"]["metadata"]["resourceVersion"] = "2"
    observations["pod"]["spec"]["containers"][0]["image"] = s["image"]
    return observations


def test_image_only_request_and_readback_preserve_original_record(setup):
    s = setup
    original = (s["creation_directory"] / "creation.json").read_bytes()
    original_selection = deepcopy(s["plan"].selected)
    proposal = revision(s)
    proposal.check_before_send(**s["observations"])
    request = proposal.request()
    assert request["method"] == "PATCH"
    assert request["content_type"] == "application/json-patch+json"
    assert request["path"].endswith("/pods/" + s["plan"].name)
    assert request["body"] == [
        {"op": "test", "path": "/metadata/uid", "value": s["pod"]["metadata"]["uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": "1"},
        {"op": "test", "path": "/spec/containers/0/image", "value": s["plan"].image},
        {"op": "replace", "path": "/spec/containers/0/image", "value": s["image"]},
    ]
    result = proposal.inspect_updated(**updated(s))
    assert result["selected"]["pod"]["uid"] == original_selection["pod"]["uid"]
    assert result["scheduled_never_started"] is True
    assert result["update_delivery_verified"] is False
    assert result["startup_authorized"] is False
    assert s["plan"].selected == original_selection
    assert (s["creation_directory"] / "creation.json").read_bytes() == original
    assert s["journal"]._read()["slots"]["secret"] is None
    assert not s["b"]["p_api"].writes and not s["b"]["r_api"].writes


@pytest.mark.parametrize("kind", ["same", "tag", "account", "region", "action", "digest", "other"])
def test_new_image_must_use_the_same_action_repository_and_a_different_digest(setup, kind):
    s = setup
    images = {
        "same": s["plan"].image,
        "tag": s["image"].split("@")[0] + ":latest",
        "account": s["image"].replace("111122223333", "999988887777"),
        "region": s["image"].replace("us-east-1", "us-west-2"),
        "action": s["image"].replace(s["plan"].binding["action_id"], str(uuid4())),
        "digest": s["image"][:-1],
        "other": None,
    }
    s["image"] = images[kind]
    with pytest.raises(Rejected, match="same_action_repository"):
        revision(s)


def change(observations, kind):
    pod = observations["pod"]
    if kind == "uid":
        pod["metadata"]["uid"] = str(uuid4())
    elif kind == "version":
        pod["metadata"]["resourceVersion"] = "3"
    elif kind == "running":
        pod["status"]["phase"] = "Running"
    elif kind in {"restart", "container_id"}:
        pod["status"]["containerStatuses"] = [
            {
                "name": "holder",
                "restartCount": int(kind == "restart"),
                "ready": False,
                "state": {"waiting": {}},
            }
        ]
        if kind == "container_id":
            pod["status"]["containerStatuses"][0]["containerID"] = "containerd://already-started"
    elif kind == "node":
        pod["spec"]["nodeName"] = "replacement-node"
    elif kind == "command":
        pod["spec"]["containers"][0]["command"] = ["sh"]
    elif kind == "env":
        pod["spec"]["containers"][0]["env"].append({"name": "EXTRA", "value": "1"})
    elif kind == "annotation":
        pod["metadata"]["annotations"]["extra"] = "1"
    elif kind == "deleting":
        pod["metadata"]["deletionTimestamp"] = "2026-10-30T00:00:00Z"
    elif kind == "sa":
        observations["service_account"]["metadata"]["uid"] = str(uuid4())
    elif kind == "namespace":
        observations["namespace"]["metadata"]["uid"] = str(uuid4())
    elif kind == "issuer":
        observations["issuer"] = observations["issuer"].replace("/id/", "/id/X")
    elif kind == "secret":
        observations["secret"] = {"kind": "Secret"}


DRIFT = [
    "uid",
    "running",
    "restart",
    "container_id",
    "node",
    "command",
    "env",
    "annotation",
    "deleting",
    "sa",
    "namespace",
    "issuer",
    "secret",
]


@pytest.mark.parametrize("kind", DRIFT + ["version"])
def test_fresh_pre_send_read_refuses_drift(setup, kind):
    proposal = revision(setup)
    observations = deepcopy(setup["observations"])
    change(observations, kind)
    with pytest.raises(Rejected):
        proposal.check_before_send(**observations)


@pytest.mark.parametrize("kind", DRIFT)
def test_post_update_read_refuses_drift_or_a_started_holder(setup, kind):
    proposal = revision(setup)
    observations = updated(setup)
    change(observations, kind)
    with pytest.raises(Rejected):
        proposal.inspect_updated(**observations)


def test_post_update_version_must_change(setup):
    proposal = revision(setup)
    observations = updated(setup)
    observations["pod"]["metadata"]["resourceVersion"] = "1"
    with pytest.raises(Rejected, match="updated_definition"):
        proposal.inspect_updated(**observations)


def test_waiting_status_churn_is_checked_without_becoming_a_spec_change(setup):
    proposal = revision(setup)
    observations = updated(setup)
    observations["pod"]["status"]["containerStatuses"] = [
        {
            "name": "holder",
            "restartCount": 0,
            "ready": False,
            "state": {"waiting": {"reason": "CreateContainerConfigError"}},
        }
    ]
    assert proposal.inspect_updated(**observations)["scheduled_never_started"]


def test_request_copy_cannot_modify_the_review(setup):
    proposal = revision(setup)
    proposal.request()["body"][-1]["value"] = "unreviewed:latest"
    assert proposal.request()["body"][-1]["value"] == setup["image"]


@pytest.mark.parametrize("field", ["image", "patch", "before", "expected"])
def test_mutating_reviewed_data_refuses(setup, field):
    proposal = revision(setup)
    if field == "image":
        proposal.image = setup["plan"].image
    elif field == "patch":
        proposal._patch[-1]["value"] = "unreviewed:latest"
    elif field == "before":
        proposal.before["metadata"]["uid"] = str(uuid4())
    else:
        proposal.expected["definition_sha256"] = "0" * 64
    with pytest.raises(Rejected, match="review_changed"):
        proposal.request()


def test_changed_original_journal_invalidates_review(setup):
    proposal = revision(setup)
    setup["journal"].observe("pod", setup["pod"])
    with pytest.raises(Rejected, match="review_changed"):
        proposal.request()


def test_unknown_original_creation_cannot_be_adopted_from_a_readback(setup):
    journal = setup["journal"]
    record = journal._read()
    record["slots"]["pod"]["acknowledged"] = None
    journal._save(record)
    with pytest.raises(Rejected, match="acknowledged_unstarted_creation"):
        revision(setup)


def test_prepared_secret_refuses_a_later_image_review(setup):
    journal = setup["journal"]
    journal._prepare("secret", {"simulated": "private configuration"})
    with pytest.raises(Rejected, match="acknowledged_unstarted_creation"):
        revision(setup)


@pytest.mark.parametrize("value", [True, 2, " ", "x" * 129])
def test_updated_resource_version_is_an_opaque_bounded_string(setup, value):
    proposal = revision(setup)
    observations = updated(setup)
    observations["pod"]["metadata"]["resourceVersion"] = value
    with pytest.raises(Rejected, match="resource_version"):
        proposal.inspect_updated(**observations)
