"""Offline execution ordering for a retained unstarted helper."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum


@pytest.fixture
def controller(tmp_path, monkeypatch):
    for key, directory in (
        ("IDP_WRITER_LEDGER", "ledger"),
        ("IDP_RETAINED_RUNTIME", "runtime"),
        ("IDP_VERIFIED_CODE", "code"),
    ):
        monkeypatch.setenv(key, str(tmp_path / directory))
    path = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/unstarted-helper-window.py"
    )
    spec = importlib.util.spec_from_file_location("unstarted_window", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.FOLDER.mkdir(parents=True, mode=0o700)
    return module


class Operations:
    def __init__(self, scope, fail=None, restore_fail=False):
        self.scope, self.fail, self.restore_fail = deepcopy(scope), fail, restore_fail
        self.calls = []

    def step(self, name):
        self.calls.append(name)
        if self.fail == name:
            raise RuntimeError("simulated-" + name)

    def current(self):
        self.step("current")

    def reuse_helper(self):
        self.step("reuse_helper")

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


def arguments(fail=None, restore_fail=False):
    scope = {
        "bounds": {
            "helper_pods": 0,
            "helper_secret_deletions": 0,
            "failed_helper_pod_deletions": 0,
            "shared_teardown": False,
        }
    }
    approval = {
        "scope_sha256": checksum(scope),
        "controller_sha256": "c" * 64,
        "published_scope_commit": "d" * 40,
        "explicit_owner_approval": True,
    }
    return scope, approval, Operations(scope, fail, restore_fail)


def run(m, scope, approval, ops):
    return m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)


def test_reuses_original_helper_before_delivery_and_never_replays(controller):
    m = controller
    scope, approval, ops = arguments()
    result = run(m, scope, approval, ops)
    assert ops.calls == [
        "current",
        "reuse_helper",
        "prepare_delivery",
        "apply_cache",
        "verify_writers",
        "restore",
    ]
    assert result["state"] == "verified"
    assert result["proofs_admitted"] == result["application_resource_deletions"] == 0
    assert result["shared_teardown"] is False
    before = (m.FOLDER / "window-execution.json").read_bytes()
    with pytest.raises(FileExistsError):
        run(m, scope, approval, ops)
    assert (m.FOLDER / "window-execution.json").read_bytes() == before
    assert ops.calls.count("reuse_helper") == 1


@pytest.mark.parametrize(
    "failure", ["current", "reuse_helper", "prepare_delivery", "apply_cache", "verify_writers"]
)
def test_each_failure_stops_later_effects_and_consumes_claim(controller, failure):
    m = controller
    scope, approval, ops = arguments(failure)
    with pytest.raises(RuntimeError, match="simulated-" + failure):
        run(m, scope, approval, ops)
    order = ["current", "reuse_helper", "prepare_delivery", "apply_cache", "verify_writers"]
    expected = order[: order.index(failure) + 1]
    assert ops.calls == expected + ([] if failure == "current" else ["restore"])
    if failure == "current":
        assert not (m.FOLDER / "window-execution.json").exists()
    else:
        record = json.loads((m.FOLDER / "window-execution.json").read_bytes())
        assert record["state"] == "stopped_requires_review" and record["stage"] == failure
        with pytest.raises(FileExistsError):
            run(m, scope, approval, Operations(scope))


def test_cache_restoration_failure_cannot_report_success(controller):
    scope, approval, ops = arguments(restore_fail=True)
    with pytest.raises(RuntimeError, match="simulated-restore"):
        run(controller, scope, approval, ops)
    record = json.loads((controller.FOLDER / "window-execution.json").read_bytes())
    assert record["state"] == "cache_restoration_requires_review"


@pytest.mark.parametrize("fault", ["scope", "controller", "approval", "publication"])
def test_unapproved_or_changed_scope_stops_before_execution_claim(controller, fault):
    scope, approval, ops = arguments()
    if fault == "scope":
        scope["bounds"]["helper_pods"] = 1
    elif fault == "controller":
        approval["controller_sha256"] = "e" * 64
    elif fault == "approval":
        approval["explicit_owner_approval"] = False
    else:
        approval["published_scope_commit"] = "main"
    with pytest.raises(AssertionError):
        run(controller, scope, approval, ops)
    assert not ops.calls and not (controller.FOLDER / "window-execution.json").exists()
