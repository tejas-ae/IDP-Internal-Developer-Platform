# ruff: noqa: F401, F811
"""Durable combined-window orchestration with simulated native operations."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest
from test_holder_creation import setup as creation_case
from test_writer_delivery import gh, recovery_setup, setup
from test_writer_pod import setup as pod_case
from test_writer_resource_reads import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("IDP_WRITER_LEDGER", str(tmp_path / "ledger"))
    monkeypatch.setenv("IDP_RETAINED_RUNTIME", str(tmp_path / "runtime"))
    monkeypatch.setenv("IDP_VERIFIED_CODE", str(tmp_path / "code"))
    path = (
        Path(__file__).resolve().parents[1]
        / "evidence/aws-rebuild/writer-startup/preparation-continuation-window.py"
    )
    spec = importlib.util.spec_from_file_location("checked_continuation_window", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.FOLDER.mkdir(parents=True, mode=0o700)
    m.CACHE.mkdir(parents=True, mode=0o700)
    return m


class Operations:
    def __init__(self, scope, fail=None, restore_fail=False):
        self.scope = deepcopy(scope)
        self.fail = fail
        self.restore_fail = restore_fail
        self.calls = []

    def step(self, name):
        self.calls.append(name)
        if self.fail == name:
            raise RuntimeError("simulated-" + name)

    def current(self):
        self.step("current")

    def replace_helper(self):
        self.step("replace_helper")

    def prepare_delivery(self):
        self.step("prepare_delivery")

    def apply_cache(self):
        self.step("apply_cache")

    def verify_writers(self):
        self.step("verify_writers")

    def restore_cache_if_owned(self):
        self.calls.append("restore")
        if self.restore_fail:
            raise RuntimeError("simulated-restore")


def args(m, fail=None, restore_fail=False):
    scope = {"original_action": "retained", "bounds": {"proof_admissions": 0, "shared_teardown": False}}
    approval = {
        "scope_sha256": checksum(scope),
        "controller_sha256": "c" * 64,
        "published_scope_commit": "d" * 40,
        "explicit_owner_approval": True,
    }
    ops = Operations(scope, fail, restore_fail)
    return scope, approval, ops


def execute(m, scope, approval, ops):
    return m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)


def record(m):
    return json.loads((m.FOLDER / "window-execution.json").read_bytes())


def test_combined_window_orders_replacement_preparation_cache_and_checks_once(window):
    m = window
    scope, approval, ops = args(m)
    result = execute(m, scope, approval, ops)
    assert ops.calls == [
        "current",
        "replace_helper",
        "prepare_delivery",
        "apply_cache",
        "verify_writers",
        "restore",
    ]
    assert result["state"] == "verified" and record(m) == result
    assert result["proofs_admitted"] == result["application_resource_deletions"] == 0
    assert result["shared_teardown"] is False
    before = (m.FOLDER / "window-execution.json").read_bytes()
    with pytest.raises(FileExistsError):
        execute(m, scope, approval, ops)
    assert (m.FOLDER / "window-execution.json").read_bytes() == before
    assert ops.calls.count("replace_helper") == ops.calls.count("apply_cache") == 1


@pytest.mark.parametrize(
    "failure", ["current", "replace_helper", "prepare_delivery", "apply_cache", "verify_writers"]
)
def test_failure_stops_later_steps_and_never_replays(window, failure):
    m = window
    scope, approval, ops = args(m, fail=failure)
    with pytest.raises(RuntimeError, match="simulated-" + failure):
        execute(m, scope, approval, ops)
    order = ["current", "replace_helper", "prepare_delivery", "apply_cache", "verify_writers"]
    assert ops.calls[: len(order[: order.index(failure) + 1])] == order[: order.index(failure) + 1]
    if failure == "current":
        assert not (m.FOLDER / "window-execution.json").exists() and ops.calls == ["current"]
    else:
        assert ops.calls[-1] == "restore"
        assert record(m)["state"] == "stopped_requires_review" and record(m)["stage"] == failure
        with pytest.raises(FileExistsError):
            execute(m, scope, approval, Operations(scope))


@pytest.mark.parametrize("failure", [None, "replace_helper", "apply_cache", "verify_writers"])
def test_restoration_failure_is_retained_and_never_reported_verified(window, failure):
    m = window
    scope, approval, ops = args(m, fail=failure, restore_fail=True)
    with pytest.raises(RuntimeError, match="simulated-restore"):
        execute(m, scope, approval, ops)
    assert record(m)["state"] == "cache_restoration_requires_review"
    with pytest.raises(FileExistsError):
        execute(m, scope, approval, Operations(scope))


@pytest.mark.parametrize("fault", ["scope", "controller", "commit", "owner", "extra"])
def test_unmatched_approval_prevents_even_preflight_or_claim(window, fault):
    m = window
    scope, approval, ops = args(m)
    if fault == "scope":
        approval["scope_sha256"] = "f" * 64
    elif fault == "controller":
        approval["controller_sha256"] = "f" * 64
    elif fault == "commit":
        approval["published_scope_commit"] = "not-a-commit"
    elif fault == "owner":
        approval["explicit_owner_approval"] = 1
    else:
        approval["unknown"] = True
    with pytest.raises(AssertionError):
        execute(m, scope, approval, ops)
    assert not ops.calls and not (m.FOLDER / "window-execution.json").exists()


@pytest.mark.parametrize("at", [1, 2])
def test_uncertain_claim_sync_keeps_consumed_claim_without_native_steps(window, monkeypatch, at):
    m = window
    scope, approval, ops = args(m)
    original = m.os.fsync
    calls = []

    def fail(fd):
        calls.append(fd)
        if len(calls) == at:
            raise OSError("simulated-sync-uncertainty")
        original(fd)

    with monkeypatch.context() as patch:
        patch.setattr(m.os, "fsync", fail)
        with pytest.raises(OSError, match="sync-uncertainty"):
            execute(m, scope, approval, ops)
    assert (m.FOLDER / "window-execution.json").exists() and ops.calls == ["current"]
    with pytest.raises(FileExistsError):
        execute(m, scope, approval, Operations(scope))


def test_failure_recording_a_stage_preserves_claim_before_native_call(window, monkeypatch):
    m = window
    scope, approval, ops = args(m)
    save = m.durable_save

    def fail(path, value):
        save(path, value)
        raise OSError("simulated-save")

    monkeypatch.setattr(m, "durable_save", fail)
    with pytest.raises(OSError, match="simulated-save"):
        execute(m, scope, approval, ops)
    assert ops.calls == ["current", "restore"] and record(m)["state"] == "stopped_requires_review"


@pytest.mark.parametrize(
    "case", ["absent", "applied", "restored", "unknown_apply", "failed_restore", "foreign_scope"]
)
def test_only_known_owned_cache_application_is_restored(window, monkeypatch, case):
    m = window
    scope = {"cache": {"scope_sha256": "a" * 64, "controller_sha256": "b" * 64}}
    ops = m.NativeOperations({"scope": scope}, "d" * 40)
    calls = []
    path = m.CACHE / "execution.json"
    stages = {"apply": {"result": "verified"}}
    if case == "restored":
        stages["restore"] = {"result": "verified"}
    if case == "unknown_apply":
        stages["apply"] = {"result": "dispatched"}
    if case == "failed_restore":
        stages["restore"] = {"result": "dispatched"}
    if case != "absent":
        durable_save(
            path, {"scope_sha256": ("f" * 64 if case == "foreign_scope" else "a" * 64), "stages": stages}
        )

    def restore(stage, digest):
        calls.append((stage, digest))
        value = json.loads(path.read_bytes())
        value["stages"]["restore"] = {"result": "verified"}
        durable_save(path, value)

    monkeypatch.setattr(m, "cache_operation", restore)
    if case in {"unknown_apply", "failed_restore", "foreign_scope"}:
        with pytest.raises(AssertionError):
            ops.restore_cache_if_owned()
        assert calls == []
    else:
        ops.restore_cache_if_owned()
        assert calls == ([("restore", "b" * 64)] if case == "applied" else [])


def test_target_comparison_keeps_nested_policy_clocks_and_boolean_types(window):
    m = window
    x = {
        "publisher": {"policy": {"selected_at": "owned-fact"}},
        "runner": {
            "selected_at": "clock",
            "state_observation": {"started_at": "clock", "observed_at": "clock", "version": 1},
            "role": {"policy": {"observed_at": "policy-fact"}},
        },
    }
    y = deepcopy(x)
    y["runner"]["selected_at"] = "new"
    y["runner"]["state_observation"]["observed_at"] = "new"
    assert checksum(m.target_identity(x)) == checksum(m.target_identity(y))
    y["runner"]["role"]["policy"]["observed_at"] = "changed"
    assert checksum(m.target_identity(x)) != checksum(m.target_identity(y))
    y = deepcopy(x)
    y["runner"]["state_observation"]["version"] = True
    assert checksum(m.target_identity(x)) != checksum(m.target_identity(y))


def test_existing_only_delivery_ancestry_review_does_not_open_or_create_a_child(recovery_setup):
    s = recovery_setup
    before = s["parent_bytes"]
    writes = gh(s)["dispatches"]
    candidate = s["recovery"](create=False)
    report = candidate.inspect_retained_parents()
    assert len(report["parents"]) == 1 and report["creation_authorized"] is False
    assert candidate.closed and candidate.fd is None and candidate.parent_fd is None
    assert not (s["recovery_directory"] / "delivery.json").exists()
    assert (s["directory"] / "delivery.json").read_bytes() == before and gh(s)["dispatches"] == writes
    with pytest.raises(Rejected, match="retained_only"):
        candidate.inspect_retained_parents()
    with pytest.raises(Rejected):
        candidate.prepare_grant()


@pytest.mark.parametrize("fault", ["create", "success", "rerun", "parent_changed"])
def test_retained_ancestry_review_refuses_create_or_unverified_ancestors(recovery_setup, fault):
    s = recovery_setup
    if fault in {"success", "rerun"}:
        value = gh(s)
        value["old_conclusion" if fault == "success" else "old_attempt"] = (
            "success" if fault == "success" else 2
        )
        s["path"].write_text(json.dumps(value))
    if fault == "parent_changed":
        (s["directory"] / "delivery.json").write_bytes(s["parent_bytes"] + b" ")
    writes = gh(s)["dispatches"]
    with pytest.raises(Rejected):
        s["recovery"](create=fault == "create").inspect_retained_parents()
    assert gh(s)["dispatches"] == writes and not (s["recovery_directory"] / "delivery.json").exists()


@pytest.mark.parametrize("fault", [None, "foreign_uid", "generation", "not_ready", "spec", "scope_hash"])
def test_cache_readiness_uses_the_scoped_metadata_route_and_checks_original_agent(window, monkeypatch, fault):
    from types import SimpleNamespace

    m = window
    parent = (
        Path(__file__).resolve().parents[1]
        / "evidence/aws-rebuild/writer-startup/fresh-source-cache-window.py"
    )
    parent_bytes = parent.read_bytes()
    changed = parent_bytes.replace(
        b'FOLDER = LEDGER / "writer-fresh-source-cache"',
        b'FOLDER = LEDGER / "writer-preparation-continuation-cache"',
    )
    (m.CACHE / "cache-window.py").write_bytes(changed)
    scope = {
        "addon_arn": "reviewed-addon",
        "addon_version": "reviewed-version",
        "daemonset_uid": "reviewed-agent",
        "original_daemonset_spec": {"template": {"spec": {"containers": [{"name": "agent"}]}}},
        "original_generation": 7,
    }
    reviewed = {
        "scope": scope,
        "scope_sha256": checksum(scope),
        "controller_sha256": m.digest(m.CACHE / "cache-window.py"),
    }
    if fault == "scope_hash":
        reviewed["scope_sha256"] = "f" * 64
    durable_save(m.CACHE / "review.json", reviewed)
    previous = m.LEDGER / "writer-fresh-source-cache"
    previous.mkdir(mode=0o700)
    durable_save(previous / "execution.json", {"stages": {"restore": {"result": "verified"}}})
    monkeypatch.setattr(m, "committed", lambda commit, path: parent_bytes)
    addon = {
        "status": "ACTIVE",
        "configurationValues": "{}",
        "addonArn": "reviewed-addon",
        "addonVersion": "reviewed-version",
    }
    requests = []

    def describe(**kwargs):
        assert kwargs == {"clusterName": "idp-development", "addonName": "eks-pod-identity-agent"}
        requests.append("addon")
        return {"addon": addon}

    reads = SimpleNamespace(clients={"eks": SimpleNamespace(describe_addon=describe)})
    ds = {
        "metadata": {"uid": "reviewed-agent", "generation": 7},
        "spec": deepcopy(scope["original_daemonset_spec"]),
        "status": {
            "observedGeneration": 7,
            "desiredNumberScheduled": 1,
            "numberReady": 1,
            "numberAvailable": 1,
            "updatedNumberScheduled": 1,
        },
    }
    if fault == "foreign_uid":
        ds["metadata"]["uid"] = "foreign"
    elif fault == "generation":
        ds["metadata"]["generation"] = 8
    elif fault == "not_ready":
        ds["status"]["numberReady"] = 0
    elif fault == "spec":
        ds["spec"] = {"changed": True}

    class Metadata:
        def __init__(self):
            self.paths = {}

        def get(self, path):
            assert self.paths == {
                "credential_agent": "/apis/apps/v1/namespaces/kube-system/daemonsets/eks-pod-identity-agent"
            }
            assert path == self.paths["credential_agent"]
            requests.append(path)
            return ds

    metadata = Metadata()
    if fault:
        with pytest.raises(AssertionError):
            m.cache_current(reads, metadata)
        if fault == "scope_hash":
            assert not requests
    else:
        result = m.cache_current(reads, metadata)
        assert result["generation"] == 7 and result["scope_sha256"] == checksum(scope)
        assert len(requests) == 2
    assert not (m.CACHE / "approval.json").exists() and not (m.CACHE / "execution.json").exists()
