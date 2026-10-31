# ruff: noqa: F401, F811
"""Actual private creation/update records; retained and fresh objects simulated."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace

import httpx
import pytest
from test_holder_image_update import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    creation_case,
    issuer_case,
    pod_case,
    policy_case,
    present,
    publication_case,
    remote_case,
    revision_case,
    send,
    updated,
)
from test_holder_image_update import setup as update_case
from test_writer_pod import endpoint
from test_writer_probe_credentials import ORIGINAL_CLIENT

from platform_core.deletion_inventory import checksum
from platform_core.holder_creation import HolderCreationJournal
from platform_core.holder_image_revision import HolderImageRevision
from platform_core.holder_image_update import HolderImageUpdateJournal
from platform_core.holder_startup_selection import UpdatedHolderSelection
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import PodStdioHoldingReader


@pytest.fixture
def setup(update_case):
    s = update_case
    with s["update"](create=True) as update:
        send(update)
        update.record_response(200, json.dumps(updated(s)["pod"]).encode())
        update.observe_updated(**updated(s))
        s["delivery"] = update
        yield s


def sources(s, plan):
    observed = updated(s)
    objects = {
        f"/api/v1/namespaces/{plan.namespace}": observed["namespace"],
        f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform": observed["service_account"],
        f"/api/v1/namespaces/{plan.namespace}/pods/{plan.name}": observed["pod"],
    }

    def read(request):
        assert request.method == "GET" and not request.url.query
        return httpx.Response(200, json=deepcopy(objects[request.url.path]))

    holder = PodStdioHoldingReader(
        plan.binding,
        plan.selected,
        ORIGINAL_CLIENT(base_url="https://eks.invalid", transport=httpx.MockTransport(read)),
        plan.catalog.guard,
        clock=plan.catalog.clock,
    )
    return replace(s["source"], runner_holder=holder)


def adopt(s, **changes):
    observations = updated(s)
    observations.update(changes)
    return s["journal"].adopt_image_update(s["delivery"], **observations)


def test_adoption_preserves_old_plan_and_record_until_configuration_is_prepared(setup):
    s = setup
    before = (s["creation_directory"] / "creation.json").read_bytes()
    old = s["plan"]
    new = adopt(s)
    assert new is s["journal"].active_plan() and new is not old
    assert s["journal"].plan is old and old.image != new.image
    assert new.selected["pod"]["uid"] == old.selected["pod"]["uid"]
    assert new.selected["pod"]["definition_sha256"] != old.selected["pod"]["definition_sha256"]
    assert (s["creation_directory"] / "creation.json").read_bytes() == before
    assert s["delivery"].closed
    with pytest.raises(Rejected, match="closed_or_unresolved"):
        s["delivery"]._read()


def test_configuration_binds_new_selection_atomically_and_reopens_without_replay(setup, certificates):
    s = setup
    original_pod = deepcopy(s["journal"]._read()["slots"]["pod"])
    plan = adopt(s)
    body = s["journal"].prepare_secret(sources(s, plan), endpoint(certificates), certificates["ca"])
    record = s["journal"]._read()
    assert record["slots"]["pod"] == original_pod
    proof = record["slots"]["secret"]["holder_update"]
    assert proof["selected"] == plan.selected
    assert record["slots"]["secret"]["body_sha256"] == checksum(body)
    assert all(
        value not in (s["creation_directory"] / "creation.json").read_text()
        for value in body["data"].values()
    )
    s["journal"].close()
    with HolderCreationJournal(s["selection"], s["plan"]) as reopened:
        restored = reopened.active_plan()
        assert restored.image == plan.image and restored.selected == plan.selected
        assert reopened.plan is s["plan"]
        with pytest.raises(Rejected, match="slot_already_retained"):
            reopened.prepare_secret(sources(s, restored), endpoint(certificates), certificates["ca"])
        reopened.dispatch("secret", body)
        reopened.claim_send("secret", body)
        with pytest.raises(Rejected, match="send_already_consumed"):
            reopened.claim_send("secret", body)


def test_original_selection_cannot_configure_an_updated_holder(setup, certificates):
    s = setup
    old_sources = sources(s, s["plan"])
    adopt(s)
    with pytest.raises(Rejected, match="original_operator_selection"):
        s["journal"].prepare_secret(old_sources, endpoint(certificates), certificates["ca"])
    assert s["journal"]._read()["slots"]["secret"] is None


def test_retained_update_prevents_old_plan_fallback_before_adoption(setup):
    with pytest.raises(Rejected, match="verified_update_selection_required"):
        setup["journal"].active_plan()


@pytest.mark.parametrize("mode", ["lost_reply", "no_observation", "unverified_observation"])
def test_incomplete_delivery_cannot_be_adopted(update_case, mode):
    s = update_case
    with s["update"](create=True) as update:
        send(update)
        if mode != "lost_reply":
            update.record_response(200, json.dumps(updated(s)["pod"]).encode())
        if mode == "unverified_observation":
            # A matching read after a lost reply remains explicitly unverified.
            record = update._read()
            record["returned"] = None
            update._save(record)
            update.observe_updated(**updated(s))
        with pytest.raises(Rejected, match="verified_delivery_required"):
            s["journal"].adopt_image_update(update, **updated(s))


@pytest.mark.parametrize("mode", ["started", "versioned_identity", "secret"])
def test_fresh_observations_must_still_show_original_unstarted_identity(setup, mode):
    s = setup
    observations = updated(s)
    if mode == "started":
        observations["pod"]["status"]["phase"] = "Running"
    elif mode == "secret":
        observations["secret"] = {"kind": "Secret"}
    else:
        observations["service_account"]["metadata"]["uid"] = "11111111-1111-4111-8111-111111111111"
    with pytest.raises(Rejected):
        adopt(s, **observations)
    assert s["journal"]._holder_selection is None and not s["delivery"].closed


@pytest.mark.parametrize("mode", ["plan", "record", "removed", "update_file"])
def test_changed_retained_selection_refuses_before_secret_dispatch(setup, mode):
    s = setup
    plan = adopt(s)
    if mode == "plan":
        plan.image = s["plan"].image
    elif mode == "record":
        s["journal"]._holder_selection.record["selected"]["pod"]["definition_sha256"] = "0" * 64
    elif mode == "removed":
        s["journal"]._holder_selection = None
    else:
        path = s["update_directory"] / "update.json"
        raw = path.read_bytes()
        path.unlink()
        path.write_bytes(raw)
        path.chmod(0o600)
    with pytest.raises(Rejected):
        s["journal"].active_plan()


def test_observing_original_pod_cannot_silently_change_creation_history_after_adoption(setup):
    s = setup
    adopt(s)
    s["journal"].observe("pod", s["pod"])
    with pytest.raises(Rejected, match="original_scope"):
        s["journal"].active_plan()


def test_a_second_adoption_is_refused(setup):
    s = setup
    adopt(s)
    with pytest.raises(Rejected, match="selection_already_retained"):
        adopt(s)


def test_malformed_retained_proof_cannot_restore_a_selection(setup):
    s = setup
    adopt(s)
    proof = deepcopy(s["journal"]._holder_selection.record)
    proof["review"]["patch"][-1]["value"] = "unreviewed:latest"
    with pytest.raises(Rejected):
        UpdatedHolderSelection(s["journal"], proof)


@pytest.mark.parametrize(
    "mode",
    [
        "unsent",
        "partial",
        "started",
        "old_version",
        "wrong_uid",
        "unverified_read",
        "wrong_patch",
        "wrong_scope",
    ],
)
def test_restoration_checks_delivery_semantics_even_with_a_supplied_matching_file_hash(setup, mode):
    s = setup
    adopt(s)
    proof = deepcopy(s["journal"]._holder_selection.record)
    path = s["update_directory"] / "update.json"
    record = json.loads(path.read_bytes())
    if mode == "unsent":
        record["dispatched"] = False
    elif mode == "partial":
        record["returned"]["body_complete"] = False
    elif mode == "started":
        record["returned"]["never_started"] = False
    elif mode == "old_version":
        record["returned"]["resource_version"] = "1"
    elif mode == "wrong_uid":
        record["returned"]["pod"]["uid"] = "11111111-1111-4111-8111-111111111111"
    elif mode == "unverified_read":
        record["observation"]["update_delivery_verified"] = False
    elif mode == "wrong_patch":
        record["request"]["body"][-1]["value"] = "unreviewed:latest"
    else:
        record["revision_scope_sha256"] = "0" * 64
    durable_save(path, record)
    proof["update_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(Rejected):
        UpdatedHolderSelection(s["journal"], proof)


def test_oversized_retained_review_is_refused_before_replacing_creation_bytes(update_case, certificates):
    s = update_case
    observations = deepcopy(s["observations"])
    observations["pod"]["metadata"]["managedFields"] = [{"bounded_test_padding": "x" * 70000}]
    proposal = HolderImageRevision(s["journal"], s["image"], **observations)
    before = (s["creation_directory"] / "creation.json").read_bytes()
    with HolderImageUpdateJournal(proposal, create=True) as update:
        send(update)
        update.record_response(200, json.dumps(updated(s)["pod"]).encode())
        update.observe_updated(**updated(s))
        plan = s["journal"].adopt_image_update(update, **updated(s))
        with pytest.raises(Rejected, match="record_limit"):
            s["journal"].prepare_secret(sources(s, plan), endpoint(certificates), certificates["ca"])
    assert (s["creation_directory"] / "creation.json").read_bytes() == before
    assert s["journal"]._read()["slots"]["secret"] is None
