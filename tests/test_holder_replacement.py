# ruff: noqa: F401, F811
"""Actual child files/locks, with simulated terminal native observations only."""

from copy import deepcopy
from datetime import timedelta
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
    endpoint,
    issuer_case,
    pod_case,
    policy_case,
    present,
    publication_case,
    remote_case,
)
from test_holder_creation import setup as creation_case

from platform_core.deletion_inventory import checksum
from platform_core.holder_creation import HolderCreationJournal, HolderReplacementReview
from platform_core.runner_contract import Rejected
from platform_core.writer_pod import RunnerHolderPod


def test_seven_real_creation_journals_share_parent_validation_without_replaying_history(
    failed_parent, certificates, monkeypatch
):
    from collections import Counter
    from contextlib import ExitStack
    from dataclasses import replace

    import httpx
    from test_writer_probe_credentials import ORIGINAL_CLIENT

    from platform_core.deletion_inventory import object_pin
    from platform_core.writer_attach import PodStdioHoldingReader
    from platform_core.writer_custody_walk import custody_check
    from platform_core.writer_preparation_continuation import OriginalPreparationContinuation

    s = failed_parent
    parent, pod, secret = s["parent"], s["failed_pod"], s["acknowledged_secret"]
    objects, original_sources = s["s"]["objects"], s["source"]
    calls = Counter()
    guard_body = HolderCreationJournal._guard.__wrapped__
    review_body = HolderReplacementReview.current.__wrapped__

    def counted_guard(owner):
        calls[owner.directory] += 1
        return guard_body(owner)

    monkeypatch.setattr(HolderCreationJournal, "_guard", custody_check(counted_guard))
    with ExitStack() as stack:
        for depth in range(7):
            held = parent
            cap = object.__new__(OriginalPreparationContinuation)
            cap.scope = checksum({"parent": held.scope, "depth": depth})

            def match(selection, catalog, binding, held=held):
                assert (
                    selection is held.selection and catalog is held.plan.catalog and binding == held.binding
                )
                held._read()

            cap.match = match
            cap.unprogressed = lambda held=held: held._read()
            review = HolderReplacementReview(parent, pod, secret, writer_preparation=cap)
            child_plan = RunnerHolderPod(parent.plan.catalog, parent.plan.image)
            child = HolderCreationJournal(parent.selection, child_plan, replacement=review, create=True)
            child.directory.mkdir(parents=True, mode=0o700)
            stack.enter_context(child)
            body = child.prepare_pod()
            child.dispatch("pod", body)
            child.claim_send("pod", body)
            next_pod = deepcopy(s["pod"])
            next_pod["metadata"]["uid"] = str(uuid4())
            child.acknowledge("pod", body, next_pod)
            selected = child_plan.select(
                objects["namespace"],
                objects["service_account"],
                next_pod,
                parent.plan.selected["context"]["issuer"],
                reviewed_pod_pin=object_pin(next_pod, "Pod", child_plan.name, child_plan.namespace),
            )
            reader = PodStdioHoldingReader(
                child.binding,
                selected,
                ORIGINAL_CLIENT(
                    base_url="https://eks.invalid",
                    transport=httpx.MockTransport(lambda r: pytest.fail("unexpected native read")),
                ),
                child.plan.catalog.guard,
                clock=child.plan.catalog.clock,
            )
            stack.callback(reader.client.close)
            sources = replace(original_sources, runner_holder=reader)
            body = child.prepare_secret(sources, endpoint(certificates), certificates["ca"])
            child.dispatch("secret", body)
            child.claim_send("secret", body)
            secret = deepcopy(body)
            secret["metadata"].update(uid=str(uuid4()), resourceVersion="2")
            child.acknowledge("secret", body, secret)
            pod = deepcopy(next_pod)
            pod["status"] = deepcopy(s["failed_pod"]["status"])
            parent = child
        preserved = {p: (p / "creation.json").read_bytes() for p in calls}
        calls.clear()
        parent._guard()
        assert len(calls) == 8 and set(calls.values()) == {2}
        optimized_checks = sum(calls.values())
        # Reproduce the old branching walk on these same real retained journals.
        with monkeypatch.context() as old:
            old.setattr(HolderCreationJournal, "_guard", counted_guard)
            old.setattr(HolderReplacementReview, "current", review_body)
            calls.clear()
            parent._guard()
            assert sum(calls.values()) == 255 and optimized_checks == 16
        assert all((p / "creation.json").read_bytes() == raw for p, raw in preserved.items())
        root = s["parent"].directory / "creation.json"
        original = root.read_bytes()
        root.write_bytes(original + b" ")
        with pytest.raises(Rejected):
            parent._guard()
        root.write_bytes(original)


@pytest.fixture
def failed_parent(creation_case, certificates):
    s = creation_case
    with s["creation"](create=True) as parent:
        body = parent.prepare_pod()
        parent.dispatch("pod", body)
        parent.claim_send("pod", body)
        parent.acknowledge("pod", body, s["pod"])
        secret = parent.prepare_secret(s["sources"](), endpoint(certificates), certificates["ca"])
        parent.dispatch("secret", secret)
        parent.claim_send("secret", secret)
        returned = deepcopy(secret)
        returned["metadata"].update(uid=str(uuid4()), resourceVersion="2")
        parent.acknowledge("secret", secret, returned)
        pod = deepcopy(s["pod"])
        now = parent.plan.catalog.clock()
        pod["status"] = {
            "phase": "Failed",
            "containerStatuses": [
                {
                    "name": "holder",
                    "restartCount": 0,
                    "state": {
                        "terminated": {
                            "exitCode": 1,
                            "reason": "Error",
                            "startedAt": (now - timedelta(seconds=60)).isoformat(),
                            "finishedAt": now.isoformat(),
                        }
                    },
                }
            ],
        }
        s.update(parent=parent, failed_pod=pod, acknowledged_secret=returned)
        yield s


def replacement(s):
    return HolderReplacementReview(s["parent"], s["failed_pod"], s["acknowledged_secret"])


def child(s, review, **kw):
    plan = RunnerHolderPod(s["parent"].plan.catalog, s["parent"].plan.image)
    return HolderCreationJournal(s["selection"], plan, replacement=review, **kw)


def test_child_has_separate_one_use_history_and_preserves_parent_uid_and_bytes(failed_parent):
    s = failed_parent
    parent = s["parent"]
    original = (parent.directory / "creation.json").read_bytes()
    review = replacement(s)
    result = child(s, review, create=True)
    assert (
        result.directory
        == s["selection"].root
        / ".local/cloud/holder-creation-replacements"
        / checksum(parent.binding)
        / parent.scope
    )
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        body = result.prepare_pod()
        result.dispatch("pod", body)
        result.claim_send("pod", body)
        next_pod = deepcopy(s["pod"])
        next_pod["metadata"]["uid"] = str(uuid4())
        acknowledged = result.acknowledge("pod", body, next_pod)
        assert acknowledged["uid"] != parent._read()["slots"]["pod"]["acknowledged"]["uid"]
        assert result._read()["slots"]["secret"] is None
    assert (parent.directory / "creation.json").read_bytes() == original
    with pytest.raises(Rejected, match="inventory"):
        with child(s, review, create=True):
            pytest.fail("consumed child must not be cleared")
    with child(s, review) as reopened:
        assert reopened._read()["slots"]["pod"]["acknowledged"] == acknowledged
        assert reopened._read()["slots"]["secret"] is None
    assert (parent.directory / "creation.json").read_bytes() == original


def test_deterministic_review_cannot_mint_an_alternate_path_for_the_same_attempt(failed_parent):
    s = failed_parent
    first, again = replacement(s), replacement(s)
    assert first.scope == again.scope and child(s, first).directory == child(s, again).directory


def test_changed_review_cannot_evade_an_existing_child_claim(failed_parent):
    s = failed_parent
    first = replacement(s)
    result = child(s, first, create=True)
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        result.prepare_pod()
    record = s["parent"]._read()
    record["slots"]["secret"]["last_observation"] = {"present": False, "pin": None}
    s["parent"]._save(record)
    changed = replacement(s)
    assert changed.scope != first.scope and child(s, changed).directory == result.directory
    with pytest.raises(Rejected, match="inventory"):
        with child(s, changed, create=True):
            pytest.fail("another review cannot mint a new child for the same parent")
    with pytest.raises(Rejected):
        with child(s, changed):
            pytest.fail("another review cannot adopt retained child bytes")


@pytest.mark.parametrize(
    "fault",
    [
        "pod_uid",
        "secret_uid",
        "mutable_secret",
        "running",
        "pending",
        "restart",
        "boolean_restart",
        "last_state",
        "successful_exit",
        "future_finish",
        "operator_history",
    ],
)
def test_unreviewed_or_progressed_parent_refuses_a_successor(failed_parent, fault):
    s = failed_parent
    pod, secret = deepcopy(s["failed_pod"]), deepcopy(s["acknowledged_secret"])
    status = pod["status"]["containerStatuses"][0]
    if fault == "pod_uid":
        pod["metadata"]["uid"] = str(uuid4())
    elif fault == "secret_uid":
        secret["metadata"]["uid"] = str(uuid4())
    elif fault == "mutable_secret":
        secret["immutable"] = False
    elif fault in {"running", "pending"}:
        pod["status"]["phase"] = fault.title()
    elif fault == "restart":
        status["restartCount"] = 1
    elif fault == "boolean_restart":
        status["restartCount"] = False
    elif fault == "last_state":
        status["lastState"] = {"terminated": {"exitCode": 1}}
    elif fault == "successful_exit":
        status["state"]["terminated"]["exitCode"] = 0
    elif fault == "future_finish":
        status["state"]["terminated"]["finishedAt"] = (
            s["parent"].plan.catalog.clock() + timedelta(seconds=1)
        ).isoformat()
    else:
        directory = s["selection"].root / ".local/cloud/writer-actions" / checksum(s["parent"].binding)
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        (directory / "acquisitions.json").write_text("retained-progress")
    with pytest.raises(Rejected):
        HolderReplacementReview(s["parent"], pod, secret)


def test_review_and_child_refuse_after_parent_lock_is_closed(failed_parent):
    s = failed_parent
    review = replacement(s)
    s["parent"].close()
    with pytest.raises(Rejected):
        review.current()
    with pytest.raises(Rejected):
        child(s, review)


def test_progress_after_review_stops_child_before_dispatch(failed_parent):
    s = failed_parent
    review = replacement(s)
    result = child(s, review, create=True)
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        retained = (result.directory / "creation.json").read_bytes()
        directory = s["selection"].root / ".local/cloud/writer-actions" / checksum(s["parent"].binding)
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        (directory / "acquisitions.json").write_text("retained-progress")
        with pytest.raises(Rejected, match="operator_history_progressed"):
            result.prepare_pod()
        assert (result.directory / "creation.json").read_bytes() == retained


@pytest.mark.parametrize("dispatched", [False, True])
def test_progress_stops_the_next_creation_boundary_without_consuming_it(failed_parent, dispatched):
    s = failed_parent
    review = replacement(s)
    result = child(s, review, create=True)
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        body = result.prepare_pod()
        if dispatched:
            result.dispatch("pod", body)
        retained = (result.directory / "creation.json").read_bytes()
        directory = s["selection"].root / ".local/cloud/writer-actions" / checksum(s["parent"].binding)
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        (directory / "acquisitions.json").write_text("retained-progress")
        boundary = result.claim_send if dispatched else result.dispatch
        with pytest.raises(Rejected, match="operator_history_progressed"):
            boundary("pod", body)
        assert (result.directory / "creation.json").read_bytes() == retained
        assert result._read()["slots"]["pod"]["send_claimed"] is False


def test_retained_reads_continue_after_writer_progress_but_new_creation_still_refuses(failed_parent):
    s = failed_parent
    review = replacement(s)
    result = child(s, review, create=True)
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        body = result.prepare_pod()
        result.dispatch("pod", body)
        result.claim_send("pod", body)
        pod = deepcopy(s["pod"])
        pod["metadata"]["uid"] = str(uuid4())
        acknowledged = result.acknowledge("pod", body, pod)
        retained = (result.directory / "creation.json").read_bytes()
        directory = s["selection"].root / ".local/cloud/writer-actions" / checksum(s["parent"].binding)
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        (directory / "acquisitions.json").write_text("retained-progress")
        # Native client's identity checks call these existing-history guards
        # during authentication; they must not erase acknowledged history.
        review.current()
        result._guard()
        assert result._read()["slots"]["pod"]["acknowledged"] == acknowledged
        with pytest.raises(Rejected, match="operator_history_progressed"):
            result.prepare_secret(None, None, None)
        assert (result.directory / "creation.json").read_bytes() == retained
    with child(s, review) as existing:
        assert existing._read()["slots"]["pod"]["acknowledged"] == acknowledged
    with pytest.raises(Rejected, match="operator_history_progressed"):
        replacement(s)
    with pytest.raises(Rejected, match="operator_history_progressed"):
        child(s, review, create=True)


def test_replacing_or_removing_child_review_is_not_an_implicit_legacy_fallback(failed_parent):
    s = failed_parent
    review = replacement(s)
    result = child(s, review, create=True)
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        result.replacement = None
        with pytest.raises(Rejected, match="replacement_changed"):
            result.prepare_pod()


def test_parent_record_change_stops_child_without_overwriting_either_history(failed_parent):
    s = failed_parent
    review = replacement(s)
    result = child(s, review, create=True)
    result.directory.mkdir(parents=True, mode=0o700)
    with result:
        retained = (result.directory / "creation.json").read_bytes()
        record = s["parent"]._read()
        record["slots"]["secret"]["last_observation"] = {"present": False, "pin": None}
        s["parent"]._save(record)
        with pytest.raises(Rejected, match="parent_changed"):
            result.prepare_pod()
        assert (result.directory / "creation.json").read_bytes() == retained


def test_present_native_secret_cannot_resolve_an_unknown_parent_send(failed_parent):
    s = failed_parent
    record = s["parent"]._read()
    record["slots"]["secret"]["acknowledged"] = None
    s["parent"]._save(record)
    with pytest.raises(Rejected, match="acknowledged_parent_required"):
        replacement(s)


def test_replacement_cannot_change_image_without_a_separate_contract(failed_parent):
    s = failed_parent
    review = replacement(s)
    plan = RunnerHolderPod(s["parent"].plan.catalog, "other.invalid/image@sha256:" + "f" * 64)
    with pytest.raises(Rejected, match="replacement_original_action"):
        HolderCreationJournal(s["selection"], plan, replacement=review)
