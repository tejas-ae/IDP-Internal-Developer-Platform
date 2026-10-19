# ruff: noqa: F811
"""Real private files/controllers and generated signatures; all remote I/O is simulated."""

import json
import os
import stat
import subprocess
import sys
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
import test_writer_probe_credentials as credential_tests
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401
from test_writer_barriers import setup as barriers_case  # noqa: F401
from test_writer_probe_credentials import setup as issuer_case  # noqa: F401

from platform_core import writer_acquisition
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition import WriterAcquisitions


@pytest.fixture
def setup(barriers_case, request, monkeypatch, tmp_path):
    s = barriers_case
    monkeypatch.setattr(credential_tests, "SID", s["binding"]["service_id"])
    issuer = request.getfixturevalue("issuer_case")
    for kind in ("publisher", "runner"):
        issuer.roles[kind] = {k: s[kind].selected["role"][k] for k in ("name", "arn", "id")}
    contexts = {"publisher": deepcopy(issuer.execution), "runner": deepcopy(issuer.context)}
    directory = tmp_path / "acquisition"
    directory.mkdir(mode=0o700)
    state = {"context_fault": None}

    def context_reader(kind):
        stamp = issuer.now.isoformat()
        result = {"started_at": stamp, "observed_at": stamp, "context": deepcopy(contexts[kind])}
        if state["context_fault"] == "changed":
            result["context"]["foreign"] = True
        elif state["context_fault"] == "stale":
            result["started_at"] = (issuer.now - timedelta(seconds=31)).isoformat()
        elif state["context_fault"] == "reverse":
            result["observed_at"] = (issuer.now - timedelta(seconds=1)).isoformat()
        return result

    def open_driver(*, create=False):
        return WriterAcquisitions(
            directory,
            s["binding"],
            s["publisher"],
            s["runner"],
            contexts,
            context_reader,
            create=create,
            clock=issuer.clock,
        )

    def acquire(kind):
        def collect(begin, previous):
            collector = (
                credential_tests.collectors.publisher_session
                if kind == "publisher"
                else credential_tests.collectors.runner_session
            )
            return collector(
                s["binding"]["service_id"],
                credential_tests.ACCOUNT,
                issuer.roles[kind],
                contexts[kind],
                begin,
                previous=previous,
                clock=issuer.clock,
                reader=issuer.actor,
            )

        return collect

    state.update(
        s=s, issuer=issuer, contexts=contexts, directory=directory, open=open_driver, acquire=acquire
    )
    state["driver"] = open_driver(create=True)
    state["journal"] = lambda: json.loads((directory / "acquisitions.json").read_text())
    return state


def test_real_collectors_keep_old_sessions_across_the_original_three_barriers(setup):
    s, d, issuer = setup["s"], setup["driver"], setup["issuer"]
    old_p, _ = d.collect("publisher", "old", setup["acquire"]("publisher"))
    old_r, _ = d.collect("runner", "old", setup["acquire"]("runner"))
    assert s["publisher"].install("identity")
    later_p, receipt = d.collect("publisher", "later", setup["acquire"]("publisher"))
    assert receipt["different_snapshot_from_previous"]
    assert s["publisher"].install("repository") and s["runner"].install()
    issuer.agent_changes["AccessKeyId"] = "fixture-agent-new"
    later_r, receipt = d.collect("runner", "later", setup["acquire"]("runner"))
    journal = setup["journal"]()
    assert set(journal["slots"]) == writer_acquisition.SLOTS
    assert all(v["state"] == "observed" for v in journal["slots"].values())
    assert all(d.held[k] is v for k, v in [("publisher", old_p), ("runner", old_r)])
    assert old_p.verify()["session_sha256"] != later_p.verify()["session_sha256"]
    assert old_r.verify()["session_sha256"] != later_r.verify()["session_sha256"]
    assert not receipt["permission_denial_verified"] and not receipt["issued_after_barrier_verified"]
    text = json.dumps(journal)
    assert all(
        secret not in text
        for secret in [
            "fixture-access-",
            "fixture-secret",
            "fixture-session-token",
            "fixture-agent-access",
            "fixture-agent-secret",
            "fixture-agent-session",
            issuer.raw_pod_token,
        ]
    )
    assert s["p_api"].writes == ["identity", "repository"] and len(s["r_api"].writes) == 1


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_successful_slot_cannot_be_replayed_even_after_restart(setup, kind):
    setup["driver"].collect(kind, "old", setup["acquire"](kind))
    count = len(setup["issuer"].requests)
    with pytest.raises(Rejected, match="replay_refused"):
        setup["open"]().collect(kind, "old", setup["acquire"](kind))
    assert len(setup["issuer"].requests) == count


@pytest.mark.parametrize("point", ["dispatched", "observed"])
def test_lost_durable_save_acknowledgement_keeps_original_slot_and_never_reissues(setup, monkeypatch, point):
    original = writer_acquisition.durable_save

    def save(path, record):
        original(path, record)
        if record["slots"].get("publisher:old", {}).get("state") == point:
            raise OSError("saved but reply lost")

    monkeypatch.setattr(writer_acquisition, "durable_save", save)
    with pytest.raises(OSError):
        setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == point
    count = len(setup["issuer"].requests)
    assert count == (0 if point == "dispatched" else 2)
    monkeypatch.setattr(writer_acquisition, "durable_save", original)
    with pytest.raises(Rejected, match="replay_refused"):
        setup["open"]().collect("publisher", "old", setup["acquire"]("publisher"))
    assert len(setup["issuer"].requests) == count


def test_uncertain_exchange_preserves_dispatch_and_poisoned_instance(setup):
    def lost_exchange(begin, previous):
        def exchange(*args):
            raise TimeoutError("simulated issuer reply lost")

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(credential_tests.collectors, "exchange_token", exchange)
            return setup["acquire"]("publisher")(begin, previous)

    with pytest.raises(TimeoutError):
        setup["driver"].collect("publisher", "old", lost_exchange)
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"
    with pytest.raises(Rejected, match="restart_required"):
        setup["driver"].collect("runner", "old", setup["acquire"]("runner"))
    with pytest.raises(Rejected, match="replay_refused"):
        setup["open"]().collect("publisher", "old", setup["acquire"]("publisher"))


@pytest.mark.parametrize("change", ["intent", "generation", "run", "role", "pod", "stale", "reverse"])
def test_current_scope_drift_before_dispatch_prevents_issuer_io(setup, change):
    s = setup["s"]
    if change == "intent":
        s["catalog"]["service"]["desired_state"] = "present"
    elif change == "generation":
        s["catalog"]["service"]["generation"] += 1
    elif change == "run":
        s["catalog"]["operation"]["workflow_run_id"] = "another-run"
    elif change == "role":
        s["p_api"].value["role"]["id"] = "AROA" + "Z" * 17
    else:
        setup["context_fault"] = "changed" if change == "pod" else change
    with pytest.raises(Rejected):
        setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    assert not setup["issuer"].requests and not setup["journal"]()["slots"]


def test_scope_change_during_dispatch_save_stops_before_issuer_io(setup, monkeypatch):
    original = writer_acquisition.durable_save

    def save(path, record):
        original(path, record)
        setup["s"]["catalog"]["service"]["desired_state"] = "present"

    monkeypatch.setattr(writer_acquisition, "durable_save", save)
    with pytest.raises(Rejected):
        setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    assert not setup["issuer"].requests
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"


def test_scope_change_after_issuer_response_leaves_dispatch_unobserved(setup):
    def collect(begin, previous):
        value = setup["acquire"]("publisher")(begin, previous)
        setup["s"]["catalog"]["service"]["desired_state"] = "present"
        return value

    with pytest.raises(Rejected):
        setup["driver"].collect("publisher", "old", collect)
    assert len(setup["issuer"].requests) == 2
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_later_sample_requires_the_actual_old_object_not_the_saved_hash(setup, kind):
    setup["driver"].collect(kind, "old", setup["acquire"](kind))
    setup["s"]["publisher"].install("identity")
    if kind == "runner":
        setup["s"]["publisher"].install("repository")
        setup["s"]["runner"].install()
    count = len(setup["issuer"].requests)
    with pytest.raises(Rejected, match="old_session_not_held"):
        setup["open"]().collect(kind, "later", setup["acquire"](kind))
    assert len(setup["issuer"].requests) == count


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_later_sample_before_barrier_refuses_without_issuer_io(setup, kind):
    setup["driver"].collect(kind, "old", setup["acquire"](kind))
    count = len(setup["issuer"].requests)
    with pytest.raises(Rejected, match="barrier_order"):
        setup["driver"].collect(kind, "later", setup["acquire"](kind))
    assert len(setup["issuer"].requests) == count


def test_repository_barrier_cannot_mask_publisher_identity_probe(setup):
    setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    setup["s"]["publisher"].install("identity")
    setup["s"]["publisher"].install("repository")
    with pytest.raises(Rejected, match="barrier_order"):
        setup["driver"].collect("publisher", "later", setup["acquire"]("publisher"))
    assert len(setup["issuer"].requests) == 2


def test_cached_runner_result_never_becomes_observed_later_sample(setup):
    setup["driver"].collect("runner", "old", setup["acquire"]("runner"))
    setup["s"]["publisher"].install("identity")
    setup["s"]["publisher"].install("repository")
    setup["s"]["runner"].install()
    with pytest.raises(Rejected, match="cached_session_not_fresh"):
        setup["driver"].collect("runner", "later", setup["acquire"]("runner"))
    assert setup["journal"]()["slots"]["runner:later"]["state"] == "dispatched"


@pytest.mark.parametrize("field", ["role", "execution", "workflow", "previous_session_sha256", "extra"])
def test_changed_collector_intent_refuses_before_any_issuer_request(setup, field):
    def acquire(begin, previous):
        def changed(intent):
            if field == "extra":
                intent["SecretAccessKey"] = "fixture-never-store"
            else:
                intent[field] = "different"
            return begin(intent)

        return setup["acquire"]("publisher")(changed, previous)

    with pytest.raises(Rejected):
        setup["driver"].collect("publisher", "old", acquire)
    assert not setup["issuer"].requests and not setup["journal"]()["slots"]


@pytest.mark.parametrize(
    "field",
    [
        "acquisition_id",
        "intent_sha256",
        "session",
        "permission_denial_verified",
        "issued_after_barrier_verified",
    ],
)
def test_unbound_or_overclaiming_result_stays_dispatched(setup, field):
    def acquire(begin, previous):
        session, receipt = setup["acquire"]("publisher")(begin, previous)
        receipt[field] = True
        return session, receipt

    with pytest.raises(Rejected, match="collector_binding"):
        setup["driver"].collect("publisher", "old", acquire)
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"


def test_repeated_begin_is_rejected_even_if_callback_catches_the_error(setup):
    def acquire(begin, previous):
        def twice(intent):
            ack = begin(intent)
            with pytest.raises(Rejected, match="begin_repeated"):
                begin(intent)
            return ack

        return setup["acquire"]("publisher")(twice, previous)

    with pytest.raises(Rejected, match="collector_result"):
        setup["driver"].collect("publisher", "old", acquire)
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"


def test_separate_process_cannot_take_the_same_retained_directory_lock(setup):
    code = "import fcntl,os,sys; f=os.open(sys.argv[1],os.O_RDWR); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)"
    with setup["driver"]._lock():
        result = subprocess.run(
            [sys.executable, "-c", code, str(setup["directory"] / "acquisitions.lock")],
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert result.returncode != 0 and "BlockingIOError" in result.stderr
        with pytest.raises(Rejected, match="busy"):
            setup["open"]()
    assert not setup["issuer"].requests


@pytest.mark.parametrize(
    "fault", ["missing", "foreign_binding", "schema", "target", "oversized", "malformed", "secret_field"]
)
def test_missing_or_changed_original_journal_is_never_recreated(setup, fault):
    path = setup["driver"].path
    data = setup["journal"]()
    if fault == "missing":
        path.unlink()
    elif fault == "oversized":
        path.write_text(" " * 65537)
    elif fault == "malformed":
        path.write_text("{")
    else:
        if fault == "foreign_binding":
            data["binding"]["action_id"] = str(uuid4())
        elif fault == "schema":
            data["schema"] = True
        elif fault == "target":
            data["targets_sha256"] = "b" * 64
        else:
            data["SecretAccessKey"] = "fixture-never-adopt"
        path.write_text(json.dumps(data))
    before = path.read_bytes() if path.exists() else None
    with pytest.raises(Rejected):
        setup["open"]()
    assert (path.read_bytes() if path.exists() else None) == before and not setup["issuer"].requests


@pytest.mark.parametrize("target", ["directory", "lock", "journal"])
def test_public_permissions_refuse_without_changing_original_files(setup, target):
    path = {
        "directory": setup["directory"],
        "lock": setup["directory"] / "acquisitions.lock",
        "journal": setup["driver"].path,
    }[target]
    path.chmod(0o755 if target == "directory" else 0o644)
    with pytest.raises(Rejected):
        setup["open"]()
    assert stat.S_IMODE(path.stat().st_mode) == (0o755 if target == "directory" else 0o644)


@pytest.mark.parametrize("target", ["lock", "journal"])
def test_symlink_cannot_be_followed(setup, target):
    path = setup["directory"] / ("acquisitions.lock" if target == "lock" else "acquisitions.json")
    original = path.read_bytes()
    other = path.with_suffix(".original")
    path.rename(other)
    path.symlink_to(other)
    with pytest.raises((Rejected, OSError)):
        setup["open"]()
    assert other.read_bytes() == original and path.is_symlink()


def test_exclusive_create_does_not_reset_history(setup):
    before = setup["driver"].path.read_bytes()
    with pytest.raises(Rejected, match="already_created"):
        setup["open"](create=True)
    assert setup["driver"].path.read_bytes() == before


def test_slow_total_collection_cannot_extend_the_thirty_second_window(setup):
    def acquire(begin, previous):
        value = setup["acquire"]("publisher")(begin, previous)
        setup["issuer"].now += timedelta(seconds=31)
        return value

    with pytest.raises(Rejected, match="stale_observation"):
        setup["driver"].collect("publisher", "old", acquire)
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"


def test_durable_file_and_directory_sync_finish_before_issuer_acknowledgement(setup, monkeypatch):
    syncs = []
    original = os.fsync

    def sync(fd):
        syncs.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        original(fd)

    monkeypatch.setattr(os, "fsync", sync)

    def acquire(begin, previous):
        def checked(intent):
            ack = begin(intent)
            assert syncs == ["file", "directory"]
            assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"
            return ack

        return setup["acquire"]("publisher")(checked, previous)

    setup["driver"].collect("publisher", "old", acquire)
    assert syncs == ["file", "directory", "file", "directory"]


def test_saved_intent_scope_is_checked_again_on_restart(setup):
    setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    data = setup["journal"]()
    row = data["slots"]["publisher:old"]
    row["intent"]["service_id"] = str(uuid4())
    row["intent_sha256"] = checksum(row["intent"])
    durable_save(setup["driver"].path, data)
    with pytest.raises(Rejected, match="intent_scope"):
        setup["open"]()


def test_unresolved_acquisition_blocks_a_different_slot_after_restart(setup):
    def fail(begin, previous):
        def lost(*args):
            raise TimeoutError("simulated exchange uncertainty")

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(credential_tests.collectors, "exchange_token", lost)
            return setup["acquire"]("publisher")(begin, previous)

    with pytest.raises(TimeoutError):
        setup["driver"].collect("publisher", "old", fail)
    count = len(setup["issuer"].requests)
    with pytest.raises(Rejected, match="unresolved_dispatch"):
        setup["open"]().collect("runner", "old", setup["acquire"]("runner"))
    assert len(setup["issuer"].requests) == count


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_old_sample_after_policy_installation_is_refused(setup, kind):
    setup["s"]["publisher"].install("identity")
    with pytest.raises(Rejected, match="barrier_order"):
        setup["driver"].collect(kind, "old", setup["acquire"](kind))
    assert not setup["issuer"].requests


def test_final_persistence_cannot_consume_the_remaining_lifetime_reserve(setup, monkeypatch):
    original_exchange = credential_tests.collectors.exchange_token
    expiry = setup["issuer"].now + timedelta(seconds=50)

    def exchange(*args):
        value = original_exchange(*args)
        value["Expiration"] = expiry.isoformat()
        return value

    original_save = writer_acquisition.durable_save

    def save(path, record):
        original_save(path, record)
        if record["slots"].get("publisher:old", {}).get("state") == "observed":
            setup["issuer"].now += timedelta(seconds=25)

    monkeypatch.setattr(credential_tests.collectors, "exchange_token", exchange)
    monkeypatch.setattr(writer_acquisition, "durable_save", save)
    with pytest.raises(Rejected, match="lifetime"):
        setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "observed"
    assert not setup["driver"].held and setup["driver"].poisoned


def test_reversed_driver_clock_after_collection_refuses_result(setup):
    def acquire(begin, previous):
        value = setup["acquire"]("publisher")(begin, previous)
        setup["issuer"].now -= timedelta(seconds=1)
        return value

    with pytest.raises(Rejected, match="clock_reversed"):
        setup["driver"].collect("publisher", "old", acquire)
    assert setup["journal"]()["slots"]["publisher:old"]["state"] == "dispatched"


@pytest.mark.parametrize("target", ["lock", "journal"])
def test_shared_inode_files_refuse_without_overwriting_any_alias(setup, target):
    path = setup["directory"] / ("acquisitions.lock" if target == "lock" else "acquisitions.json")
    original = path.read_bytes()
    alias = path.with_suffix(".alias")
    os.link(path, alias)
    with pytest.raises(Rejected):
        setup["open"]()
    assert path.read_bytes() == alias.read_bytes() == original


@pytest.mark.parametrize("fault", ["synthetic", "different_guard"])
def test_synthetic_action_or_different_catalog_guard_refuses_without_issuer_io(setup, fault):
    if fault == "synthetic":
        setup["s"]["binding"]["evidence_mode"] = "synthetic"
    else:
        setup["s"]["runner"].guard = lambda _: deepcopy(setup["s"]["catalog"])
    before = setup["driver"].path.read_bytes()
    with pytest.raises(Rejected):
        setup["open"]()
    assert setup["driver"].path.read_bytes() == before and not setup["issuer"].requests


def test_replacing_the_held_old_object_cannot_change_original_session_identity(setup):
    setup["driver"].collect("publisher", "old", setup["acquire"]("publisher"))
    other, _ = setup["acquire"]("publisher")(lambda intent: intent["acquisition_id"], None)
    setup["driver"].held["publisher"] = other
    setup["s"]["publisher"].install("identity")
    count = len(setup["issuer"].requests)
    with pytest.raises(Rejected, match="old_session_changed"):
        setup["driver"].collect("publisher", "later", setup["acquire"]("publisher"))
    assert len(setup["issuer"].requests) == count
