"""Parallelize independent tests; keep shared-role database tests serial."""

import argparse
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
COUNTS = ("tests", "failures", "errors", "skipped")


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


def run_checks(root, paths, output, *, execute=subprocess.run):
    reports = []
    for name, marker, distribution in (
        ("unit", "not integration", ["-n", "2", "--dist", "worksteal", "--max-worker-restart", "0"]),
        ("integration", "integration", ["-n", "0"]),
    ):
        report = output.with_name(name + "-tests.xml")
        if report.exists() or output.exists():
            raise ValueError("Refusing to reuse test reports")
        report.parent.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable,
            "-m",
            "pytest",
            *distribution,
            "-m",
            marker,
            "--durations=20",
            "--junitxml=" + str(report),
            *paths,
        ]
        result = execute(command, cwd=root, check=False)
        if result.returncode:
            return result.returncode
        reports.append(report)
    counts = combine_reports(reports, output)
    if any(counts[key] for key in ("failures", "errors", "skipped")):
        return 1
    print("Complete Python report:", counts)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/ci/tests.xml")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    return run_checks(ROOT, args.paths, args.output.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
