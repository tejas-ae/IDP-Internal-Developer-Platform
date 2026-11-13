"""Offline pending-helper composition; no native clients are created."""

import importlib.util
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_unstarted_helper_window import Operations, arguments


@pytest.fixture
def controller(tmp_path, monkeypatch):
    for key, name in [
        ("IDP_WRITER_LEDGER", "ledger"),
        ("IDP_RETAINED_RUNTIME", "runtime"),
        ("IDP_VERIFIED_CODE", "code"),
    ]:
        monkeypatch.setenv(key, str(tmp_path / name))
    path = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/pending-helper-window.py"
    )
    spec = importlib.util.spec_from_file_location("pending_helper_controller", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.FOLDER.mkdir(parents=True, mode=0o700)
    return m


def run(m, scope, approval, ops):
    return m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)


def test_pending_window_reuses_helper_and_restores_cache_without_replay(controller):
    m = controller
    scope, approval, ops = arguments()
    assert run(m, scope, approval, ops)["state"] == "verified"
    assert ops.calls == [
        "current",
        "reuse_helper",
        "prepare_delivery",
        "apply_cache",
        "verify_writers",
        "restore",
    ]
    saved = (m.FOLDER / "window-execution.json").read_bytes()
    with pytest.raises(FileExistsError):
        run(m, scope, approval, Operations(scope))
    assert (m.FOLDER / "window-execution.json").read_bytes() == saved


@pytest.mark.parametrize(
    "stage", ["current", "reuse_helper", "prepare_delivery", "apply_cache", "verify_writers"]
)
def test_each_failure_stops_and_preserves_consumed_window(controller, stage):
    m = controller
    scope, approval, ops = arguments(stage)
    with pytest.raises(RuntimeError, match="simulated-" + stage):
        run(m, scope, approval, ops)
    order = ["current", "reuse_helper", "prepare_delivery", "apply_cache", "verify_writers"]
    assert ops.calls == order[: order.index(stage) + 1] + ([] if stage == "current" else ["restore"])
    if stage != "current":
        record = json.loads((m.FOLDER / "window-execution.json").read_text())
        assert record["state"] == "stopped_requires_review"
        assert record["proofs_admitted"] == record["application_resource_deletions"] == 0
        assert record["shared_teardown"] is False


@pytest.mark.parametrize("fault", ["scope", "controller", "owner", "publication"])
def test_changed_approval_cannot_claim_window(controller, fault):
    m = controller
    scope, approval, ops = arguments()
    if fault == "scope":
        scope["changed"] = True
    elif fault == "controller":
        approval["controller_sha256"] = "e" * 64
    elif fault == "owner":
        approval["explicit_owner_approval"] = False
    else:
        approval["published_scope_commit"] = "main"
    with pytest.raises(AssertionError):
        run(m, scope, approval, ops)
    assert not ops.calls and not (m.FOLDER / "window-execution.json").exists()


def test_cache_restore_failure_stays_unresolved(controller):
    m = controller
    scope, approval, ops = arguments(restore_fail=True)
    with pytest.raises(RuntimeError, match="simulated-restore"):
        run(m, scope, approval, ops)
    assert (
        json.loads((m.FOLDER / "window-execution.json").read_text())["state"]
        == "cache_restoration_requires_review"
    )


@pytest.mark.parametrize("fail_guard", [False, True])
def test_reuse_binds_existing_creation_before_startup_and_secret_absence(controller, monkeypatch, fail_guard):
    m = controller
    calls = []
    creation = object()
    plan = SimpleNamespace(selected={"pod": "same-selected-pod"})

    def guard():
        calls.append("guard")
        if fail_guard:
            raise RuntimeError("offline-custody-drift")

    helper = SimpleNamespace(guard=guard, parent=creation, plan=plan)

    class Client:
        def __init__(self, *a, **kw):
            assert kw["creation"] is creation and kw["startup"] == "budget" and kw["release"] == "release"
            calls.append("client")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            calls.append("close")

        def _pending_holder(self):
            calls.append("pending")

        def _absent_creation(self, kind):
            assert kind == "secret"
            calls.append("secret_absent")

    monkeypatch.setattr(m, "OriginalKubernetesClient", Client)
    monkeypatch.setattr(m, "HolderStartupBudget", lambda *a: "budget")
    monkeypatch.setattr(
        m,
        "HolderReleaseGate",
        lambda budget, seconds: "release" if budget == "budget" and seconds == 240 else None,
    )
    with ExitStack() as stack:
        live = {
            "scope": {},
            "helper": helper,
            "stack": stack,
            "catalog": SimpleNamespace(binding={}, guard=object()),
            "reads": object(),
            "tools": {"aws": "pinned-aws"},
            "pin": {"aws_executable_sha256": "a" * 64, "kubeconfig_sha256": "b" * 64},
        }
        ops = m.NativeOperations(live, "c" * 40)
        if fail_guard:
            with pytest.raises(RuntimeError, match="offline-custody-drift"):
                ops.reuse_helper()
            assert calls == ["guard"] and "creation" not in live
        else:
            ops.reuse_helper()
            assert live["creation"] is creation and live["active"] is plan
            assert calls == ["guard", "client", "pending", "secret_absent"]
    if not fail_guard:
        assert calls[-1] == "close"


@pytest.mark.parametrize("flag", ["-O", "-OO"])
def test_optimized_mode_refuses_before_any_private_configuration(flag):
    path = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/pending-helper-window.py"
    )
    p = subprocess.run([sys.executable, flag, str(path), "run"], env={}, capture_output=True)
    assert p.returncode != 0 and b"pending_helper_requires_assertion_checks" in p.stderr


def test_cache_subprocess_uses_new_code_and_retained_data_with_explicit_bounds(controller, monkeypatch):
    m = controller
    m.CACHE.mkdir(mode=0o700)
    driver = m.CACHE / "cache-window.py"
    driver.write_text("# offline driver\n")
    driver.chmod(0o600)
    digest = m.digest(driver)
    review = m.CACHE / "review.json"
    review.write_text(json.dumps({"controller_sha256": digest}))
    review.chmod(0o600)
    calls = []

    def subprocess_run(args, **kw):
        calls.append((args, kw))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(m.subprocess, "run", subprocess_run)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "must-not-propagate")
    m.cache_operation("apply", digest)
    args, kw = calls[0]
    assert args[-1] == "apply" and kw["timeout"] == 720 and kw["cwd"] == m.RUNTIME
    assert kw["env"]["PYTHONPATH"] == str(m.CODE / "src") + os.pathsep + str(m.CODE / "scripts")
    assert (
        kw["env"]["IDP_RETAINED_RUNTIME"] == str(m.RUNTIME) and kw["env"]["IDP_CACHE_WINDOW"] == m.CACHE.name
    )
    assert "AWS_SECRET_ACCESS_KEY" not in kw["env"]


@pytest.mark.parametrize("key", ["helper_pods", "helper_secret_deletions", "failed_helper_pod_deletions"])
@pytest.mark.parametrize("value", [1, False])
def test_replacement_allowance_or_boolean_zero_refuses_before_claim(controller, key, value):
    from platform_core.deletion_inventory import checksum

    scope, approval, ops = arguments()
    scope["bounds"][key] = value
    ops.scope = scope
    approval["scope_sha256"] = checksum(scope)
    with pytest.raises(AssertionError):
        run(controller, scope, approval, ops)
    assert not ops.calls and not (controller.FOLDER / "window-execution.json").exists()


def test_delivery_factory_binds_unused_record_without_extending_failed_job_chain(
    controller, monkeypatch, tmp_path
):
    m = controller
    m.CONNECTION = tmp_path
    (tmp_path / "tls").mkdir()
    (tmp_path / "tls/ca.pem").write_text("public-offline-ca")
    calls = []
    monkeypatch.setattr(m, "UnissuedPublisherDelivery", lambda *a, **kw: calls.append((a, kw)))
    creation = object()
    live = {
        "selection": object(),
        "catalog": object(),
        "github": object(),
        "reads": SimpleNamespace(clients={"s3": object()}),
        "identity": SimpleNamespace(
            foundation={"state_bucket_name": "offline-bucket"}, context={"account_id": "offline-owner"}
        ),
        "source": "a" * 40,
        "tls": {"endpoint": {}},
        "retained_creation": creation,
        "scope": {"delivery_parent_sha256": "b" * 64, "delivery_recovery_chain": ["c" * 64]},
        "pending_candidate": {"unissued_delivery_record_sha256": "d" * 64},
        "preparation": object(),
    }
    m.make_delivery(live, create=True)
    args, kwargs = calls[0]
    assert kwargs["original_creation"] is creation and kwargs["recovery_chain"] == ("c" * 64,)
    assert kwargs["unissued_sha256"] == "d" * 64 and kwargs["create"] is True
