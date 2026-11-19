# ruff: noqa: F811
"""Real files, process locks and generated signatures; all remote responses simulated."""

import hashlib
import json
import os
import stat
import subprocess
import sys
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401
from test_writer_acquisition import setup as acquisition_case  # noqa: F401
from test_writer_auth import setup as auth_case  # noqa: F401
from test_writer_barriers import setup as barriers_case  # noqa: F401
from test_writer_context import setup as context_case  # noqa: F401
from test_writer_probe_credentials import setup as issuer_case  # noqa: F401

from platform_core import writer_messages
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_messages import SESSION, HolderObservationJournal


@pytest.fixture
def populated(acquisition_case):
    a = acquisition_case
    a["sessions"] = {
        kind: a["driver"].collect(kind, "old", a["acquire"](kind))[0] for kind in ["publisher", "runner"]
    }
    return a


@pytest.fixture
def setup(populated, auth_case):
    s = auth_case
    assert s["acquisition"] is populated
    s["driver"] = populated["driver"]
    s["driver"].context_reader = s["verifier"].contexts
    s["open_messages"] = lambda **kw: HolderObservationJournal(
        s["driver"], s["verifier"], clock=s["issuer"].clock, **kw
    )
    s["messages"] = s["open_messages"](create=True)
    s.update(
        sent=[], reply_change=lambda body: None, after_send=lambda: None, raw_reply=None, wrong_token=False
    )

    def send(raw):
        request = json.loads(raw)
        saved = json.loads(s["messages"].path.read_text())
        row = next(v for v in saved["observations"].values() if v["envelope"] == request)
        assert row["state"] == "dispatched" and row["request_sha256"] == checksum(request)
        s["sent"].append(raw)
        session = populated["sessions"][request["kind"]].verify()
        body = {
            "schema": 1,
            "command_id": request["command_id"],
            "challenge": request["challenge"],
            "request_sha256": checksum(request),
            "session": {
                k: session[k] for k in SESSION | {"started_at", "observed_at", "permission_denial_verified"}
            },
        }
        s["reply_change"](body)
        s["after_send"]()
        token = s["sign"](request["kind"]) if not s["wrong_token"] else "fixture-private-token"
        raw_reply = s["raw_reply"] if s["raw_reply"] is not None else json.dumps(body).encode()
        s["last_reply"] = raw_reply
        return token, raw_reply

    s["send"] = send
    return s


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_authenticated_observation_is_durable_bound_and_leaves_acquisition_bytes_intact(setup, kind):
    s = setup
    m = s["messages"]
    original = (s["driver"].directory / "acquisitions.json").read_bytes()
    e = m.prepare(kind, "old")
    result = m.dispatch(e, s["send"])
    assert result["session"]["session_sha256"] == e["session"]["session_sha256"]
    assert result["reply_sha256"] == hashlib.sha256(s["last_reply"]).hexdigest()
    assert all(
        result[k] is False
        for k in ["permission_denial_verified", "message_transport_verified", "independent_cloud_observation"]
    )
    assert list(m.read()["observations"].values())[0]["state"] == "observed" and not m.poisoned
    assert (s["driver"].directory / "acquisitions.json").read_bytes() == original and len(s["sent"]) == 1
    private = m.path.read_text()
    for value in [
        "fixture-private-token",
        "fixture-secret",
        "fixture-agent-secret",
        "fixture-session-token",
        s["sign"](kind),
    ]:
        assert value not in private
    assert stat.S_IMODE(m.path.stat().st_mode) == 0o600
    result["session"]["kind"] = "changed"
    assert list(m.read()["observations"].values())[0]["receipt"]["session"]["kind"] == kind


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_completed_dispatch_and_same_logical_observation_cannot_be_replayed_after_restart(setup, kind):
    s = setup
    e = s["messages"].prepare(kind, "old")
    s["messages"].dispatch(e, s["send"])
    with pytest.raises(Rejected):
        s["open_messages"]().dispatch(e, s["send"])
    with pytest.raises(Rejected):
        s["open_messages"]().prepare(kind, "old")
    assert len(s["sent"]) == 1


def test_pending_preparation_is_resumed_at_the_original_request_without_new_challenge(setup):
    s = setup
    e = s["messages"].prepare("publisher", "old")
    with pytest.raises(Rejected):
        s["open_messages"]().prepare("runner", "old")
    restarted = s["open_messages"]()
    assert list(restarted.read()["observations"].values())[0]["envelope"] == e
    restarted.dispatch(e, s["send"])
    assert len(s["sent"]) == 1


def test_a_new_original_barrier_stage_gets_a_distinct_observation_without_resetting_history(setup):
    s = setup
    m = s["messages"]
    e = m.prepare("publisher", "old")
    m.dispatch(e, s["send"])
    assert s["acquisition"]["s"]["publisher"].install("identity")
    later = m.prepare("publisher", "old")
    assert later["policy_sha256"] != e["policy_sha256"] and later["challenge"] != e["challenge"]
    m.dispatch(later, s["send"])
    assert len(m.read()["observations"]) == 2 and len(s["sent"]) == 2


@pytest.mark.parametrize("sample", ["later", "unknown"])
def test_only_existing_observed_acquisitions_can_be_selected(setup, sample):
    with pytest.raises(Rejected):
        setup["messages"].prepare("publisher", sample)
    assert not setup["sent"] and not setup["messages"].read()["observations"]


def test_unknown_acquisition_blocks_observation_without_dispatch(setup):
    s = setup
    p = s["driver"].path
    d = json.loads(p.read_text())
    row = d["slots"]["runner:old"]
    row["state"] = "dispatched"
    row.pop("session")
    durable_save(p, d)
    with pytest.raises(Rejected):
        s["messages"].prepare("publisher", "old")
    assert not s["sent"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("command", "issue_credentials"),
        ("kind", "runner"),
        ("sample", "later"),
        ("command_id", str(uuid4())),
        ("challenge", "b" * 64),
        ("binding_sha256", "b" * 64),
        ("holder_selection_sha256", "b" * 64),
        ("policy_sha256", "b" * 64),
        ("acquisition_sha256", "b" * 64),
        ("schema", True),
    ],
    ids=[
        "command",
        "kind",
        "sample",
        "command-id",
        "challenge",
        "binding",
        "holder",
        "policy",
        "acquisition",
        "schema",
    ],
)
def test_changed_request_never_reaches_transport(setup, field, value):
    s = setup
    e = s["messages"].prepare("publisher", "old")
    e[field] = value
    with pytest.raises(Rejected):
        s["messages"].dispatch(e, s["send"])
    assert not s["sent"] and list(s["messages"].read()["observations"].values())[0]["state"] == "prepared"


@pytest.mark.parametrize(
    "change",
    [
        "challenge",
        "command_id",
        "request_sha256",
        "schema",
        "extra",
        "foreign_session",
        "kind",
        "role",
        "expiry",
        "permission",
        "stale",
        "reverse",
        "future",
    ],
)
def test_reply_must_match_the_exact_challenge_request_session_and_time_window(setup, change):
    s = setup

    def alter(b):
        if change in ["challenge", "request_sha256"]:
            b[change] = "b" * 64
        elif change == "command_id":
            b["command_id"] = str(uuid4())
        elif change == "schema":
            b["schema"] = True
        elif change == "extra":
            b["credentials"] = "fixture-private-token"
        elif change == "foreign_session":
            b["session"]["session_sha256"] = "b" * 64
        elif change == "kind":
            b["session"]["kind"] = "runner"
        elif change == "role":
            b["session"]["role_sha256"] = "b" * 64
        elif change == "expiry":
            b["session"]["expires_at"] = (s["issuer"].now + timedelta(hours=1)).isoformat()
        elif change == "permission":
            b["session"]["permission_denial_verified"] = True
        elif change == "stale":
            b["session"]["started_at"] = (s["issuer"].now - timedelta(seconds=31)).isoformat()
        elif change == "reverse":
            b["session"]["started_at"] = (s["issuer"].now + timedelta(seconds=1)).isoformat()
        else:
            b["session"]["observed_at"] = (s["issuer"].now + timedelta(seconds=6)).isoformat()

    s["reply_change"] = alter
    e = s["messages"].prepare("publisher", "old")
    with pytest.raises(Rejected, match="dispatch_unresolved"):
        s["messages"].dispatch(e, s["send"])
    assert len(s["sent"]) == 1 and s["messages"].poisoned
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"
    with pytest.raises(Rejected):
        s["open_messages"]().dispatch(e, s["send"])


@pytest.mark.parametrize(
    "raw", [b"not-json", b"[]", b"null", b"", b"x" * 16385, b'{"schema":1,"schema":1}', b'{"invalid":NaN}']
)
def test_invalid_or_oversized_reply_preserves_uncertain_dispatch_without_private_error_text(setup, raw):
    s = setup
    s["raw_reply"] = raw
    e = s["messages"].prepare("publisher", "old")
    with pytest.raises(Rejected) as error:
        s["messages"].dispatch(e, s["send"])
    assert str(error.value) == "holder_message_dispatch_unresolved_read_original_journal"
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_purpose_token_is_verified_fresh_for_each_bound_reply(setup, kind):
    s = setup
    s["wrong_token"] = True
    e = s["messages"].prepare(kind, "old")
    with pytest.raises(Rejected):
        s["messages"].dispatch(e, s["send"])
    assert len(s["sent"]) == 1 and s["verifier"].last_authentication is None


def test_lost_transport_reply_is_not_resent_in_this_or_restarted_process(setup):
    s = setup
    e = s["messages"].prepare("publisher", "old")
    calls = []

    def lost(raw):
        calls.append(raw)
        raise TimeoutError("fixture-private-token")

    with pytest.raises(Rejected):
        s["messages"].dispatch(e, lost)
    with pytest.raises(Rejected):
        s["messages"].dispatch(e, lost)
    with pytest.raises(Rejected):
        s["open_messages"]().dispatch(e, lost)
    with pytest.raises(Rejected):
        s["open_messages"]().prepare("runner", "old")
    assert len(calls) == 1


@pytest.mark.parametrize("state", ["dispatched", "observed"])
def test_lost_durable_save_acknowledgement_requires_original_readback_never_resend(setup, monkeypatch, state):
    s = setup
    m = s["messages"]
    e = m.prepare("publisher", "old")
    original = writer_messages.durable_save

    def lost(path, value):
        original(path, value)
        if any(v["state"] == state for v in value["observations"].values()):
            raise OSError("lost-save-ack")

    monkeypatch.setattr(writer_messages, "durable_save", lost)
    with pytest.raises(Rejected):
        m.dispatch(e, s["send"])
    assert list(m.read()["observations"].values())[0]["state"] == state
    assert len(s["sent"]) == (0 if state == "dispatched" else 1)
    monkeypatch.setattr(writer_messages, "durable_save", original)
    with pytest.raises(Rejected):
        s["open_messages"]().dispatch(e, s["send"])


def test_file_and_directory_are_synced_before_transport_is_called(setup, monkeypatch):
    s = setup
    m = s["messages"]
    e = m.prepare("publisher", "old")
    events = []
    original = os.fsync

    def sync(fd):
        events.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        return original(fd)

    monkeypatch.setattr(os, "fsync", sync)

    def send(raw):
        events.append("send")
        return s["send"](raw)

    m.dispatch(e, send)
    assert events[:3] == ["file", "directory", "send"] and events[3:] == ["file", "directory"]


@pytest.mark.parametrize("seconds", [31, -1])
def test_expired_or_reversed_prepared_window_refuses_before_sending(setup, seconds):
    s = setup
    e = s["messages"].prepare("publisher", "old")
    s["issuer"].now += timedelta(seconds=seconds)
    with pytest.raises(Rejected):
        s["messages"].dispatch(e, s["send"])
    assert not s["sent"]


def test_total_window_includes_sending_authentication_and_final_persistence(setup):
    s = setup
    e = s["messages"].prepare("publisher", "old")
    s["after_send"] = lambda: setattr(s["issuer"], "now", s["issuer"].now + timedelta(seconds=31))
    with pytest.raises(Rejected):
        s["messages"].dispatch(e, s["send"])
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"


def test_policy_change_during_a_reply_stays_unresolved(setup):
    s = setup
    e = s["messages"].prepare("publisher", "old")
    s["after_send"] = lambda: s["acquisition"]["s"]["publisher"].install("identity")
    with pytest.raises(Rejected):
        s["messages"].dispatch(e, s["send"])
    assert list(s["messages"].read()["observations"].values())[0]["state"] == "dispatched"


@pytest.mark.parametrize(
    "change", ["missing", "symlink", "hardlink", "permissions", "oversize", "foreign", "duplicates"]
)
def test_original_private_journal_cannot_be_replaced_adopted_or_parsed_ambiguously(setup, change, tmp_path):
    s = setup
    p = s["messages"].path
    raw = p.read_bytes()
    if change == "missing":
        p.unlink()
    elif change == "symlink":
        target = tmp_path / "copy"
        target.write_bytes(raw)
        target.chmod(0o600)
        p.unlink()
        p.symlink_to(target)
    elif change == "hardlink":
        os.link(p, tmp_path / "alias")
    elif change == "permissions":
        p.chmod(0o644)
    elif change == "oversize":
        p.write_bytes(b"x" * 131073)
    elif change == "foreign":
        d = json.loads(raw)
        d["binding"]["action_id"] = str(uuid4())
        p.write_text(json.dumps(d))
    else:
        p.write_bytes(b'{"schema":1,"schema":1}')
    with pytest.raises(Rejected):
        s["open_messages"]()
    assert not s["sent"]


def test_existing_journal_is_never_recreated_by_create_true(setup):
    with pytest.raises(Rejected):
        setup["open_messages"](create=True)


def test_message_and_acquisition_paths_share_real_process_exclusion(setup):
    s = setup
    code = 'import fcntl,sys; f=open(sys.argv[1],"r+"); fcntl.flock(f,fcntl.LOCK_EX); print("ready",flush=True); sys.stdin.readline()'
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(s["driver"].directory / "acquisitions.lock")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "ready"
        with pytest.raises(Rejected, match="busy"):
            s["messages"].prepare("publisher", "old")
    finally:
        child.communicate("\n", timeout=5)
    assert child.returncode == 0 and not s["sent"]
    s["open_messages"]().prepare("publisher", "old")


def test_prepare_window_includes_the_initial_current_context_reads(setup, monkeypatch):
    s = setup
    m = s["messages"]
    original = m._current

    def slow(*args):
        result = original(*args)
        s["issuer"].now += timedelta(seconds=31)
        return result

    monkeypatch.setattr(m, "_current", slow)
    with pytest.raises(Rejected):
        m.prepare("publisher", "old")
    assert not m.read()["observations"] and not s["sent"]


@pytest.mark.parametrize("change", ["token_expiry", "clock_reversal", "message_expiry"])
def test_final_save_does_not_end_the_expiry_or_clock_checks(setup, monkeypatch, change):
    s = setup
    m = s["messages"]
    if change == "token_expiry":
        s["claims"]["publisher"]["exp"] = int(s["issuer"].now.timestamp()) + 32
    if change == "clock_reversal":
        s["after_send"] = lambda: setattr(s["issuer"], "now", s["issuer"].now + timedelta(seconds=1))
    e = m.prepare("publisher", "old")
    original = writer_messages.durable_save

    def save(path, value):
        original(path, value)
        if any(row["state"] == "observed" for row in value["observations"].values()):
            seconds = {"token_expiry": 3, "clock_reversal": -0.5, "message_expiry": 31}[change]
            s["issuer"].now += timedelta(seconds=seconds)

    monkeypatch.setattr(writer_messages, "durable_save", save)
    with pytest.raises(Rejected):
        m.dispatch(e, s["send"])
    assert m.poisoned and len(s["sent"]) == 1
    assert list(m.read()["observations"].values())[0]["state"] == "observed"


@pytest.mark.parametrize("duplicate", ["command_id", "challenge"])
def test_journal_refuses_duplicate_command_id_or_challenge_across_logical_slots(setup, duplicate):
    s = setup
    m = s["messages"]
    m.prepare("publisher", "old")
    record = json.loads(m.path.read_text())
    row = deepcopy(next(iter(record["observations"].values())))
    e = row["envelope"]
    e["policy_sha256"] = "b" * 64
    if duplicate != "command_id":
        e["command_id"] = str(uuid4())
    if duplicate != "challenge":
        e["challenge"] = "c" * 64
    row["request_sha256"] = checksum(e)
    record["observations"][writer_messages._key(e)] = row
    durable_save(m.path, record)
    with pytest.raises(Rejected):
        s["open_messages"]()
    assert not s["sent"]
