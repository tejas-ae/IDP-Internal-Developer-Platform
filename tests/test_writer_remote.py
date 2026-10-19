# ruff: noqa: F401, F811
"""Real private journals and held objects; transport, issuers and APIs are simulated."""

import json
import os
import stat
from copy import deepcopy
from datetime import timedelta

import httpx
import pytest
import test_writer_probe_credentials as credential_tests
from test_writer_auth import (
    acquisition_case,
    barriers_case,
    case,
    context_case,
    policy_case,
    publication_case,
)
from test_writer_auth import setup as auth_case
from test_writer_probe_credentials import setup as base_issuer_case

from platform_core import writer_acquisition, writer_remote
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import HolderObservationJournal
from platform_core.writer_remote import HeldWriterAcquisitions, RemoteWriterAcquisitions


@pytest.fixture
def issuer_case(base_issuer_case):
    base_issuer_case.fixture_http_factory = httpx.Client
    return base_issuer_case


@pytest.fixture
def setup(auth_case, monkeypatch):
    s = auth_case
    a = s["acquisition"]
    c = a["driver"]
    c.context_reader = s["verifier"].contexts
    auth_factory = httpx.Client
    issuer_factory = s["issuer"].fixture_http_factory

    def client(**options):
        auth_transport = auth_factory(timeout=5, follow_redirects=False, trust_env=False)._transport
        issuer_transport = issuer_factory(**options)._transport

        def handle(request):
            transport = (
                auth_transport
                if request.url.host == "token.actions.githubusercontent.com"
                else issuer_transport
            )
            return transport.handle_request(request)

        return credential_tests.ORIGINAL_CLIENT(**options, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(httpx, "Client", client)
    s.update(
        driver=c,
        requests=[],
        replies=[],
        initial_token=None,
        reply_token=None,
        change_intent=lambda value: None,
        change_ack=lambda value: None,
        change_reply=lambda value: None,
        after_exchange=lambda: None,
    )
    s["open_remote"] = lambda **kw: RemoteWriterAcquisitions(c, s["verifier"], clock=s["issuer"].clock, **kw)
    s["remote_acquisition"] = s["open_remote"](create=True)
    s["holders"] = {
        kind: HeldWriterAcquisitions(
            c.binding, s["verifier"].scope, kind, a["acquire"](kind), clock=s["issuer"].clock
        )
        for kind in ("publisher", "runner")
    }

    def exchange(raw, begin):
        e = json.loads(raw)
        kind = e["kind"]
        saved = (
            s["remote_acquisition"].read if False else json.loads(s["remote_acquisition"].path.read_bytes())
        )
        assert saved["requests"][kind + ":" + e["sample"]]["state"] == "dispatched"
        s["requests"].append(raw)

        def acknowledged(intent):
            value = json.loads(intent)
            s["change_intent"](value)
            ack = json.loads(begin(s["initial_token"] or s["sign"](kind), _canonical(value)))
            s["change_ack"](ack)
            return _canonical(ack)

        reply = json.loads(s["holders"][kind].collect(raw, acknowledged))
        s["change_reply"](reply)
        result = _canonical(reply)
        s["replies"].append(result)
        s["after_exchange"]()
        return s["reply_token"] or s["sign"](kind), result

    s["exchange"] = exchange
    s["collect"] = lambda kind="publisher", sample="old": s["remote_acquisition"].collect(
        kind, sample, exchange
    )
    return s


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_remote_collection_keeps_real_objects_in_holder_and_original_schema(setup, kind):
    s = setup
    receipt = s["collect"](kind)
    row = s["driver"]._load()["slots"][kind + ":old"]
    holder = s["holders"][kind]
    assert not s["driver"].held and receipt["acquisition_sha256"] == checksum(row)
    assert row["state"] == "observed" and set(row) == {"state", "intent", "intent_sha256", "session"}
    executor = holder.executor("old", row)
    assert executor.session is holder.held["old"]
    assert holder.executor("old", row) is executor
    assert receipt["message_transport_verified"] is receipt["permission_denial_verified"] is False
    assert receipt["issued_after_barrier_verified"] is receipt["independent_cloud_observation"] is False
    assert stat.S_IMODE(s["remote_acquisition"].path.stat().st_mode) == 0o600
    text = (
        s["remote_acquisition"].path.read_text()
        + s["driver"].path.read_text()
        + repr(s["requests"] + s["replies"])
    )
    assert all(
        secret not in text
        for secret in [
            "fixture-secret",
            "fixture-access-",
            "fixture-agent-access",
            "fixture-agent-secret",
            "fixture-session-token",
            s["issuer"].raw_pod_token,
            s["sign"](kind),
        ]
    )
    messages = HolderObservationJournal(s["driver"], s["verifier"], create=True, clock=s["issuer"].clock)
    command = messages.prepare(kind, "old")
    reply = executor.execute(_canonical(command))
    result = messages.dispatch(command, lambda raw: (s["sign"](kind), reply))
    assert result["session"]["session_sha256"] == row["session"]["session_sha256"]


def test_both_original_objects_survive_all_three_barriers_for_later_samples(setup):
    s = setup
    s["collect"]("publisher")
    s["collect"]("runner")
    old = {k: h.held["old"] for k, h in s["holders"].items()}
    controllers = s["acquisition"]["s"]
    controllers["publisher"].install("identity")
    s["collect"]("publisher", "later")
    controllers["publisher"].install("repository")
    controllers["runner"].install()
    s["issuer"].agent_changes["AccessKeyId"] = "fixture-agent-new"
    s["collect"]("runner", "later")
    assert set(s["driver"]._load()["slots"]) == writer_acquisition.SLOTS
    assert all(h.held["old"] is old[k] and h.held["later"] is not old[k] for k, h in s["holders"].items())
    assert not s["driver"].held


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_replay_refuses_after_operator_restart_without_reissuing(setup, kind):
    s = setup
    s["collect"](kind)
    count = len(s["issuer"].requests)
    with pytest.raises(Rejected, match="replay"):
        s["open_remote"]().collect(kind, "old", s["exchange"])
    assert len(s["issuer"].requests) == count


@pytest.mark.parametrize("token_at", ["initial_token", "reply_token"])
def test_both_tokens_are_freshly_authenticated_and_unknown_result_stays_unresolved(setup, token_at):
    s = setup
    s[token_at] = "fixture-private-invalid-bearer"
    with pytest.raises(Rejected, match="holder_token_verification_failed"):
        s["collect"]()
    assert len(s["issuer"].requests) == (0 if token_at == "initial_token" else 2)
    d = s["remote_acquisition"].read()
    assert d["requests"]["publisher:old"]["state"] == "dispatched"
    with pytest.raises(Rejected, match="unresolved"):
        s["open_remote"]().collect("runner", "old", s["exchange"])


@pytest.mark.parametrize("field", ["schema", "request_sha256", "intent_sha256", "acquisition_id", "extra"])
def test_holder_requires_exact_durable_begin_ack_before_issuer_io(setup, field):
    s = setup
    s["change_ack"] = lambda ack: ack.update({field: True if field == "schema" else "fixture-private-wrong"})
    with pytest.raises(Rejected, match="begin_acknowledgement"):
        s["collect"]()
    assert not s["issuer"].requests
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "dispatched"
    assert s["holders"]["publisher"].poisoned


@pytest.mark.parametrize(
    "field", ["role", "execution", "workflow", "previous_session_sha256", "SecretAccessKey"]
)
def test_foreign_intent_never_enters_original_journal_or_reaches_issuer(setup, field):
    s = setup
    s["change_intent"] = lambda intent: intent.update({field: "fixture-private-wrong"})
    with pytest.raises(Rejected):
        s["collect"]()
    assert not s["issuer"].requests and not s["driver"]._load()["slots"]
    assert "fixture-private-wrong" not in s["remote_acquisition"].path.read_text()


@pytest.mark.parametrize(
    "field",
    [
        "schema",
        "request_sha256",
        "intent_sha256",
        "acquisition_id",
        "session",
        "previous",
        "SecretAccessKey",
        "provenance",
    ],
)
def test_unbound_overclaiming_or_secret_reply_cannot_be_persisted(setup, field):
    s = setup
    s["change_reply"] = lambda reply: reply.update({field: True})
    with pytest.raises((Rejected, TypeError)):
        s["collect"]()
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "dispatched"
    assert s["remote_acquisition"].read()["requests"]["publisher:old"]["state"] == "dispatched"


@pytest.mark.parametrize(
    "point",
    ["remote-dispatched", "original-dispatched", "remote-begin", "original-observed", "remote-observed"],
)
def test_lost_save_acknowledgement_preserves_uncertainty_and_blocks_retry(setup, monkeypatch, point):
    s = setup
    original = writer_remote.durable_save

    def save(path, record):
        original(path, record)
        if path.name == "acquisitions.json":
            row = record["slots"].get("publisher:old", {})
            label = "original-" + row.get("state", "empty")
        else:
            row = record["requests"].get("publisher:old", {})
            label = (
                "remote-begin"
                if row.get("state") == "dispatched" and "begin" in row
                else "remote-" + row.get("state", "empty")
            )
        if label == point:
            raise OSError("simulated saved acknowledgement lost")

    monkeypatch.setattr(writer_remote, "durable_save", save)
    monkeypatch.setattr(writer_acquisition, "durable_save", save)
    with pytest.raises(OSError):
        s["collect"]()
    count = len(s["issuer"].requests)
    assert count == (2 if point.endswith("observed") else 0)
    with pytest.raises(Rejected, match="replay"):
        s["open_remote"]().collect("publisher", "old", s["exchange"])
    assert len(s["issuer"].requests) == count


@pytest.mark.parametrize("change", ["catalog", "role", "context", "expired", "reversed"])
def test_changed_scope_or_window_during_exchange_refuses_observed_save(setup, change):
    s = setup

    def changed():
        if change == "catalog":
            s["acquisition"]["s"]["catalog"]["service"]["generation"] += 1
        elif change == "role":
            s["acquisition"]["s"]["p_api"].value["role"]["id"] = "AROA" + "Z" * 17
        elif change == "context":
            s["gh"].job["status"] = "completed"
        else:
            s["issuer"].now += timedelta(seconds=31 if change == "expired" else -1)

    s["after_exchange"] = changed
    with pytest.raises(Rejected):
        s["collect"]()
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "dispatched"


def test_unresolved_final_pair_blocks_the_existing_observation_path(setup, monkeypatch):
    s = setup
    original = writer_remote.durable_save

    def save(path, record):
        if (
            path.name == writer_remote.NAME
            and record["requests"].get("publisher:old", {}).get("state") == "observed"
        ):
            raise OSError("simulated final receipt not saved")
        original(path, record)

    monkeypatch.setattr(writer_remote, "durable_save", save)
    with pytest.raises(OSError):
        s["collect"]()
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "observed"
    m = HolderObservationJournal(s["driver"], s["verifier"], create=True, clock=s["issuer"].clock)
    with pytest.raises(Rejected, match="unresolved"):
        m.prepare("publisher", "old")


def test_remote_mode_cannot_be_bypassed_through_local_collect(setup):
    s = setup
    with pytest.raises(Rejected, match="remote_mode"):
        s["driver"].collect("publisher", "old", s["acquisition"]["acquire"]("publisher"))
    assert not s["issuer"].requests


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "symlink",
        "hardlink",
        "permissions",
        "schema",
        "scope",
        "extra",
        "oversized",
        "duplicate_json",
    ],
)
def test_reopening_never_recreates_or_adopts_changed_remote_history(setup, fault):
    s = setup
    path = s["remote_acquisition"].path
    d = json.loads(path.read_bytes())
    if fault == "missing":
        path.unlink()
    elif fault == "symlink":
        other = path.with_suffix(".original")
        path.rename(other)
        path.symlink_to(other)
    elif fault == "hardlink":
        os.link(path, path.with_suffix(".alias"))
    elif fault == "permissions":
        path.chmod(0o644)
    elif fault == "oversized":
        path.write_bytes(b"x" * 131073)
    elif fault == "duplicate_json":
        path.write_bytes(b'{"schema":1,"schema":1}')
    else:
        d[{"schema": "schema", "scope": "holder_selection_sha256", "extra": "SecretAccessKey"}[fault]] = True
        path.write_bytes(_canonical(d))
    before = path.read_bytes() if path.exists() else None
    with pytest.raises((Rejected, OSError)):
        s["open_remote"]()
    assert (path.read_bytes() if path.exists() else None) == before


@pytest.mark.parametrize("sample", ["old", "later"])
def test_holder_restart_cannot_reconstruct_an_old_object_or_executor_from_hashes(setup, sample):
    s = setup
    s["collect"]()
    h = HeldWriterAcquisitions(
        s["driver"].binding,
        s["verifier"].scope,
        "publisher",
        s["acquisition"]["acquire"]("publisher"),
        clock=s["issuer"].clock,
    )
    with pytest.raises(Rejected, match="actual_session_required"):
        h.executor(sample, s["driver"]._load()["slots"]["publisher:old"])


def test_file_and_directory_sync_complete_before_the_holder_may_issue(setup, monkeypatch):
    s = setup
    synced = []
    original = os.fsync

    def sync(fd):
        synced.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        original(fd)

    monkeypatch.setattr(os, "fsync", sync)

    def ack(value):
        assert synced == ["file", "directory"] * 3
        assert not s["issuer"].requests

    s["change_ack"] = ack
    s["collect"]()
    assert synced == ["file", "directory"] * 5


def test_cached_later_runner_snapshot_never_becomes_observed(setup):
    s = setup
    s["collect"]("runner")
    controls = s["acquisition"]["s"]
    controls["publisher"].install("identity")
    controls["publisher"].install("repository")
    controls["runner"].install()
    with pytest.raises(Rejected, match="cached_session_not_fresh"):
        s["collect"]("runner", "later")
    assert s["driver"]._load()["slots"]["runner:later"]["state"] == "dispatched"


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b'{"schema":1,"schema":1}', b'{"x":NaN}', b"x" * 16385])
def test_malformed_or_oversized_holder_request_refuses_before_collector(setup, raw):
    s = setup
    with pytest.raises((Rejected, ValueError)):
        s["holders"]["publisher"].collect(raw, lambda raw: b"never")
    assert not s["issuer"].requests and not s["driver"]._load()["slots"]


@pytest.mark.parametrize("point", ["before_begin", "after_begin", "after_issuance"])
def test_lost_exchange_does_not_reissue_or_clear_unknown_dispatch(setup, point):
    s = setup

    def exchange(raw, begin):
        if point == "before_begin":
            raise TimeoutError("simulated lost connection")
        if point == "after_issuance":
            s["exchange"](raw, begin)
            raise TimeoutError("simulated lost reply")

        def acknowledged(intent):
            begin(s["sign"]("publisher"), intent)
            raise TimeoutError("simulated lost begin acknowledgement")

        s["holders"]["publisher"].collect(raw, acknowledged)

    with pytest.raises(TimeoutError):
        s["remote_acquisition"].collect("publisher", "old", exchange)
    count = len(s["issuer"].requests)
    assert count == (2 if point == "after_issuance" else 0)
    with pytest.raises(Rejected, match="unresolved"):
        s["open_remote"]().collect("runner", "old", s["exchange"])
    assert len(s["issuer"].requests) == count


@pytest.mark.parametrize(
    "field",
    [
        "role_sha256",
        "expires_at",
        "session_sha256",
        "permission_denial_verified",
        "SecretAccessKey",
        "session_binding_version",
    ],
)
def test_unacceptable_session_metadata_never_becomes_original_observed_row(setup, field):
    s = setup

    def changed(reply):
        reply["session"][field] = {
            "role_sha256": "0" * 64,
            "expires_at": s["issuer"].now.isoformat(),
            "session_sha256": "invalid",
            "permission_denial_verified": True,
            "SecretAccessKey": "fixture-private-never-save",
            "session_binding_version": True,
        }[field]

    s["change_reply"] = changed
    with pytest.raises(Rejected):
        s["collect"]()
    assert s["driver"]._load()["slots"]["publisher:old"]["state"] == "dispatched"
    assert "fixture-private-never-save" not in s["driver"].path.read_text()


def test_final_receipt_save_cannot_extend_the_request_window(setup, monkeypatch):
    s = setup
    original = writer_remote.durable_save

    def save(path, data):
        original(path, data)
        if data.get("requests", {}).get("publisher:old", {}).get("state") == "observed":
            s["issuer"].now += timedelta(seconds=31)

    monkeypatch.setattr(writer_remote, "durable_save", save)
    with pytest.raises(Rejected):
        s["collect"]()
    assert s["remote_acquisition"].read()["requests"]["publisher:old"]["state"] == "observed"
    assert s["remote_acquisition"].poisoned


def test_changed_barrier_after_begin_save_stops_before_issuer_io(setup, monkeypatch):
    s = setup
    original = writer_remote.durable_save

    def save(path, data):
        original(path, data)
        if "begin" in data.get("requests", {}).get("publisher:old", {}):
            s["acquisition"]["s"]["catalog"]["service"]["generation"] += 1

    monkeypatch.setattr(writer_remote, "durable_save", save)
    with pytest.raises(Rejected):
        s["collect"]()
    assert not s["issuer"].requests


def test_holder_instance_does_not_accept_overlapping_collection_or_executor_creation(setup):
    h = setup["holders"]["publisher"]
    with h.lock:
        with pytest.raises(Rejected, match="busy"):
            h.collect(b"not-read", lambda raw: b"not-called")
        with pytest.raises(Rejected, match="busy"):
            h.executor("old", {})
    assert not h.poisoned and not setup["issuer"].requests


def test_operator_does_not_reenter_its_original_file_lock(setup):
    s = setup
    with s["driver"]._lock():
        with pytest.raises(Rejected, match="busy"):
            s["collect"]()
    assert not s["issuer"].requests


def test_remote_mode_cannot_be_created_over_completed_local_history(setup):
    s = setup
    s["collect"]()
    before = s["remote_acquisition"].path.read_bytes()
    with pytest.raises(Rejected, match="fresh_original_required"):
        s["open_remote"](create=True)
    assert s["remote_acquisition"].path.read_bytes() == before


def test_old_hash_cannot_substitute_for_a_restarted_holder_during_later_collection(setup):
    s = setup
    s["collect"]()
    s["acquisition"]["s"]["publisher"].install("identity")
    s["holders"]["publisher"] = HeldWriterAcquisitions(
        s["driver"].binding,
        s["verifier"].scope,
        "publisher",
        s["acquisition"]["acquire"]("publisher"),
        clock=s["issuer"].clock,
    )
    count = len(s["issuer"].requests)
    with pytest.raises(Rejected, match="actual_old_required"):
        s["collect"]("publisher", "later")
    assert len(s["issuer"].requests) == count


def test_holder_rejects_secret_fields_from_a_changed_collector_before_serializing_intent(setup):
    s = setup
    original = s["holders"]["publisher"].collector

    def collector(begin, previous):
        def changed(intent):
            return begin(intent | {"SecretAccessKey": "fixture-private-never-send"})

        return original(changed, previous)

    s["holders"]["publisher"].collector = collector
    with pytest.raises(Rejected, match="holder_intent"):
        s["collect"]()
    assert not s["issuer"].requests and not s["driver"]._load()["slots"]


def test_same_executor_retains_duplicate_observation_memory(setup):
    s = setup
    s["collect"]()
    row = s["driver"]._load()["slots"]["publisher:old"]
    m = HolderObservationJournal(s["driver"], s["verifier"], create=True, clock=s["issuer"].clock)
    raw = _canonical(m.prepare("publisher", "old"))
    holder = s["holders"]["publisher"]
    holder.executor("old", row).execute(raw)
    with pytest.raises(Rejected):
        holder.executor("old", row).execute(raw)
