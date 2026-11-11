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


@pytest.fixture(
    params=["preparation-continuation-window.py", "unused-successor-window.py", "startup-recovery-window.py"]
)
def window(tmp_path, monkeypatch, request):
    monkeypatch.setenv("IDP_WRITER_LEDGER", str(tmp_path / "ledger"))
    monkeypatch.setenv("IDP_RETAINED_RUNTIME", str(tmp_path / "runtime"))
    monkeypatch.setenv("IDP_VERIFIED_CODE", str(tmp_path / "code"))
    path = Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup" / request.param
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
        ('FOLDER = LEDGER / "' + m.CACHE.name + '"').encode(),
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
    previous = (
        m.LEDGER
        / {
            "writer-preparation-continuation-cache": "writer-fresh-source-cache",
            "writer-unused-successor-cache": "writer-preparation-continuation-cache",
            "writer-startup-recovery-cache": "writer-unused-successor-cache",
        }[m.CACHE.name]
    )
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


def diagnostic():
    return {
        "outcome": "failed",
        "stage": "http_headers",
        "category": "http_timeout",
        "checkpoints": [{"stage": "validation", "elapsed_seconds": 0.25}],
    }


@pytest.mark.parametrize("fail", [False, True])
def test_startup_trace_is_saved_on_success_and_failure_without_payloads(window, fail):
    from types import SimpleNamespace

    m = window
    live = {"client": SimpleNamespace(last_request_diagnostic=diagnostic())}

    def verify(current):
        m.startup_checkpoint(current, "publisher_ready")
        if fail:
            raise RuntimeError("private-token-and-endpoint")
        return 42

    if fail:
        with pytest.raises(RuntimeError, match="private-token"):
            m.verify_with_diagnostics(live, m.FOLDER, verify)
    else:
        assert m.verify_with_diagnostics(live, m.FOLDER, verify) == 42
    value = json.loads((m.FOLDER / "startup-diagnostics.json").read_bytes())
    assert value["outcome"] == ("stopped" if fail else "complete")
    assert value["timing_origin"] == "verify_writers_entry_not_native_process_start"
    assert value["request_diagnostic_status"] == "available"
    assert value["last_request_is_not_necessarily_failure_cause"] is True
    assert value["last_request"] == diagnostic()
    assert len(value["checkpoints"]) == 1 and "private-token" not in json.dumps(value)
    with pytest.raises(AssertionError):
        m.verify_with_diagnostics(live, m.FOLDER, verify)


@pytest.mark.parametrize(
    "fault", ["extra", "stage", "category", "nan", "infinite", "bool", "backward", "too_many", "empty"]
)
def test_invalid_request_diagnostic_is_omitted_without_exception_text(window, fault):
    from types import SimpleNamespace

    m = window
    value = diagnostic()
    if fault == "extra":
        value["authorization"] = "private-token"
    elif fault in {"stage", "category"}:
        value[fault] = "private-endpoint"
    elif fault in {"nan", "infinite", "bool"}:
        value["checkpoints"][0]["elapsed_seconds"] = {
            "nan": float("nan"),
            "infinite": float("inf"),
            "bool": True,
        }[fault]
    elif fault == "backward":
        value["checkpoints"].append({"stage": "operator_token", "elapsed_seconds": 0.1})
    elif fault == "too_many":
        value["checkpoints"] *= 7
    else:
        value["checkpoints"] = []
    live = {"client": SimpleNamespace(last_request_diagnostic=value)}
    m.verify_with_diagnostics(live, m.FOLDER, lambda _: None)
    report = json.loads((m.FOLDER / "startup-diagnostics.json").read_bytes())
    assert report["request_diagnostic_status"] == "unavailable" and "last_request" not in report
    assert "private-" not in json.dumps(report)


def test_diagnostic_write_failure_still_restores_cache_and_consumes_window(window, monkeypatch):
    m = window
    scope, approval, ops = args(m)
    original_save = m.durable_save

    def save(path, value):
        if path.name == "startup-diagnostics.json":
            raise OSError("simulated-disk-failure")
        original_save(path, value)

    monkeypatch.setattr(m, "durable_save", save)
    ops.verify_writers = lambda: m.verify_with_diagnostics({}, m.FOLDER, lambda _: None)
    with pytest.raises(OSError, match="simulated-disk-failure"):
        execute(m, scope, approval, ops)
    assert ops.calls[-1] == "restore"
    assert record(m)["state"] == "stopped_requires_review"
    with pytest.raises(FileExistsError):
        execute(m, scope, approval, Operations(scope))


def test_startup_milestones_refuse_skips_repeats_and_clock_regression(window, monkeypatch):
    m = window
    ticks = iter([10, 11, 10.5])
    monkeypatch.setattr(m.time, "perf_counter", lambda: next(ticks))
    live = {}

    def verify(current):
        with pytest.raises(AssertionError):
            m.startup_checkpoint(current, "secret_created")
        m.startup_checkpoint(current, "publisher_ready")
        with pytest.raises(AssertionError):
            m.startup_checkpoint(current, "publisher_ready")
        with pytest.raises(AssertionError):
            m.startup_checkpoint(current, "deployment_observed")

    m.verify_with_diagnostics(live, m.FOLDER, verify)
    report = json.loads((m.FOLDER / "startup-diagnostics.json").read_bytes())
    assert report["checkpoints"] == [{"milestone": "publisher_ready", "elapsed_seconds": 1}]


def test_trace_is_written_after_verification_and_keeps_private_permissions(window, monkeypatch):
    import stat

    m = window
    writes = []
    original_save = m.durable_save

    def save(path, value):
        writes.append(path.name)
        original_save(path, value)

    monkeypatch.setattr(m, "durable_save", save)

    def verify(live):
        for milestone in m.STARTUP_MILESTONES:
            m.startup_checkpoint(live, milestone)
            assert not writes
        return "done"

    assert m.verify_with_diagnostics({}, m.FOLDER, verify) == "done"
    assert writes == ["startup-diagnostics.json"]
    path = m.FOLDER / writes[0]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    report = json.loads(path.read_bytes())
    assert [item["milestone"] for item in report["checkpoints"]] == list(m.STARTUP_MILESTONES)


def test_interrupted_verification_still_records_stop_without_exception_text(window):
    m = window

    def verify(live):
        raise KeyboardInterrupt("private-exception")

    with pytest.raises(KeyboardInterrupt):
        m.verify_with_diagnostics({}, m.FOLDER, verify)
    value = json.loads((m.FOLDER / "startup-diagnostics.json").read_bytes())
    assert value["outcome"] == "stopped" and "private-exception" not in json.dumps(value)


def test_native_operations_uses_diagnostic_wrapper(window, monkeypatch):
    m = window
    live = {}
    ops = object.__new__(m.NativeOperations)
    ops.live = live
    monkeypatch.setattr(m, "verify_writers", lambda current: m.startup_checkpoint(current, "publisher_ready"))
    ops.verify_writers()
    assert (m.FOLDER / "startup-diagnostics.json").exists()


@pytest.fixture(params=["unused-successor-window.py", "startup-recovery-window.py"])
def compatibility_window(tmp_path, monkeypatch, request):
    from types import SimpleNamespace

    return window.__wrapped__(tmp_path, monkeypatch, SimpleNamespace(param=request.param))


@pytest.fixture
def startup_window(tmp_path, monkeypatch):
    from types import SimpleNamespace

    return window.__wrapped__(tmp_path, monkeypatch, SimpleNamespace(param="startup-recovery-window.py"))


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "scope",
        "binding",
        "successful",
        "execution_scope",
        "proof",
        "removal",
        "teardown",
        "authenticated",
        "result",
    ],
)
def test_latest_retained_startup_stop_requires_original_failed_unproved_history(
    startup_window, monkeypatch, fault
):
    m = startup_window
    folder = m.LEDGER / "writer-unused-successor-window"
    folder.mkdir(mode=0o700)
    binding = {"original": "action"}
    scope = {"binding": binding}
    expected = checksum(scope)
    monkeypatch.setattr(m, "RETAINED_STOP_SCOPE", expected)
    review = {"scope": scope, "scope_sha256": expected}
    execution = {
        "scope_sha256": expected,
        "state": "stopped_requires_review",
        "proofs_admitted": 0,
        "application_resource_deletions": 0,
        "shared_teardown": False,
    }
    if fault == "scope":
        review["scope_sha256"] = "f" * 64
    elif fault == "binding":
        binding = {"foreign": "action"}
    elif fault == "successful":
        execution["state"] = "verified"
    elif fault == "execution_scope":
        execution["scope_sha256"] = "f" * 64
    elif fault == "proof":
        execution["proofs_admitted"] = 1
    elif fault == "removal":
        execution["application_resource_deletions"] = 1
    elif fault == "teardown":
        execution["shared_teardown"] = True
    elif fault in {"authenticated", "result"}:
        durable_save(
            folder / ("runner-authenticated.json" if fault == "authenticated" else "window-result.json"), {}
        )
    durable_save(folder / "window-review.json", review)
    durable_save(folder / "window-execution.json", execution)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    if fault:
        with pytest.raises(AssertionError):
            m.retained_startup_stop(binding)
    else:
        assert m.retained_startup_stop(binding) == review
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert not tuple(m.FOLDER.iterdir())


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "other_job",
        "step",
        "wrong_limit",
        "duplicate_limit",
        "old_digest",
        "current_digest",
        "head",
        "source",
        "extra_metadata",
        "unknown_input",
        "runtime_refused",
    ],
)
def test_verification_allowance_is_exact_and_never_bypasses_runtime_review(
    startup_window, monkeypatch, fault
):
    import hashlib

    m = startup_window
    path = ".github/workflows/verify.yml"
    original = b"jobs:\n  checks:\n    timeout-minutes: 20\n    steps:\n      - run: make check\n  identity:\n    timeout-minutes: 5\n"
    if fault == "duplicate_limit":
        original += b"  other:\n    timeout-minutes: 20\n"
    current = original.replace(b"timeout-minutes: 20", b"timeout-minutes: 30", 1)
    if fault == "other_job":
        current = current.replace(b"timeout-minutes: 5", b"timeout-minutes: 6")
    elif fault == "step":
        current += b"    steps:\n      - run: unreviewed-command\n"
    elif fault == "wrong_limit":
        current = current.replace(b"timeout-minutes: 30", b"timeout-minutes: 31")

    def sha(value):
        return hashlib.sha256(value).hexdigest()

    image = {"source_commit": "image", "input_checksums": {path: sha(original)}}
    runtime = {"original-runtime-module": {"image": "a" * 64, "current": "b" * 64}}
    changed = deepcopy(runtime) | {path: {"image": sha(original), "current": sha(current)}}
    if fault == "old_digest":
        changed[path]["image"] = "f" * 64
    elif fault == "current_digest":
        changed[path]["current"] = "f" * 64
    elif fault == "extra_metadata":
        changed[path]["approved"] = True
    elif fault == "unknown_input":
        changed["unreviewed-runtime-module"] = {"image": "c" * 64, "current": "d" * 64}
    calls = []

    def committed(commit, selected):
        assert selected == path and commit in {"image", "verified", "head"}
        if commit == "image":
            return original
        if fault == "head" and commit == "head" or fault == "source" and commit == "verified":
            return current + b"# changed after selection\n"
        return current

    def runtime_review(selected_image, selected_changes, source, head):
        calls.append(deepcopy(selected_changes))
        assert selected_image is image and selected_changes == runtime
        assert source == "verified" and head == "head"
        if fault == "runtime_refused":
            raise Rejected("simulated_runtime_compatibility_refused")
        return {"review": "original-runtime-review", "changed_inputs_sha256": checksum(runtime)}

    monkeypatch.setattr(m, "committed", committed)
    monkeypatch.setattr(m, "_verify_retained_runtime_compatibility", runtime_review)
    if fault:
        with pytest.raises((AssertionError, Rejected)):
            m.verify_retained_compatibility(image, changed, "verified", "head")
        assert bool(calls) == (fault in {"unknown_input", "runtime_refused"})
    else:
        result = m.verify_retained_compatibility(image, changed, "verified", "head")
        assert calls == [runtime]
        assert result["runtime_compatibility"]["review"] == "original-runtime-review"
        assert result["verification_workflow"]["holder_runtime_changed"] is False
        assert result["changed_inputs_sha256"] == checksum(changed)
    assert not tuple(m.FOLDER.iterdir())


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "changed_input",
        "extra_input",
        "false_review",
        "wrong_image",
        "wrong_count",
        "default_path",
        "negative_case",
        "script_digest",
        "head_changed",
        "numeric_boolean",
    ],
)
def test_retained_compatibility_binds_exact_review_script_and_hashes(
    compatibility_window, monkeypatch, fault
):
    m = compatibility_window
    root = Path(__file__).resolve().parents[1]
    path = "evidence/aws-rebuild/writer-startup/empty-probe-image-compatibility.json"
    script = "evidence/aws-rebuild/writer-startup/empty-probe-image-compatibility.py"
    reviewed = json.loads((root / path).read_text())
    changed = deepcopy(reviewed["changed_inputs"])
    image = {
        "source_commit": reviewed["image_source"],
        "input_checksums": {str(n): "unchanged" for n in range(49)},
    }
    prior = {
        "success": True,
        "changed_inputs": {
            "src/platform_core/writer_startup.py": deepcopy(changed["src/platform_core/writer_startup.py"])
        },
    }
    if fault == "changed_input":
        changed["src/platform_core/writer_acquisition.py"]["current"] = "f" * 64
    elif fault == "extra_input":
        changed["unknown.py"] = {"image": "a", "current": "b"}
    elif fault == "false_review":
        reviewed["success"] = False
    elif fault == "wrong_image":
        image["source_commit"] = "f" * 40
    elif fault == "wrong_count":
        reviewed["unchanged_inputs"] = 45
    elif fault in {"default_path", "numeric_boolean"}:
        reviewed["legacy_module_ast_identical_after_explicit_default_path_expansion"][
            "src/platform_core/writer_acquisition.py"
        ] = False if fault == "default_path" else 1
    elif fault == "negative_case":
        reviewed["negative_mutations_refused"]["changed-live-probe-context"] = False
    elif fault == "script_digest":
        reviewed["analysis_script_sha256"] = "f" * 64

    def committed(source, name):
        if name.endswith("recovery-image-compatibility.json"):
            return json.dumps(prior).encode()
        if name == script:
            return (root / script).read_bytes()
        assert name == path
        return json.dumps(reviewed).encode() + (b" " if fault == "head_changed" and source == "head" else b"")

    monkeypatch.setattr(m, "committed", committed)
    if fault:
        with pytest.raises(AssertionError):
            m.verify_retained_compatibility(image, changed, "verified", "head")
    else:
        result = m.verify_retained_compatibility(image, changed, "verified", "head")
        assert result["review"] == "exact-empty-probe-default-paths"
        assert result["changed_inputs_sha256"] == checksum(changed)


def test_original_compatibility_exception_remains_exact(compatibility_window, monkeypatch):
    m = compatibility_window
    changed = {"src/platform_core/writer_startup.py": {"image": "a", "current": "b"}}
    monkeypatch.setattr(
        m, "committed", lambda *args: json.dumps({"success": True, "changed_inputs": changed}).encode()
    )
    assert (
        m.verify_retained_compatibility({}, changed, "verified", "head")["review"]
        == "original-startup-exception"
    )
