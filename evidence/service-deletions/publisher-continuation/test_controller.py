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
    prior = tmp_path / ".local/cloud/writer-delivery-recovery" / checksum(binding) / "delivery.json"
    prior.parent.mkdir(parents=True, mode=0o700)
    prior.write_bytes(b"unchanged-prior-recovery-record\n")
    scope = {
        "retained_parents": [{"sha256": m.digest(parent)}, {"sha256": m.digest(prior)}],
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
        child = m.continuation_directory(s["binding"])
        child.mkdir(parents=True, mode=0o700)
    with pytest.raises(AssertionError):
        m.empty_history(s["binding"])


def test_run_read_uses_only_two_pinned_get_targets(case):
    m, s, a, c, p = case

    class Reader:
        def _run(self, args):
            c.append(args)
            return b'{"id":41225625475}'

    assert m.checked_run(Reader(), 41225625475) == {"id": 41225625475}
    assert c == [
        [
            "api",
            "--method",
            "GET",
            f"repos/{m.REPOSITORY}/actions/runs/41225625475",
            "--hostname",
            "github.com",
        ]
    ]
    with pytest.raises(AssertionError):
        m.checked_run(Reader(), 1)
    assert len(c) == 1


def test_publication_factory_uses_the_real_decimal_string_contract(case):
    m, s, a, calls, parent = case
    reader = m.publication_reader()
    assert reader.reader.repository == m.REPOSITORY
    assert reader.repository_id == str(m.REPOSITORY_ID)
    assert isinstance(reader.repository_id, str) and calls == []


def test_original_integer_call_is_still_rejected_by_strict_api(case):
    m, s, a, calls, parent = case
    from platform_core.runner_contract import Rejected

    with pytest.raises(Rejected, match="publication_closure_reader_scope"):
        m.PublicationRunReader(m.GithubReader(m.REPOSITORY), m.REPOSITORY_ID)
    assert calls == []


def test_publication_contract_is_checked_before_native_preflight(case, monkeypatch):
    m, s, a, calls, parent = case
    from platform_core.runner_contract import Rejected

    # Restore the actual preflight instead of the isolated stop installed by case.
    spec = importlib.util.spec_from_file_location("actual_recovery_preflight", m.HERE)
    actual = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(actual)
    monkeypatch.setattr(actual, "REPOSITORY", "foreign/repository")

    def unexpected_read(name):
        calls.append(name)
        raise AssertionError("native_read_before_reader_contract")

    monkeypatch.setattr(actual, "read", unexpected_read)
    with pytest.raises(Rejected, match="untrusted_build_repository"):
        with actual.original():
            raise AssertionError("unexpected_live_context")
    assert calls == []


def test_failed_recovery_change_does_not_skip_restoration(case, monkeypatch):
    m, s, a, calls, parent = case

    @contextmanager
    def changed():
        m.parent_paths(s["binding"])[1].write_bytes(b"changed-prior-under-test\n")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", changed)
    with pytest.raises(AssertionError, match="recovery_delivery_changed"):
        m.run(s, a)
    assert calls == ["apply", "restore"]
