# ruff: noqa: F401, F811
"""Real parent/child files and original components; external services simulated."""

import hashlib
import json
import os
from copy import deepcopy

import pytest
from test_binding_helper_window import controller as window_controller
from test_holder_creation import setup as creation_case
from test_holder_replacement import failed_parent
from test_stopped_preparation_review import stopped
from test_writer_delivery import recovery_setup, setup
from test_writer_pod import setup as pod_case
from test_writer_probe_credentials import ORIGINAL_CLIENT
from test_writer_resource_reads import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    connected,
    context_case,
    issuer_case,
    model,
    partial,
    policy_case,
    publication_case,
    remote_case,
    wired,
)

from platform_core import writer_bootstrap
from platform_core.deletion_inventory import checksum
from platform_core.holder_creation import HolderCreationJournal, HolderReplacementReview
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_bootstrap import JOURNALS, LOCKS, OriginalWriterOperator
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_preparation_continuation import RECEIPT, OriginalPreparationContinuation
from platform_core.writer_resource_reads import ConnectedWriterResources


@pytest.fixture
def prepared(partial, monkeypatch):
    s, parent_resources, pool, state, directory, hashes = partial
    monkeypatch.setattr(writer_bootstrap, "WriterAcquisitions", WriterAcquisitions)
    resources = ConnectedWriterResources(
        s["identity"],
        s["b"]["catalog"],
        s["tool"],
        hashlib.sha256(s["tool"].read_bytes()).hexdigest(),
        read_pool=pool,
    )
    resources.select()
    template = s["b"]["source"]
    sources = resources.sources(
        template.publisher_holder,
        template.runner_holder,
        template.publications,
        template.jobs,
        template.deployment_selection,
        template.deployment_reader,
    )
    return s, parent_resources, resources, sources, directory, hashes


def contents(path):
    return {p.name: p.read_bytes() for p in path.iterdir()}


def make(prepared, review, *, create=True):
    s, parent, resources, sources, _, _ = prepared
    return OriginalWriterOperator(
        s["b"]["selection"], resources.catalog, sources, create=create, continuation=review
    )


def test_new_coordinator_preserves_parent_and_retains_its_own_complete_inventory(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    before = contents(directory)
    with OriginalPreparationContinuation(parent, hashes) as review:
        assert review.directory == s["b"][
            "selection"
        ].root / ".local/cloud/writer-action-continuations" / checksum(parent.binding)
        assert not review.directory.exists()
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review) as operator:
            assert operator.directory == review.directory
            assert set(contents(operator.directory)) == JOURNALS | LOCKS | {RECEIPT}
            assert operator.acquisitions._load()["slots"] == {}
            assert operator.remote.read()["requests"] == {}
            receipt = json.loads((operator.directory / RECEIPT).read_bytes())
            assert receipt["parent_hashes"] == hashes and receipt["scope_sha256"] == review.scope
            review.current()  # Legitimate child progress cannot revoke parent reads.
            with pytest.raises(Rejected, match="child_claimed"):
                review.unprogressed()
        assert contents(directory) == before
    with pytest.raises(Rejected, match="not_open"):
        review.current()


def test_existing_child_owned_fences_reopen_without_new_create_or_sample_reconstruction(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    before = contents(directory)
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review) as operator:
            resources.bind(operator)
            assert operator.publisher.install("identity") and operator.publisher.install("repository")
            assert operator.runner.install()
        child_before = contents(review.directory)
    with OriginalPreparationContinuation(parent, hashes, create=False) as existing:
        with make(prepared, existing, create=False) as reopened:
            assert reopened.publisher.read()["identity_fence"] is not None
            assert reopened.runner.read()["runner_fence"] is not None
            assert reopened.acquisitions.held == {} and reopened.remote.read()["requests"] == {}
            with pytest.raises(Rejected, match="existing_only"):
                existing.unprogressed()
        assert contents(existing.directory) == child_before
    assert contents(directory) == before
    assert model(s)["writes"] == ["put-role-policy", "set-repository-policy", "put-role-policy"]


def test_default_create_and_reopen_still_refuse_the_original_partial_history(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    before = contents(directory)
    for create in (True, False):
        with pytest.raises(Rejected):
            with OriginalWriterOperator(s["b"]["selection"], resources.catalog, sources, create=create):
                pytest.fail("No implicit continuation is permitted")
        assert contents(directory) == before


@pytest.mark.parametrize("fault", ["unknown", "missing", "changed", "lock_replaced", "mode", "closed"])
def test_parent_change_or_closed_review_stops_an_open_child(prepared, fault):
    s, parent, resources, sources, directory, hashes = prepared
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review) as operator:
            if fault == "unknown":
                (directory / "acquisitions.json").write_text("{}")
            elif fault == "missing":
                (directory / "runner-fence.json").unlink()
            elif fault == "changed":
                p = directory / "publisher-fence.json"
                p.write_bytes(p.read_bytes() + b"\n")
            elif fault == "lock_replaced":
                p = directory / "operator.lock"
                p.rename(directory / "old.lock")
                p.touch(mode=0o600)
                (directory / "old.lock").unlink()
            elif fault == "mode":
                (directory / "operator.lock").chmod(0o644)
            else:
                review.close()
            child_before = contents(operator.directory)
            with pytest.raises(Rejected):
                operator.guard(parent.binding)
            assert contents(operator.directory) == child_before


@pytest.mark.parametrize("fault", ["extra", "missing", "parent", "scope", "future", "schema"])
def test_changed_child_receipt_refuses_use_and_reopen(prepared, fault):
    s, parent, resources, sources, directory, hashes = prepared
    before = contents(directory)
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review) as operator:
            path = operator.directory / RECEIPT
            receipt = json.loads(path.read_bytes())
            if fault == "extra":
                receipt["extra"] = True
            elif fault == "missing":
                del receipt["parent_hashes"]
            elif fault == "parent":
                receipt["parent"] += "/foreign"
            elif fault == "scope":
                receipt["scope_sha256"] = "f" * 64
            elif fault == "schema":
                receipt["schema"] = True
            else:
                receipt["created_at"] = "2999-01-01T00:00:00+00:00"
            path.write_text(json.dumps(receipt))
            with pytest.raises(Rejected):
                operator.guard(parent.binding)
    with pytest.raises(Rejected):
        with OriginalPreparationContinuation(parent, hashes, create=False):
            pytest.fail("A changed receipt cannot authorize existing history")
    assert contents(directory) == before


@pytest.mark.parametrize("failed_fsync", [1, 3])
def test_partial_child_write_is_retained_and_cannot_mint_another_child(prepared, monkeypatch, failed_fsync):
    s, parent, resources, sources, directory, hashes = prepared
    before = contents(directory)
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        calls = []
        original_fsync = writer_bootstrap.os.fsync

        def interrupted(fd):
            calls.append(fd)
            if len(calls) == failed_fsync:
                raise OSError("simulated_uncertain_fsync")
            return original_fsync(fd)

        with monkeypatch.context() as changes:
            changes.setattr(writer_bootstrap.os, "fsync", interrupted)
            with pytest.raises(OSError):
                with make(prepared, review):
                    pytest.fail("Uncertain receipt write must stop")
        assert set(contents(review.directory)) == (set() if failed_fsync == 1 else {"operator.lock", RECEIPT})
        assert review.claim_path.is_file()
        claim_bytes = review.claim_path.read_bytes()
        retained = contents(review.directory)
        with pytest.raises(Rejected):
            with make(prepared, review):
                pytest.fail("No repeat create")
        assert contents(review.directory) == retained
        assert review.claim_path.read_bytes() == claim_bytes
        canonical = review.directory
    with pytest.raises(Rejected):
        with OriginalPreparationContinuation(parent, hashes, create=False):
            pytest.fail("Incomplete reopen")
    another = OriginalPreparationContinuation(parent, hashes)
    assert another.directory == canonical
    with pytest.raises(Rejected):
        with another:
            pytest.fail("Another review cannot mint a retry path")
    assert contents(directory) == before


def test_parent_hash_revision_cannot_change_the_child_location(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review):
            pass
        canonical = review.directory
    path = directory / "runner-fence.json"
    value = json.loads(path.read_bytes())
    value["target"]["selected_at"] = parent.catalog.clock().isoformat()
    value["target_sha256"] = checksum(value["target"])
    path.write_text(json.dumps(value))
    changed = dict(hashes)
    changed[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    other = OriginalPreparationContinuation(parent, changed)
    assert other.directory == canonical and other.scope != review.scope
    with pytest.raises(Rejected, match="child_claimed"):
        with other:
            pytest.fail("A changed review does not permit another child")


def test_missing_child_cannot_erase_the_separate_consumed_claim(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    before = contents(directory)
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review):
            pass
        claim = review.claim_path.read_bytes()
        for path in review.directory.iterdir():
            path.unlink()
        review.directory.rmdir()
    with pytest.raises(Rejected, match="child_claimed"):
        with OriginalPreparationContinuation(parent, hashes):
            pytest.fail("Lost child records cannot become a fresh attempt")
    assert review.claim_path.read_bytes() == claim and contents(directory) == before


@pytest.mark.parametrize("fault", ["scope", "extra", "missing", "memory"])
def test_changed_claim_stops_use_and_refuses_existing_reopen(prepared, fault):
    s, parent, resources, sources, directory, hashes = prepared
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review) as operator:
            if fault == "memory":
                review._claim_value["directory_identity"][1] += 1
            elif fault == "missing":
                review.claim_path.unlink()
            else:
                value = json.loads(review.claim_path.read_bytes())
                if fault == "scope":
                    value["receipt"]["scope_sha256"] = "f" * 64
                else:
                    value["extra"] = True
                review.claim_path.write_text(json.dumps(value))
            with pytest.raises((Rejected, FileNotFoundError)):
                operator.guard(parent.binding)
    if fault != "memory":
        with pytest.raises((Rejected, FileNotFoundError)):
            with OriginalPreparationContinuation(parent, hashes, create=False):
                pytest.fail("A changed or absent claim cannot be adopted")


def test_nested_policy_time_named_field_is_not_ignored_as_an_observation(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        sources.runner_selected["role"]["trust"]["selected_at"] = "different-authority-field"
        with pytest.raises(Rejected, match="original_targets"):
            make(prepared, review)
        assert not any(review.directory.iterdir())


def test_report_dict_or_changed_mode_cannot_stand_in_for_the_concrete_review(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    with pytest.raises(Rejected, match="concrete_continuation"):
        make(prepared, {"reviewed": True})
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.create = False
        with pytest.raises(Rejected, match="scope_changed"):
            review.current()


def test_holder_creation_requires_the_same_concrete_unprogressed_parent_review(prepared, failed_parent):
    s, parent, resources, sources, directory, hashes = prepared
    h = failed_parent
    before = contents(directory)
    with pytest.raises(Rejected, match="operator_history_progressed"):
        HolderReplacementReview(h["parent"], h["failed_pod"], h["acknowledged_secret"])
    with OriginalPreparationContinuation(parent, hashes) as preparation:
        review = HolderReplacementReview(
            h["parent"], h["failed_pod"], h["acknowledged_secret"], writer_preparation=preparation
        )
        plan = RunnerHolderPod(h["parent"].plan.catalog, h["parent"].plan.image)
        child = HolderCreationJournal(h["selection"], plan, create=True, replacement=review)
        child.directory.mkdir(parents=True, mode=0o700)
        with child:
            pod = child.prepare_pod()
            preparation.directory.mkdir(parents=True, mode=0o700)
            (preparation.directory / "operator.lock").touch(mode=0o600)
            review.current()
            assert child._read()["slots"]["pod"]["dispatched"] is False
            with pytest.raises(Rejected, match="child_consumed"):
                child.dispatch("pod", pod)
        assert contents(directory) == before


def test_existing_only_holder_review_preserves_scope_and_never_opens_creation(prepared, failed_parent):
    s, parent, resources, sources, directory, hashes = prepared
    h = failed_parent
    review = HolderReplacementReview(
        h["parent"], h["failed_pod"], h["acknowledged_secret"], existing_only=True
    )
    expected = dict(review.review)
    assert "writer_preparation_scope" not in expected
    assert checksum(expected) == review.scope
    review.current()
    with pytest.raises(Rejected, match="existing_only"):
        review.unprogressed()
    plan = RunnerHolderPod(h["parent"].plan.catalog, h["parent"].plan.image)
    with pytest.raises(Rejected, match="existing_only"):
        HolderCreationJournal(h["selection"], plan, create=True, replacement=review)


@pytest.mark.parametrize("progressed", [False, True])
def test_recovered_delivery_checks_the_concrete_continuation_without_dispatch(
    prepared, recovery_setup, progressed
):
    s, parent, resources, sources, directory, hashes = prepared
    d = recovery_setup
    before = contents(directory)
    with pytest.raises(Rejected, match="operator_history_exists"):
        d["recovery"](create=True).inspect_parents()
    with OriginalPreparationContinuation(parent, hashes) as preparation:
        if progressed:
            preparation.directory.mkdir(parents=True, mode=0o700)
            (preparation.directory / "operator.lock").touch(mode=0o600)
        candidate = d["recovery"](create=True, writer_preparation=preparation)
        if progressed:
            with pytest.raises(Rejected, match="child_consumed"):
                candidate.inspect_parents()
        else:
            report = candidate.inspect_parents()
            assert len(report["parents"]) == 1
            assert candidate.scope["writer_preparation_scope"] == preparation.scope
            assert not (d["recovery_directory"] / "delivery.json").exists()
        assert contents(directory) == before
        assert (d["directory"] / "delivery.json").read_bytes() == d["parent_bytes"]


def test_delivery_creation_steps_refuse_after_child_claim_but_history_stays_readable(
    prepared, recovery_setup
):
    s, parent, resources, sources, directory, hashes = prepared
    d = recovery_setup
    with OriginalPreparationContinuation(parent, hashes) as preparation:
        preparation.directory.mkdir(parents=True, mode=0o700)
        with d["recovery"](create=True, writer_preparation=preparation) as candidate:
            preparation.claim_child()
            before = (candidate.directory / "delivery.json").read_bytes()
            for step in (candidate.prepare_grant, candidate.install_secret, candidate.dispatch):
                with pytest.raises(Rejected, match="child_claimed"):
                    step()
                assert (candidate.directory / "delivery.json").read_bytes() == before
            candidate._source()
            assert candidate._read()["grant"] is None


@pytest.fixture
def unused_child(prepared):
    s, parent, resources, sources, directory, hashes = prepared
    with OriginalPreparationContinuation(parent, hashes) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with make(prepared, review):
            pass
        child = review.directory
        claim = review.claim_path
    return prepared, child, claim


def unused_review(unused_child):
    from platform_core.writer_unused_review import review_unused_child

    prepared, child, claim = unused_child
    return review_unused_child(
        prepared[1],
        prepared[5],
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in child.iterdir()},
        hashlib.sha256(claim.read_bytes()).hexdigest(),
    )


def test_unused_complete_review_is_read_only_and_not_retry_authority(unused_child):
    prepared, child, claim = unused_child
    before, parent_before, claim_before = contents(child), contents(prepared[4]), claim.read_bytes()
    with unused_review(unused_child) as report:
        assert report["local_progress_absent"] is True
        assert report["native_state_verified"] is False
        assert report["remote_credentials_absent_proven"] is False
        assert report["retry_authorized"] is False
    assert contents(child) == before and contents(prepared[4]) == parent_before
    assert claim.read_bytes() == claim_before
    with pytest.raises(Rejected, match="child_claimed"):
        with OriginalPreparationContinuation(prepared[1], prepared[5]):
            pass


@pytest.mark.parametrize(
    "name,key",
    [
        ("acquisitions.json", "slots"),
        ("remote-acquisitions.json", "requests"),
        ("holder-observations.json", "observations"),
        ("publisher-probes.json", "requests"),
    ],
)
def test_unused_review_refuses_even_one_progress_record(unused_child, name, key):
    _, child, _ = unused_child
    path = child / name
    value = json.loads(path.read_bytes())
    value[key] = {"attempt": {"state": "intent"}}
    path.write_text(json.dumps(value))
    with pytest.raises(Rejected, match="progress_or_schema"):
        with unused_review(unused_child):
            pass


@pytest.mark.parametrize("name", ["operator.lock", "acquisitions.lock"])
def test_unused_review_refuses_busy_child_without_modification(unused_child, name):
    import fcntl

    _, child, _ = unused_child
    before = contents(child)
    with (child / name).open("rb") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected, match="busy"):
            with unused_review(unused_child):
                pass
    assert contents(child) == before


@pytest.mark.parametrize("fault", ["replace_file", "change_file", "extra_file", "claim", "permissions"])
def test_unused_review_detects_changes_while_report_is_held(unused_child, fault):
    _, child, claim = unused_child
    with pytest.raises(Rejected):
        with unused_review(unused_child):
            path = child / "acquisitions.json"
            if fault == "replace_file":
                raw = path.read_bytes()
                path.unlink()
                path.write_bytes(raw)
                path.chmod(0o600)
            elif fault == "change_file":
                path.write_bytes(path.read_bytes() + b" ")
            elif fault == "extra_file":
                (child / "unexpected").write_bytes(b"x")
            elif fault == "claim":
                claim.write_bytes(claim.read_bytes() + b" ")
            else:
                path.chmod(0o644)


@pytest.mark.parametrize("name", ["publisher-fence.json", "runner-fence.json"])
def test_unused_review_refuses_policy_intent(unused_child, name):
    _, child, _ = unused_child
    path = child / name
    value = json.loads(path.read_bytes())
    if name == "publisher-fence.json":
        value["component"]["steps"] = {"identity": {"state": "intent"}}
    else:
        value["state"] = "intent"
    path.write_text(json.dumps(value))
    with pytest.raises(Rejected, match="fence_progress"):
        with unused_review(unused_child):
            pass


def successor(unused_child, *, create=True):
    from platform_core.writer_unused_successor import UnusedPreparationSuccessor

    prepared, child, claim = unused_child
    return UnusedPreparationSuccessor(
        prepared[1],
        prepared[5],
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in child.iterdir()},
        hashlib.sha256(claim.read_bytes()).hexdigest(),
        create=create,
    )


def test_unused_successor_initializes_once_preserving_both_parents_and_claim(unused_child):
    prepared, child, claim = unused_child
    old_child, old_root, old_claim = contents(child), contents(prepared[4]), claim.read_bytes()
    with successor(unused_child) as review:
        assert review.directory == prepared[0]["b"][
            "selection"
        ].root / ".local/cloud/writer-unused-successors" / checksum(prepared[1].binding)
        assert not review.directory.exists() and not review.claim_path.exists()
        review.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, review) as operator:
            assert operator.acquisitions._load()["slots"] == {}
            assert operator.remote.read()["requests"] == {}
            assert set(contents(review.directory)) == JOURNALS | LOCKS | {RECEIPT}
        successor_before = contents(review.directory)
    assert (
        contents(child) == old_child and contents(prepared[4]) == old_root and claim.read_bytes() == old_claim
    )
    with pytest.raises(Rejected, match="child_claimed"):
        with successor(unused_child):
            pass
    with successor(unused_child, create=False) as existing:
        with make(prepared, existing, create=False) as operator:
            assert operator.acquisitions.held == {}
        assert contents(existing.directory) == successor_before
    with pytest.raises(Rejected, match="not_open"):
        review.current()


@pytest.mark.parametrize("fault", ["child_hashes", "parent_claim", "directory", "create"])
def test_successor_scope_cannot_change_while_held(unused_child, fault):
    with successor(unused_child) as review:
        if fault == "child_hashes":
            review.child_hashes["acquisitions.json"] = "f" * 64
        elif fault == "parent_claim":
            review.parent_claim_hash = "f" * 64
        elif fault == "directory":
            review.directory = review.directory.with_name("arbitrary-retry")
        else:
            review.create = False
        with pytest.raises(Rejected):
            review.unprogressed()


def test_successor_partial_initialization_consumes_separate_claim(unused_child, monkeypatch):
    prepared, child, claim = unused_child
    before, old_claim = contents(child), claim.read_bytes()

    def fail(*args, **kwargs):
        raise RuntimeError("simulated-probe-initialization-stop")

    monkeypatch.setattr(writer_bootstrap, "EcrProbeJournal", fail)
    with successor(unused_child) as review:
        review.directory.mkdir(mode=0o700, parents=True)
        with pytest.raises(RuntimeError, match="simulated-probe"):
            with make(prepared, review):
                pass
        assert review.claim_path.exists()
    with pytest.raises(Rejected):
        with successor(unused_child):
            pass
    with pytest.raises(Rejected):
        with successor(unused_child, create=False):
            pass
    assert contents(child) == before and claim.read_bytes() == old_claim


def test_successor_fsync_uncertainty_never_releases_a_retry(unused_child, monkeypatch):
    prepared, child, claim = unused_child
    before = contents(child)
    with successor(unused_child) as review:
        review.directory.mkdir(mode=0o700, parents=True)

        def fail(fd):
            raise OSError("simulated-claim-sync-uncertainty")

        with monkeypatch.context() as patch:
            patch.setattr(os, "fsync", fail)
            with pytest.raises(OSError, match="simulated-claim"):
                review.claim_child()
        assert review.claim_path.exists()
    with pytest.raises(Rejected, match="child_claimed"):
        with successor(unused_child):
            pass
    assert contents(child) == before


def test_successor_detects_original_child_changes_during_use(unused_child):
    _, child, _ = unused_child
    with pytest.raises(Rejected):
        with successor(unused_child) as review:
            path = child / "acquisitions.json"
            path.write_bytes(path.read_bytes() + b" ")
            review.unprogressed()


def test_successor_keeps_old_child_locks_held(unused_child):
    import fcntl

    _, child, _ = unused_child
    with successor(unused_child):
        for name in LOCKS:
            with (child / name).open("rb") as handle:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_successor_exposes_only_existing_ancestor_for_helper_history(unused_child):
    prepared, child, claim = unused_child
    with successor(unused_child) as review:
        ancestor = review.retained_preparation
        assert type(ancestor) is OriginalPreparationContinuation
        assert ancestor.create is False and ancestor.directory == child
        assert ancestor.claim_path == claim
        with pytest.raises(Rejected, match="existing_only"):
            ancestor.unprogressed()
    with pytest.raises(Rejected):
        review.retained_preparation


@pytest.mark.parametrize("which", ["current", "ancestor", "foreign", "none"])
def test_historical_delivery_preparation_requires_concrete_current_or_retained_scope(unused_child, which):
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery

    with successor(unused_child) as review:
        delivery = object.__new__(RecoveredPublisherDelivery)
        delivery.writer_preparation = review
        value = {
            "current": review.scope,
            "ancestor": review.retained_preparation.scope,
            "foreign": "f" * 64,
            "none": None,
        }[which]
        if which in {"foreign", "none"}:
            with pytest.raises(Rejected, match="historical_preparation_scope"):
                delivery._historical_preparation_scope(value)
        else:
            delivery._historical_preparation_scope(value)


def test_historical_preparation_cannot_be_inferred_without_capability():
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery

    delivery = object.__new__(RecoveredPublisherDelivery)
    delivery.writer_preparation = None
    with pytest.raises(Rejected, match="historical_preparation_required"):
        delivery._historical_preparation_scope("f" * 64)


@pytest.fixture
def mount_case(unused_child, tmp_path, monkeypatch):
    from platform_core import writer_mount_custody as mount
    from platform_core.writer_attach import _PinnedFile

    prepared, directory, claim = unused_child
    value = json.loads(claim.read_bytes())
    info = directory.stat()
    value["directory_identity"] = [info.st_dev + 1, info.st_ino]
    claim.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")))
    child_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    tools = {}
    for name in ("df", "diskutil"):
        path = tmp_path / (name + "-fixture")
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o700)
        tools[name] = _PinnedFile(path, hashlib.sha256(path.read_bytes()).hexdigest(), executable=True)
    uuid = "12345678-1234-1234-1234-123456789abc"
    calls = []

    def volume(path, selected):
        calls.append(path)
        return uuid

    monkeypatch.setattr(mount, "_tools", lambda hashes: tools)
    monkeypatch.setattr(mount, "_volume_uuid", volume)
    proposal = {
        "schema": 1,
        "binding_sha256": checksum(prepared[1].binding),
        "directory": str(directory),
        "claim_path": str(claim),
        "claim_sha256": hashlib.sha256(claim.read_bytes()).hexdigest(),
        "child_hashes": child_hashes,
        "recorded_identity": value["directory_identity"],
        "reviewed_identity": [info.st_dev, info.st_ino],
        "volume_uuid": uuid,
        "tool_sha256": {k: v.digest for k, v in tools.items()},
        "owner_context": "Mac restarted; folder unchanged",
    }
    path = tmp_path / "mount-review.json"

    def make_review():
        path.write_text(json.dumps(proposal))
        path.chmod(0o600)
        return mount.ReviewedMountCustody(path, hashlib.sha256(path.read_bytes()).hexdigest())

    return unused_child, proposal, make_review, calls


def test_mount_review_reopens_only_existing_parent_without_rewriting_claim(mount_case):
    unused, proposal, review, calls = mount_case
    prepared, child, claim = unused
    before, parent_before, raw = contents(child), contents(prepared[4]), claim.read_bytes()
    with pytest.raises(Rejected, match="claim_directory_changed"):
        with OriginalPreparationContinuation(prepared[1], prepared[5], create=False):
            pass
    selected = review()
    with OriginalPreparationContinuation(
        prepared[1], prepared[5], create=False, mount_review=selected
    ) as old:
        assert old.scope == json.loads(raw)["receipt"]["scope_sha256"]
        for _ in range(3):
            old.current()
        with pytest.raises(Rejected, match="existing_only"):
            old.unprogressed()
    assert calls == [child]
    assert claim.read_bytes() == raw and contents(child) == before and contents(prepared[4]) == parent_before
    with pytest.raises(Rejected, match="existing_only_mount_review"):
        OriginalPreparationContinuation(prepared[1], prepared[5], mount_review=selected)


def test_mount_scope_is_explicit_in_successor_while_ancestor_scope_stays_original(mount_case):
    from platform_core.writer_unused_successor import UnusedPreparationSuccessor

    unused, proposal, make_review, _ = mount_case
    prepared, child, claim = unused
    review = make_review()
    before, raw = contents(child), claim.read_bytes()
    with UnusedPreparationSuccessor(
        prepared[1], prepared[5], proposal["child_hashes"], proposal["claim_sha256"], mount_review=review
    ) as cap:
        assert cap._scope()["parent_mount_custody_scope"] == review.scope
        assert cap.retained_preparation.scope == json.loads(raw)["receipt"]["scope_sha256"]
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap) as operator:
            assert operator.acquisitions._load()["slots"] == {}
    assert claim.read_bytes() == raw and contents(child) == before


@pytest.mark.parametrize(
    "fault",
    [
        "same_device",
        "different_inode",
        "wrong_device",
        "foreign_claim",
        "foreign_binding",
        "unknown_field",
        "missing_file",
        "foreign_hash",
        "missing_context",
        "uuid_shape",
    ],
)
def test_mount_review_refuses_unreviewed_identity_or_inventory(mount_case, fault):
    _, value, make_review, _ = mount_case
    if fault == "same_device":
        value["recorded_identity"][0] = value["reviewed_identity"][0]
    elif fault == "different_inode":
        value["recorded_identity"][1] += 1
    elif fault == "wrong_device":
        value["reviewed_identity"][0] += 100
    elif fault == "foreign_claim":
        value["claim_sha256"] = "f" * 64
    elif fault == "foreign_binding":
        value["binding_sha256"] = "f" * 64
    elif fault == "unknown_field":
        value["allow_any_device"] = True
    elif fault == "missing_file":
        value["child_hashes"].pop("acquisitions.json")
    elif fault == "foreign_hash":
        value["child_hashes"]["acquisitions.json"] = "f" * 64
    elif fault == "missing_context":
        value["owner_context"] = "unknown"
    else:
        value["volume_uuid"] = "unknown"
    with pytest.raises(Rejected):
        make_review()


@pytest.mark.parametrize(
    "fault", ["claim", "child_bytes", "child_replaced", "review_bytes", "extra_file", "permissions"]
)
def test_mount_review_refuses_changes_after_volume_observation(mount_case, fault):
    unused, proposal, make_review, _ = mount_case
    _, child, claim = unused
    review = make_review()
    path = child / "acquisitions.json"
    if fault == "claim":
        claim.write_bytes(claim.read_bytes() + b" ")
    elif fault == "child_bytes":
        path.write_bytes(path.read_bytes() + b" ")
    elif fault == "child_replaced":
        raw = path.read_bytes()
        path.unlink()
        path.write_bytes(raw)
        path.chmod(0o600)
    elif fault == "review_bytes":
        review.proposal.path.write_bytes(review.proposal.path.read_bytes() + b" ")
    elif fault == "extra_file":
        (child / "extra").write_bytes(b"x")
    else:
        path.chmod(0o644)
    with pytest.raises(Rejected):
        review.current()


def test_mount_review_refuses_a_different_observed_volume(mount_case, monkeypatch):
    _, _, make_review, _ = mount_case
    monkeypatch.setattr(
        "platform_core.writer_mount_custody._volume_uuid",
        lambda *args: "ffffffff-ffff-ffff-ffff-ffffffffffff",
    )
    with pytest.raises(Rejected, match="reviewed_volume"):
        make_review()


def test_mount_review_pins_tool_objects_after_observation(mount_case):
    _, _, make_review, _ = mount_case
    review = make_review()
    review.tools["df"] = review.tools["diskutil"]
    with pytest.raises(Rejected, match="tools_changed"):
        review.current()


@pytest.fixture
def partial_successor(unused_child, monkeypatch):
    def stop(*args, **kwargs):
        raise RuntimeError("simulated-probe-initialization-stop")

    with monkeypatch.context() as changes:
        changes.setattr(writer_bootstrap, "EcrProbeJournal", stop)
        with successor(unused_child) as preparation:
            preparation.directory.mkdir(mode=0o700, parents=True)
            with pytest.raises(RuntimeError, match="simulated-probe"):
                with make(unused_child[0], preparation):
                    pytest.fail("Partial successor must never return an operator")
            directory, claim = preparation.directory, preparation.claim_path
    return unused_child, directory, claim


def partial_review(partial_successor, *, hashes=None, claim_hash=None, mount_review=None):
    from platform_core.writer_partial_successor_review import review_partial_successor

    unused, directory, claim = partial_successor
    prepared, child, child_claim = unused
    return review_partial_successor(
        prepared[1],
        prepared[5],
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in child.iterdir()},
        hashlib.sha256(child_claim.read_bytes()).hexdigest(),
        hashes
        if hashes is not None
        else {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()},
        claim_hash if claim_hash is not None else hashlib.sha256(claim.read_bytes()).hexdigest(),
        mount_review=mount_review,
    )


def test_partial_successor_review_preserves_all_ancestors_and_does_not_reopen(partial_successor, monkeypatch):
    unused, directory, claim = partial_successor
    prepared, child, child_claim = unused
    before = [
        contents(prepared[4]),
        contents(child),
        contents(directory),
        child_claim.read_bytes(),
        claim.read_bytes(),
    ]

    def no_native(*args, **kwargs):
        pytest.fail("Read-only local custody must not call cloud readers")

    monkeypatch.setattr(prepared[1], "call", no_native)
    with partial_review(partial_successor) as report:
        assert report["missing_journal"] == "publisher-probes.json"
        assert report["local_progress_absent"] is True
        for key in [
            "native_state_verified",
            "remote_credentials_absent_proven",
            "normal_reopen_supported",
            "retry_authorized",
        ]:
            assert report[key] is False
        assert report["new_journals_created"] == 0
        assert not hasattr(report, "claim_child")
    assert before == [
        contents(prepared[4]),
        contents(child),
        contents(directory),
        child_claim.read_bytes(),
        claim.read_bytes(),
    ]
    assert not (directory / "publisher-probes.json").exists()
    with pytest.raises(Rejected):
        with successor(unused, create=False):
            pytest.fail("Review cannot repair normal reopening")
    with pytest.raises(Rejected):
        with successor(unused):
            pytest.fail("Review cannot clear the consumed claim")


@pytest.mark.parametrize(
    "name,key",
    [
        ("acquisitions.json", "slots"),
        ("remote-acquisitions.json", "requests"),
        ("holder-observations.json", "observations"),
        ("publisher-fence.json", "component"),
        ("runner-fence.json", "state"),
    ],
)
def test_partial_review_rejects_progress_even_with_matching_new_hashes(partial_successor, name, key):
    _, directory, _ = partial_successor
    path = directory / name
    value = json.loads(path.read_bytes())
    if key == "component":
        value[key]["steps"] = {"identity": {"state": "intent"}}
    elif key == "state":
        value[key] = "intent"
    else:
        value[key] = {"record": {}}
    path.write_text(json.dumps(value))
    with pytest.raises(Rejected):
        with partial_review(partial_successor):
            pass


@pytest.mark.parametrize(
    "fault",
    [
        "extra_probe",
        "missing_file",
        "wrong_hash",
        "wrong_claim",
        "claim_scope",
        "claim_directory",
        "receipt_scope",
        "receipt_time",
        "targets",
        "holder_scope",
        "schema_boolean",
        "file_mode",
        "file_hardlink",
        "file_symlink",
        "nonempty_lock",
    ],
)
def test_partial_review_refuses_changed_or_unknown_boundary(partial_successor, fault):
    from datetime import UTC, datetime, timedelta

    _, directory, claim = partial_successor
    hashes = None
    claim_hash = None
    if fault == "extra_probe":
        (directory / "publisher-probes.json").write_text("{}")
    elif fault == "missing_file":
        (directory / "holder-observations.json").unlink()
    elif fault == "wrong_hash":
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
        hashes["acquisitions.json"] = "f" * 64
    elif fault == "wrong_claim":
        claim_hash = "f" * 64
    elif fault in {"claim_scope", "claim_directory"}:
        value = json.loads(claim.read_bytes())
        if fault == "claim_scope":
            value["receipt"]["scope_sha256"] = "f" * 64
        else:
            value["directory_identity"][1] += 1
        claim.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")))
    else:
        path = directory / "acquisitions.json"
        if fault == "file_mode":
            path.chmod(0o644)
        elif fault == "file_hardlink":
            os.link(path, directory.parent / "outside-hardlink")
        elif fault == "file_symlink":
            other = directory.parent / "outside-data"
            path.rename(other)
            path.symlink_to(other)
        elif fault == "nonempty_lock":
            (directory / "operator.lock").write_text("not-empty")
        else:
            path = directory / (RECEIPT if fault.startswith("receipt_") else "acquisitions.json")
            if fault == "holder_scope":
                path = directory / "holder-observations.json"
            value = json.loads(path.read_bytes())
            if fault == "receipt_scope":
                value["scope_sha256"] = "f" * 64
            elif fault == "receipt_time":
                value["created_at"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
            elif fault == "targets":
                value["targets_sha256"] = "f" * 64
            elif fault == "holder_scope":
                value["holder_selection_sha256"] = "f" * 64
            else:
                value["schema"] = True
            path.write_text(json.dumps(value))
    with pytest.raises((Rejected, OSError)):
        with partial_review(partial_successor, hashes=hashes, claim_hash=claim_hash):
            pass


@pytest.mark.parametrize("name", ["operator.lock", "acquisitions.lock"])
def test_partial_review_requires_both_existing_locks(partial_successor, name):
    import fcntl

    _, directory, _ = partial_successor
    with (directory / name).open("rb") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected, match="writer_partial_busy"):
            with partial_review(partial_successor):
                pass


@pytest.mark.parametrize("fault", ["partial", "claim", "ancestor"])
def test_partial_review_rechecks_custody_after_report_is_yielded(partial_successor, fault):
    unused, directory, claim = partial_successor
    with pytest.raises(Rejected):
        with partial_review(partial_successor):
            if fault == "claim":
                value = claim.read_bytes()
                claim.unlink()
                claim.write_bytes(value)
                claim.chmod(0o600)
            elif fault == "ancestor":
                (unused[1] / "acquisitions.json").write_text("{}")
            else:
                (directory / "acquisitions.json").write_text("{}")


def test_partial_review_keeps_ancestor_mount_reconciliation_explicit(mount_case, monkeypatch):
    from platform_core.writer_unused_successor import UnusedPreparationSuccessor

    unused, proposal, make_review, _ = mount_case
    prepared, child, old_claim = unused
    mount = make_review()
    old_bytes = old_claim.read_bytes()

    def stop(*args, **kwargs):
        raise RuntimeError("simulated-probe-initialization-stop")

    with monkeypatch.context() as changes:
        changes.setattr(writer_bootstrap, "EcrProbeJournal", stop)
        with UnusedPreparationSuccessor(
            prepared[1],
            prepared[5],
            proposal["child_hashes"],
            proposal["claim_sha256"],
            mount_review=mount,
        ) as capability:
            capability.directory.mkdir(mode=0o700, parents=True)
            with pytest.raises(RuntimeError, match="simulated-probe"):
                with make(prepared, capability):
                    pass
            partial = unused, capability.directory, capability.claim_path
            scope = capability.scope
    with partial_review(partial, mount_review=mount) as report:
        assert report["historical_scope_sha256"] == scope
        assert report["normal_reopen_supported"] is False
    assert old_claim.read_bytes() == old_bytes
    with pytest.raises(Rejected, match="claim_directory_changed"):
        with partial_review(partial):
            pass


def startup_successor(partial_successor, *, create=True):
    from platform_core.writer_startup_successor import StartupPreparationSuccessor

    unused, partial, partial_claim = partial_successor
    prepared, child, child_claim = unused
    return StartupPreparationSuccessor(
        prepared[1],
        prepared[5],
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in child.iterdir()},
        hashlib.sha256(child_claim.read_bytes()).hexdigest(),
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in partial.iterdir()},
        hashlib.sha256(partial_claim.read_bytes()).hexdigest(),
        create=create,
    )


def test_startup_successor_creates_once_without_repairing_any_ancestor(partial_successor):
    unused, partial, partial_claim = partial_successor
    prepared, child, child_claim = unused
    directories = [prepared[4], child, partial]
    before = [contents(d) for d in directories]
    claims = [child_claim.read_bytes(), partial_claim.read_bytes()]
    with startup_successor(partial_successor) as cap:
        old = cap.retained_preparation
        assert old.create is False
        assert old.scope == json.loads(partial_claim.read_bytes())["receipt"]["scope_sha256"]
        assert (
            old.retained_preparation.scope == json.loads(child_claim.read_bytes())["receipt"]["scope_sha256"]
        )
        assert cap.directory not in directories and cap.scope != old.scope
        assert cap.directory.parent.name == "writer-startup-recoveries"
        for action in [old.unprogressed, old.claim_child, old.__enter__]:
            with pytest.raises(Rejected):
                action()
        with pytest.raises(Rejected):
            with make(prepared, old, create=False):
                pytest.fail("Historical partial view cannot reopen an operator")
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap) as operator:
            assert operator.acquisitions._load()["slots"] == {}
            assert operator.remote.read()["requests"] == {}
        new_directory, new_claim = cap.directory, cap.claim_path
        after = contents(new_directory)
        claim_bytes = new_claim.read_bytes()
    with pytest.raises(Rejected):
        old.current()
    assert [contents(d) for d in directories] == before
    assert [child_claim.read_bytes(), partial_claim.read_bytes()] == claims
    assert not (partial / "publisher-probes.json").exists()
    with pytest.raises(Rejected):
        with startup_successor(partial_successor):
            pytest.fail("A consumed coordinator claim cannot be cleared")
    with startup_successor(partial_successor, create=False) as existing:
        assert existing.directory == new_directory
        with make(prepared, existing, create=False):
            pass
    assert contents(new_directory) == after and new_claim.read_bytes() == claim_bytes


@pytest.mark.parametrize(
    "fault",
    [
        "partial_hashes",
        "partial_claim",
        "child_hashes",
        "directory",
        "create",
        "retained_parent",
        "retained_grandparent",
    ],
)
def test_startup_successor_rejects_scope_change(partial_successor, fault):
    with startup_successor(partial_successor) as cap:
        if fault == "partial_hashes":
            cap.partial_hashes["acquisitions.json"] = "f" * 64
        elif fault == "partial_claim":
            cap.partial_claim_hash = "f" * 64
        elif fault == "child_hashes":
            cap.child_hashes["acquisitions.json"] = "f" * 64
        elif fault == "directory":
            cap.directory = cap.directory.with_name("another-attempt")
        elif fault == "retained_parent":
            cap._retained_preparation = cap.retained_preparation.retained_preparation
        elif fault == "retained_grandparent":
            cap.retained_preparation._retained_preparation = None
        else:
            cap.create = False
        with pytest.raises(Rejected):
            cap.unprogressed()


def test_startup_successor_partial_creation_keeps_every_old_claim_consumed(partial_successor, monkeypatch):
    unused, partial, partial_claim = partial_successor
    prepared = unused[0]
    before = contents(partial), partial_claim.read_bytes()

    def stop(*a, **kw):
        raise RuntimeError("simulated-new-coordinator-stop")

    with monkeypatch.context() as changes:
        changes.setattr(writer_bootstrap, "EcrProbeJournal", stop)
        with startup_successor(partial_successor) as cap:
            cap.directory.mkdir(parents=True, mode=0o700)
            with pytest.raises(RuntimeError, match="new-coordinator-stop"):
                with make(prepared, cap):
                    pass
            assert cap.claim_path.exists()
            assert not (cap.directory / "publisher-probes.json").exists()
    for create in [True, False]:
        with pytest.raises(Rejected):
            with startup_successor(partial_successor, create=create):
                pass
    assert (contents(partial), partial_claim.read_bytes()) == before


def test_startup_successor_claim_sync_failure_never_releases_another_attempt(partial_successor, monkeypatch):
    def fail_sync(*args):
        raise OSError("simulated-claim-sync-failure")

    with startup_successor(partial_successor) as cap:
        cap.directory.mkdir(parents=True, mode=0o700)
        with monkeypatch.context() as changes:
            changes.setattr(os, "fsync", fail_sync)
            with pytest.raises(OSError, match="claim-sync"):
                with make(partial_successor[0][0], cap):
                    pass
        assert cap.claim_path.exists()
        assert not any(cap.directory.iterdir())
    with pytest.raises(Rejected):
        with startup_successor(partial_successor):
            pass


@pytest.mark.parametrize("which", ["root", "complete_child", "partial_child"])
@pytest.mark.parametrize("name", ["operator.lock", "acquisitions.lock"])
def test_startup_successor_holds_all_six_ancestor_locks(partial_successor, which, name):
    import fcntl

    unused, partial, _ = partial_successor
    directory = {"root": unused[0][4], "complete_child": unused[1], "partial_child": partial}[which]
    with startup_successor(partial_successor):
        with (directory / name).open("rb") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_startup_successor_refuses_changed_partial_custody_while_open(partial_successor):
    with pytest.raises(Rejected):
        with startup_successor(partial_successor) as cap:
            (partial_successor[1] / "acquisitions.json").write_text("{}")
            cap.current()


def test_startup_successor_rechecks_native_caller_before_creation(partial_successor, monkeypatch):
    resources = partial_successor[0][0][1]
    monkeypatch.setattr(resources, "call", lambda *args: {"Account": "0" * 12, "Arn": "foreign"})
    with pytest.raises(Rejected, match="original_caller"):
        with startup_successor(partial_successor):
            pytest.fail("Changed native caller must not obtain a creation gate")


def test_startup_successor_retains_explicit_mount_custody(mount_case, monkeypatch):
    from platform_core.writer_startup_successor import StartupPreparationSuccessor
    from platform_core.writer_unused_successor import UnusedPreparationSuccessor

    unused, proposal, make_review, _ = mount_case
    prepared, child, old_claim = unused
    mount = make_review()
    original_claim = old_claim.read_bytes()

    def stop(*a, **kw):
        raise RuntimeError("simulated-probe-stop")

    with monkeypatch.context() as changes:
        changes.setattr(writer_bootstrap, "EcrProbeJournal", stop)
        with UnusedPreparationSuccessor(
            prepared[1], prepared[5], proposal["child_hashes"], proposal["claim_sha256"], mount_review=mount
        ) as old:
            old.directory.mkdir(parents=True, mode=0o700)
            with pytest.raises(RuntimeError, match="probe-stop"):
                with make(prepared, old):
                    pass
            directory, claim = old.directory, old.claim_path
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    claim_hash = hashlib.sha256(claim.read_bytes()).hexdigest()
    before, old_bytes = contents(directory), claim.read_bytes()
    with StartupPreparationSuccessor(
        prepared[1],
        prepared[5],
        proposal["child_hashes"],
        proposal["claim_sha256"],
        hashes,
        claim_hash,
        mount_review=mount,
    ) as fresh:
        assert fresh._scope()["parent_mount_custody_scope"] == mount.scope
        assert fresh.retained_preparation.scope == json.loads(old_bytes)["receipt"]["scope_sha256"]
        fresh.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, fresh):
            pass
    assert contents(directory) == before and claim.read_bytes() == old_bytes
    assert old_claim.read_bytes() == original_claim
    with pytest.raises(Rejected, match="claim_directory_changed"):
        with StartupPreparationSuccessor(
            prepared[1], prepared[5], proposal["child_hashes"], proposal["claim_sha256"], hashes, claim_hash
        ):
            pass


@pytest.mark.parametrize("which", ["current", "partial", "complete", "foreign", "none"])
def test_startup_successor_delivery_scopes_require_exact_retained_ancestry(partial_successor, which):
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery

    with startup_successor(partial_successor) as cap:
        delivery = object.__new__(RecoveredPublisherDelivery)
        delivery.writer_preparation = cap
        values = {
            "current": cap.scope,
            "partial": cap.retained_preparation.scope,
            "complete": cap.retained_preparation.retained_preparation.scope,
            "foreign": "f" * 64,
            "none": None,
        }
        if which in {"foreign", "none"}:
            with pytest.raises(Rejected, match="historical_preparation_scope"):
                delivery._historical_preparation_scope(values[which])
        else:
            delivery._historical_preparation_scope(values[which])


def test_reserved_secret_handoff_preserves_recovery_creation_gate(
    partial_successor, failed_parent, certificates
):
    import threading
    from dataclasses import replace
    from uuid import uuid4

    import httpx
    from test_writer_pod import endpoint

    from platform_core.deletion_inventory import object_pin
    from platform_core.writer_attach import PodStdioHoldingReader
    from platform_core.writer_bootstrap import OriginalWriterOperator
    from platform_core.writer_release import HolderReleaseGate
    from platform_core.writer_secret_release import PreparedSecretRelease
    from platform_core.writer_startup import HolderStartupBudget

    prepared = partial_successor[0][0]
    h = failed_parent
    with startup_successor(partial_successor) as cap:
        old_records = contents(partial_successor[1]), partial_successor[2].read_bytes()
        review = HolderReplacementReview(
            h["parent"], h["failed_pod"], h["acknowledged_secret"], writer_preparation=cap
        )
        plan = RunnerHolderPod(h["catalog"], h["parent"].plan.image)
        child = HolderCreationJournal(h["selection"], plan, create=True, replacement=review)
        child.directory.mkdir(parents=True, mode=0o700)
        with child:
            body = child.prepare_pod()
            child.dispatch("pod", body)
            child.claim_send("pod", body)
            pod = deepcopy(h["pod"])
            pod["metadata"].update(uid=str(uuid4()), resourceVersion="4")
            child.acknowledge("pod", body, pod)
            objects = h["s"]["objects"]
            issuer = h["plan"].selected["context"]["issuer"]
            selected = plan.select(
                objects["namespace"],
                objects["service_account"],
                pod,
                issuer,
                reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
            )
            budget = HolderStartupBudget(cap.binding, selected, cap.catalog.guard, clock=cap.catalog.clock)
            gate = HolderReleaseGate(budget)
            # Native reads are simulated here; separate handoff tests exercise
            # the actual HTTPS sender and TLS/TokenReview path.
            client = object.__new__(OriginalKubernetesClient)
            ORIGINAL_CLIENT.__init__(
                client,
                base_url="https://eks.invalid",
                transport=httpx.MockTransport(
                    lambda request: pytest.fail("No HTTP send in custody composition check")
                ),
            )
            client.creation, client.startup, client.release = child, budget, gate
            client.authenticated, client.poisoned = True, False
            client.creation_mutex = threading.Lock()

            def pending():
                check = RunnerHolderPod(cap.catalog, plan.image)
                assert (
                    check.select(
                        objects["namespace"],
                        objects["service_account"],
                        pod,
                        issuer,
                        reviewed_pod_pin=selected["pod"],
                    )
                    == selected
                )

            client._pending_holder = pending
            client._absent_creation = lambda kind: (
                pytest.fail("Only Secret absence is reviewed") if kind != "secret" else None
            )
            try:
                reader = PodStdioHoldingReader(
                    cap.binding, selected, client, cap.catalog.guard, clock=cap.catalog.clock
                )
                sources = replace(prepared[3], runner_holder=reader)
                secret = child.prepare_secret(sources, endpoint(certificates), certificates["ca"])
                handoff = PreparedSecretRelease(client, sources, secret, preparation=cap).reserve()
                cap.directory.mkdir(parents=True, mode=0o700)
                with OriginalWriterOperator(
                    cap.selection,
                    cap.catalog,
                    sources,
                    create=True,
                    startup=budget,
                    continuation=cap,
                    pre_release=handoff,
                ):
                    with pytest.raises(Rejected, match="child_claimed"):
                        child._creation_gate()
                    handoff._before_send(client)
                    gate.start()
                    handoff._start_send(client)
                    handoff._authorize(client, secret)
                    returned = deepcopy(secret)
                    returned["metadata"].update(uid=str(uuid4()), resourceVersion="5")
                    child.acknowledge("secret", secret, returned)
                    handoff._complete()
                    assert gate.state == "waiting" and budget.state == "prepared"
                    with pytest.raises(Rejected, match="child_claimed"):
                        child._creation_gate()
                assert cap.claim_path.exists()
            finally:
                ORIGINAL_CLIENT.close(client)
        assert (contents(partial_successor[1]), partial_successor[2].read_bytes()) == old_records


@pytest.fixture
def unstarted_partial(partial_successor, monkeypatch):
    prepared = partial_successor[0][0]

    def stop(*args, **kwargs):
        raise RuntimeError("simulated-runner-initialization-stop")

    with monkeypatch.context() as patch:
        patch.setattr(writer_bootstrap, "RunnerFence", stop)
        with startup_successor(partial_successor) as cap:
            cap.directory.mkdir(parents=True, mode=0o700)
            with pytest.raises(RuntimeError, match="runner-initialization-stop"):
                with make(prepared, cap):
                    pass
            result = cap.directory, cap.claim_path
    assert set(contents(result[0])) == {"operator.lock", "preparation.json", "publisher-fence.json"}
    return partial_successor, result


def unstarted_args(case):
    partial, (directory, claim) = case
    unused, older, older_claim = partial
    prepared, child, child_claim = unused

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    return (
        prepared[1],
        prepared[5],
        {p.name: sha(p) for p in child.iterdir()},
        sha(child_claim),
        {p.name: sha(p) for p in older.iterdir()},
        sha(older_claim),
        {p.name: sha(p) for p in directory.iterdir()},
        sha(claim),
    )


def test_unstarted_custody_and_new_coordinator_preserve_missing_history(unstarted_partial):
    from platform_core.writer_unstarted_recovery import (
        UnstartedPreparationSuccessor,
        review_unstarted_preparation,
    )

    partial, (directory, claim) = unstarted_partial
    prepared = partial[0][0]
    before, claimed = contents(directory), claim.read_bytes()
    args = unstarted_args(unstarted_partial)
    with review_unstarted_preparation(*args) as report:
        assert report["existing_ancestor_locks"] == 7 and report["retry_authorized"] is False
    with UnstartedPreparationSuccessor(*args) as cap:
        old = cap.retained_preparation
        assert old.scope == json.loads(claimed)["receipt"]["scope_sha256"]
        for action in (old.__enter__, old.unprogressed, old.claim_child):
            with pytest.raises(Rejected):
                action()
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap) as op:
            assert op.acquisitions._load()["slots"] == {}
        assert contents(directory) == before and claim.read_bytes() == claimed
    with pytest.raises(Rejected):
        with UnstartedPreparationSuccessor(*args):
            pass
    assert not (directory / "acquisitions.lock").exists()


@pytest.mark.parametrize("fault", ["extra", "publisher_progress", "claim", "busy", "changed_during_review"])
def test_unstarted_review_refuses_drift_and_progress(unstarted_partial, fault):
    import fcntl

    from platform_core.writer_unstarted_recovery import review_unstarted_preparation

    directory, claim = unstarted_partial[1]
    if fault == "publisher_progress":
        p = directory / "publisher-fence.json"
        value = json.loads(p.read_bytes())
        value["component"]["steps"] = {"identity": {"state": "intent"}}
        p.write_text(json.dumps(value))
    args = unstarted_args(unstarted_partial)
    if fault == "extra":
        (directory / "acquisitions.lock").touch(mode=0o600)
    if fault == "claim":
        claim.write_bytes(claim.read_bytes() + b" ")
    if fault == "busy":
        with (directory / "operator.lock").open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with pytest.raises(Rejected):
                with review_unstarted_preparation(*args):
                    pass
    elif fault == "changed_during_review":
        with pytest.raises(Rejected):
            with review_unstarted_preparation(*args):
                (directory / "publisher-fence.json").write_bytes(b"changed")
    else:
        with pytest.raises(Rejected):
            with review_unstarted_preparation(*args):
                pass


@pytest.mark.parametrize("which", ["current", "unstarted", "partial", "complete", "foreign", "none"])
def test_unstarted_delivery_scopes_require_all_exact_locked_ancestors(unstarted_partial, which):
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery
    from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor

    with UnstartedPreparationSuccessor(*unstarted_args(unstarted_partial)) as cap:
        delivery = object.__new__(RecoveredPublisherDelivery)
        delivery.writer_preparation = cap
        values = {
            "current": cap.scope,
            "unstarted": cap.retained_preparation.scope,
            "partial": cap.retained_preparation.retained_preparation.scope,
            "complete": cap.retained_preparation.retained_preparation.retained_preparation.scope,
            "foreign": "f" * 64,
            "none": None,
        }
        if which in {"foreign", "none"}:
            with pytest.raises(Rejected, match="historical_preparation_scope"):
                delivery._historical_preparation_scope(values[which])
        else:
            delivery._historical_preparation_scope(values[which])


def test_retained_three_file_creation_integrates_with_new_sender(
    partial_successor, failed_parent, certificates, monkeypatch
):
    """Keep the real historical creation/preparation chain through a new send."""
    import threading
    from dataclasses import replace
    from uuid import uuid4

    import httpx
    from test_writer_pod import endpoint

    from platform_core.deletion_inventory import checksum, object_pin
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
    from platform_core.writer_attach import PodStdioHoldingReader
    from platform_core.writer_release import HolderReleaseGate
    from platform_core.writer_secret_release import PreparedSecretRelease
    from platform_core.writer_startup import HolderStartupBudget
    from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor

    prepared, h = partial_successor[0][0], failed_parent
    objects = h["s"]["objects"]
    plan = RunnerHolderPod(h["catalog"], h["parent"].plan.image)
    pod = deepcopy(h["pod"])
    pod["metadata"].update(uid=str(uuid4()), resourceVersion="4")
    issuer = h["plan"].selected["context"]["issuer"]

    def client_for(creation, budget=None, gate=None):
        client = object.__new__(OriginalKubernetesClient)
        ORIGINAL_CLIENT.__init__(
            client,
            base_url="https://eks.invalid",
            transport=httpx.MockTransport(lambda request: pytest.fail("Native requests are simulated here")),
        )
        client.creation, client.startup, client.release = creation, budget, gate
        client.catalog, client.clock = creation.plan.catalog, creation.plan.catalog.clock
        client.authenticated, client.poisoned = True, False
        client.creation_mutex = threading.Lock()

        def pending():
            check = RunnerHolderPod(client.catalog, plan.image)
            assert (
                check.select(
                    objects["namespace"],
                    objects["service_account"],
                    pod,
                    issuer,
                    reviewed_pod_pin=plan.selected["pod"],
                )
                == plan.selected
            )

        client._pending_holder = pending
        client._absent_creation = lambda kind: None if kind == "secret" else pytest.fail("Secret only")
        return client

    def sources_for(cap, client):
        reader = PodStdioHoldingReader(
            cap.binding, plan.selected, client, cap.catalog.guard, clock=cap.catalog.clock
        )
        return replace(prepared[3], runner_holder=reader)

    with startup_successor(partial_successor) as old:
        review = HolderReplacementReview(
            h["parent"], h["failed_pod"], h["acknowledged_secret"], writer_preparation=old
        )
        creation = HolderCreationJournal(h["selection"], plan, create=True, replacement=review)
        creation.directory.mkdir(parents=True, mode=0o700)
        with creation:
            body = creation.prepare_pod()
            creation.dispatch("pod", body)
            creation.claim_send("pod", body)
            creation.acknowledge("pod", body, pod)
            plan.select(
                objects["namespace"],
                objects["service_account"],
                pod,
                issuer,
                reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
            )
            budget = HolderStartupBudget(
                old.binding, plan.selected, old.catalog.guard, clock=old.catalog.clock
            )
            gate = HolderReleaseGate(budget)
            client = client_for(creation, budget, gate)
            try:
                sources = sources_for(old, client)
                secret = creation.prepare_secret(sources, endpoint(certificates), certificates["ca"])
                handoff = PreparedSecretRelease(client, sources, secret, preparation=old).reserve()
                old.directory.mkdir(parents=True, mode=0o700)

                def stop(*args, **kwargs):
                    raise RuntimeError("simulated-runner-initialization-stop")

                with monkeypatch.context() as patch:
                    patch.setattr(writer_bootstrap, "RunnerFence", stop)
                    with pytest.raises(RuntimeError, match="initialization-stop"):
                        with OriginalWriterOperator(
                            old.selection,
                            old.catalog,
                            sources,
                            create=True,
                            startup=budget,
                            continuation=old,
                            pre_release=handoff,
                        ):
                            pass
                partial = partial_successor, (old.directory, old.claim_path)
                original = (creation.directory / "creation.json").read_bytes()
                digest = creation.pinned.digest
            finally:
                ORIGINAL_CLIENT.close(client)

    with UnstartedPreparationSuccessor(*unstarted_args(partial)) as cap:
        review = HolderReplacementReview(
            h["parent"],
            h["failed_pod"],
            h["acknowledged_secret"],
            writer_preparation=cap.retained_preparation,
            existing_only=True,
        )
        with HolderCreationJournal(h["selection"], plan, replacement=review) as creation:
            reader = client_for(creation)
            budget = HolderStartupBudget(
                cap.binding, plan.selected, cap.catalog.guard, clock=cap.catalog.clock
            )
            gate = HolderReleaseGate(budget)
            client = client_for(creation, budget, gate)
            try:
                custody = UnstartedPodCustody(creation, reader, digest)
                sources = sources_for(cap, client)
                secret = creation.active_plan().configuration(
                    sources, endpoint(certificates), certificates["ca"]
                )
                reservation = UnstartedSecretReservation(custody, checksum(secret))
                reservation.reserve()
                handoff = PreparedSecretRelease(
                    client, sources, secret, preparation=cap, successor=reservation
                ).reserve()
                cap.directory.mkdir(parents=True, mode=0o700)
                with OriginalWriterOperator(
                    cap.selection,
                    cap.catalog,
                    sources,
                    create=True,
                    startup=budget,
                    continuation=cap,
                    pre_release=handoff,
                ):
                    handoff._before_send(client)
                    gate.start()
                    handoff._start_send(client)
                    handoff._authorize(client, secret)
                    returned = deepcopy(secret)
                    returned["metadata"].update(uid=str(uuid4()), resourceVersion="5")
                    handoff._acknowledge(secret, returned)
                    handoff._complete()
                    assert reservation._read()["slots"]["secret"]["acknowledged"] is not None
                    assert (creation.directory / "creation.json").read_bytes() == original
                    assert creation._read()["slots"]["secret"]["acknowledged"] is None
            finally:
                ORIGINAL_CLIENT.close(client)
                ORIGINAL_CLIENT.close(reader)


@pytest.fixture
def completed_unstarted_child(unstarted_partial):
    from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor

    prepared = unstarted_partial[0][0][0]
    ancestry = unstarted_args(unstarted_partial)
    with UnstartedPreparationSuccessor(*ancestry) as cap:
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap):
            pass
        directory, claim = cap.directory, cap.claim_path
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    return ancestry, directory, claim, hashes


def test_completed_unstarted_review_holds_nine_locks_without_claiming_child(completed_unstarted_child):
    from platform_core.writer_completed_unstarted_review import _locked_completed_unstarted

    ancestry, directory, claim, hashes = completed_unstarted_child
    before, old_claim = contents(directory), claim.read_bytes()
    with _locked_completed_unstarted(
        *ancestry, completed_hashes=hashes, completed_claim_hash=hashlib.sha256(old_claim).hexdigest()
    ) as (view, report):
        assert report["existing_preparation_locks"] == 9 and report["local_progress_absent"]
        for field in [
            "authenticated_native_read_performed",
            "remote_credentials_absent_proven",
            "retry_authorized",
        ]:
            assert report[field] is False
        assert report["new_journals_created"] == 0
        for action in [view.__enter__, view.claim_child, view.unprogressed]:
            with pytest.raises(Rejected):
                action()
    assert contents(directory) == before and claim.read_bytes() == old_claim


@pytest.mark.parametrize("fault", ["extra", "claim", "probe_progress", "probe_target", "busy", "after_yield"])
def test_completed_unstarted_review_refuses_drift_progress_or_busy_lock(completed_unstarted_child, fault):
    import fcntl
    from contextlib import ExitStack

    from platform_core.writer_completed_unstarted_review import review_completed_unstarted_preparation

    ancestry, directory, claim, hashes = completed_unstarted_child
    claim_hash = hashlib.sha256(claim.read_bytes()).hexdigest()
    if fault == "extra":
        (directory / "unexpected.json").write_text("{}")
    elif fault == "claim":
        claim_hash = "f" * 64
    elif fault.startswith("probe_"):
        path = directory / "publisher-probes.json"
        value = json.loads(path.read_text())
        if fault == "probe_progress":
            value["requests"] = {"attempt": {}}
        else:
            value["target_sha256"] = "f" * 64
        path.write_text(json.dumps(value))
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    with ExitStack() as stack:
        if fault == "busy":
            handle = stack.enter_context((directory / "acquisitions.lock").open("rb"))
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected):
            with review_completed_unstarted_preparation(
                *ancestry, completed_hashes=hashes, completed_claim_hash=claim_hash
            ):
                if fault == "after_yield":
                    (directory / "acquisitions.json").write_text("{}")


def prepared_recovery(case, **kwargs):
    from platform_core.writer_prepared_recovery import PreparedStartupRecovery

    ancestry, _, claim, hashes = case
    return PreparedStartupRecovery(
        *ancestry,
        completed_hashes=hashes,
        completed_claim_hash=hashlib.sha256(claim.read_bytes()).hexdigest(),
        **kwargs,
    )


def test_prepared_recovery_creates_one_new_coordinator_and_preserves_all_history(
    completed_unstarted_child, unstarted_partial
):
    ancestry, old, claim, hashes = completed_unstarted_child
    before, old_claim = contents(old), claim.read_bytes()
    prepared = unstarted_partial[0][0][0]
    with prepared_recovery(completed_unstarted_child) as cap:
        assert cap.retained_preparation.scope == json.loads(old_claim)["receipt"]["scope_sha256"]
        assert cap.directory != old and not cap.claim_path.exists()
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap) as op:
            assert op.acquisitions._load()["slots"] == {} and op.probes._load()["requests"] == {}
            assert cap.claim_path.exists()
    assert contents(old) == before and claim.read_bytes() == old_claim
    with pytest.raises(Rejected):
        with prepared_recovery(completed_unstarted_child):
            pass


@pytest.mark.parametrize("which", ["current", "complete", "three", "eight", "nine", "foreign", "none"])
def test_prepared_recovery_delivery_accepts_only_exact_locked_ancestry(completed_unstarted_child, which):
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery

    with prepared_recovery(completed_unstarted_child) as cap:
        scopes = [cap.scope]
        ancestor = cap
        for _ in range(4):
            ancestor = ancestor.retained_preparation
            scopes.append(ancestor.scope)
        value = dict(zip(["current", "complete", "three", "eight", "nine"], scopes))
        value.update(foreign="f" * 64, none=None)
        delivery = object.__new__(RecoveredPublisherDelivery)
        delivery.writer_preparation = cap
        if which in {"foreign", "none"}:
            with pytest.raises(Rejected):
                delivery._historical_preparation_scope(value[which])
        else:
            delivery._historical_preparation_scope(value[which])


@pytest.fixture
def completed_prepared_child(completed_unstarted_child, unstarted_partial, monkeypatch):
    prepared = unstarted_partial[0][0][0]
    s = prepared[0]
    catalog = s["b"]["catalog"]
    original_fetchone = catalog.pool.fetchone
    guard_snapshot = s["b"]["b"]["catalog"]

    def fresh_catalog_row():
        # Both real catalog queries use clock_timestamp() at read time. The
        # retained-history fixture must not expire merely because CI is slow.
        stamp = catalog.clock().isoformat()
        row = original_fetchone()
        row[0]["observed_at"] = stamp
        guard_snapshot["observed_at"] = stamp
        return row

    monkeypatch.setattr(catalog.pool, "fetchone", fresh_catalog_row)
    s["original_catalog_fetchone"] = original_fetchone
    s["fresh_catalog_fetchone"] = fresh_catalog_row
    with prepared_recovery(completed_unstarted_child) as cap:
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap):
            pass
        directory, claim = cap.directory, cap.claim_path
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    return completed_unstarted_child, directory, claim, hashes


def observed_recovery(case, **kwargs):
    from platform_core.writer_observed_recovery import ObservedStartupRecovery

    (ancestry, _, old_claim, old_hashes), _, claim, hashes = case
    return ObservedStartupRecovery(
        *ancestry,
        completed_hashes=old_hashes,
        completed_claim_hash=hashlib.sha256(old_claim.read_bytes()).hexdigest(),
        prepared_hashes=hashes,
        prepared_claim_hash=hashlib.sha256(claim.read_bytes()).hexdigest(),
        **kwargs,
    )


def test_observed_recovery_claims_only_new_child_and_keeps_completed_prepared_history(
    completed_prepared_child, unstarted_partial
):
    _, old, claim, hashes = completed_prepared_child
    before, old_claim = contents(old), claim.read_bytes()
    prepared = unstarted_partial[0][0][0]
    with observed_recovery(completed_prepared_child) as cap:
        assert cap.retained_preparation.scope == json.loads(old_claim)["receipt"]["scope_sha256"]
        assert cap.directory != old and not cap.claim_path.exists()
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap) as op:
            assert op.acquisitions._load()["slots"] == {} and op.probes._load()["requests"] == {}
    assert contents(old) == before and claim.read_bytes() == old_claim
    with pytest.raises(Rejected):
        with observed_recovery(completed_prepared_child):
            pass


@pytest.mark.parametrize("fault", ["extra", "claim", "probe_progress", "busy", "after_yield"])
def test_observed_recovery_refuses_changed_or_busy_prepared_parent(completed_prepared_child, fault):
    import fcntl
    from contextlib import ExitStack

    _, directory, claim, hashes = completed_prepared_child
    if fault == "extra":
        (directory / "unexpected.json").write_text("{}")
    elif fault == "claim":
        claim.write_text("{}")
    elif fault == "probe_progress":
        path = directory / "publisher-probes.json"
        value = json.loads(path.read_text())
        value["requests"] = {"attempt": {}}
        path.write_text(json.dumps(value))
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    with ExitStack() as stack:
        if fault == "busy":
            handle = stack.enter_context((directory / "acquisitions.lock").open("rb"))
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected):
            with observed_recovery(completed_prepared_child):
                if fault == "after_yield":
                    (directory / "acquisitions.json").write_text("{}")


@pytest.mark.parametrize("which", [0, 1, 2, 3, 4, 5, "foreign"])
def test_observed_delivery_allows_only_its_six_exact_preparation_scopes(completed_prepared_child, which):
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery

    with observed_recovery(completed_prepared_child) as cap:
        scopes = [cap.scope]
        ancestor = cap
        for _ in range(5):
            ancestor = ancestor.retained_preparation
            scopes.append(ancestor.scope)
        delivery = object.__new__(RecoveredPublisherDelivery)
        delivery.writer_preparation = cap
        if which == "foreign":
            with pytest.raises(Rejected):
                delivery._historical_preparation_scope("f" * 64)
        else:
            delivery._historical_preparation_scope(scopes[which])


def test_history_fixture_uses_database_read_time_without_relaxing_freshness(
    completed_prepared_child, unstarted_partial, monkeypatch
):
    from datetime import timedelta

    from platform_core.delete_guard import validate_snapshot

    s, _, resources, _, _, _ = unstarted_partial[0][0][0]
    catalog = resources.catalog
    binding = deepcopy(resources.binding)
    stale = (catalog.clock() - timedelta(seconds=31)).isoformat()
    catalog.pool.value["observed_at"] = stale
    s["b"]["b"]["catalog"]["observed_at"] = stale
    monkeypatch.setattr(catalog.pool, "fetchone", s["original_catalog_fetchone"])
    with pytest.raises(Rejected, match="stale_observation"):
        catalog.inspect()
    with pytest.raises(Rejected, match="original_binding_required"):
        catalog.guard(binding)
    monkeypatch.setattr(catalog.pool, "fetchone", s["fresh_catalog_fetchone"])
    assert catalog.inspect()["current_action_observed"]
    snapshot = catalog.guard(binding)
    assert validate_snapshot(binding, snapshot) == binding
    assert snapshot["observed_at"] != stale and snapshot["binding"] == binding
    catalog.pool.value["service"]["desired_state"] = "present"
    with pytest.raises(Rejected):
        catalog.guard(binding)


def test_completed_history_checks_each_ancestry_once_per_validation(completed_prepared_child, monkeypatch):
    from platform_core.writer_completed_unstarted_review import _HistoricalCompletedUnstarted
    from platform_core.writer_prepared_recovery import PreparedStartupRecovery
    from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor

    with observed_recovery(completed_prepared_child) as cap:
        prepared = cap.retained_preparation
        unstarted = prepared.retained_preparation
        assert isinstance(unstarted, _HistoricalCompletedUnstarted)
        for retained, base in (
            (prepared, PreparedStartupRecovery),
            (unstarted, UnstartedPreparationSuccessor),
        ):
            calls = []
            original = base.current

            def counted(self, original=original, retained=retained, calls=calls):
                if self is retained:
                    calls.append(self)
                return original(self)

            with monkeypatch.context() as patch:
                patch.setattr(base, "current", counted)
                retained.current()
                assert len(calls) == 1
                retained.current()
                # No cross-call cache: every authority boundary revalidates.
                assert len(calls) == 2


def test_successor_uses_retained_root_checks_without_cross_call_reuse(completed_prepared_child, monkeypatch):
    with observed_recovery(completed_prepared_child) as cap:
        view = cap._view
        original = view._guard
        calls = []

        def guard():
            calls.append(True)
            return original()

        monkeypatch.setattr(view, "_guard", guard)
        cap.current()
        # The oldest inventory brackets its child validation with fresh root
        # checks. Successor layers must not add the same root check again.
        assert len(calls) == 2
        cap.current()
        assert len(calls) == 4


def test_successor_rejects_substituted_root_and_changed_ancestor_claim(completed_prepared_child):
    from copy import copy

    with observed_recovery(completed_prepared_child) as cap:
        view = cap._view
        try:
            cap._view = copy(view)
            with pytest.raises(Rejected, match="root_view_changed"):
                cap.current()
        finally:
            cap._view = view
        ancestor = cap.retained_preparation
        original = deepcopy(ancestor._claim_value)
        try:
            ancestor._claim_value["directory_identity"][1] += 1
            with pytest.raises(Rejected, match="claim_changed"):
                cap.current()
        finally:
            ancestor._claim_value = original
        cap.current()


@pytest.fixture
def completed_observed_child(completed_prepared_child, unstarted_partial):
    prepared = unstarted_partial[0][0][0]
    with observed_recovery(completed_prepared_child) as cap:
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap):
            pass
        directory, claim = cap.directory, cap.claim_path
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    return completed_prepared_child, directory, claim, hashes


def observed_custody_args(case):
    (
        ((ancestry, _, completed_claim, completed_hashes), _, prepared_claim, prepared_hashes),
        _,
        claim,
        hashes,
    ) = case
    return ancestry, {
        "completed_hashes": completed_hashes,
        "completed_claim_hash": hashlib.sha256(completed_claim.read_bytes()).hexdigest(),
        "prepared_hashes": prepared_hashes,
        "prepared_claim_hash": hashlib.sha256(prepared_claim.read_bytes()).hexdigest(),
        "observed_hashes": hashes,
        "observed_claim_hash": hashlib.sha256(claim.read_bytes()).hexdigest(),
    }


def test_completed_observed_review_is_read_only_and_holds_original_locks(completed_observed_child):
    import fcntl

    from platform_core.writer_completed_observed_review import review_completed_observed_preparation

    _, directory, claim, hashes = completed_observed_child
    before, original_claim = contents(directory), claim.read_bytes()
    ancestry, options = observed_custody_args(completed_observed_child)
    with review_completed_observed_preparation(*ancestry, **options) as report:
        assert report["observed_hashes"] == hashes and report["existing_preparation_locks"] == 13
        assert report["retry_authorized"] is report["remote_credentials_absent_proven"] is False
        assert report["new_journals_created"] == 0
        for name in LOCKS:
            with (directory / name).open("rb") as handle:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert contents(directory) == before and claim.read_bytes() == original_claim


@pytest.mark.parametrize(
    "fault",
    [
        "extra",
        "claim",
        "probe",
        "acquisition",
        "remote",
        "observation",
        "publisher",
        "runner",
        "busy",
        "after_yield",
        "same_bytes_replaced",
    ],
)
def test_completed_observed_review_rejects_drift_and_progress(completed_observed_child, fault):
    import fcntl
    from contextlib import ExitStack

    from platform_core.writer_completed_observed_review import review_completed_observed_preparation

    _, directory, claim, hashes = completed_observed_child
    ancestry, options = observed_custody_args(completed_observed_child)
    if fault == "extra":
        (directory / "unexpected.json").write_text("{}")
    elif fault == "claim":
        claim.write_text("{}")
    elif fault in {"probe", "acquisition", "remote", "observation", "publisher", "runner"}:
        name, key = {
            "probe": ("publisher-probes.json", "requests"),
            "acquisition": ("acquisitions.json", "slots"),
            "remote": ("remote-acquisitions.json", "requests"),
            "observation": ("holder-observations.json", "observations"),
            "publisher": ("publisher-fence.json", "component"),
            "runner": ("runner-fence.json", "state"),
        }[fault]
        path = directory / name
        value = json.loads(path.read_text())
        if fault == "publisher":
            value[key]["steps"] = {"identity": {"state": "dispatched"}}
        else:
            value[key] = "dispatched" if fault == "runner" else {"attempt": {}}
        path.write_text(json.dumps(value))
        options["observed_hashes"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    with ExitStack() as stack:
        if fault == "busy":
            handle = stack.enter_context((directory / "acquisitions.lock").open("rb"))
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected):
            with review_completed_observed_preparation(*ancestry, **options):
                if fault == "after_yield":
                    (directory / "acquisitions.json").write_text("{}")
                elif fault == "same_bytes_replaced":
                    path = directory / "publisher-probes.json"
                    replacement = directory / "temporary.json"
                    replacement.write_bytes(path.read_bytes())
                    replacement.chmod(0o600)
                    replacement.replace(path)


def test_binding_successor_claims_only_new_child_and_preserves_parent(
    completed_observed_child, unstarted_partial
):
    from platform_core.writer_binding_successor import BindingPreparationSuccessor

    _, directory, claim, _ = completed_observed_child
    before, original_claim = contents(directory), claim.read_bytes()
    ancestry, options = observed_custody_args(completed_observed_child)
    prepared = unstarted_partial[0][0][0]
    with BindingPreparationSuccessor(*ancestry, **options) as cap:
        assert cap.directory != directory and not cap.directory.exists() and not cap.claim_path.exists()
        assert cap.retained_preparation.directory == directory
        assert cap.directory.parent.name == "writer-binding-successors"
        cap.directory.mkdir(parents=True, mode=0o700)
        with make(prepared, cap) as operator:
            assert set(contents(operator.directory)) == JOURNALS | LOCKS | {RECEIPT}
            assert operator.acquisitions._load()["slots"] == {} and operator.probes._load()["requests"] == {}
        child, child_claim = cap.directory, cap.claim_path
    assert contents(directory) == before and claim.read_bytes() == original_claim
    with pytest.raises(Rejected, match="child_claimed"):
        with BindingPreparationSuccessor(*ancestry, **options):
            pass
    retained_child = contents(child)
    with BindingPreparationSuccessor(*ancestry, create=False, **options) as existing:
        assert existing.directory == child and existing.claim_path == child_claim
        with pytest.raises(Rejected, match="existing_only"):
            existing.unprogressed()
    assert contents(child) == retained_child


def test_binding_successor_refuses_changed_inputs_and_rechecks_ancestry(completed_observed_child):
    from platform_core.writer_binding_successor import BindingPreparationSuccessor

    ancestry, options = observed_custody_args(completed_observed_child)
    with BindingPreparationSuccessor(*ancestry, **options) as cap:
        cap.observed_hashes["publisher-probes.json"] = "f" * 64
        with pytest.raises(Rejected, match="scope_changed"):
            cap.current()


@pytest.fixture
def binding_failed_parent(completed_prepared_child, creation_case, certificates, monkeypatch):
    # This fixture uses real read time, as its catalog query already does.
    monkeypatch.setattr(creation_case["source"].publisher_holder, "clock", creation_case["catalog"].clock)
    yield from failed_parent.__wrapped__(creation_case, certificates)


def binding_fixture_resources(previous):
    resources = ConnectedWriterResources(
        previous.identity,
        previous.catalog,
        previous.tool.path,
        previous.tool.digest,
        read_pool=previous.read_pool,
    )
    resources.select()
    return resources


def test_binding_fixture_collects_new_targets_without_renewing_old_observations(prepared):
    from datetime import timedelta

    from platform_core.delete_guard import fresh

    previous = prepared[2]
    old_stamp = (previous.catalog.clock() - timedelta(seconds=31)).isoformat()
    selected = previous.selected["runner"]
    selected["selected_at"] = old_stamp
    selected["state_observation"]["started_at"] = old_stamp
    selected["state_observation"]["observed_at"] = old_stamp
    previous.selected_sha256 = checksum(previous.selected)
    before = deepcopy(previous.selected)
    with pytest.raises(Rejected, match="stale_observation"):
        fresh(selected["selected_at"], previous.catalog.clock())
    resources = binding_fixture_resources(previous)
    for stamp in (
        resources.selected["runner"]["selected_at"],
        resources.selected["runner"]["state_observation"]["observed_at"],
    ):
        fresh(stamp, resources.catalog.clock())
    assert previous.selected == before
    assert resources.selected["runner"]["role"] == previous.selected["runner"]["role"]


@pytest.fixture
def binding_integration(
    completed_prepared_child, unstarted_partial, binding_failed_parent, setup, certificates, monkeypatch
):
    """Real journals/binder/release; native observations and POST are simulated."""
    import ssl
    import threading
    from contextlib import ExitStack
    from dataclasses import replace
    from datetime import timedelta
    from uuid import uuid4

    import botocore.auth
    import httpx
    from test_writer_delivery import ready
    from test_writer_pod import endpoint

    from platform_core.deletion_inventory import object_pin
    from platform_core.publication_fence import durable_save
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.writer_attach import PodStdioHoldingReader
    from platform_core.writer_binding_delivery import BindingPublisherDelivery
    from platform_core.writer_binding_successor import BindingPreparationSuccessor
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery
    from platform_core.writer_exchange import _canonical
    from platform_core.writer_release import HolderReleaseGate
    from platform_core.writer_secret_release import PreparedSecretRelease
    from platform_core.writer_startup import HolderStartupBudget
    from platform_core.writer_unissued_delivery import UnissuedPublisherDelivery

    prepared, h, d = unstarted_partial[0][0][0], binding_failed_parent, setup
    objects = h["s"]["objects"]
    plan = RunnerHolderPod(h["catalog"], h["parent"].plan.image)
    pod = deepcopy(h["pod"])
    pod["metadata"].update(uid=str(uuid4()), resourceVersion="4")
    issuer = h["plan"].selected["context"]["issuer"]
    state = {"posts": [], "present": False, "after_post": lambda: None}

    def client_for(creation, budget=None, gate=None):
        client = object.__new__(OriginalKubernetesClient)
        ORIGINAL_CLIENT.__init__(
            client,
            base_url="https://eks.invalid",
            transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected transport")),
        )
        client.creation, client.startup, client.release = creation, budget, gate
        client._original_startup, client._original_release = budget, gate
        client.catalog, client.clock = creation.plan.catalog, creation.plan.catalog.clock
        client.authenticated, client.poisoned = True, False
        client.creation_mutex = threading.Lock()
        client._current = lambda: None

        def pending():
            check = RunnerHolderPod(client.catalog, plan.image)
            assert (
                check.select(
                    objects["namespace"],
                    objects["service_account"],
                    pod,
                    issuer,
                    reviewed_pod_pin=plan.selected["pod"],
                )
                == plan.selected
            )

        def absent(kind):
            if kind != "secret" or state["present"]:
                raise Rejected("fixture_secret_not_absent")

        def post(path, *, json, **kwargs):
            handoff = client._pending_secret_release
            handoff._authorize(client, json)
            assert state["resources"].operator is handoff._operator
            assert budget.state == "prepared" and gate.state == "waiting"
            state["posts"].append(path)
            state["present"] = True
            returned = deepcopy(json)
            returned["metadata"].update(uid=str(uuid4()), resourceVersion="5")
            state["after_post"]()
            return httpx.Response(201, json=returned)

        client._pending_holder, client._absent_creation, client.post = pending, absent, post
        return client

    def sources_for(cap, client, resources=None):
        reader = PodStdioHoldingReader(
            cap.binding, plan.selected, client, cap.catalog.guard, clock=cap.catalog.clock
        )
        original = prepared[3]
        if resources is None:
            resources = binding_fixture_resources(prepared[2])
        return resources.sources(
            original.publisher_holder,
            reader,
            original.publications,
            original.jobs,
            original.deployment_selection,
            original.deployment_reader,
        )

    def expire(path):
        row = json.loads(path.read_bytes())
        old = d["b"]["catalog"].clock().replace(microsecond=0) - timedelta(seconds=1200)
        with monkeypatch.context() as patch:
            patch.setattr(
                botocore.auth,
                "get_current_datetime",
                lambda remove_tzinfo=True: old.replace(tzinfo=None) if remove_tzinfo else old,
            )
            url = d["sdk"].generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": row["scope"]["bucket"],
                    "Key": f"holder-bootstrap/{checksum(row['binding'])}/{row['nonce']}/publisher.json",
                    "ExpectedBucketOwner": row["scope"]["owner"],
                },
                ExpiresIn=600,
                HttpMethod="GET",
            )
        row["grant"].update(
            created_at=old.isoformat(), expires_at=(old + timedelta(seconds=600)).isoformat(), url=url
        )
        durable_save(path, row)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    with observed_recovery(completed_prepared_child) as old:
        review = HolderReplacementReview(
            h["parent"], h["failed_pod"], h["acknowledged_secret"], writer_preparation=old
        )
        creation = HolderCreationJournal(h["selection"], plan, create=True, replacement=review)
        creation.directory.mkdir(parents=True, mode=0o700)
        with creation:
            body = creation.prepare_pod()
            creation.dispatch("pod", body)
            creation.claim_send("pod", body)
            creation.acknowledge("pod", body, pod)
            plan.select(
                objects["namespace"],
                objects["service_account"],
                pod,
                issuer,
                reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
            )
            with d["make"](create=True) as parent:
                ready(d, parent)
            parent_digest = expire(d["directory"] / "delivery.json")
            args = (
                creation.selection,
                old.catalog,
                d["github"],
                d["sdk"],
                "idp-state-abcdefghijklmnop",
                "111122223333",
                d["source"],
                d["endpoint"],
                certificates["ca"],
            )
            unused = RecoveredPublisherDelivery(
                *args,
                original_creation=creation,
                parent_sha256=parent_digest,
                writer_preparation=old,
                create=True,
            )
            unused_dir = (
                creation.selection.root / ".local/cloud/writer-delivery-recovery" / checksum(creation.binding)
            )
            unused_dir.mkdir(parents=True, mode=0o700)
            with unused:
                pass
            unused_digest = hashlib.sha256((unused_dir / "delivery.json").read_bytes()).hexdigest()
            branch_dir = (
                creation.selection.root
                / ".local/cloud/writer-delivery-unissued-successors"
                / checksum(creation.binding)
                / unused_digest
            )
            branch_dir.mkdir(parents=True, mode=0o700)
            with UnissuedPublisherDelivery(
                *args,
                original_creation=creation,
                parent_sha256=parent_digest,
                writer_preparation=old,
                unissued_sha256=unused_digest,
                create=True,
            ) as branch:
                ready(d, branch)
            branch_digest = expire(branch_dir / "delivery.json")
            budget = HolderStartupBudget(
                old.binding, plan.selected, old.catalog.guard, clock=old.catalog.clock
            )
            client = client_for(creation, budget, HolderReleaseGate(budget))
            try:
                sources = sources_for(old, client)
                secret = creation.prepare_secret(sources, endpoint(certificates), certificates["ca"])
                handoff = PreparedSecretRelease(client, sources, secret, preparation=old).reserve()
                old.directory.mkdir(parents=True, mode=0o700)
                with OriginalWriterOperator(
                    old.selection,
                    old.catalog,
                    sources,
                    create=True,
                    startup=budget,
                    continuation=old,
                    pre_release=handoff,
                ):
                    pass
                old_case = (
                    completed_prepared_child,
                    old.directory,
                    old.claim_path,
                    {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in old.directory.iterdir()},
                )
                original_creation = (creation.directory / "creation.json").read_bytes()
                original_hash = creation.pinned.digest
            finally:
                ORIGINAL_CLIENT.close(client)
    ancestry, options = observed_custody_args(old_case)
    with ExitStack() as stack:
        cap = stack.enter_context(BindingPreparationSuccessor(*ancestry, **options))
        review = HolderReplacementReview(
            h["parent"],
            h["failed_pod"],
            h["acknowledged_secret"],
            writer_preparation=cap.retained_preparation,
            existing_only=True,
        )
        creation = stack.enter_context(HolderCreationJournal(h["selection"], plan, replacement=review))
        reader = client_for(creation)
        stack.callback(ORIGINAL_CLIENT.close, reader)
        custody = UnstartedPodCustody(creation, reader, original_hash)
        budget = HolderStartupBudget(cap.binding, plan.selected, cap.catalog.guard, clock=cap.catalog.clock)
        gate = HolderReleaseGate(budget)
        client = client_for(creation, budget, gate)
        stack.callback(ORIGINAL_CLIENT.close, client)
        previous = prepared[2]
        resources = binding_fixture_resources(previous)
        sources = sources_for(cap, client, resources)
        secret = creation.active_plan().configuration(sources, endpoint(certificates), certificates["ca"])
        state["resources"] = resources
        cap.directory.mkdir(parents=True, mode=0o700)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = tls.maximum_version = ssl.TLSVersion.TLSv1_3

        def make_delivery(**kw):
            return BindingPublisherDelivery(
                *args,
                original_creation=creation,
                parent_sha256=parent_digest,
                writer_preparation=cap,
                unstarted_custody=custody,
                unissued_sha256=kw.pop("unissued_sha256", unused_digest),
                failed_branch_sha256=kw.pop("failed_branch_sha256", branch_digest),
                **kw,
            )

        retained = {
            p: p.read_bytes()
            for p in [
                old_case[2],
                *(old_case[1] / n for n in old_case[3]),
                unused_dir / "delivery.json",
                branch_dir / "delivery.json",
            ]
        }
        state.update(
            stack=stack,
            native_pod_snapshot=deepcopy(pod),
            preparation=cap,
            custody=custody,
            client=client,
            sources=sources,
            configuration=secret,
            tls=tls,
            creation=creation,
            old_creation=original_creation,
            make_delivery=make_delivery,
            setup=d,
            unused_path=unused_dir / "delivery.json",
            branch_path=branch_dir / "delivery.json",
            expire=expire,
            retained=retained,
        )
        yield state
        assert (creation.directory / "creation.json").read_bytes() == original_creation


def test_driver_reopens_consumed_holder_ancestry_without_new_creation(
    binding_integration, binding_failed_parent, monkeypatch
):
    import runpy
    from pathlib import Path

    s = binding_integration
    original = s["creation"].replacement
    parent, preparation = original.parent, original.writer_preparation
    assert preparation.create is False
    before = contents(parent.directory)
    for key in ("IDP_WRITER_LEDGER", "IDP_RETAINED_RUNTIME", "IDP_VERIFIED_CODE"):
        monkeypatch.setenv(key, str(parent.selection.root))
    driver = runpy.run_path(
        str(
            Path(__file__).resolve().parents[1]
            / "evidence/aws-rebuild/writer-startup/binding-helper-window.py"
        )
    )
    h = binding_failed_parent
    review = driver["review_retained_holder"](parent, h["failed_pod"], h["acknowledged_secret"], preparation)
    assert review.review == original.review and review.scope == original.scope
    review.current()
    with pytest.raises(Rejected, match="existing_only"):
        HolderCreationJournal(parent.selection, s["creation"].plan, replacement=review, create=True)
    with pytest.raises(Rejected, match="existing_only"):
        review.unprogressed()
    assert contents(parent.directory) == before


def test_binding_controller_uses_separate_send_and_real_ready_state_binder(binding_integration, monkeypatch):
    from platform_core import writer_binding_controller as controller
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = binding_integration
    from platform_core.writer_secret_release import PreparedSecretRelease

    with pytest.raises(Rejected, match="original_preparation"):
        PreparedSecretRelease(s["client"], s["sources"], s["configuration"], preparation=s["preparation"])
    with pytest.raises(Rejected, match="original_creation"):
        s["preparation"].match_creation(s["creation"].replacement.parent)
    monkeypatch.setattr(controller, "PreparedHolderAttachment", lambda *a, **kw: object())
    directory = UnstartedSecretReservation(s["custody"], checksum(s["configuration"])).directory
    result = controller.prepare_binding_holder(
        stack=s["stack"],
        client=s["client"],
        custody=s["custody"],
        preparation=s["preparation"],
        resources=s["resources"],
        sources=s["sources"],
        configuration=s["configuration"],
        expected_reservation_directory=directory,
        attachment_options={},
        tls_context=s["tls"],
    )
    assert len(s["posts"]) == 1 and s["resources"].operator is result.operator
    assert result.operator.pre_release.successor is result.reservation
    assert result.reservation._read()["slots"]["secret"]["acknowledged"] is not None
    assert s["creation"]._read()["slots"]["secret"]["acknowledged"] is None
    with pytest.raises(Rejected, match="effects_not_started"):
        result.operator.guard(result.operator.binding)
    assert all(p.read_bytes() == raw for p, raw in s["retained"].items())


def run_binding_controller(s, monkeypatch):
    from platform_core import writer_binding_controller as controller
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    monkeypatch.setattr(controller, "PreparedHolderAttachment", lambda *a, **kw: object())
    directory = UnstartedSecretReservation(s["custody"], checksum(s["configuration"])).directory
    return controller.prepare_binding_holder(
        stack=s["stack"],
        client=s["client"],
        custody=s["custody"],
        preparation=s["preparation"],
        resources=s["resources"],
        sources=s["sources"],
        configuration=s["configuration"],
        expected_reservation_directory=directory,
        attachment_options={},
        tls_context=s["tls"],
    )


def age_binding_sources(s, seconds):
    from datetime import timedelta

    selected = s["sources"].runner_selected
    stamp = (s["creation"].plan.catalog.clock() - timedelta(seconds=seconds)).isoformat()
    selected["selected_at"] = stamp
    selected["state_observation"]["started_at"] = stamp
    selected["state_observation"]["observed_at"] = stamp
    s["resources"].selected_sha256 = checksum(s["resources"].selected)


@pytest.mark.parametrize("age", [31, 90])
def test_binding_release_refreshes_after_preparation_delay_without_mutating_sources(
    binding_integration, monkeypatch, age
):
    s = binding_integration
    age_binding_sources(s, age)
    before = deepcopy(s["sources"].runner_selected)
    source_scope = s["sources"].scope()
    reads = []
    for name, obj, attribute in [
        ("role", s["sources"].runner_api, "snapshot"),
        ("state", s["resources"].state, "collect"),
        ("associations", s["resources"].associations, "call"),
    ]:
        original = getattr(obj, attribute)

        def observe(*args, _name=name, _original=original, **kwargs):
            reads.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(obj, attribute, observe)
    result = run_binding_controller(s, monkeypatch)
    assert s["sources"].runner_selected == before and s["sources"].scope() == source_scope
    assert set(reads) == {"role", "state", "associations"}
    assert len(s["posts"]) == 1 and result.operator.sources is s["sources"]
    assert result.reservation._read()["slots"]["secret"]["acknowledged"] is not None
    assert all(p.read_bytes() == raw for p, raw in s["retained"].items())


def test_binding_controller_lost_acknowledgment_never_resends(binding_integration, monkeypatch):
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = binding_integration

    def lost():
        raise TimeoutError("simulated-accepted-request-with-lost-response")

    s["after_post"] = lost
    directory = UnstartedSecretReservation(s["custody"], checksum(s["configuration"])).directory
    with pytest.raises(TimeoutError):
        run_binding_controller(s, monkeypatch)
    before = (directory / "reservation.json").read_bytes()
    assert json.loads(before)["slots"]["secret"]["acknowledged"] is None
    with pytest.raises(Rejected):
        run_binding_controller(s, monkeypatch)
    assert len(s["posts"]) == 1 and (directory / "reservation.json").read_bytes() == before
    assert all(p.read_bytes() == raw for p, raw in s["retained"].items())


@pytest.mark.parametrize("fault", ["path", "tls", "attachment"])
def test_binding_controller_static_failure_does_not_consume_send(binding_integration, monkeypatch, fault):
    import ssl

    from platform_core import writer_binding_controller as controller
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = binding_integration
    directory = UnstartedSecretReservation(s["custody"], checksum(s["configuration"])).directory
    monkeypatch.setattr(controller, "PreparedHolderAttachment", lambda *a, **kw: object())
    tls, selected = s["tls"], directory
    if fault == "path":
        selected = directory.with_name("unreviewed")
    elif fault == "tls":
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    else:

        def fail(*args, **kwargs):
            raise RuntimeError("simulated-static-attachment-failure")

        monkeypatch.setattr(controller, "PreparedHolderAttachment", fail)
    with pytest.raises((Rejected, RuntimeError)):
        controller.prepare_binding_holder(
            stack=s["stack"],
            client=s["client"],
            custody=s["custody"],
            preparation=s["preparation"],
            resources=s["resources"],
            sources=s["sources"],
            configuration=s["configuration"],
            expected_reservation_directory=selected,
            attachment_options={},
            tls_context=tls,
        )
    assert not directory.exists() and not s["preparation"].claim_path.exists() and not s["posts"]
    assert not list(s["preparation"].directory.iterdir())


def test_binding_delivery_preserves_forks_and_dispatches_only_new_job(binding_integration):
    import fcntl

    from test_writer_delivery import gh, ready

    s = binding_integration
    report = s["make_delivery"](create=True).inspect_parents()
    assert report["branch_ancestry"] == {
        "unissued_sha256": hashlib.sha256(s["unused_path"].read_bytes()).hexdigest(),
        "failed_branch_sha256": hashlib.sha256(s["branch_path"].read_bytes()).hexdigest(),
        "failed_run_id": 124,
    }
    directory = report["directory"]
    directory.mkdir(parents=True, mode=0o700)
    before = gh(s["setup"])
    with s["make_delivery"](create=True) as delivery:
        scopes, ancestor = [], s["preparation"]
        for i in range(7):
            scopes.append(ancestor.scope)
            delivery._historical_preparation_scope(ancestor.scope)
            if i < 6:
                ancestor = ancestor.retained_preparation
        with pytest.raises(Rejected, match="historical_preparation_scope"):
            delivery._historical_preparation_scope("f" * 64)
        assert len(set(scopes)) == 7
        for path in (s["unused_path"], s["branch_path"]):
            with (path.parent / "delivery.lock").open("rb") as handle:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        ready(s["setup"], delivery)
        assert delivery._read()["steps"]["dispatch"]["response"]["workflow_run_id"] == 125
        nonce = delivery._read()["nonce"]
        assert nonce not in {
            json.loads(p.read_bytes())["nonce"] for p in (s["unused_path"], s["branch_path"])
        }
    assert gh(s["setup"])["secret_writes"] == before["secret_writes"] + 1
    assert gh(s["setup"])["dispatches"] == before["dispatches"] + 1
    assert all(p.read_bytes() == raw for p, raw in s["retained"].items())
    with s["make_delivery"](create=False) as reopened:
        with pytest.raises(Rejected, match="no_resend"):
            reopened.dispatch()


@pytest.mark.parametrize(
    "fault", ["published", "uncertain", "binding", "preparation", "parent", "unused", "grant"]
)
def test_binding_delivery_rejects_rehashed_invalid_branch(binding_integration, fault):
    from platform_core.publication_fence import durable_save

    s = binding_integration
    path = s["unused_path"] if fault == "unused" else s["branch_path"]
    row = json.loads(path.read_bytes())
    if fault == "published":
        row["steps"]["publish"] = {"state": "checked"}
    elif fault == "uncertain":
        row["steps"]["dispatch"]["state"] = "dispatched"
    elif fault == "binding":
        row["binding"] = {"foreign": True}
    elif fault == "preparation":
        row["scope"]["writer_preparation_scope"] = "f" * 64
    elif fault == "parent":
        row["scope"]["unissued_parent_sha256"] = "f" * 64
    elif fault == "unused":
        row["grant"] = {"unexpected": True}
    else:
        row["grant"]["binding_sha256"] = "f" * 64
    durable_save(path, row)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    kw = {"unissued_sha256" if fault == "unused" else "failed_branch_sha256": digest}
    # A changed unused digest selects a different canonical fork; never adopt the old path.
    with pytest.raises((Rejected, FileNotFoundError)):
        s["make_delivery"](create=True, **kw).inspect_parents()


@pytest.mark.parametrize("fault", ["success", "running", "attempt"])
def test_binding_delivery_rejects_nonfailed_or_repeated_job(binding_integration, fault):
    from test_writer_delivery import gh

    s = binding_integration
    value = gh(s["setup"])
    if fault == "success":
        value["prior_conclusion"] = "success"
    elif fault == "running":
        value["prior_status"] = "in_progress"
    else:
        value["prior_attempt"] = 2
    s["setup"]["path"].write_text(json.dumps(value))
    with pytest.raises(Rejected, match="run_not_failed"):
        s["make_delivery"](create=True).inspect_parents()


def test_binding_delivery_rejects_reused_branch_reply_without_retry(binding_integration):
    from test_writer_delivery import gh, prepare

    s = binding_integration
    directory = s["make_delivery"](create=True).inspect_parents()["directory"]
    directory.mkdir(parents=True, mode=0o700)
    with s["make_delivery"](create=True) as delivery:
        prepare(s["setup"], delivery)
        delivery.install_secret()
        value = gh(s["setup"])
        before = value["dispatches"]
        value["reply_id"] = 124
        s["setup"]["path"].write_text(json.dumps(value))
        with pytest.raises(Rejected, match="run_reply_reused"):
            delivery._validate_run_id(124)
        with pytest.raises(Rejected, match="unresolved_no_resend"):
            delivery.dispatch()
        record = (directory / "delivery.json").read_bytes()
        assert json.loads(record)["steps"]["dispatch"]["state"] == "returned"
        assert json.loads(record)["steps"]["dispatch"]["response"]["workflow_run_id"] == 124
        with pytest.raises(Rejected, match="no_resend"):
            delivery.dispatch()
        assert gh(s["setup"])["dispatches"] == before + 1
        assert (directory / "delivery.json").read_bytes() == record


@pytest.fixture
def unsent_recovery_case(binding_integration, tmp_path):
    from pathlib import Path

    from test_writer_delivery import ready

    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
    from platform_core.writer_context import REPOSITORY_ID
    from platform_core.writer_unsent_recovery import UnsentBindingRecoveryReview

    s = binding_integration
    root = s["creation"].selection.root
    ledger = tmp_path / "recovery-ledger"
    ledger.mkdir(mode=0o700)
    reservation = UnstartedSecretReservation(s["custody"], checksum(s["configuration"]))
    reservation.reserve()
    directory = s["make_delivery"](create=True).inspect_parents()["directory"]
    directory.mkdir(parents=True, mode=0o700)
    with s["make_delivery"](create=True) as delivery:
        ready(s["setup"], delivery)
    s["expire"](directory / "delivery.json")
    row = json.loads((directory / "delivery.json").read_bytes())

    def pin(p):
        i = p.stat()
        return dict(
            device=i.st_dev,
            inode=i.st_ino,
            size=i.st_size,
            mode=i.st_mode & 0o777,
            owner=i.st_uid,
            sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        )

    def save(p, value):
        p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        p.write_text(json.dumps(value))
        p.chmod(0o600)

    creation = s["creation"].directory / "creation.json"
    intake = ledger / "binding-recovery-intake/files.json"
    save(
        intake,
        {
            "retained_files": {str(p): pin(p) for p in [creation, s["unused_path"], s["branch_path"]]},
            "observed_operator_claim_sha256": s["preparation"].observed_claim_hash,
        },
    )
    scope = dict(
        binding=s["creation"].binding,
        binding_candidate_sha256=pin(intake)["sha256"],
        helper={
            "creation_directory": str(creation.parent),
            "creation_record_sha256": pin(creation)["sha256"],
            "original_selected": s["creation"].active_plan().selected,
        },
        secret_reservation_directory=str(reservation.directory),
        delivery_directory=str(directory),
        failed_branch_sha256=pin(s["branch_path"])["sha256"],
        unissued_delivery_record_sha256=pin(s["unused_path"])["sha256"],
        preparation_scope_sha256=s["preparation"].scope,
        operator_child_directory=str(s["preparation"].directory),
        operator_claim_path=str(s["preparation"].claim_path),
        workflow_id=s["sources"].publisher_holder.selected["workflow_id"],
    )
    window = ledger / "writer-binding-helper-window"
    save(
        window / "window-review.json",
        dict(scope=scope, scope_sha256=checksum(scope), controller_sha256="c" * 64),
    )
    save(
        window / "window-approval.json",
        dict(
            scope_sha256=checksum(scope),
            controller_sha256="c" * 64,
            explicit_owner_approval=True,
            published_scope_commit=row["scope"]["source"],
        ),
    )
    save(
        window / "window-execution.json",
        dict(
            scope_sha256=checksum(scope),
            controller_sha256="c" * 64,
            state="stopped_requires_review",
            stage="verify_writers",
            proofs_admitted=0,
            application_resource_deletions=0,
            shared_teardown=False,
        ),
    )
    save(window / "startup-profile-review.json", {"secret_body_sha256": checksum(s["configuration"])})
    cache = ledger / "writer-binding-helper-cache"
    cache_scope = {
        "original_configuration": "{}",
        "original_generation": 21,
        "restore": {"configurationValues": "{}"},
    }
    save(cache / "review.json", {"scope": cache_scope, "scope_sha256": checksum(cache_scope)})
    save(
        cache / "execution.json",
        {
            "scope_sha256": checksum(cache_scope),
            "stages": {
                "apply": {"result": "verified", "generation": 22},
                "restore": {"result": "verified", "generation": 23},
            },
        },
    )
    audit = ledger / "binding-helper-claimed-window-readback"
    save(
        audit / "result.json",
        dict(
            scope_sha256=checksum(scope),
            native_readback_succeeded=True,
            helper_phase="Pending",
            helper_process_started=False,
            configuration_secret_absent=True,
            cache_ready=True,
            cache_generation=23,
            application_health="Healthy",
            application_sync="Synced",
            service_only_deny_policies_present={
                "runner": False,
                "publisher_identity": False,
                "repository": False,
            },
            credential_samples=0,
            service_policy_installs=0,
        ),
    )
    save(
        audit / "current-holding-run.json",
        dict(
            id=row["steps"]["dispatch"]["response"]["workflow_run_id"],
            run_attempt=1,
            status="completed",
            conclusion="failure",
            head_sha=row["scope"]["source"],
            workflow_id=s["sources"].publisher_holder.selected["workflow_id"],
            path=".github/workflows/writer-probes.yml",
            event="workflow_dispatch",
            head_branch="main",
            repository={"id": REPOSITORY_ID},
        ),
    )
    files = [p for p in ledger.rglob("*") if p.is_file() and p != intake]
    files += [
        reservation.directory / "reservation.json",
        directory / "delivery.json",
        directory / "delivery.lock",
    ]
    operator = s["preparation"].directory
    i = operator.stat()
    manifest = ledger / "binding-helper-claimed-window-custody.json"
    value = dict(
        scope_sha256=checksum(scope),
        files={str(p): pin(p) for p in files},
        empty_operator_directory=dict(
            path=str(operator), device=i.st_dev, inode=i.st_ino, mode=i.st_mode & 0o777, owner=i.st_uid
        ),
    )
    save(manifest, value)

    def repin():
        value["files"] = {str(p): pin(p) for p in files}
        save(manifest, value)

    return dict(
        s=s,
        ledger=ledger,
        root=root,
        manifest=manifest,
        scope=scope,
        files=files,
        save=save,
        repin=repin,
        review=lambda preparation=None: UnsentBindingRecoveryReview(
            root, ledger, pin(manifest)["sha256"], preparation=preparation
        ),
    )


def test_unsent_recovery_plan_holds_history_without_creating_successors(unsent_recovery_case):
    from pathlib import Path

    s = unsent_recovery_case
    before = {p: p.read_bytes() for p in s["files"]}
    with s["review"]() as review:
        plan = review.plan()
        assert plan["execution_ready"] is plan["retry_authorized"] is False
        assert plan["fresh_native_observation"] is False and plan["native_writes"] == 0
        assert len(set(plan["paths"].values())) == 3
        assert all(not Path(p).exists() for p in plan["paths"].values())
        with pytest.raises(BlockingIOError):
            with s["review"]():
                pytest.fail("A second reviewer cannot borrow locked custody")
        assert review.plan() == plan
    assert {p: p.read_bytes() for p in before} == before
    with pytest.raises(Rejected):
        review.plan()


def test_unsent_recovery_rejects_rehashed_invalid_history(unsent_recovery_case):
    from pathlib import Path

    s = unsent_recovery_case
    scope = s["scope"]
    reservation = Path(scope["secret_reservation_directory"]) / "reservation.json"
    delivery = Path(scope["delivery_directory"]) / "delivery.json"
    job = s["ledger"] / "binding-helper-claimed-window-readback/current-holding-run.json"
    cache = s["ledger"] / "writer-binding-helper-cache/execution.json"
    cases = [
        (reservation, lambda v: v.update(native_send_authorized=True)),
        (reservation, lambda v: v["slots"]["secret"].update(dispatched=True)),
        (reservation, lambda v: v["slots"]["secret"].update(send_claimed=True)),
        (reservation, lambda v: v["slots"]["secret"].update(acknowledged={})),
        (reservation, lambda v: v.update(schema=True)),
        (reservation, lambda v: v["selection"].update(parent_record_sha256="f" * 64)),
        (delivery, lambda v: v["steps"].update(publish={})),
        (delivery, lambda v: v.update(schema=True)),
        (delivery, lambda v: v["steps"]["secret"].update(request_sha256="invalid")),
        (job, lambda v: v.update(conclusion="success")),
        (job, lambda v: v.update(run_attempt=2)),
        (job, lambda v: v.update(head_sha="f" * 40)),
        (cache, lambda v: v["stages"]["restore"].update(result="returned")),
    ]
    for path, change in cases:
        original = path.read_bytes()
        value = json.loads(original)
        change(value)
        s["save"](path, value)
        s["repin"]()
        with pytest.raises(Rejected):
            with s["review"]():
                pytest.fail("Rehashing cannot legitimize progressed or mismatched history")
        path.write_bytes(original)
        s["repin"]()
    with s["review"]() as review:
        assert review.plan()["execution_ready"] is False


def test_unsent_recovery_refuses_progress_and_existing_candidate(unsent_recovery_case):
    from pathlib import Path

    s = unsent_recovery_case
    operator = Path(s["scope"]["operator_child_directory"])
    with s["review"]() as review:
        plan = review.plan()
        candidate = Path(plan["paths"]["secret_successor_directory"])
        candidate.mkdir(parents=True, mode=0o700)
        with pytest.raises(Rejected, match="successor_exists"):
            review.plan()
        candidate.rmdir()
        (operator / "unexpected").write_bytes(b"keep")
        with pytest.raises(Rejected, match="directory_changed"):
            review.current()
        (operator / "unexpected").unlink()
        assert review.plan() == plan
        named = s["ledger"] / "writer-binding-helper-window/window-execution.json"
        backup = named.with_suffix(".backup")
        named.rename(backup)
        named.symlink_to(backup)
        with pytest.raises(Rejected, match="canonical_path"):
            review.current()
        named.unlink()
        backup.rename(named)
        assert review.plan() == plan


@pytest.fixture
def unsent_binding_case(unsent_recovery_case, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    from test_writer_delivery import ready

    from platform_core import writer_binding_controller as controller
    from platform_core.publication_closure import PublicationRunReader
    from platform_core.writer_context import GithubHoldingReader
    from platform_core.writer_resource_reads import ConnectedWriterResources
    from platform_core.writer_unsent_binding import UnsentBindingRecovery

    case = unsent_recovery_case
    s = case["s"]
    # These descriptions are already exclusively locked by the original
    # preparation/creation. The linked review must pin, not reacquire, them.
    case["files"].extend(
        [
            s["creation"].directory / "creation.lock",
            s["preparation"]._view.directory / "operator.lock",
        ]
    )
    case["repin"]()
    before = {p: p.read_bytes() for p in case["files"]}
    with case["review"](s["preparation"]) as review:
        recovery = UnsentBindingRecovery(review, s["preparation"], s["custody"])
        original = s["make_delivery"](create=True)
        args = (
            original.selection,
            original.catalog,
            original.github,
            original.s3,
            original.scope["bucket"],
            original.scope["owner"],
            original.scope["source"],
            original.scope["endpoint"],
            original.scope["ca_pem"],
        )
        kwargs = dict(
            original_creation=original.creation,
            parent_sha256=original.parent.digest,
            recovery_chain=original.recovery_chain,
            writer_preparation=original.writer_preparation,
            unstarted_custody=original.custody,
            unissued_sha256=original.scope["unissued_parent_sha256"],
            failed_branch_sha256=original.scope["failed_unissued_branch_sha256"],
        )
        observed = json.loads(
            (case["ledger"] / "binding-helper-claimed-window-readback/current-holding-run.json").read_text()
        )
        live_job = deepcopy(observed)
        original_run = original.github._run

        def github_read(argv, *a, **kw):
            if any(v.endswith("/actions/runs/" + str(observed["id"])) for v in argv):
                return json.dumps(live_job).encode()
            return original_run(argv, *a, **kw)

        monkeypatch.setattr(original.github, "_run", github_read)
        monkeypatch.setattr(controller, "PreparedHolderAttachment", lambda *a, **kw: object())
        original_sources = s["sources"]

        def make_delivery(**kw):
            return controller.prepare_binding_delivery(*args, recovery=recovery, **kwargs, **kw)

        def activate():
            if recovery._delivery is not None:
                return
            path = Path(recovery.plan["paths"]["delivery_successor_directory"])
            path.mkdir(parents=True, mode=0o700)
            delivery = s["stack"].enter_context(make_delivery(create=True))
            ready(s["setup"], delivery)
            run_id = delivery._read()["steps"]["dispatch"]["response"]["workflow_run_id"]
            previous = original_sources.publisher_holder
            selected = deepcopy(previous.selected)
            selected["context"] = {"source": delivery.scope["source"], "run_id": str(run_id), "attempt": "1"}
            selected["job_id"] += 100

            def holding_read(path):
                if path.startswith("actions/workflows/publish.yml/"):
                    return original_sources.publications.reader.read(path)
                old_path = path.replace(
                    "actions/runs/" + str(run_id), "actions/runs/" + previous.selected["context"]["run_id"]
                )
                value = deepcopy(previous.reader.read(old_path))
                if "jobs?" in path:
                    for job in value["jobs"]:
                        job.update(id=selected["job_id"], run_id=run_id, head_sha=delivery.scope["source"])
                elif path.startswith("actions/runs/"):
                    value.update(id=run_id, head_sha=delivery.scope["source"])
                return value

            holder = GithubHoldingReader(
                recovery.preparation.binding,
                selected,
                SimpleNamespace(repository=previous.reader.repository, read=holding_read),
                previous.guard,
                clock=previous.clock,
            )
            holder.collect()
            previous_resources = s["resources"]
            resources = ConnectedWriterResources(
                previous_resources.identity,
                previous_resources.catalog,
                previous_resources.tool.path,
                previous_resources.tool.digest,
                read_pool=previous_resources.read_pool,
            )
            resources.select()
            sources = resources.sources(
                holder,
                original_sources.runner_holder,
                PublicationRunReader(holder.reader, original_sources.publications.repository_id),
                original_sources.jobs,
                original_sources.deployment_selection,
                original_sources.deployment_reader,
            )
            s["resources"], s["sources"] = resources, sources
            s["configuration"] = s["creation"].active_plan().configuration(sources, args[-2], args[-1])

        def release(**overrides):
            activate()
            values = dict(
                stack=s["stack"],
                client=s["client"],
                custody=s["custody"],
                preparation=s["preparation"],
                resources=s["resources"],
                sources=s["sources"],
                configuration=s["configuration"],
                expected_reservation_directory=Path(recovery.plan["paths"]["secret_successor_directory"]),
                attachment_options={},
                tls_context=s["tls"],
                recovery=recovery,
            )
            values.update(overrides)
            return controller.prepare_binding_holder(**values)

        yield dict(
            case=case,
            s=s,
            recovery=recovery,
            review=review,
            release=release,
            make_delivery=make_delivery,
            activate=activate,
            original_sources=original_sources,
            live_job=live_job,
            observed=observed,
        )
        assert {p: p.read_bytes() for p in before} == before


def test_unsent_binding_controller_uses_new_send_and_original_owned_initialization(unsent_binding_case):
    from pathlib import Path

    from platform_core.writer_unsent_binding import UnsentBindingSecretReservation

    t = unsent_binding_case
    s, recovery = t["s"], t["recovery"]
    target = Path(recovery.plan["paths"]["secret_successor_directory"])
    with pytest.raises(Rejected, match="active_delivery_required"):
        recovery.match(s["preparation"], s["creation"])
    with pytest.raises(Rejected, match="reservation_path"):
        t["release"](expected_reservation_directory=target.with_name("other"))
    assert not target.exists() and not s["posts"]
    with pytest.raises(Rejected, match="publisher_context_changed"):
        recovery.match_sources(t["original_sources"])
    with pytest.raises(Rejected, match="recovery_type"):
        t["release"](recovery={"scope": recovery.scope})
    age_binding_sources(s, 90)
    frozen = deepcopy(s["sources"].runner_selected)
    result = t["release"]()
    assert type(result.reservation) is UnsentBindingSecretReservation
    assert result.reservation.directory == target and result.operator.continuation is s["preparation"]
    assert result.operator.pre_release.successor is result.reservation
    assert result.reservation._read()["slots"]["secret"]["acknowledged"] is not None
    assert s["sources"].runner_selected == frozen and len(s["posts"]) == 1
    assert s["preparation"].claim_path.exists()
    with pytest.raises(Rejected, match="empty_operator_claim"):
        t["review"].current()
    with pytest.raises(Rejected, match="effects_not_started"):
        result.operator.guard(result.operator.binding)
    with pytest.raises((Rejected, FileExistsError)):
        t["release"]()
    assert len(s["posts"]) == 1


def test_unsent_binding_uncertain_response_preserves_only_new_send(unsent_binding_case):
    from pathlib import Path

    t = unsent_binding_case
    s = t["s"]

    def lost():
        raise TimeoutError("simulated-accepted-secret-with-lost-response")

    s["after_post"] = lost
    with pytest.raises(TimeoutError):
        t["release"]()
    path = Path(t["recovery"].plan["paths"]["secret_successor_directory"]) / "reservation.json"
    before = path.read_bytes()
    record = json.loads(before)
    assert record["slots"]["secret"]["send_claimed"] is True
    assert record["slots"]["secret"]["acknowledged"] is None
    s["present"] = False
    with pytest.raises((Rejected, FileExistsError)):
        t["release"]()
    assert path.read_bytes() == before and len(s["posts"]) == 1


def test_unsent_binding_delivery_checks_current_failure_and_uses_distinct_job(unsent_binding_case):
    from pathlib import Path

    from test_writer_delivery import ready

    t = unsent_binding_case
    for field, value in [
        ("conclusion", "success"),
        ("run_attempt", 2),
        ("head_sha", "f" * 40),
        ("repository", {"id": 0}),
    ]:
        original = deepcopy(t["live_job"][field])
        t["live_job"][field] = value
        with pytest.raises(Rejected, match="parent_run_not_failed"):
            t["make_delivery"](create=True).inspect_parents()
        t["live_job"][field] = original
    report = t["make_delivery"](create=True).inspect_parents()
    path = Path(t["recovery"].plan["paths"]["delivery_successor_directory"])
    assert report["directory"] == path
    assert report["unsent_binding_ancestry"]["failed_binding_run_id"] == t["observed"]["id"]
    path.mkdir(parents=True, mode=0o700)
    with t["make_delivery"](create=True) as delivery:
        ready(t["s"]["setup"], delivery)
        row = delivery._read()
        old = json.loads((Path(t["case"]["scope"]["delivery_directory"]) / "delivery.json").read_bytes())
        assert row["nonce"] != old["nonce"]
        assert row["steps"]["dispatch"]["response"]["workflow_run_id"] != t["observed"]["id"]
    before = (path / "delivery.json").read_bytes()
    with pytest.raises(Rejected):
        with t["make_delivery"](create=True):
            pytest.fail("A retained delivery cannot be dispatched again")
    assert (path / "delivery.json").read_bytes() == before


def test_unsent_binding_reused_reply_is_returned_unchecked_and_never_resent(unsent_binding_case):
    from pathlib import Path

    from test_writer_delivery import gh, prepare

    t = unsent_binding_case
    path = Path(t["recovery"].plan["paths"]["delivery_successor_directory"])
    path.mkdir(parents=True, mode=0o700)
    with t["make_delivery"](create=True) as delivery:
        prepare(t["s"]["setup"], delivery)
        delivery.install_secret()
        row = gh(t["s"]["setup"])
        before = row["dispatches"]
        row["reply_id"] = t["observed"]["id"]
        t["s"]["setup"]["path"].write_text(json.dumps(row))
        with pytest.raises(Rejected, match="run_reply_reused"):
            delivery._validate_run_id(t["observed"]["id"])
        with pytest.raises(Rejected, match="unresolved_no_resend"):
            delivery.dispatch()
        saved = (path / "delivery.json").read_bytes()
        assert json.loads(saved)["steps"]["dispatch"]["state"] == "returned"
        with pytest.raises(Rejected, match="no_resend"):
            delivery.dispatch()
        assert (path / "delivery.json").read_bytes() == saved
        assert gh(t["s"]["setup"])["dispatches"] == before + 1


def test_unsent_window_releases_through_the_original_controller(
    unsent_binding_case, window_controller, monkeypatch
):
    import time

    t, m = unsent_binding_case, window_controller
    t["activate"]()
    s = t["s"]
    monkeypatch.setattr(m, "server_context", lambda: s["tls"])
    live = dict(
        startup_diagnostics={"started": time.perf_counter(), "checkpoints": []},
        stack=s["stack"],
        client=s["client"],
        custody=s["custody"],
        preparation=s["preparation"],
        resources=s["resources"],
        recovery=t["recovery"],
        scope={"secret_reservation_directory": t["recovery"].plan["paths"]["secret_successor_directory"]},
        tools={"aws": m.HERE, "kubectl": m.HERE},
        installed={
            "kubectl_binary_sha256": "a" * 64,
            "aws_binary_sha256": "b" * 64,
            "attach_kubeconfig": str(m.HERE),
            "kubeconfig_sha256": "c" * 64,
        },
    )
    for name in ("publisher_ready", "deployment_observed", "sources_prepared"):
        m.startup_checkpoint(live, name)
    with pytest.raises(Rejected, match="controller_checkpoint"):
        t["release"](checkpoint={})
    operator = m.prepare_and_release_holder(live, s["sources"], s["configuration"])
    assert operator.continuation is s["preparation"]
    assert live["secret_reservation"].recovery is t["recovery"]
    assert live["secret_reservation"]._read()["slots"]["secret"]["acknowledged"] is not None
    checkpoints = live["startup_diagnostics"]["checkpoints"]
    assert len(s["posts"]) == 1
    assert [v["milestone"] for v in checkpoints] == list(m.STARTUP_MILESTONES[:6])
    assert [v["elapsed_seconds"] for v in checkpoints] == sorted(v["elapsed_seconds"] for v in checkpoints)


@pytest.mark.parametrize("failed_event", ["operator_assembled", "resources_bound_before_release"])
def test_reporting_failure_preserves_new_preparation_without_releasing_helper(
    unsent_binding_case, window_controller, failed_event
):
    import time

    t, m = unsent_binding_case, window_controller
    t["activate"]()
    s = t["s"]
    live = {"startup_diagnostics": {"started": time.perf_counter(), "checkpoints": []}}
    for name in m.STARTUP_MILESTONES[:3]:
        m.startup_checkpoint(live, name)

    def checkpoint(name):
        assert not s["posts"]
        assert (s["resources"].operator is not None) == (name == "resources_bound_before_release")
        m.startup_checkpoint(live, name)
        if name == failed_event:
            raise RuntimeError("simulated-startup-reporting-failure")

    with pytest.raises(RuntimeError, match="simulated-startup-reporting-failure"):
        t["release"](checkpoint=checkpoint)
    names = [v["milestone"] for v in live["startup_diagnostics"]["checkpoints"]]
    assert names == list(m.STARTUP_MILESTONES[: m.STARTUP_MILESTONES.index(failed_event) + 1])
    assert not s["posts"]
    with pytest.raises((Rejected, FileExistsError)):
        t["release"]()
    assert not s["posts"]


@pytest.fixture
def acknowledged_recovery_case(unsent_binding_case, request):
    from pathlib import Path

    from platform_core.writer_acknowledged_recovery import AcknowledgedBindingRecoveryReview

    t = unsent_binding_case
    s, case = t["s"], t["case"]
    result = t["release"]()
    plan = deepcopy(t["recovery"].plan)
    delivery = t["recovery"]._delivery
    if getattr(request, "param", False) == "expired":
        s["expire"](delivery.directory / "delivery.json")
    row = deepcopy(delivery._read())
    scope = deepcopy(case["scope"])
    scope["helper"]["new_pod_manifest"] = s["creation"].active_plan().manifest()
    scope.update(
        unsent_binding_plan=plan,
        unsent_binding_recovery_scope=t["recovery"].scope,
        secret_reservation_directory=str(result.reservation.directory),
        delivery_directory=str(delivery.directory),
        window_directory=plan["paths"]["window_directory"],
        cache={"generation": 23, "scope_sha256": "c" * 64},
        tls=row["scope"]["endpoint"],
        ca_sha256=hashlib.sha256(row["scope"]["ca_pem"].encode()).hexdigest(),
    )
    ledger = case["ledger"]
    key = checksum(
        {k: plan[k] for k in ("consumed_scope_sha256", "reservation_sha256", "failed_delivery_sha256")}
    )
    reviewdir = ledger / ("writer-unsent-review-" + key)
    window = Path(scope["window_directory"])
    cache = ledger / ("writer-unsent-cache-" + key)
    audit = ledger / "unsent-window-approved-independent-readback"
    save = case["save"]
    save(
        reviewdir / "window-review.json",
        dict(scope=scope, scope_sha256=checksum(scope), controller_sha256="d" * 64),
    )
    save(
        reviewdir / "window-approval.json",
        dict(
            scope_sha256=checksum(scope),
            controller_sha256="d" * 64,
            published_scope_commit=row["scope"]["source"],
            explicit_owner_approval=True,
        ),
    )
    save(
        window / "window-execution.json",
        dict(
            scope_sha256=checksum(scope),
            controller_sha256="d" * 64,
            state="stopped_requires_review",
            stage="verify_writers",
            proofs_admitted=0,
            application_resource_deletions=0,
            shared_teardown=False,
        ),
    )
    save(window / "startup-profile-review.json", dict(secret_body_sha256=checksum(s["configuration"])))
    save(
        window / "startup-diagnostics.json",
        dict(
            outcome="stopped",
            checkpoints=[
                dict(milestone=n, elapsed_seconds=i)
                for i, n in enumerate(["publisher_ready", "deployment_observed", "sources_prepared"])
            ],
        ),
    )
    save(
        cache / "execution.json",
        dict(
            scope_sha256="c" * 64,
            stages={
                "apply": {"result": "verified", "generation": 24},
                "restore": {"result": "verified", "generation": 25},
            },
        ),
    )
    save(
        audit / "result.json",
        dict(
            scope_sha256=checksum(scope),
            native_readback_succeeded=True,
            original_helper_identity_verified=True,
            configuration_secret_present=True,
            helper_process_started=True,
            runner_authenticated=False,
            helper_phase="Running",
            cache_generation=25,
            cache_ready=True,
            cache_default_configuration=True,
            application_health="Healthy",
            application_sync="Synced",
            credential_samples=0,
            policy_installs=0,
            sql_proofs_admitted=0,
            service_only_deny_policies_present={
                "publisher_identity": False,
                "repository": False,
                "runner": False,
            },
        ),
    )
    ack = result.reservation._read()["slots"]["secret"]["acknowledged"]
    save(
        audit / "secret-native-metadata.json",
        dict(status=200, metadata={k: ack[k] for k in ("name", "namespace", "uid")}),
    )
    old_run = deepcopy(t["observed"])
    old_run.update(
        id=row["steps"]["dispatch"]["response"]["workflow_run_id"], head_sha=row["scope"]["source"]
    )
    save(audit / "holding-run.json", old_run)
    # Close all concrete transport/protocol owners before acquiring the new
    # read-only custody. No sender or capability is recreated from the files.
    t["review"].close()
    if getattr(request, "param", False):
        result.operator.close()
        delivery.close()
    else:
        s["stack"].close()
    operator = s["preparation"].directory
    parent = Path(json.loads((operator / "preparation.json").read_text())["parent"])
    files = [
        p
        for folder in (
            reviewdir,
            window,
            cache,
            audit,
            operator,
            delivery.directory,
            result.reservation.directory,
        )
        for p in folder.iterdir()
        if p.is_file()
    ]
    files += [
        s["preparation"].claim_path,
        *(
            parent / n
            for n in ("operator.lock", "acquisitions.lock", "publisher-fence.json", "runner-fence.json")
        ),
    ]
    manifest = ledger / "unsent-window-stopped-attempt-custody.json"

    def pin(p):
        i = p.stat()
        return dict(
            device=i.st_dev,
            inode=i.st_ino,
            size=i.st_size,
            mode=i.st_mode & 0o777,
            owner=i.st_uid,
            sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        )

    def repin():
        save(manifest, dict(scope_sha256=checksum(scope), files={str(p): pin(p) for p in files}))

    repin()
    return dict(
        root=case["root"],
        ledger=ledger,
        manifest=manifest,
        files=files,
        scope=scope,
        operator=operator,
        save=save,
        repin=repin,
        case=case,
        audit=audit,
        window=window,
        cache=cache,
        preparation=s["preparation"],
        creation=s["creation"],
        native_pod=deepcopy(s["native_pod_snapshot"]),
        configuration=deepcopy(s["configuration"]),
        acknowledgment=deepcopy(ack),
        review=lambda: AcknowledgedBindingRecoveryReview(case["root"], ledger, pin(manifest)["sha256"]),
    )


@pytest.mark.parametrize("acknowledged_recovery_case", [True], indirect=True)
def test_binding_recovery_connects_original_creation_and_completed_coordinator(
    acknowledged_recovery_case, monkeypatch
):
    import fcntl
    from datetime import timedelta

    from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
    from platform_core.writer_binding_recovery import BindingSecretAcknowledgment, review_binding_recovery
    from platform_core.writer_successor_secret_review import SuccessorSecretAcknowledgment

    t = acknowledged_recovery_case
    before = {p: p.read_bytes() for p in t["files"]}
    digest = hashlib.sha256(t["manifest"].read_bytes()).hexdigest()
    pod = deepcopy(t["native_pod"])
    now = t["preparation"].catalog.clock()
    pod["status"] = {
        "phase": "Failed",
        "containerStatuses": [
            {
                "name": "holder",
                "restartCount": 0,
                "state": {
                    "terminated": {
                        "exitCode": 1,
                        "startedAt": (now - timedelta(seconds=10)).isoformat(),
                        "finishedAt": (now - timedelta(seconds=1)).isoformat(),
                    }
                },
            }
        ],
    }
    secret = deepcopy(t["configuration"])
    secret["metadata"].update(uid=t["acknowledgment"]["uid"], resourceVersion="5")
    with pytest.raises(Rejected, match="original_protocol"):
        with review_binding_recovery(
            t["root"], t["ledger"], digest, preparation=None, creation=t["creation"]
        ):
            pytest.fail("Foreign protocol reached review")
    with review_binding_recovery(
        t["root"], t["ledger"], digest, preparation=t["preparation"], creation=t["creation"]
    ) as context:
        assert type(context.acknowledgment) is BindingSecretAcknowledgment
        assert context.acknowledgment.current() == t["acknowledgment"]
        checked = []
        original_current = context.review.current

        def counted_current():
            checked.append(True)
            return original_current()

        with monkeypatch.context() as patch:
            patch.setattr(context.review, "current", counted_current)
            context.current()
            assert len(checked) == 2  # One traversal per fresh walk.
            context.current()
            assert len(checked) == 4  # Neither walk is reused by a separate call.
            patch.setattr(
                context.review, "current", lambda: (_ for _ in ()).throw(Rejected("changed_custody"))
            )
            with pytest.raises(Rejected, match="changed_custody"):
                context.current()
        with (t["operator"] / "operator.lock").open("rb") as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(Rejected):
            SuccessorSecretAcknowledgment(
                t["creation"],
                parent_record_sha256=context.acknowledgment.parent_record_sha256,
                reservation_sha256=context.acknowledgment.pinned.digest,
                body_sha256=context.acknowledgment.body_sha256,
            )
        report = context.inspect_helper(pod, secret)
        assert (
            report["provided_snapshots_match"]
            and report["complete_coordinator_checked"]
            and report["existing_only_review"]
        )
        assert (
            not report["execution_ready"]
            and not report["creation_authorized"]
            and not report["deletion_authorized"]
        )
        assert (
            not report["authenticated_native_read_performed"]
            and not report["remote_credentials_absent_proven"]
        )
        with pytest.raises(Rejected, match="original_components"):
            AcknowledgedSuccessorReplacement(
                context.acknowledgment, pod, secret, writer_preparation=t["preparation"]
            )
        with pytest.raises(Rejected, match="child_claimed"):
            context.preparation.unprogressed()
        for target, field, value in [
            ("pod", "phase", "Running"),
            ("pod", "restart", 1),
            ("secret", "uid", "other"),
            ("secret", "body", "changed"),
        ]:
            p, q = deepcopy(pod), deepcopy(secret)
            if target == "pod" and field == "phase":
                p["status"]["phase"] = value
            elif target == "pod":
                p["status"]["containerStatuses"][0]["restartCount"] = value
            elif field == "uid":
                q["metadata"]["uid"] = value
            else:
                q["data"]["profile.json"] = value
            with pytest.raises(Rejected):
                context.inspect_helper(p, q)
        context.current()
    with pytest.raises(Rejected, match="components_changed"):
        context.current()
    t["preparation"].current()
    t["creation"]._read()
    with (t["operator"] / "operator.lock").open("rb") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert {p: p.read_bytes() for p in before} == before


def test_acknowledged_recovery_holds_complete_history_without_restoring_authority(acknowledged_recovery_case):
    import fcntl
    from pathlib import Path

    t = acknowledged_recovery_case
    before = {p: p.read_bytes() for p in t["files"]}
    with t["review"]() as review:
        plan = review.plan()
        assert plan["coordinator"].startswith("complete") and plan["configuration"].startswith("acknowledged")
        assert plan["historical_helper_phase"] == "Running"
        assert not any(
            plan[n]
            for n in (
                "execution_ready",
                "retry_authorized",
                "replacement_authorized",
                "deletion_authorized",
                "teardown_authorized",
                "sender_restored",
                "startup_deadline_restored",
                "remote_credentials_absent_proven",
                "native_configuration_body_verified",
                "fresh_native_observation",
            )
        )
        assert all(not Path(p).exists() for p in plan["paths"].values())
        with (t["operator"] / "operator.lock").open("rb") as held:
            with pytest.raises(BlockingIOError):
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        review.current()
    with pytest.raises(Rejected, match="components_changed"):
        review.current()
    assert {p: p.read_bytes() for p in before} == before


def test_acknowledged_recovery_rejects_rehashed_progress_and_broken_history(acknowledged_recovery_case):
    from pathlib import Path

    t = acknowledged_recovery_case
    paths = {
        "journal": t["operator"] / "acquisitions.json",
        "claim": Path(t["scope"]["operator_claim_path"]),
        "reservation": Path(t["scope"]["secret_reservation_directory"]) / "reservation.json",
        "run": t["audit"] / "holding-run.json",
        "audit": t["audit"] / "result.json",
        "cache": t["cache"] / "execution.json",
        "trace": t["window"] / "startup-diagnostics.json",
    }
    mutations = [
        ("journal", lambda v: v["slots"].update(new={})),
        ("claim", lambda v: v.update(directory_identity=[0, 0])),
        ("reservation", lambda v: v["slots"]["secret"].update(acknowledged=None)),
        ("reservation", lambda v: v["slots"]["secret"].update(send_claimed=False)),
        ("reservation", lambda v: v["slots"]["secret"]["acknowledged"].update(uid="different")),
        ("run", lambda v: v.update(conclusion="success")),
        ("run", lambda v: v.update(run_attempt=2)),
        ("audit", lambda v: v.update(helper_process_started=False)),
        ("audit", lambda v: v.update(policy_installs=1)),
        ("cache", lambda v: v["stages"]["restore"].update(result="returned")),
        ("trace", lambda v: v["checkpoints"].append(dict(milestone="operator_assembled", elapsed_seconds=3))),
    ]
    for name, mutate in mutations:
        path = paths[name]
        before = path.read_bytes()
        v = json.loads(before)
        mutate(v)
        t["save"](path, v)
        t["repin"]()
        try:
            with pytest.raises((Rejected, TypeError, KeyError)):
                with t["review"]():
                    pytest.fail(
                        "Rehashing cannot turn progressed or mismatched records into recovery authority"
                    )
        finally:
            path.write_bytes(before)
            t["repin"]()
    with t["review"]() as review:
        assert review.plan()["execution_ready"] is False


def test_acknowledged_recovery_refuses_candidate_reuse_and_changed_inventory(acknowledged_recovery_case):
    from pathlib import Path

    t = acknowledged_recovery_case
    with t["review"]() as review:
        plan = review.plan()
        candidate = Path(plan["paths"]["coordinator_review"])
        candidate.mkdir(mode=0o700, parents=True)
        with pytest.raises(Rejected, match="candidate_exists"):
            review.plan()
        candidate.rmdir()
        unexpected = t["operator"] / "unexpected.json"
        unexpected.write_text("{}")
        with pytest.raises(Rejected, match="directory_changed"):
            review.current()
        unexpected.unlink()
        assert review.plan() == plan


def acknowledged_terminal_snapshots(t):
    from datetime import timedelta

    pod = deepcopy(t["native_pod"])
    now = t["preparation"].catalog.clock()
    pod["status"] = {
        "phase": "Failed",
        "containerStatuses": [
            {
                "name": "holder",
                "restartCount": 0,
                "state": {
                    "terminated": {
                        "exitCode": 1,
                        "startedAt": (now - timedelta(seconds=10)).isoformat(),
                        "finishedAt": (now - timedelta(seconds=1)).isoformat(),
                    }
                },
            }
        ],
    }
    secret = deepcopy(t["configuration"])
    secret["metadata"].update(uid=t["acknowledgment"]["uid"], resourceVersion="5")
    return pod, secret


@pytest.mark.parametrize("acknowledged_recovery_case", [True], indirect=True)
def test_acknowledged_successor_keeps_consumed_parent_and_claims_only_one_new_directory(
    acknowledged_recovery_case,
):
    from types import SimpleNamespace

    from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
    from platform_core.writer_binding_recovery import review_binding_recovery

    t = acknowledged_recovery_case
    before = {p: p.read_bytes() for p in t["files"]}
    digest = hashlib.sha256(t["manifest"].read_bytes()).hexdigest()
    pod, secret = acknowledged_terminal_snapshots(t)
    with pytest.raises(Rejected, match="concrete_context"):
        AcknowledgedPreparationSuccessor(SimpleNamespace(), SimpleNamespace())
    with review_binding_recovery(
        t["root"], t["ledger"], digest, preparation=t["preparation"], creation=t["creation"]
    ) as context:
        retained = AcknowledgedSuccessorReplacement(
            context.acknowledgment, pod, secret, writer_preparation=context.preparation, existing_only=True
        )
        expected = context.review.plan()["paths"]["coordinator_review"]
        cap = AcknowledgedPreparationSuccessor(context, retained)
        assert str(cap.directory) == expected and not cap.directory.exists() and not cap.claim_path.exists()
        with cap:
            assert cap.retained_preparation is context.preparation
            with pytest.raises(Rejected, match="child_claimed"):
                context.preparation.unprogressed()
            replacement = AcknowledgedSuccessorReplacement(
                context.acknowledgment, pod, secret, writer_preparation=cap
            )
            assert (
                replacement.existing_only is False
                and replacement.depth == context.creation.replacement.depth + 1
            )
            proposal = HolderCreationJournal(
                context.creation.selection,
                RunnerHolderPod(cap.catalog, context.creation.plan.image),
                replacement=replacement,
                create=True,
            )
            assert not proposal.directory.exists()
            # A separate local coordinator does not make a still-live old grant reusable.
            from platform_core.writer_acknowledged_delivery import AcknowledgedPublisherDelivery

            d = t["case"]["s"]["setup"]
            proposal.directory.mkdir(parents=True, mode=0o700)
            with proposal:
                with pytest.raises(Rejected, match="expired_parent_required"):
                    AcknowledgedPublisherDelivery(
                        cap.selection,
                        cap.catalog,
                        d["github"],
                        d["sdk"],
                        "idp-state-abcdefghijklmnop",
                        "111122223333",
                        d["source"],
                        d["endpoint"],
                        d["certificates"]["ca"],
                        preparation=cap,
                        creation=proposal,
                        create=True,
                    )
            for field, value in [
                ("context", SimpleNamespace()),
                ("retained_helper", SimpleNamespace()),
                ("directory", cap.directory.with_name("other")),
            ]:
                original = getattr(cap, field)
                setattr(cap, field, value)
                with pytest.raises(Rejected):
                    cap.current()
                setattr(cap, field, original)
                cap.current()
            for field, value in [
                ("_ack_scope", "0" * 64),
                ("existing_only", False),
                ("parent_sha256", "0" * 64),
            ]:
                original = getattr(retained, field)
                setattr(retained, field, value)
                with pytest.raises(Rejected, match="context_changed"):
                    cap.current()
                setattr(retained, field, original)
                cap.current()
            cap.directory.mkdir(parents=True, mode=0o700)
            cap.claim_child()
            claim = cap.claim_path.read_bytes()
            assert not list(cap.directory.iterdir())
            with pytest.raises(Rejected, match="child_claimed"):
                cap.claim_child()
            with pytest.raises(Rejected, match="child_claimed"):
                replacement.unprogressed()
            assert cap.claim_path.read_bytes() == claim
        with pytest.raises(Rejected, match="not_open"):
            cap.current()
        with pytest.raises(Rejected, match="child_claimed"):
            with AcknowledgedPreparationSuccessor(context, retained):
                pytest.fail("Consumed child replayed")
        with pytest.raises((Rejected, FileNotFoundError)):
            with AcknowledgedPreparationSuccessor(context, retained, create=False):
                pytest.fail("Partial child reopened")
        assert context.creation.fd is not None
        context.current()
    assert {p: p.read_bytes() for p in t["files"]} == before


@pytest.fixture
def acknowledged_successor_case(acknowledged_recovery_case, binding_failed_parent, monkeypatch):
    import ssl
    import threading
    from contextlib import ExitStack
    from types import SimpleNamespace
    from uuid import uuid4

    import httpx
    from test_writer_delivery import ready
    from test_writer_pod import endpoint

    import platform_core.writer_acknowledged_controller as controller
    import platform_core.writer_bootstrap_deadline as bootstrap
    from platform_core.deletion_inventory import object_pin
    from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
    from platform_core.publication_closure import PublicationRunReader
    from platform_core.writer_acknowledged_controller import prepare_acknowledged_holder
    from platform_core.writer_acknowledged_delivery import AcknowledgedPublisherDelivery
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
    from platform_core.writer_attach import PodStdioHoldingReader
    from platform_core.writer_binding_recovery import review_binding_recovery
    from platform_core.writer_context import REPOSITORY_ID, STEP, GithubHoldingReader
    from platform_core.writer_release import HolderReleaseGate
    from platform_core.writer_startup import HolderStartupBudget

    # Expiry is tested separately with an advancing clock. This integration
    # fixture holds simulated time steady while CI performs real local IO.
    monkeypatch.setattr(bootstrap, "time", SimpleNamespace(monotonic=lambda: 0.0))

    t = acknowledged_recovery_case
    s = t["case"]["s"]
    d = s["setup"]
    before = {p: p.read_bytes() for p in t["files"]}
    pod, secret = acknowledged_terminal_snapshots(t)
    digest = hashlib.sha256(t["manifest"].read_bytes()).hexdigest()
    with ExitStack() as stack:
        context = stack.enter_context(
            review_binding_recovery(
                t["root"], t["ledger"], digest, preparation=t["preparation"], creation=t["creation"]
            )
        )
        retained = AcknowledgedSuccessorReplacement(
            context.acknowledgment, pod, secret, writer_preparation=context.preparation, existing_only=True
        )
        recovery_plan = context.review.plan()
        expected = recovery_plan["paths"]
        cap = stack.enter_context(AcknowledgedPreparationSuccessor(context, retained))
        replacement = AcknowledgedSuccessorReplacement(
            context.acknowledgment, pod, secret, writer_preparation=cap
        )
        plan = RunnerHolderPod(cap.catalog, context.creation.plan.image)
        creation = HolderCreationJournal(cap.selection, plan, replacement=replacement, create=True)
        creation.directory.mkdir(parents=True, mode=0o700)
        stack.enter_context(creation)
        newpod = deepcopy(t["native_pod"])
        newpod["metadata"].update(uid=str(uuid4()), resourceVersion="8")
        body = creation.prepare_pod()
        creation.dispatch("pod", body)
        creation.claim_send("pod", body)
        creation.acknowledge("pod", body, newpod)
        h = binding_failed_parent
        objects = h["s"]["objects"]
        plan.select(
            objects["namespace"],
            objects["service_account"],
            newpod,
            h["plan"].selected["context"]["issuer"],
            reviewed_pod_pin=object_pin(newpod, "Pod", plan.name, plan.namespace),
        )
        history = {}
        for path in context.review._raw:
            if path.name == "delivery.json":
                row = context.review._json(path)
                if "dispatch" in row["steps"]:
                    run = row["steps"]["dispatch"]["response"]["workflow_run_id"]
                    history[run] = dict(
                        id=run,
                        run_attempt=1,
                        status="completed",
                        conclusion="failure",
                        head_sha=row["scope"]["source"],
                        head_branch="main",
                        event="workflow_dispatch",
                        path=".github/workflows/writer-probes.yml",
                        workflow_id=context.review.scope["workflow_id"],
                        repository={"id": REPOSITORY_ID},
                    )
        original_run = d["github"]._run

        def github_read(argv, *args, **kwargs):
            for run, observed in history.items():
                if any(v.endswith("/actions/runs/" + str(run)) for v in argv):
                    return json.dumps(observed).encode()
            return original_run(argv, *args, **kwargs)

        monkeypatch.setattr(d["github"], "_run", github_read)
        args = (
            cap.selection,
            cap.catalog,
            d["github"],
            d["sdk"],
            "idp-state-abcdefghijklmnop",
            "111122223333",
            d["source"],
            d["endpoint"],
            d["certificates"]["ca"],
        )
        delivery = AcknowledgedPublisherDelivery(*args, preparation=cap, creation=creation, create=True)
        directory = delivery._directory_path(cap.binding)
        assert str(directory) == expected["delivery_review"]
        directory.mkdir(parents=True, mode=0o700)
        stack.enter_context(delivery)
        budget = HolderStartupBudget(cap.binding, plan.selected, cap.catalog.guard, clock=cap.catalog.clock)
        client = object.__new__(OriginalKubernetesClient)
        ORIGINAL_CLIENT.__init__(
            client,
            base_url="https://eks.invalid",
            transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected external request")),
        )
        stack.callback(ORIGINAL_CLIENT.close, client)
        client.creation, client.startup, client.release = creation, budget, HolderReleaseGate(budget)
        client._original_startup, client._original_release = budget, client.release
        client.catalog, client.clock = cap.catalog, cap.catalog.clock
        client.authenticated, client.poisoned = True, False
        client.creation_mutex = threading.Lock()
        client._current = lambda: None
        state = {"posts": [], "present": False, "after_post": lambda: None}

        def pending():
            assert creation.read_selected_plan()[1].selected == plan.selected

        def absent(kind):
            if kind != "secret" or state["present"]:
                raise Rejected("fixture_secret_not_absent")

        def post(path, *, json, **kwargs):
            handoff = client._pending_secret_release
            handoff._authorize(client, json)
            assert state["resources"].operator is handoff._operator
            assert budget.state == "prepared" and client.release.state == "waiting"
            state["posts"].append(path)
            state["present"] = True
            returned = deepcopy(json)
            returned["metadata"].update(uid=str(uuid4()), resourceVersion="9")
            state["after_post"]()
            return httpx.Response(201, json=returned)

        client._pending_holder, client._absent_creation, client.post = pending, absent, post
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = tls.maximum_version = ssl.TLSVersion.TLSv1_3
        monkeypatch.setattr(controller, "PreparedHolderAttachment", lambda *a, **kw: object())
        original_sources = s["sources"]

        def activate():
            ready(d, delivery)
            run = delivery._read()["steps"]["dispatch"]["response"]["workflow_run_id"]
            previous = original_sources.publisher_holder
            started = previous.clock().isoformat()
            selected = deepcopy(previous.selected)
            selected["context"] = {"source": delivery.scope["source"], "run_id": str(run), "attempt": "1"}
            selected["job_id"] += 200

            def read(path):
                if path.startswith("actions/workflows/publish.yml/"):
                    return original_sources.publications.reader.read(path)
                oldpath = path.replace(
                    "actions/runs/" + str(run), "actions/runs/" + previous.selected["context"]["run_id"]
                )
                value = deepcopy(previous.reader.read(oldpath))
                if "jobs?" in path:
                    for job in value["jobs"]:
                        job.update(
                            id=selected["job_id"],
                            run_id=run,
                            head_sha=delivery.scope["source"],
                            started_at=started,
                        )
                        next(step for step in job["steps"] if step["name"] == STEP)["started_at"] = started
                elif path.startswith("actions/runs/"):
                    value.update(id=run, head_sha=delivery.scope["source"])
                return value

            holder = GithubHoldingReader(
                cap.binding,
                selected,
                SimpleNamespace(repository=previous.reader.repository, read=read),
                previous.guard,
                clock=previous.clock,
            )
            holder.collect()
            runner = PodStdioHoldingReader(
                cap.binding, plan.selected, client, cap.catalog.guard, clock=cap.catalog.clock
            )
            resources = binding_fixture_resources(cap.resources)
            sources = resources.sources(
                holder,
                runner,
                PublicationRunReader(holder.reader, original_sources.publications.repository_id),
                original_sources.jobs,
                original_sources.deployment_selection,
                original_sources.deployment_reader,
            )
            state.update(resources=resources, sources=sources)
            state["configuration"] = creation.prepare_secret(
                sources, endpoint(d["certificates"]), d["certificates"]["ca"]
            )
            cap.directory.mkdir(parents=True, mode=0o700)

        def release(**overrides):
            values = dict(
                stack=stack,
                client=client,
                preparation=cap,
                resources=state["resources"],
                sources=state["sources"],
                configuration=state["configuration"],
                attachment_options={},
                tls_context=tls,
            )
            values.update(overrides)
            return prepare_acknowledged_holder(**values)

        yield dict(
            t=t,
            stack=stack,
            context=context,
            cap=cap,
            creation=creation,
            delivery=delivery,
            history=history,
            state=state,
            setup=d,
            activate=activate,
            release=release,
            original_sources=original_sources,
            recovery_plan=recovery_plan,
            tls=tls,
            client=client,
            newpod=newpod,
            terminal_pod=pod,
            terminal_secret=secret,
        )
        assert context.creation.fd is not None
        assert {p: p.read_bytes() for p in before} == before


@pytest.mark.parametrize("acknowledged_recovery_case", ["expired"], indirect=True)
def test_acknowledged_controller_prepares_new_operator_before_one_secret_send(
    acknowledged_successor_case, monkeypatch
):
    from test_acknowledged_window import source_receipt

    import platform_core.writer_acknowledged_window as window
    from platform_core.publication_fence import durable_save
    from platform_core.writer_secret_release import PreparedSecretRelease

    t = acknowledged_successor_case
    cap, delivery, state = t["cap"], t["delivery"], t["state"]
    with pytest.raises(Rejected, match="checked_dispatch_required"):
        cap.match_sources(cap.selection, cap.catalog, t["original_sources"])
    with pytest.raises(Rejected, match="original_delivery"):
        cap.bind_delivery(delivery)
    t["activate"]()
    cap.match_sources(cap.selection, cap.catalog, state["sources"])
    with pytest.raises(Rejected, match="publisher_context_changed"):
        cap.match_sources(cap.selection, cap.catalog, t["original_sources"])
    with pytest.raises(Rejected, match="original_components"):
        t["release"](tls_context=object())
    with pytest.raises(Rejected, match="original_components"):
        t["release"](sources=t["original_sources"])
    assert not state["posts"] and not cap.claim_path.exists()
    age_binding_sources(
        dict(sources=state["sources"], resources=state["resources"], creation=t["creation"]), 90
    )
    frozen = deepcopy(state["sources"].runner_selected)
    original_body = deepcopy(state["configuration"])
    # Reproduce the stale frozen-bundle failure without claiming or sending.
    with monkeypatch.context() as patch:
        patch.setattr(PreparedSecretRelease, "_configuration_sources", lambda handoff: handoff.sources)
        with pytest.raises(Rejected, match="stale_observation"):
            PreparedSecretRelease(t["client"], state["sources"], state["configuration"], preparation=cap)
    assert not cap.claim_path.exists() and not state["posts"]
    events = []
    released, stages, failures = {}, [], []

    def native_check(scope):
        stages.append("preflight")
        cap.current()
        assert scope["preparation_scope_sha256"] == cap.scope

    def existing_helper(scope):
        stages.append("helper")
        cap.match_creation(t["creation"])

    def existing_delivery(scope):
        stages.append("delivery")
        assert cap._delivery is delivery
        delivery._current()

    def verify(scope):
        stages.append("verify")
        released["result"] = t["release"](checkpoint=events.append)

    source = "f" * 40
    hooks = window.AcknowledgedWindowHooks(
        source_current=lambda: source_receipt(window, source),
        published_controller=lambda *args: stages.append("publication"),
        native_preflight=native_check,
        replace_helper=existing_helper,
        prepare_delivery=existing_delivery,
        apply_cache=lambda scope: stages.append("cache"),
        verify_writers=verify,
        restore_cache_if_owned=lambda scope: stages.append("restore"),
    )
    adapter = window.AcknowledgedExecutionAdapter(
        cap, t["recovery_plan"], hooks, source_commit=source, native_scope={"intake_sha256": "c" * 64}
    )
    invoke = adapter._invoke

    def observe_stage(stage):
        try:
            return invoke(stage)
        except Exception as exc:
            failures.append((stage, exc))
            raise

    monkeypatch.setattr(adapter, "_invoke", observe_stage)
    adapter.write_review()
    durable_save(
        adapter.review_directory / "window-approval.json",
        {
            "scope_sha256": adapter.scope_sha256,
            "controller_sha256": adapter.controller_sha256,
            "published_scope_commit": source,
            "explicit_owner_approval": True,
        },
    )
    # Native hooks are simulated; the release still uses real journals and owners.
    try:
        finished = adapter.execute()
    except Rejected:
        if failures:
            stage, failure = failures[0]
            raise AssertionError(f"Simulated controller failed in {stage}") from failure
        raise
    assert stages == ["publication", "preflight", "helper", "delivery", "cache", "verify", "restore"]
    assert finished["state"] == "completed" and finished["native_writer_proof_claimed"] is False
    result = released["result"]
    assert events == ["operator_assembled", "resources_bound_before_release"]
    assert result.operator.continuation is cap and state["resources"].operator is result.operator
    assert result.handoff.successor is None and result.handoff.creation is t["creation"]
    assert len(state["posts"]) == 1
    assert state["sources"].runner_selected == frozen and state["configuration"] == original_body
    assert t["creation"]._read()["slots"]["secret"]["acknowledged"] is not None
    assert cap.claim_path.exists() and len(list(cap.directory.iterdir())) == 9
    # Publish checks remain available after claiming the child; no new job or grant is permitted.
    cap.match_sources(cap.selection, cap.catalog, state["sources"])
    for method in (delivery.prepare_grant, delivery.install_secret, delivery.dispatch):
        with pytest.raises(Rejected, match="child_claimed"):
            method()
    with pytest.raises(Rejected):
        t["release"]()
    assert len(state["posts"]) == 1


@pytest.mark.parametrize("acknowledged_recovery_case", ["expired"], indirect=True)
def test_acknowledged_delivery_rejects_changed_history_nonce_and_uncertain_reply(acknowledged_successor_case):
    from test_writer_delivery import gh

    t = acknowledged_successor_case
    delivery = t["delivery"]
    original = deepcopy(t["history"])
    oldrun = sorted(original)[-1]
    for field, bad in [
        ("status", "in_progress"),
        ("conclusion", "success"),
        ("run_attempt", 2),
        ("head_sha", "0" * 40),
        ("head_branch", "other"),
        ("event", "push"),
        ("workflow_id", 1),
        ("repository", {"id": 1}),
        ("path", ".github/workflows/other.yml"),
    ]:
        t["history"][oldrun][field] = bad
        with pytest.raises(Rejected, match="run_not_failed"):
            delivery._source()
        t["history"][oldrun] = deepcopy(original[oldrun])
    row = delivery._read()
    path = delivery.directory / "delivery.json"
    before = path.read_bytes()
    row["nonce"] = next(iter(delivery._history()[0]))
    t["t"]["save"](path, row)
    with pytest.raises(Rejected, match="nonce_reused"):
        delivery._read()
    path.write_bytes(before)
    delivery.prepare_grant(seconds=600)
    delivery.install_secret()
    ds = gh(t["setup"])
    ds["reply_id"] = oldrun
    t["setup"]["path"].write_text(json.dumps(ds))
    with pytest.raises(Rejected, match="unresolved_no_resend"):
        delivery.dispatch()
    retained = path.read_bytes()
    dispatched = gh(t["setup"])["dispatches"]
    assert delivery._read()["steps"]["dispatch"]["state"] == "returned"
    with pytest.raises(Rejected, match="unresolved_no_resend"):
        delivery.dispatch()
    assert gh(t["setup"])["dispatches"] == dispatched and path.read_bytes() == retained
    assert not t["cap"].claim_path.exists() and not t["state"]["posts"]


@pytest.mark.parametrize("acknowledged_recovery_case", ["expired"], indirect=True)
def test_acknowledged_controller_keeps_lost_secret_response_and_never_retries(acknowledged_successor_case):
    t = acknowledged_successor_case
    t["activate"]()

    def lost():
        raise TimeoutError("simulated-new-helper-configuration-acknowledgment-lost")

    t["state"]["after_post"] = lost
    with pytest.raises(TimeoutError):
        t["release"]()
    path = t["creation"].directory / "creation.json"
    before = path.read_bytes()
    slot = t["creation"]._read()["slots"]["secret"]
    assert slot["send_claimed"] is True and slot["acknowledged"] is None
    assert t["cap"].claim_path.exists() and len(t["state"]["posts"]) == 1
    with pytest.raises(Rejected):
        t["release"]()
    assert path.read_bytes() == before and len(t["state"]["posts"]) == 1


def stopped_native_manifest(t, stopped):
    """Pin the real old fixture journals at the same incomplete point as the stop."""
    from platform_core.publication_fence import durable_save
    from platform_core.writer_exchange import _canonical
    from platform_core.writer_stopped_preparation import StoppedPreparationReview, file_pin

    cap, creation, delivery = t["cap"], t["creation"], t["delivery"]
    body = t["state"]["configuration"]
    creation.dispatch("secret", body)
    creation.claim_send("secret", body)
    cap.claim_child()
    durable_save(cap.directory / "preparation.json", cap.receipt())
    lock = cap.directory / "operator.lock"
    lock.touch(mode=0o600, exist_ok=False)
    paths = dict(stopped["paths"])
    paths.update(
        creation=creation.directory / "creation.json",
        coordinator_claim=cap.claim_path,
        coordinator_receipt=cap.directory / "preparation.json",
        coordinator_lock=lock,
        delivery=delivery.directory / "delivery.json",
        delivery_lock=delivery.directory / "delivery.lock",
    )
    directories = dict(
        stopped["directories"],
        creation=creation.directory,
        coordinator=cap.directory,
        delivery=delivery.directory,
    )
    values = stopped["values"]
    publishing = t["state"]["sources"].publisher_holder
    values["selection"] = {
        "binding": cap.binding,
        "selected": creation.active_plan().selected,
        "image": creation.plan.image,
    }
    values["pod"] = deepcopy(t["native_pod"])
    old_scope = values["review"]["scope"]
    old_scope.update(
        binding=cap.binding,
        source_commit=publishing.selected["context"]["source"],
        preparation_scope_sha256=cap.scope,
        recovery_plan_sha256=checksum(
            {
                "paths": {
                    "coordinator_review": str(cap.directory),
                    "delivery_review": str(delivery.directory),
                    "window_review": str(directories["execution"]),
                },
            }
        ),
    )
    old_scope["native"]["helper"] = {
        "canonical_child_directory": str(creation.directory),
        "new_pod_manifest": creation.plan.manifest(),
        "predecessor_review": deepcopy(creation.replacement.review),
    }
    old_scope["native"]["workflow_id"] = publishing.selected["workflow_id"]
    values["assembled"]["recovery_plan"] = {
        "paths": {
            "coordinator_review": str(cap.directory),
            "delivery_review": str(delivery.directory),
            "window_review": str(directories["execution"]),
        },
    }
    values["startup_profile"]["secret_body_sha256"] = checksum(body)
    old_job = values["observed_outcome"]["holding_job"]
    row = delivery._read()
    old_job.update(
        run_id=row["steps"]["dispatch"]["response"]["workflow_run_id"],
        job_id=publishing.selected["job_id"],
        source=old_scope["source_commit"],
    )
    # The older reusable fixture uses a separate synthetic bucket. Model the
    # stopped working-account delivery against this fixture's actual backend.
    bucket = cap.resources.backend["bucket"]
    row["scope"]["bucket"] = row["grant"]["bucket"] = bucket
    row["grant"]["url"] = t["setup"]["sdk"].generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": f"holder-bootstrap/{checksum(cap.binding)}/{row['nonce']}/publisher.json",
            "ExpectedBucketOwner": row["scope"]["owner"],
        },
        ExpiresIn=600,
        HttpMethod="GET",
    )
    secret_name = f"IDP_HOLDER_{checksum(cap.binding)}_{row['nonce'].replace('-', '')}".upper()
    row["steps"]["secret"]["request_sha256"] = checksum(
        {
            "name": secret_name,
            "grant_sha256": hashlib.sha256(_canonical(row["grant"])).hexdigest(),
        }
    )
    delivery.close()
    durable_save(paths["delivery"], row)
    for name in ("review", "approval", "entry", "launch", "execution", "assembled", "observed_outcome"):
        values[name]["scope_sha256"] = checksum(old_scope)
    for name in (
        "selection",
        "pod",
        "review",
        "approval",
        "entry",
        "launch",
        "execution",
        "assembled",
        "observed_outcome",
        "startup_profile",
    ):
        durable_save(paths[name], values[name])
    manifest = stopped["manifest"]
    durable_save(
        manifest,
        {
            "schema": 1,
            "purpose": "stopped-writer-preparation-custody",
            "runtime": str(cap.selection.root),
            "ledger": str(manifest.parent),
            "files": {
                name: {"path": str(path), "pin": file_pin(path.stat(), path.read_bytes())}
                for name, path in paths.items()
            },
            "directories": {
                name: {
                    "path": str(path),
                    "identity": [path.stat().st_dev, path.stat().st_ino],
                    "names": sorted(p.name for p in path.iterdir()),
                }
                for name, path in directories.items()
            },
        },
    )
    return StoppedPreparationReview(manifest, hashlib.sha256(manifest.read_bytes()).hexdigest()), paths


@pytest.mark.parametrize("acknowledged_recovery_case", ["expired"], indirect=True)
@pytest.mark.parametrize(
    "lost_ack,failed_holder", [(False, False), (True, False), (False, True), (False, "lost_update")]
)
def test_retained_native_uses_real_delivery_coordinator_and_one_send(
    acknowledged_successor_case, binding_failed_parent, stopped, monkeypatch, lost_ack, failed_holder
):
    from datetime import datetime, timedelta
    from pathlib import Path
    from types import SimpleNamespace

    from test_writer_delivery import gh

    import platform_core.writer_bootstrap_deadline as deadline
    import platform_core.writer_retained_native as native
    import platform_core.writer_retained_recovery_execution as driver
    from platform_core.publication_fence import durable_save
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.writer_context import REPOSITORY_ID
    from platform_core.writer_delivery import PublisherDelivery
    from platform_core.writer_operator import _private_json
    from platform_core.writer_readers import DeploymentWriterReader
    from platform_core.writer_recovery_driver import _expectations
    from platform_core.writer_retained_account import RetainedAccountObservations
    from platform_core.writer_startup_connection import _matches_operator_reader

    t = acknowledged_successor_case
    t["activate"]()
    cap, state, setup = t["cap"], t["state"], t["setup"]
    (cap.selection.root / ".local/cloud").chmod(0o700)
    objects = binding_failed_parent["s"]["objects"]
    t["native_pod"] = t["newpod"]
    review, paths = stopped_native_manifest(t, stopped)
    original = {name: path.read_bytes() for name, path in paths.items()}
    t["creation"].close()
    if not lost_ack:
        changed = deepcopy(t["terminal_pod"])
        changed["status"]["containerStatuses"][0]["state"]["terminated"]["exitCode"] += 1
        with pytest.raises(Rejected, match="stopped_predecessor_mismatch"), review:
            native.AcknowledgedSuccessorReplacement.from_stopped_review(
                review, t["context"], changed, t["context"].preparation
            )
        review = type(review)(review.path, review.digest)
    with (
        review,
        native.open_stopped_creation(
            review,
            t["context"],
            t["terminal_pod"],
            None,
            objects["namespace"],
            objects["service_account"],
        ) as creation,
    ):
        client = t["client"]
        client.creation, client.identity = creation, cap.resources.identity
        client._pending_holder = lambda: creation.read_selected_plan()
        custody_client = object.__new__(OriginalKubernetesClient)
        ORIGINAL_CLIENT.__init__(custody_client, base_url="https://eks.invalid")
        t["stack"].callback(ORIGINAL_CLIENT.close, custody_client)
        custody_client.creation, custody_client.catalog = creation, cap.catalog
        custody_client.authenticated, custody_client.poisoned = True, False
        custody_client.startup = custody_client.release = None
        custody_client.clock = client.clock
        custody_client._pending_holder, custody_client._absent_creation = (
            client._pending_holder,
            client._absent_creation,
        )
        custody = UnstartedPodCustody(creation, custody_client, creation.pinned.digest)
        account = object.__new__(RetainedAccountObservations)
        account._cache_window = None
        account._review = review
        account._kube = SimpleNamespace(
            identity=client.identity, catalog=cap.catalog, reads=SimpleNamespace(clients={"s3": setup["sdk"]})
        )
        account._github = setup["github"]
        account._scope = scope = driver._scope(
            review, review.plan(), setup["source"], verify_writers=not lost_ack
        )
        account._expected = expected = _expectations(review, review.plan())
        account._configuration = account._prepared = None
        account._pin = checksum(scope)
        account._current = lambda checked: (
            review.current() if checked == scope else pytest.fail("scope drift")
        )
        old_publisher = state["sources"].publisher_holder
        old_run = expected["run"]["id"]
        new_run = 123 + gh(setup)["dispatches"]
        new_job = expected["job_id"] + 1

        reads = []
        elapsed = [0.0]

        def metadata(path):
            reads.append(path)
            # Charge each simulated GitHub request, including the reads before
            # the local deadline object exists, to the original job start.
            if not lost_ack:
                elapsed[0] += 4
            value = deepcopy(
                old_publisher.reader.read(path.replace(f"actions/runs/{new_run}", f"actions/runs/{old_run}"))
            )
            if "/jobs?" in path:
                value["jobs"][0].update(id=new_job, run_id=new_run)
            elif path.startswith(f"actions/runs/{new_run}"):
                value["id"] = new_run
            return value

        account._github_get = metadata
        if not lost_ack:
            init = deadline.PublisherBootstrapDeadline.__init__
            original_enter = native.OriginalWriterOperator.__enter__
            original_release = client.release_prepared_holder

            def clocked_budget(self, publisher_scope, started_at, wall):
                # Model discovery five seconds after the holding step begins.
                origin = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                init(
                    self,
                    publisher_scope,
                    started_at,
                    lambda: origin + timedelta(seconds=5 + elapsed[0]),
                    monotonic=lambda: elapsed[0],
                )

            def clocked_assembly(operator):
                result = original_enter(operator)
                # Model local initialization while the held publisher waits.
                elapsed[0] += 20
                return result

            def clocked_release(handoff):
                # Model the remaining send checks on the same original clock.
                elapsed[0] += 24
                return original_release(handoff)

            monkeypatch.setattr(client, "release_prepared_holder", clocked_release)
            monkeypatch.setattr(deadline.PublisherBootstrapDeadline, "__init__", clocked_budget)
            monkeypatch.setattr(native.OriginalWriterOperator, "__enter__", clocked_assembly)

        def observe(checked):
            account._current(checked)
            if account._prepared is not None:
                budget, publisher = account._prepared
                budget.remaining(publisher.scope)
            return {
                "namespace": objects["namespace"],
                "service_account": objects["service_account"],
                "pod": t["native_pod"],
                "configuration": {
                    "http_status": 404,
                    "namespace": expected["pod"]["namespace"],
                    "body": {
                        "apiVersion": "v1",
                        "kind": "Status",
                        "reason": "NotFound",
                        "code": 404,
                        "details": {"name": expected["secret_name"], "kind": "secrets"},
                    },
                },
                "run": dict(expected["run"], repository={"id": REPOSITORY_ID}),
                "job": {
                    "id": expected["job_id"],
                    "run_id": old_run,
                    "head_sha": expected["run"]["head_sha"],
                    "status": "completed",
                    "conclusion": "failure",
                },
                "cache": {
                    "addon_status": "ACTIVE",
                    "configuration": {},
                    "generation": 27,
                    "observed_generation": 27,
                    "ready": True,
                },
            }

        account.observe = observe
        previous = cap.resources
        resources = state["resources"] = ConnectedWriterResources(
            previous.identity,
            previous.catalog,
            previous.tool.path,
            previous.tool.digest,
            read_pool=previous.read_pool,
        )
        deployment = object.__new__(DeploymentWriterReader)
        deployment.client, deployment.binding = client, cap.binding
        deployment.selected = state["sources"].deployment_selection
        deployment.collect = state["sources"].deployment_reader
        monkeypatch.setattr(
            native,
            "PreparedHolderAttachment",
            lambda reader, preparation_budget=None, **values: SimpleNamespace(
                reader=reader, preparation_budget=preparation_budget, **values
            ),
        )

        def publish_fixture(delivery, operator, mailbox, *, preparation_budget):
            assert operator is resources.operator and preparation_budget is account._prepared[0]
            delivery._write_once(
                "publish",
                mailbox,
                lambda: {"status": 200},
                lambda value: value,
                lambda value: None,
                payload=mailbox,
            )

        mailboxes = SimpleNamespace(holder={"fixture": True}, operator={"fixture": False})
        signed = []

        def prepare_local_mailboxes(binding, bucket, owner, guard, sdk, *, clock):
            assert binding == cap.binding and bucket == resources.backend["bucket"]
            assert owner == resources.account and sdk is setup["sdk"]
            assert guard == resources.catalog.guard and clock == resources.catalog.clock
            signed.append(gh(setup)["dispatches"])
            return mailboxes

        monkeypatch.setattr(native, "prepare_mailboxes", prepare_local_mailboxes)

        def verify_fixture(
            stack,
            operator,
            attachment,
            tls,
            delivery,
            resources,
            budget,
            fixture,
            *,
            mailboxes,
            cache_guard,
        ):
            assert cache_guard is None
            assert _matches_operator_reader(operator.remote, operator.observations, attachment, operator)
            assert fixture == "sha256:" + "d" * 64
            assert attachment.preparation_budget is None
            if failed_holder:
                raise Rejected("fixture_publisher_deadline")
            delivery.publish(operator, mailboxes.holder, preparation_budget=budget)
            return {"credential_samples": 4, "publisher_denials": 16, "runner_state_denials": 2}

        monkeypatch.setattr(PublisherDelivery, "publish", publish_fixture)
        monkeypatch.setattr(native, "_verify_retained_writers", verify_fixture)
        # The initial publisher snapshot reads IAM and ECR independently of the job.
        # Charge a slow selection to the fetch budget only after dispatch.
        select = resources.publisher_api.snapshot
        selection_dispatches = []

        def slow_selection():
            dispatches = gh(setup)["dispatches"]
            selection_dispatches.append(dispatches)
            if len(selection_dispatches) == 1 and not lost_ack and dispatches > before["dispatches"]:
                elapsed[0] += 45
            return select()

        monkeypatch.setattr(resources.publisher_api, "snapshot", slow_selection)
        recovery = native.RetainedAccountRecovery(
            t["stack"],
            account,
            custody,
            client,
            resources,
            deployment,
            endpoint=setup["endpoint"],
            ca=setup["certificates"]["ca"],
            attachment_options={},
            tls_context=t["tls"],
        )
        if lost_ack:

            def lost():
                raise TimeoutError("simulated lost configuration response")

            state["after_post"] = lost
        failures = []
        invoke = driver._invoke

        def diagnostic(*args):
            try:
                return invoke(*args)
            except Exception as exc:
                failures.append(exc)
                raise

        monkeypatch.setattr(driver, "_invoke", diagnostic)
        approval = review.ledger / "fixture-approval.json"
        durable_save(
            approval,
            {
                "scope_sha256": checksum(scope),
                "controller_sha256": scope["controller_sha256"],
                "published_scope_commit": setup["source"],
                "explicit_owner_approval": True,
            },
        )

        def execute():
            return driver.execute_retained_recovery(
                review.path,
                review.digest,
                source_commit=setup["source"],
                approval=approval,
                hooks=recovery.hooks,
                verify_writers=not lost_ack,
            )

        before = gh(setup)
        try:
            result = execute()
        except Rejected as exc:
            expected_failure = (
                (
                    lost_ack
                    and isinstance(failures[0], TimeoutError)
                    or failed_holder
                    and str(failures[0]) == "fixture_publisher_deadline"
                )
                if failures
                else False
            )
            if not expected_failure:
                if failures:
                    raise AssertionError("retained native stage failed") from failures[0]
                raise
            assert "stopped_requires_review" in str(exc)
        else:
            assert not lost_ack and result["state"] == "writer_verification_observed"
            assert result["writer_verification_complete"] is True
            assert result["receipts"]["verify_writers"]["publisher_denials"] == 16
        after = gh(setup)
        # Polling and one render use the same selected publisher. A second
        # render would add eight 4-second reads and expire the original clock.
        assert selection_dispatches[0] == before["dispatches"]
        assert len(reads) == 10
        if not lost_ack:
            budget, publisher = account._prepared
            assert elapsed[0] == 84
            assert budget.remaining(publisher.scope) == 31
        assert signed == ([] if lost_ack else [before["dispatches"]])
        assert after["dispatches"] == before["dispatches"] + 1
        assert after["secret_writes"] == before["secret_writes"] + 1
        assert len(state["posts"]) == 1
        assert recovery.operator.directory == Path(scope["paths"]["coordinator"]) / "operator"
        assert {p.name for p in recovery.operator.directory.iterdir()} == JOURNALS | LOCKS | {RECEIPT}
        separate = _private_json(Path(scope["paths"]["configuration"]) / "reservation.json")[0]
        assert separate["slots"]["secret"]["send_claimed"] is True
        assert (separate["slots"]["secret"]["acknowledged"] is None) == lost_ack
        with pytest.raises(Rejected, match="already_started"):
            execute()
        assert len(state["posts"]) == 1 and gh(setup)["dispatches"] == after["dispatches"]
        assert {name: path.read_bytes() for name, path in paths.items()} == original
        if failed_holder:
            _check_preserved_working_account(
                t,
                review,
                scope,
                creation,
                account._configuration[1],
                objects,
                monkeypatch,
                lose_update=failed_holder == "lost_update",
            )


def _check_preserved_working_account(t, review, scope, creation, body, objects, monkeypatch, *, lose_update):
    from datetime import timedelta
    from pathlib import Path
    from uuid import uuid4

    from platform_core.deletion_inventory import object_pin
    from platform_core.holder_admission import holder_admission_revision
    from platform_core.publication_fence import durable_save
    from platform_core.runner_jobs import admission_objects, job_manifest
    from platform_core.writer_acknowledged_native import VerifiedWorkingCode, review_preserved_account
    from platform_core.writer_operator import _private_json

    cloud = review.runtime / ".local/cloud"
    coordinator = Path(scope["paths"]["coordinator"])
    entry = cloud / f"writer-retained-recovery-{coordinator.name}.entry.json"
    progress_path = cloud / f"writer-retained-recovery-{coordinator.name}.progress.json"
    progress = _private_json(progress_path)[0]
    # The simulator omits shared cache operations. Model the previously
    # verified restoration in the fixture's historical readback.
    durable_save(
        progress_path, {**progress, "failed_stage": "verify_writers", "cache_restoration": "verified"}
    )
    receipts = progress["receipts"]
    ack_path = Path(scope["paths"]["configuration"]) / "reservation.json"
    ack_row, ack_sha = _private_json(ack_path)
    pod = deepcopy(t["native_pod"])
    now = creation.plan.catalog.clock()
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
                        "startedAt": (now - timedelta(seconds=30)).isoformat(),
                        "finishedAt": now.isoformat(),
                    }
                },
            }
        ],
    }
    secret = deepcopy(body)
    secret["metadata"].update(uid=ack_row["slots"]["secret"]["acknowledged"]["uid"], resourceVersion="9")
    plan = creation.plan
    _, contract = job_manifest(
        plan.namespace,
        "example.invalid/runner@sha256:" + "a" * 64,
        {"service_id": plan.binding["service_id"], "operation_id": str(uuid4()), "generation": 1},
        "a" * 64,
    )
    policy, binding = admission_objects(plan.namespace, uuid4().hex[:12], contract["data"])[2:4]
    for obj in (policy, binding):
        obj["metadata"].update(uid=str(uuid4()), resourceVersion="1", generation=1)
    status = {"observedGeneration": 1, "typeChecking": {}}
    policy["status"] = status
    creator = "arn:aws:iam::111122223333:user/holder-test"
    policy = holder_admission_revision(
        plan,
        policy,
        binding,
        creator=creator,
        reviewed_pins={
            name: object_pin(obj, obj["kind"], obj["metadata"]["name"], None)
            for name, obj in (("policy", policy), ("binding", binding))
        },
    )["policy"]
    policy["status"] = status
    proof_dir = review.ledger / "preserved-launch-fixture"
    proof_dir.mkdir(mode=0o700)
    classification = proof_dir / "classification.json"
    account_review = {
        "parent_digests": {
            "entry": _private_json(entry)[1],
            "progress": _private_json(progress_path)[1],
            "acknowledgment": ack_sha,
            "delivery": receipts["prepare_delivery"]["record_sha256"],
        },
        "previous_scope_sha256": checksum(scope),
        "previous_manifest_sha256": review.digest,
        "retained_helper_pin": plan.selected["pod"],
        "acknowledged_secret_pin": ack_row["slots"]["secret"]["acknowledged"],
        "holding_run_id": receipts["prepare_delivery"]["run_id"],
        "configuration_body_sha256": checksum(body),
        "paths": {"recovery_classification": str(classification)},
    }
    durable_save(
        classification,
        {
            "review_scope_sha256": checksum(account_review),
            "consumed_configuration_preserved": True,
            "new_execution_authorized": False,
        },
    )
    account_review_path = proof_dir / "review-scope.json"
    durable_save(account_review_path, account_review)
    launch_plan = proof_dir / "failed-helper-recovery-plan.json"
    durable_save(
        launch_plan,
        {
            "kind": "failed-helper-recovery-plan",
            "execution_ready": False,
            "live_retry_authorized": False,
            "resource_deletions": 0,
            "cache_changes": 0,
            "previous_execution_scope_sha256": checksum(scope),
            "review_scope_sha256": _private_json(account_review_path)[1],
            "classification_sha256": _private_json(classification)[1],
            "holding_run_excluded": account_review["holding_run_id"],
            "parent_digests": {
                "claim": _private_json(coordinator / "operator.claim.json")[1],
                "reservation": ack_sha,
                "delivery": receipts["prepare_delivery"]["record_sha256"],
            },
            "preserved_objects": {
                "pod": account_review["retained_helper_pin"],
                "secret": account_review["acknowledged_secret_pin"],
            },
        },
    )
    suffix = "-" + checksum([creation.scope, ack_sha, pod["metadata"]["uid"]])[:10]
    absence = {
        kind: (
            404,
            {
                "apiVersion": "v1",
                "kind": "Status",
                "reason": "NotFound",
                "code": 404,
                "details": {"name": name + suffix, "kind": resource},
            },
        )
        for kind, name, resource in (("Pod", plan.name, "pods"), ("Secret", plan.secret_name, "secrets"))
    }
    originals = {
        "pod": pod,
        "secret": secret,
        "namespace": objects["namespace"],
        "account": objects["service_account"],
        "policy": policy,
        "binding": binding,
    }
    code = object.__new__(VerifiedWorkingCode)
    code.source_commit = t["setup"]["source"]
    code.current = lambda: {"source_commit": code.source_commit}
    code.file = lambda name: Path(__file__).resolve().parents[1] / name
    paths = [
        ack_path,
        entry,
        progress_path,
        coordinator / "operator.claim.json",
        Path(scope["paths"]["delivery"]) / "delivery.json",
        creation.pinned.path,
    ]
    retained_bytes = [path.read_bytes() for path in paths]
    creation.close()

    owners = code, review, t["context"], t["terminal_pod"]
    inputs = {
        "plan_path": launch_plan,
        "plan_sha256": _private_json(launch_plan)[1],
        "old_scope": scope,
        "originals": originals,
        "successor_absence": absence,
        "creator": creator,
    }

    with review_preserved_account(*owners, **inputs) as (child, admission, draft):
        assert child.fd is None and not child.directory.exists()
        assert child.plan.name == plan.name + suffix
        assert child.plan.secret_name == plan.secret_name + suffix
        assert draft["execution_authorized"] is admission["installation_approved"] is False
        assert draft["preserved_objects"] == {
            "pod": account_review["retained_helper_pin"],
            "secret": account_review["acknowledged_secret_pin"],
        }
        assert draft["helper_removals"] == draft["cache_changes"] == 0
        assert draft["shared_teardown"] is False
        child_directory = child.directory
    with (
        pytest.raises(Rejected, match="successor_absence_required"),
        review_preserved_account(
            *owners, **(inputs | {"successor_absence": {**absence, "Secret": (200, secret)}})
        ),
    ):
        pytest.fail("Refused an occupied successor name too late")
    with (
        pytest.raises(Rejected, match="original_acknowledged_stop"),
        review_preserved_account(*owners, **(inputs | {"old_scope": {**scope, "source_commit": "f" * 64}})),
    ):
        pytest.fail("Changed consumed scope was accepted")
    _check_preserved_installation(
        owners, inputs, draft, child_directory, proof_dir, monkeypatch, lose_update, t["setup"]
    )
    assert [path.read_bytes() for path in paths] == retained_bytes


def _check_preserved_installation(
    owners, inputs, draft, child_path, proof_dir, monkeypatch, lose_update, setup
):
    from contextlib import closing
    from types import SimpleNamespace
    from uuid import uuid4

    import httpx

    from platform_core import writer_preserved_installation as installer
    from platform_core.holder_admission import admitted_holder_labels, admitted_holder_spec
    from platform_core.publication_fence import durable_save
    from platform_core.writer_acknowledged_native import install_preserved_account
    from platform_core.writer_operator import _private_json

    code, _, context, _ = owners
    originals, names = inputs["originals"], draft["successor_names"]
    namespace = originals["namespace"]["metadata"]["name"]
    base = f"/api/v1/namespaces/{namespace}"
    pod_path, secret_path = base + "/pods/" + names["Pod"], base + "/secrets/" + names["Secret"]
    group = "/apis/admissionregistration.k8s.io/v1/"
    policy_path = group + "validatingadmissionpolicies/" + originals["policy"]["metadata"]["name"]
    objects = {
        base: originals["namespace"],
        base + "/serviceaccounts/terraform": originals["account"],
        base + "/pods/" + originals["pod"]["metadata"]["name"]: originals["pod"],
        base + "/secrets/" + originals["secret"]["metadata"]["name"]: originals["secret"],
        policy_path: deepcopy(originals["policy"]),
        group + "validatingadmissionpolicybindings/" + originals["binding"]["metadata"]["name"]: originals[
            "binding"
        ],
    }
    writes = []

    def request(req):
        path = req.url.path
        if req.method == "PUT":
            assert path == policy_path and not writes
            value = json.loads(req.content)
            assert value["metadata"]["resourceVersion"] == originals["policy"]["metadata"]["resourceVersion"]
            assert value["spec"]["variables"][:-1] == originals["policy"]["spec"]["variables"]
            assert value["spec"]["variables"][-1]["name"] == "successorHolderAllowed"
            writes.append("policy")
            value["metadata"].update(resourceVersion="2", generation=2)
            value["status"] = {"observedGeneration": 2, "typeChecking": {}}
            objects[path] = value
            if lose_update:
                raise httpx.ReadTimeout("simulated lost policy response")
            return httpx.Response(200, json=value)
        assert req.method == "GET", "unexpected write method"
        if path in objects:
            return httpx.Response(200, json=objects[path])
        assert path in (pod_path, secret_path)
        kind = "Pod" if path == pod_path else "Secret"
        status, value = inputs["successor_absence"][kind]
        return httpx.Response(status, json=value)

    def client(**kwargs):
        return ORIGINAL_CLIENT(base_url=kwargs["base_url"], transport=httpx.MockTransport(request))

    def pod_client(stack, reader, creation):
        assert creation.fd is not None

        def create(kind, body):
            assert kind == "pod" and body["metadata"]["name"] == names["Pod"]
            assert writes == ["policy"]
            writes.append("pod")
            creation.dispatch(kind, body)
            creation.claim_send(kind, body)
            pod = deepcopy(body)
            pod["metadata"].update(uid=str(uuid4()), resourceVersion="1", labels=admitted_holder_labels(body))
            pod["spec"] = admitted_holder_spec(body)
            # The initial create response can precede scheduling.
            creation.acknowledge(kind, body, pod)
            pod["spec"]["nodeName"] = "fixture-node"
            pod["status"] = {"phase": "Pending", "conditions": [{"type": "PodScheduled", "status": "True"}]}
            objects[pod_path] = pod

        return SimpleNamespace(create_holder=create)

    monkeypatch.setattr(installer, "httpx", SimpleNamespace(Client=client, HTTPTransport=lambda **_: None))
    monkeypatch.setattr(installer, "_pod_client", pod_client)
    reader = object.__new__(OriginalKubernetesClient)
    ORIGINAL_CLIENT.__init__(reader, base_url="https://eks.invalid", transport=httpx.MockTransport(request))
    reader.authenticated, reader.poisoned = True, False
    reader.creation = reader.release = reader.startup = None
    reader.catalog = context.creation.plan.catalog
    reader.identity = SimpleNamespace(
        selection=context.creation.selection, context={"principal_arn": draft["creator"]}
    )
    reader.selected_base_url, reader.tls = "https://eks.invalid", None
    reader._current, reader._token = lambda: None, lambda: "fixture-token"
    approval = proof_dir / "installation-approval.json"
    receipt = child_path.with_name(child_path.name + ".installation.json")
    # Match the private creation ancestors of the working account.
    child_path.parent.parent.chmod(0o700)
    child_path.parent.chmod(0o700)

    def run():
        return install_preserved_account(
            *owners,
            client=reader,
            approval_path=approval,
            approval_sha256=_private_json(approval)[1],
            **inputs,
        )

    with closing(reader):
        durable_save(
            approval,
            {
                "scope_sha256": "a" * 64,
                "source_commit": code.source_commit,
                "explicit_owner_approval": True,
            },
        )
        with pytest.raises(Rejected, match="explicit_approval_required"):
            run()
        assert not writes and not receipt.exists() and not child_path.exists()
        durable_save(
            approval,
            {
                "scope_sha256": checksum(draft),
                "source_commit": code.source_commit,
                "explicit_owner_approval": True,
            },
        )
        if lose_update:
            with pytest.raises(httpx.ReadTimeout):
                run()
            state = _private_json(receipt)[0]
            assert state["stage"] == "stopped_requires_review"
            assert state["failed_stage"] == "policy_send_claimed"
            assert writes == ["policy"] and state["pod_creates"] == 0
        else:
            state = run()
            assert state == _private_json(receipt)[0]
            assert state["stage"] == "scheduled_pending_secret_absent"
            assert state["selected"]["context"]["pod_name"] == names["Pod"]
            assert writes == ["policy", "pod"]
            assert state["policy_updates"] == state["pod_creates"] == 1
        with pytest.raises(Rejected, match="child_already_exists"):
            run()
    if not lose_update:
        from platform_core.writer_acknowledged_native import review_preserved_account
        from platform_core.writer_preserved_verification import PreservedPublisherDelivery
        from platform_core.writer_startup import HolderStartupBudget

        scope_path = proof_dir / "installation-scope.json"
        durable_save(scope_path, draft)
        journal = child_path / "creation.json"
        pins = (
            scope_path,
            _private_json(scope_path)[1],
            _private_json(receipt)[1],
            _private_json(journal)[1],
        )
        installed = {
            **originals,
            "policy": objects[policy_path],
            "successor_pod": objects[pod_path],
            "successor_secret_absence": inputs["successor_absence"]["Secret"],
        }
        options = {**inputs, "originals": installed, "successor_absence": None, "installed": pins}
        before = journal.read_bytes(), receipt.read_bytes()
        with review_preserved_account(*owners, **options) as (creation, preparation):
            assert creation.plan.selected == state["selected"]
            assert creation.plan.name == names["Pod"] and creation.plan.secret_name == names["Secret"]
            assert creation._read()["slots"]["secret"] is None
            budget = HolderStartupBudget(
                creation.binding,
                creation.plan.selected,
                preparation.catalog.guard,
                preserved_replacement=creation.replacement,
            )
            assert budget.state == "prepared"
            delivery = PreservedPublisherDelivery(
                preparation,
                creation,
                setup["github"],
                setup["sdk"],
                setup["source"],
                setup["endpoint"],
                setup["certificates"]["ca"],
            )
            assert delivery._directory_path(creation.binding) != preparation._late_delivery.path.parent
            old_run = delivery._history[-1][0]
            with pytest.raises(Rejected, match="preserved_verification_run_reused"):
                delivery._validate_run_id(old_run)
        changed = deepcopy(installed)
        changed["successor_pod"]["metadata"]["uid"] = str(uuid4())
        with pytest.raises(Rejected, match="holder_pod_reviewed_definition"):
            with review_preserved_account(*owners, **(options | {"originals": changed})):
                pytest.fail("Changed successor accepted")
        assert (journal.read_bytes(), receipt.read_bytes()) == before
        _check_consumed_successor_reopens_separately(owners, options, pins, setup)
    assert secret_path not in objects
    assert objects[base + "/pods/" + originals["pod"]["metadata"]["name"]] == originals["pod"]
    assert objects[base + "/secrets/" + originals["secret"]["metadata"]["name"]] == originals["secret"]


def _check_consumed_successor_reopens_separately(owners, options, pins, setup):
    from uuid import uuid4

    from platform_core.publication_fence import durable_save
    from platform_core.writer_acknowledged_native import review_preserved_account
    from platform_core.writer_attach import _PinnedFile
    from platform_core.writer_operator import _private_json
    from platform_core.writer_preserved_stop import PreservedStopCustody
    from platform_core.writer_preserved_verification import PreservedPublisherDelivery

    def pin(path):
        return _PinnedFile(path, _private_json(path)[1])

    _, review, _, _ = owners
    with review_preserved_account(*owners, **options) as (child, preparation):
        body = {"fixture": "old consumed configuration"}
        child._prepare("secret", body)
        child.dispatch("secret", body)
        child.claim_send("secret", body)
        old_creation = child.pinned.path
        preparation.directory.mkdir(mode=0o700, parents=True)
        preparation.claim_child()
        durable_save(preparation.directory / "preparation.json", preparation.receipt())
        old_claim = preparation.claim_path
        old_directory = preparation.directory
        old_delivery = old_directory.with_name(old_directory.name + ".delivery")
        old_delivery.mkdir(mode=0o700)
        late = _private_json(preparation._late_delivery.path)[0]
        stopped_run = late["steps"]["dispatch"]["response"]["workflow_run_id"] + 100
        late["steps"]["dispatch"]["response"]["workflow_run_id"] = stopped_run
        late["nonce"] = str(uuid4())
        old_delivery = old_delivery / "delivery.json"
        durable_save(old_delivery, late)
    retained = (old_creation, old_claim, old_delivery)
    original_bytes = [p.read_bytes() for p in retained]
    # The stop reader is exercised separately against the full stop manifest.
    # Simulate that reader's already validated pins around the real owners here.
    stop = object.__new__(PreservedStopCustody)
    stop._review = review
    stop._manifest = pin(pins[0])
    stop.claim, stop.creation, stop.delivery = pin(old_claim), pin(old_creation), pin(old_delivery)
    stop._progress = stop._manifest
    stop._pins = stop._manifest, stop.claim, stop.creation, stop.delivery, stop._progress
    stop._paths = {
        key: str(old_directory.with_name("recovered-" + key))
        for key in ("coordinator", "configuration", "delivery")
    }
    stop._paths_hash = checksum(stop._paths)
    options = {**options, "installed": (*pins[:3], stop.creation.digest), "stopped_writer": stop}
    with review_preserved_account(*owners, **options) as (child, recovered):
        assert recovered.directory == stop.path("coordinator")
        assert recovered.recovery_parent.directory == old_directory
        assert recovered.claim_path != old_claim
        assert child.pinned.path == old_creation
        delivery = PreservedPublisherDelivery(
            recovered,
            child,
            setup["github"],
            setup["sdk"],
            setup["source"],
            setup["endpoint"],
            setup["certificates"]["ca"],
        )
        assert delivery._directory_path(child.binding) == stop.path("delivery")
        with pytest.raises(Rejected, match="preserved_verification_run_reused"):
            delivery._validate_run_id(stopped_run)
    assert [p.read_bytes() for p in retained] == original_bytes
