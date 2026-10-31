# ruff: noqa: F401, F811
"""Real private update/creation records; all Kubernetes observations simulated."""

import hashlib
import json
import os
from copy import deepcopy
from uuid import uuid4

import pytest
from test_holder_image_revision import (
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
    revision,
    updated,
)
from test_holder_image_revision import setup as revision_case

from platform_core.deletion_inventory import checksum
from platform_core.holder_image_update import HolderImageUpdateJournal
from platform_core.runner_contract import Rejected


@pytest.fixture
def setup(revision_case):
    s = revision_case
    proposal = revision(s)
    s["update_directory"] = (
        s["selection"].root / ".local/cloud/holder-image-updates" / checksum(proposal.binding)
    )
    s["update_directory"].mkdir(parents=True, mode=0o700)
    s["update"] = lambda **kw: HolderImageUpdateJournal(proposal, **kw)
    s["proposal"] = proposal
    return s


def saved(s):
    return json.loads((s["update_directory"] / "update.json").read_bytes())


def send(journal):
    journal.dispatch(journal.request)
    journal.claim_send(journal.request)


def test_one_reply_and_independent_read_prove_delivery_without_startup(setup):
    s = setup
    original = (s["creation_directory"] / "creation.json").read_bytes()
    with s["update"](create=True) as journal:
        send(journal)
        journal.record_response(200, json.dumps(updated(s)["pod"]).encode())
        assert journal._read()["observation"] is None
        observed = journal.observe_updated(**updated(s))
        assert observed["update_delivery_verified"] is True
        assert observed["startup_authorized"] is False
    assert (s["creation_directory"] / "creation.json").read_bytes() == original
    assert s["journal"]._read()["slots"]["secret"] is None
    assert (s["update_directory"] / "update.json").stat().st_mode & 0o777 == 0o600


def test_lost_reply_and_matching_readback_never_authorize_a_resend(setup):
    s = setup
    with s["update"](create=True) as journal:
        send(journal)
    with s["update"]() as reopened:
        observed = reopened.observe_updated(**updated(s))
        assert observed["update_delivery_verified"] is False
        assert observed["startup_authorized"] is False
        with pytest.raises(Rejected, match="no_resend"):
            reopened.dispatch(reopened.request)
        with pytest.raises(Rejected, match="send_already_consumed"):
            reopened.claim_send(reopened.request)
    with pytest.raises(Rejected, match="existing_attempt"):
        with s["update"](create=True):
            pass
    assert saved(s)["returned"] is None


def test_intent_saved_without_send_claim_cannot_be_reissued(setup):
    s = setup
    with s["update"](create=True) as journal:
        journal.dispatch(journal.request)
    with s["update"]() as reopened:
        with pytest.raises(Rejected, match="no_resend"):
            reopened.dispatch(reopened.request)
        assert reopened.observe_updated(**updated(s))["update_delivery_verified"] is False


@pytest.mark.parametrize(
    "mode",
    [
        "wrong_uid",
        "old_image",
        "unchanged_version",
        "conflict",
        "status",
        "invalid_json",
        "partial",
        "running",
        "restart",
        "unscheduled",
        "missing_status",
    ],
)
def test_unusable_response_is_retained_and_cannot_prove_delivery(setup, mode):
    s = setup
    value = updated(s)["pod"]
    status, complete = 200, True
    if mode == "wrong_uid":
        value["metadata"]["uid"] = str(uuid4())
    if mode == "old_image":
        value["spec"]["containers"][0]["image"] = s["plan"].image
    if mode == "unchanged_version":
        value["metadata"]["resourceVersion"] = "1"
    if mode == "conflict":
        status = 409
    if mode == "status":
        value = {"kind": "Status", "message": "private diagnostic"}
    if mode == "running":
        value["status"]["phase"] = "Running"
    if mode == "restart":
        value["status"]["containerStatuses"] = [
            {"name": "holder", "restartCount": 1, "ready": False, "state": {"waiting": {}}}
        ]
    if mode == "unscheduled":
        value["status"]["conditions"] = []
    if mode == "missing_status":
        value.pop("status")
    raw = b"not JSON: private diagnostic" if mode == "invalid_json" else json.dumps(value).encode()
    if mode == "partial":
        complete = False
    with s["update"](create=True) as journal:
        send(journal)
        journal.record_response(status, raw, complete=complete)
        assert journal.observe_updated(**updated(s))["update_delivery_verified"] is False
        with pytest.raises(Rejected, match="already_retained"):
            journal.record_response(status, raw, complete=complete)
    record = saved(s)
    assert record["returned"]["body_sha256"] == hashlib.sha256(raw).hexdigest()
    assert record["returned"]["body_complete"] is complete
    assert "private diagnostic" not in (s["update_directory"] / "update.json").read_text()


def test_returned_result_is_saved_before_a_later_original_guard_refuses(setup, monkeypatch):
    s = setup
    with s["update"](create=True) as journal:
        send(journal)

        def stale():
            raise Rejected("simulated_later_catalog_refusal")

        monkeypatch.setattr(s["proposal"], "_current", stale)
        with pytest.raises(Rejected, match="later_catalog_refusal"):
            journal.record_response(200, json.dumps(updated(s)["pod"]).encode())
    assert saved(s)["returned"]["pod"] == s["proposal"].expected
    assert saved(s)["observation"] is None


def test_response_cannot_be_recorded_before_sole_send_is_claimed(setup):
    with setup["update"](create=True) as journal:
        journal.dispatch(journal.request)
        with pytest.raises(Rejected, match="unsent"):
            journal.record_response(200, b"{}")


def test_changed_request_cannot_consume_intent_or_send_slot(setup):
    with setup["update"](create=True) as journal:
        changed = deepcopy(journal.request)
        changed["body"][-1]["value"] = "unreviewed:latest"
        with pytest.raises(Rejected, match="changed_request"):
            journal.dispatch(changed)
        assert journal._read()["dispatched"] is False
        journal.dispatch(journal.request)
        with pytest.raises(Rejected, match="already_consumed_or_changed"):
            journal.claim_send(changed)
        assert journal._read()["send_claimed"] is False


@pytest.mark.parametrize("mode", ["permission", "symlink", "hardlink", "replacement", "extra"])
def test_changed_private_record_or_inventory_refuses(setup, mode):
    s = setup
    with s["update"](create=True) as journal:
        path = s["update_directory"] / "update.json"
        if mode == "permission":
            path.chmod(0o644)
        elif mode == "symlink":
            other = s["update_directory"].parent / "retained-copy.json"
            path.rename(other)
            path.symlink_to(other)
        elif mode == "hardlink":
            os.link(path, s["update_directory"].parent / "extra-link.json")
        elif mode == "replacement":
            raw = path.read_bytes()
            path.unlink()
            path.write_bytes(raw)
            path.chmod(0o600)
        else:
            (s["update_directory"] / "foreign.json").write_text("{}")
        with pytest.raises(Rejected):
            journal.dispatch(journal.request)


def test_unchanged_record_cannot_be_reopened_with_a_different_review(setup):
    s = setup
    with s["update"](create=True):
        pass
    other = revision(s)
    other.before["metadata"]["resourceVersion"] = "3"
    with pytest.raises(Rejected, match="review_changed"):
        HolderImageUpdateJournal(other)


def test_creation_mutex_serializes_wrappers_in_the_same_process(setup):
    s = setup
    with s["update"](create=True) as journal:
        s["journal"].mutex.acquire()
        try:
            with pytest.raises(Rejected, match="creation_busy"):
                journal.dispatch(journal.request)
        finally:
            s["journal"].mutex.release()
        assert not journal._read()["dispatched"]


def test_original_creation_lock_cannot_be_replaced_or_closed(setup):
    s = setup
    with s["update"](create=True) as journal:
        s["journal"].close()
        with pytest.raises(Rejected, match="original_scope"):
            journal.dispatch(journal.request)
