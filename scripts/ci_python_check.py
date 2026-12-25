"""Parallelize independent tests; keep shared-role database tests serial.

Without options everything runs here. On GitHub several machines share the work: each one runs a --group,
the unit tests also a --part of it, and --combine then proves that together they ran every test once.
"""

import argparse
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
COUNTS = ("tests", "failures", "errors", "skipped")
GROUPS = {
    "unit": ("not integration", ["-n", "2", "--dist", "worksteal", "--max-worker-restart", "0"]),
    "integration": ("integration", ["-n", "0"]),
}


def combine_reports(paths, destination):
    combined = ET.Element("testsuites")
    totals = dict.fromkeys(COUNTS, 0)
    seen = set()
    for path in paths:
        root = ET.parse(path).getroot()
        if root.tag != "testsuites" or not len(root):
            raise ValueError("Missing test suites")
        for suite in root:
            if suite.tag != "testsuite" or suite.findall("testsuite"):
                raise ValueError("Expected flat pytest suites")
            counts = {key: int(suite.attrib[key]) for key in COUNTS}
            cases = suite.findall("testcase")
            if any(value < 0 for value in counts.values()) or counts["tests"] != len(cases):
                raise ValueError("Test report count mismatch")
            for key, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
                if counts[key] != sum(len(case.findall(tag)) for case in cases):
                    raise ValueError("Test report outcome mismatch")
            for case in cases:
                identity = case.attrib["classname"], case.attrib["name"]
                if identity in seen:
                    raise ValueError("A test appears in both groups")
                seen.add(identity)
            for key in COUNTS:
                totals[key] += counts[key]
            combined.append(deepcopy(suite))
    if totals["tests"] == 0:
        raise ValueError("No tests ran")
    combined.attrib.update({key: str(value) for key, value in totals.items()})
    destination.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(combined).write(destination, encoding="utf-8", xml_declaration=True)
    return totals


def run_group(root, name, paths, report, *, part="1/1", execute=subprocess.run):
    if report.exists():
        raise ValueError("Refusing to reuse test reports")
    report.parent.mkdir(parents=True, exist_ok=True)
    marker, distribution = GROUPS[name]
    command = [
        sys.executable,
        "-m",
        "pytest",
        *distribution,
        "-m",
        marker,
        "--part=" + part,
        "--durations=20",
        "--junitxml=" + str(report),
        *paths,
    ]
    return execute(command, cwd=root, check=False).returncode


def run_checks(root, paths, output, *, execute=subprocess.run):
    if output.exists():
        raise ValueError("Refusing to reuse test reports")
    reports = []
    for name in GROUPS:
        reports.append(output.with_name(name + "-tests.xml"))
        if code := run_group(root, name, paths, reports[-1], execute=execute):
            return code
    return finish(reports, output)


def combine(root, folder, output, *, execute=subprocess.run):
    """Merge the reports of all machines, but only if they contain every collected test."""
    listing = execute(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    collected = re.search(r"^([0-9]+) tests collected", listing.stdout, re.MULTILINE)
    if listing.returncode or not collected:
        raise ValueError("The complete list of tests is not available")
    return finish(sorted(folder.rglob("*-tests.xml")), output, expected=int(collected[1]))


def finish(reports, output, expected=None):
    counts = combine_reports(reports, output)
    if expected is not None and counts["tests"] != expected:
        print("Reported tests:", counts["tests"], "collected tests:", expected)
        return 1
    if any(counts[key] for key in ("failures", "errors", "skipped")):
        return 1
    print("Complete Python report:", counts)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/ci/tests.xml")
    parser.add_argument("--group", choices=list(GROUPS))
    parser.add_argument("--part", default="1/1", help="N/M: one of M equal parts of the group")
    parser.add_argument("--combine", type=Path, help="Folder with the reports of all machines")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    if args.combine:
        return combine(ROOT, args.combine, args.output.resolve())
    if args.group:
        name = args.group + "-" + args.part.replace("/", "-of-") + "-tests.xml"
        return run_group(ROOT, args.group, args.paths, args.output.resolve().with_name(name), part=args.part)
    return run_checks(ROOT, args.paths, args.output.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
