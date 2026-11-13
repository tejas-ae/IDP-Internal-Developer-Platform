# ruff: noqa: F401, F811
"""Real private journals/locks; original catalog and holder identities simulated."""

import json
import os
import threading
from copy import deepcopy
from uuid import uuid4

import pytest
from test_writer_operator import present
from test_writer_pod import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    endpoint,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_pod import setup as pod_case

from platform_core import holder_creation as creation
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected


@pytest.fixture
def setup(pod_case):
    s = pod_case
    directory = s["selection"].root / ".local/cloud/holder-creations" / checksum(s["plan"].binding)
    directory.mkdir(parents=True, mode=0o700)
    s.update(
        creation_directory=directory,
        creation=lambda **kw: creation.HolderCreationJournal(s["selection"], s["plan"], **kw),
    )
    return s


def record(s):
    return json.loads((s["creation_directory"] / "creation.json").read_text())


def test_lost_reply_and_later_absence_never_authorize_a_resend(setup):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        observed = journal.observe("pod", s["pod"])
        assert observed == dict(
            present=True, returned_uid_matches=None, acknowledged=False, resend_permitted=False
        )
    with s["creation"]() as reopened:
        with pytest.raises(Rejected, match="no_resend"):
            reopened.dispatch("pod", body)
        assert reopened.observe("pod", None)["acknowledged"] is False
        with pytest.raises(Rejected, match="already_retained"):
            reopened.prepare_pod()
    assert record(s)["slots"]["pod"]["acknowledged"] is None
    assert record(s)["slots"]["pod"]["dispatched"] is True


def test_recorded_returned_uid_stays_original_when_a_same_name_object_is_replaced(setup):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        journal.claim_send("pod", body)
        pin = journal.acknowledge("pod", body, s["pod"])
        assert journal.observe("pod", s["pod"])["returned_uid_matches"] is True
        changed = deepcopy(s["pod"])
        changed["metadata"]["uid"] = str(uuid4())
        assert journal.observe("pod", changed)["returned_uid_matches"] is False
        assert record(s)["slots"]["pod"]["acknowledged"] == pin
    assert not s["b"]["p_api"].writes and not s["b"]["r_api"].writes


def test_secret_configuration_is_hashed_privately_after_the_acknowledged_pod(setup, certificates):
    s = setup
    with s["creation"](create=True) as journal:
        pod = journal.prepare_pod()
        journal.dispatch("pod", pod)
        journal.claim_send("pod", pod)
        journal.acknowledge("pod", pod, s["pod"])
        sources = s["sources"]()
        secret = journal.prepare_secret(sources, endpoint(certificates), certificates["ca"])
        journal.dispatch("secret", secret)
        returned = deepcopy(secret)
        returned["metadata"].update(uid=str(uuid4()), resourceVersion="2")
        journal.claim_send("secret", secret)
        journal.acknowledge("secret", secret, returned)
        assert journal.observe("secret", returned)["returned_uid_matches"] is True
        raw = (s["creation_directory"] / "creation.json").read_text()
        assert all(v not in raw for v in secret["data"].values())
        assert "profile.json" not in raw and "ca.pem" not in raw
    assert all((p.stat().st_mode & 0o777) == 0o600 for p in s["creation_directory"].iterdir())


def test_secret_refuses_a_selected_pod_without_the_original_create_ack(setup, certificates):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        sources = s["sources"]()
        with pytest.raises(Rejected, match="original_pod_selection"):
            journal.prepare_secret(sources, endpoint(certificates), certificates["ca"])


def test_secret_refuses_a_different_uid_even_when_its_manifest_is_the_same(setup, certificates):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        other = deepcopy(s["pod"])
        other["metadata"]["uid"] = str(uuid4())
        journal.claim_send("pod", body)
        journal.acknowledge("pod", body, other)
        sources = s["sources"]()
        with pytest.raises(Rejected, match="original_pod_selection"):
            journal.prepare_secret(sources, endpoint(certificates), certificates["ca"])


def test_changed_request_bytes_cannot_consume_the_prepared_slot(setup):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        body["spec"]["containers"][0]["image"] = "unreviewed:latest"
        with pytest.raises(Rejected, match="no_resend_or_changed_body"):
            journal.dispatch("pod", body)
        assert record(s)["slots"]["pod"]["dispatched"] is False


def test_returned_identity_cannot_appear_before_dispatch(setup):
    with setup["creation"](create=True) as journal:
        body = journal.prepare_pod()
        with pytest.raises(Rejected, match="original_dispatch"):
            journal.acknowledge("pod", body, setup["pod"])


@pytest.mark.parametrize("fault", ["uid", "annotation", "kind"])
def test_wrong_create_response_does_not_become_an_acknowledged_identity(setup, fault):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        returned = deepcopy(s["pod"])
        if fault == "uid":
            returned["metadata"]["uid"] = "not-a-uid"
        elif fault == "annotation":
            returned["metadata"]["annotations"] = {}
        else:
            returned["kind"] = "Secret"
        with pytest.raises((Rejected, KeyError)):
            journal.claim_send("pod", body)
            journal.acknowledge("pod", body, returned)
        assert record(s)["slots"]["pod"]["acknowledged"] is None


def test_second_operator_cannot_open_or_replace_the_original_history(setup):
    with setup["creation"](create=True) as original:
        second = setup["creation"]()
        with pytest.raises(Rejected, match="busy"):
            second.__enter__()
        assert second.closed and second.fd is None
        original.prepare_pod()
    with pytest.raises(Rejected, match="original_inventory"):
        setup["creation"](create=True).__enter__()


def test_missing_history_cannot_be_recreated_or_silently_completed(setup):
    with setup["creation"](create=True):
        pass
    (setup["creation_directory"] / "creation.json").unlink()
    with pytest.raises(Rejected, match="original_inventory"):
        setup["creation"]().__enter__()
    with pytest.raises(Rejected, match="original_inventory"):
        setup["creation"](create=True).__enter__()


def test_unknown_file_and_identical_replacement_refuse_before_dispatch(setup):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        unexpected = s["creation_directory"] / "unexpected.json"
        unexpected.write_text("{}")
        with pytest.raises(Rejected, match="original_inventory"):
            journal.dispatch("pod", body)
        unexpected.unlink()
        path = s["creation_directory"] / "creation.json"
        replacement = path.with_suffix(".replacement")
        replacement.write_bytes(path.read_bytes())
        replacement.chmod(0o600)
        os.replace(replacement, path)
        with pytest.raises(Rejected, match="file_changed"):
            journal.dispatch("pod", body)


def test_lost_local_save_reply_retains_dispatch_and_refuses_after_reopen(setup, monkeypatch):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        original = creation.durable_save

        def uncertain(path, value):
            original(path, value)
            raise OSError("simulated lost fsync acknowledgement")

        with monkeypatch.context() as patch:
            patch.setattr(creation, "durable_save", uncertain)
            with pytest.raises(OSError):
                journal.dispatch("pod", body)
        assert journal.poisoned
    with s["creation"]() as reopened:
        with pytest.raises(Rejected, match="no_resend"):
            reopened.dispatch("pod", body)


def test_overlapping_dispatches_cannot_both_consume_one_slot(setup, monkeypatch):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        entered = threading.Event()
        release = threading.Event()
        errors = []
        original = journal._save

        def pause(value):
            entered.set()
            assert release.wait(2)
            return original(value)

        monkeypatch.setattr(journal, "_save", pause)

        def dispatch():
            try:
                journal.dispatch("pod", body)
            except BaseException as error:
                errors.append(error)

        thread = threading.Thread(target=dispatch)
        thread.start()
        assert entered.wait(2)
        try:
            with pytest.raises(Rejected, match="busy"):
                journal.dispatch("pod", body)
        finally:
            release.set()
            thread.join(2)
        assert not thread.is_alive() and not errors
        assert record(s)["slots"]["pod"]["dispatched"] is True


def test_action_loss_stops_before_creating_any_local_history(setup):
    s = setup
    journal = s["creation"](create=True)
    present({"value": s["value"]})
    with pytest.raises(Rejected):
        journal.__enter__()
    assert journal.closed and list(s["creation_directory"].iterdir()) == []


@pytest.mark.parametrize("change", ["missing", "wrong", "extra", "topology"])
def test_creation_ack_requires_only_the_exact_create_time_provider_labels(setup, change):
    s = setup
    with s["creation"](create=True) as journal:
        body = journal.prepare_pod()
        journal.dispatch("pod", body)
        journal.claim_send("pod", body)
        returned = deepcopy(s["pod"])
        labels = returned["metadata"]["labels"]
        if change == "missing":
            labels.pop("eks.amazonaws.com/pod-identity")
        elif change == "wrong":
            labels["eks.amazonaws.com/pod-identity"] = "disabled"
        elif change == "extra":
            labels["other"] = "value"
        else:
            labels["topology.kubernetes.io/zone"] = "us-east-1a"
        with pytest.raises(Rejected, match="response_metadata"):
            journal.acknowledge("pod", body, returned)
        assert record(s)["slots"]["pod"]["acknowledged"] is None


def test_record_and_plan_read_is_fresh_and_returns_no_mutation_capability(setup, monkeypatch):
    s = setup
    with s["creation"](create=True) as creation:
        original, reads = creation._read, []

        def checked():
            reads.append(True)
            return original()

        monkeypatch.setattr(creation, "_read", checked)
        record, plan = creation.read_selected_plan()
        assert plan is s["plan"] and len(reads) == 1
        record["slots"]["secret"] = {"invented": True}
        fresh, same_plan = creation.read_selected_plan()
        assert fresh["slots"]["secret"] is None and same_plan is plan and len(reads) == 2
        assert creation.active_plan() is plan and len(reads) == 3
