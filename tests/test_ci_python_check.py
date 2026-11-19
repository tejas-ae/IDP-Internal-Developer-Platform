from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from scripts.ci_python_check import combine_reports, run_checks


def report(path, *, name="test_example", outcome=None):
    root = ET.Element("testsuites")
    counts = dict(tests="1", failures="0", errors="0", skipped="0")
    if outcome:
        counts[{"failure": "failures", "error": "errors", "skipped": "skipped"}[outcome]] = "1"
    suite = ET.SubElement(root, "testsuite", name="pytest", **counts)
    case = ET.SubElement(suite, "testcase", classname="tests.example", name=name)
    if outcome:
        ET.SubElement(case, outcome)
    ET.ElementTree(root).write(path)
    return path


def test_combined_report_preserves_every_case_and_failure(tmp_path):
    paths = [report(tmp_path / "a.xml"), report(tmp_path / "b.xml", name="other", outcome="failure")]
    output = tmp_path / "combined.xml"
    assert combine_reports(paths, output) == dict(tests=2, failures=1, errors=0, skipped=0)
    assert len(ET.parse(output).getroot().findall(".//testcase")) == 2


@pytest.mark.parametrize("fault", ["missing", "duplicate", "count", "outcome", "empty"])
def test_incomplete_or_inconsistent_report_cannot_become_a_pass(tmp_path, fault):
    a = report(tmp_path / "a.xml")
    b = report(tmp_path / "b.xml", name="other")
    if fault == "missing":
        b.unlink()
    else:
        tree = ET.parse(b)
        if fault == "duplicate":
            tree.getroot().find(".//testcase").set("name", "test_example")
        elif fault == "count":
            tree.getroot().find("testsuite").set("tests", "2")
        elif fault == "outcome":
            tree.getroot().find("testsuite").set("errors", "1")
        else:
            tree.getroot().clear()
        tree.write(b)
    with pytest.raises((ValueError, FileNotFoundError)):
        combine_reports([a, b], tmp_path / "combined.xml")
    assert not (tmp_path / "combined.xml").exists()


@pytest.mark.parametrize("failed_group", [None, "unit", "integration"])
def test_database_group_is_serial_and_failed_group_stops_receipt(tmp_path, failed_group):
    commands = []

    def execute(command, **kwargs):
        commands.append(command)
        marker = command[command.index("-m", 3) + 1]
        group = "unit" if marker == "not integration" else "integration"
        target = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--junitxml=")))
        report(target, name=group)
        return SimpleNamespace(returncode=1 if group == failed_group else 0)

    output = tmp_path / "tests.xml"
    assert run_checks(tmp_path, [], output, execute=execute) == (1 if failed_group else 0)
    assert commands[0][commands[0].index("-n") + 1] == "2"
    assert commands[0][commands[0].index("--max-worker-restart") + 1] == "0"
    if len(commands) == 2:
        assert commands[1][commands[1].index("-n") + 1] == "0"
    assert output.exists() == (failed_group is None)
