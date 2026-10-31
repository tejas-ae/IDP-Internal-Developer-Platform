"""Isolated stop/restore checks for the one-shot operational recovery controller."""

import importlib.util
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum


@pytest.fixture
def case(tmp_path, monkeypatch):
    here = Path(__file__).with_name("live-window.py")
    spec = importlib.util.spec_from_file_location("recovery_window_under_test", here)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    window, cache = tmp_path / "window", tmp_path / "cache"
    window.mkdir(mode=0o700)
    cache.mkdir(mode=0o700)
    for name, value in [("ROOT", tmp_path), ("FOLDER", window), ("CACHE", cache)]:
        monkeypatch.setattr(m, name, value)
    binding = {"retained": "test-original"}
    parent = tmp_path / ".local/cloud/writer-delivery" / checksum(binding) / "delivery.json"
    parent.parent.mkdir(parents=True, mode=0o700)
    parent.write_bytes(b"unchanged-original-record\n")
    scope = {
        "binding": binding,
        "recovery_parent": {"sha256": m.digest(parent)},
        "cache_scope_sha256": "a" * 64,
        "cache_controller_sha256": "b" * 64,
    }
    approval = {
        "scope_sha256": checksum(scope),
        "controller_sha256": m.digest(m.HERE),
        "explicit_owner_approval": True,
    }
    calls = []

    @contextmanager
    def stopped():
        calls.append("original")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", stopped)

    def cache_step(stage):
        calls.append(stage)
        if stage == "apply":
            m.durable_save(cache / "execution.json", {"stages": {"apply": {"result": "verified"}}})
        else:
            row = json.loads((cache / "execution.json").read_bytes())
            row["stages"]["restore"] = {"result": "verified"}
            m.durable_save(cache / "execution.json", row)

    monkeypatch.setattr(m, "cache", cache_step)
    return m, scope, approval, calls, parent


def test_native_stop_restores_verified_apply_and_preserves_parent(case):
    m, s, a, c, p = case
    before = p.read_bytes()
    with pytest.raises(RuntimeError, match="isolated_native_gate_stop"):
        m.run(s, a)
    assert c == ["apply", "original", "restore"] and p.read_bytes() == before
    assert json.loads((m.FOLDER / "window-execution.json").read_bytes())["state"] == "stopped_requires_review"
    assert json.loads((m.CACHE / "approval.json").read_bytes()) == {
        "scope_sha256": s["cache_scope_sha256"],
        "controller_sha256": s["cache_controller_sha256"],
        "approved_operations": ["apply", "restore"],
        "explicit_owner_approval": True,
    }


def test_consumed_window_is_never_replayed(case):
    m, s, a, c, p = case
    with pytest.raises(RuntimeError):
        m.run(s, a)
    first = list(c)
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == first


@pytest.mark.parametrize("result", [None, "returned", "dispatched"])
def test_uncertain_apply_is_retained_without_restore_or_retry(case, monkeypatch, result):
    m, s, a, c, p = case

    def uncertain(stage):
        c.append(stage)
        m.durable_save(
            m.CACHE / "execution.json", {"stages": {"apply": {"result": result, "send_claimed": True}}}
        )
        raise RuntimeError("unknown_provider_reply")

    monkeypatch.setattr(m, "cache", uncertain)
    with pytest.raises(RuntimeError, match="unknown_provider_reply"):
        m.run(s, a)
    assert c == ["apply"]
    row = json.loads((m.CACHE / "execution.json").read_bytes())
    assert row["stages"]["apply"]["send_claimed"] and "restore" not in row["stages"]


def test_parent_change_does_not_skip_cache_restoration(case, monkeypatch):
    m, s, a, c, p = case

    @contextmanager
    def changed():
        p.write_bytes(b"changed-under-test\n")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", changed)
    with pytest.raises(AssertionError, match="original_delivery_changed"):
        m.run(s, a)
    assert c == ["apply", "restore"]


def test_uncertain_restore_is_not_resent(case, monkeypatch):
    m, s, a, c, p = case

    def interrupted(stage):
        c.append(stage)
        if stage == "apply":
            m.durable_save(m.CACHE / "execution.json", {"stages": {"apply": {"result": "verified"}}})
        else:
            m.durable_save(
                m.CACHE / "execution.json",
                {
                    "stages": {
                        "apply": {"result": "verified"},
                        "restore": {"send_claimed": True, "result": "returned"},
                    }
                },
            )
            raise RuntimeError("restore_requires_review")

    monkeypatch.setattr(m, "cache", interrupted)
    with pytest.raises(RuntimeError, match="restore_requires_review"):
        m.run(s, a)
    assert c == ["apply", "original", "restore"]
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == ["apply", "original", "restore"]


def test_unapproved_controller_makes_no_claim_or_cache_request(case):
    m, s, a, c, p = case
    a["explicit_owner_approval"] = False
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == [] and list(m.FOLDER.iterdir()) == [] and list(m.CACHE.iterdir()) == []


def test_existing_cache_approval_is_not_reused(case):
    m, s, a, c, p = case
    m.durable_save(m.CACHE / "approval.json", a)
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == [] and not (m.FOLDER / "window-execution.json").exists()


@pytest.mark.parametrize("mutation", ["history", "permissions", "symlink", "child"])
def test_progressed_or_untrusted_history_is_rejected(case, mutation):
    m, s, a, c, p = case
    directory = m.ROOT / ".local/cloud/writer-actions" / checksum(s["binding"])
    directory.mkdir(parents=True, mode=0o700)
    m.empty_history(s["binding"])
    if mutation == "history":
        (directory / "remote.json").write_text("{}")
    elif mutation == "permissions":
        directory.chmod(0o755)
    elif mutation == "symlink":
        directory.rename(directory.with_name("retained-original"))
        directory.symlink_to(directory.with_name("retained-original"), target_is_directory=True)
    else:
        child = m.ROOT / ".local/cloud/writer-delivery-recovery" / checksum(s["binding"])
        child.mkdir(parents=True, mode=0o700)
    with pytest.raises(AssertionError):
        m.empty_history(s["binding"])


def test_run_read_uses_only_two_pinned_get_targets(case):
    m, s, a, c, p = case

    class Reader:
        def _run(self, args):
            c.append(args)
            return b'{"id":41220151302}'

    assert m.checked_run(Reader(), 41220151302) == {"id": 41220151302}
    assert c == [
        [
            "api",
            "--method",
            "GET",
            f"repos/{m.REPOSITORY}/actions/runs/41220151302",
            "--hostname",
            "github.com",
        ]
    ]
    with pytest.raises(AssertionError):
        m.checked_run(Reader(), 1)
    assert len(c) == 1
