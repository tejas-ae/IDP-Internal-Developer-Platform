import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from scripts.ci_python_check import combine, combine_reports, run_checks, run_group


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


def test_one_machine_runs_only_its_part(tmp_path):
    commands = []

    def execute(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0)

    target = tmp_path / "unit-2-of-4-tests.xml"
    assert run_group(tmp_path, "unit", [], target, part="2/4", execute=execute) == 0
    assert "--part=2/4" in commands[0] and "--junitxml=" + str(target) in commands[0]
    assert commands[0][commands[0].index("-m", 3) + 1] == "not integration"
    target.write_text("from an earlier run")
    with pytest.raises(ValueError, match="reuse"):
        run_group(tmp_path, "unit", [], target, part="2/4", execute=execute)


@pytest.mark.parametrize(
    "listing,outcome,accepted",
    [
        ("3 tests collected in 0.10s", None, True),
        ("4 tests collected in 0.10s", None, False),
        ("3 tests collected in 0.10s", "failure", False),
        ("3 tests collected in 0.10s", "skipped", False),
    ],
)
def test_the_parts_count_only_when_together_they_are_everything(tmp_path, listing, outcome, accepted):
    for part in (1, 2, 3):
        folder = tmp_path / "parts" / f"part-unit-{part}"
        folder.mkdir(parents=True)
        report(folder / f"unit-{part}-tests.xml", name=f"test_{part}", outcome=outcome if part == 3 else None)

    def execute(command, **kwargs):
        assert "--collect-only" in command
        return SimpleNamespace(returncode=0, stdout="tests/test_x.py::test_1\n\n" + listing + "\n")

    output = tmp_path / "tests.xml"
    assert combine(tmp_path, tmp_path / "parts", output, execute=execute) == (0 if accepted else 1)
    assert len(ET.parse(output).getroot().findall(".//testcase")) == 3


def test_without_the_complete_list_nothing_is_accepted(tmp_path):
    def execute(command, **kwargs):
        return SimpleNamespace(returncode=2, stdout="1 error during collection")

    with pytest.raises(ValueError, match="complete list"):
        combine(tmp_path, tmp_path, tmp_path / "tests.xml", execute=execute)


def test_a_result_belongs_to_every_file_that_starts_a_check():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/verify.yml").read_text()
    listed = set(
        re.search(r"paths=\((.*?)\)", (root / "scripts/ci_content_key.sh").read_text(), re.S)[1].split()
    )
    # The pull request starts for these files, so a change in one of them must not find an old result.
    watched = {path.removesuffix("/**") for path in re.findall(r"^      - '(.+)'$", workflow, re.M)}
    assert len(watched) > 10 and watched <= listed
    # A path that no longer exists would silently watch nothing.
    assert all((root / path).exists() for path in listed)
    assert workflow.count("scripts/ci_content_key.sh") == 2


def test_the_parts_share_the_tests_without_a_gap(request):
    """The real option, on this file."""
    path = Path(__file__)

    def collected(*options):
        command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *options]
        lines = subprocess.run(
            [*command, str(path)], cwd=request.config.rootpath, capture_output=True, text=True, check=True
        ).stdout.splitlines()
        return [line for line in lines if "::" in line]

    parts = [collected(f"--part={n}/3") for n in (1, 2, 3)]
    assert sorted(sum(parts, [])) == sorted(collected()) and all(parts)
    assert max(map(len, parts)) - min(map(len, parts)) <= 1
