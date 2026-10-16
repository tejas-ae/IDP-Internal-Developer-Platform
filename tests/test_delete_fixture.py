import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fixture(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "delete_fixture_check", ROOT / "scripts/delete_execution_check.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "REPORT", tmp_path / "report.json")
    monkeypatch.setattr(module, "JOURNAL", tmp_path / "journal.json")
    return module


def test_existing_report_prevents_new_deletion_setup(fixture, monkeypatch):
    fixture.REPORT.write_text("{}")
    monkeypatch.setattr(
        fixture.subprocess, "check_output", lambda *a, **k: pytest.fail("No subprocess permitted")
    )
    with pytest.raises(RuntimeError, match="preserve_original_deletion_execution_report"):
        fixture.preflight()


def test_original_incomplete_run_prevents_replacement(fixture, monkeypatch):
    fixture.JOURNAL.write_text(json.dumps({"completed": False, "dispatch_attempted": True}))
    monkeypatch.setattr(
        fixture.subprocess, "check_output", lambda *a, **k: pytest.fail("No subprocess permitted")
    )
    with pytest.raises(RuntimeError, match="reconcile_original_deletion_execution_first"):
        fixture.preflight()


def test_changed_inputs_stop_before_docker_or_database(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "ROOT", tmp_path)
    monkeypatch.setattr(fixture, "INPUTS", ["source.py"])
    (tmp_path / "source.py").write_text("new")
    monkeypatch.setattr(
        fixture.subprocess, "check_output", lambda args, **k: "a" * 40 if args[1] == "rev-parse" else b"old"
    )
    with pytest.raises(RuntimeError, match="commit_deletion_execution_inputs_first"):
        fixture.preflight()
