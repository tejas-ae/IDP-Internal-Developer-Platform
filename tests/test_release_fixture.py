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
        "release_fixture_check", ROOT / "scripts/release_execution_check.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "REPORT", tmp_path / "report.json")
    monkeypatch.setattr(module, "JOURNAL", tmp_path / "journal.json")
    return module


def test_existing_release_report_blocks_new_setup(fixture, monkeypatch):
    fixture.REPORT.write_text("{}")
    monkeypatch.setattr(
        fixture.subprocess, "check_output", lambda *a, **k: pytest.fail("No subprocess is permitted")
    )
    with pytest.raises(RuntimeError, match="preserve_original_release_execution_report"):
        fixture.preflight()


def test_incomplete_original_release_blocks_new_setup(fixture, monkeypatch):
    fixture.JOURNAL.write_text(json.dumps({"completed": False, "dispatch_attempted": True}))
    monkeypatch.setattr(
        fixture.subprocess, "check_output", lambda *a, **k: pytest.fail("No subprocess is permitted")
    )
    with pytest.raises(RuntimeError, match="reconcile_original_release_execution_first"):
        fixture.preflight()


def test_uncommitted_release_inputs_stop_before_image_or_database(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "ROOT", tmp_path)
    monkeypatch.setattr(fixture, "INPUTS", ["source.py"])
    (tmp_path / "source.py").write_text("changed source")
    monkeypatch.setattr(
        fixture.subprocess,
        "check_output",
        lambda args, **kwargs: "a" * 40 if args[1] == "rev-parse" else b"old source",
    )
    with pytest.raises(RuntimeError, match="commit_release_execution_inputs_first"):
        fixture.preflight()


def test_old_worker_selection_stops_before_execution(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "ROOT", tmp_path)
    monkeypatch.setattr(fixture, "INPUTS", [])
    monkeypatch.setattr(fixture.subprocess, "check_output", lambda *a, **k: b"a" * 40)
    directory = tmp_path / ".local/cloud"
    directory.mkdir(parents=True)
    (directory / "release-worker-image.json").write_text(json.dumps({"input_checksums": {"old": "checksum"}}))
    monkeypatch.setattr(fixture.release_worker_image, "inputs", lambda: {"current": "checksum"})
    with pytest.raises(RuntimeError, match="build_current_release_worker_first"):
        fixture.preflight()
