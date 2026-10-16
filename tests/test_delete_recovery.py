import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def recovery(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "delete_recovery_fixture", ROOT / "scripts/delete_execution_recovery.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "REPORT", tmp_path / "recovery.json")
    return module


def checkpoint():
    values = {
        "fixture_id": "fixture",
        "service_id": "service",
        "operation_id": "operation",
        "workflow_run_id": "run",
    }
    return (
        {
            **values,
            "success": False,
            "failure_type": "RaiseException",
            "checks": dict.fromkeys(map(str, range(11)), True),
        },
        {**values, "completed": False, "dispatch_attempted": True, "containers": ["server", "worker"]},
    )


def test_recovery_accepts_only_the_original_unproven_checkpoint(recovery):
    recovery.guard(*checkpoint())


def test_existing_recovery_report_blocks_replacement(recovery):
    recovery.REPORT.write_text("{}")
    with pytest.raises(RuntimeError, match="preserve_original_deletion_recovery_report"):
        recovery.guard(*checkpoint())


@pytest.mark.parametrize("change", [{"completed": True}, {"recovery_attempted": True}])
def test_completed_or_attempted_recovery_cannot_restart(recovery, change):
    failed, journal = checkpoint()
    journal.update(change)
    with pytest.raises(RuntimeError, match="reconcile_original_deletion_recovery_first"):
        recovery.guard(failed, journal)


@pytest.mark.parametrize(
    "which,key,value",
    [
        ("failed", "success", True),
        ("failed", "failure_type", "OtherError"),
        ("journal", "workflow_run_id", "replacement"),
        ("journal", "containers", ["new"]),
        ("failed", "checks", {"changed": True}),
    ],
)
def test_changed_original_identity_or_checkpoint_refuses_recovery(recovery, which, key, value):
    failed, journal = checkpoint()
    (failed if which == "failed" else journal)[key] = value
    with pytest.raises(RuntimeError, match="original_deletion_checkpoint_not_recoverable"):
        recovery.guard(failed, journal)
