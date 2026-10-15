"""Build the maintained image and check its identity inside a disposable container."""

import hashlib
import json
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def check():
    directory = ROOT / ".local/ci"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    journal_path = directory / "image-fixture.json"
    if journal_path.exists() and not json.loads(journal_path.read_text())["completed"]:
        raise RuntimeError("reconcile_original_image_fixture_first")
    fixture = uuid4().hex[:12]
    raw = directory / fixture
    raw.mkdir(mode=0o700)
    context = raw / "context"
    context.mkdir(mode=0o700)
    for name in ["Dockerfile", "app.py"]:
        shutil.copyfile(ROOT / "templates/python-http" / name, context / name)
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    image = "idp-ci-check:" + fixture
    container = "idp-ci-check-" + fixture
    sid = str(uuid4())
    version = "ci-" + source[:12]
    names = ["templates/python-http/Dockerfile", "templates/python-http/app.py", "scripts/ci_image_check.py"]
    snapshot = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
    if any(
        hashlib.sha256(subprocess.check_output(["git", "show", source + ":" + name], cwd=ROOT)).hexdigest()
        != checksum
        for name, checksum in snapshot.items()
    ):
        raise RuntimeError("commit_image_inputs_before_verification")
    journal = {"fixture": fixture, "container": container, "image": image, "completed": False}
    journal_path.write_text(json.dumps(journal) + "\n")
    report = {
        "classification": "Real Linux application image build and isolated local-container verification",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "aws_resources_created": 0,
        "registry_upload_performed": False,
        "application_deployment_verified": False,
    }

    def docker(args, name):
        result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180, check=False)
        (raw / (name + ".log")).write_text(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError("image_check_step_failed_" + name)
        return result.stdout

    try:
        start = time.monotonic()
        docker(
            [
                "build",
                "--platform",
                "linux/amd64",
                "--label",
                "Fixture=" + fixture,
                "--build-arg",
                "APP_VERSION=" + version,
                "-t",
                image,
                str(context),
            ],
            "build",
        )
        report["build_seconds"] = time.monotonic() - start
        built = json.loads(docker(["image", "inspect", image], "image-inspect"))[0]
        report["image_id"] = built["Id"]
        report["checks"]["linux_amd64_nonroot_image"] = (
            built["Os"] == "linux"
            and built["Architecture"] == "amd64"
            and built["Config"]["User"] == "10001:10001"
        )
        docker(
            [
                "run",
                "-d",
                "--name",
                container,
                "--label",
                "Fixture=" + fixture,
                "--network",
                "none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=64",
                "--memory=128m",
                "--cpus=0.5",
                "-e",
                "SERVICE_ID=" + sid,
                "-e",
                "SERVICE_GENERATION=1",
                image,
            ],
            "container-start",
        )
        observed = json.loads(docker(["inspect", container], "container-inspect"))[0]
        host = observed["HostConfig"]
        report["checks"]["restricted_runtime"] = (
            host["ReadonlyRootfs"]
            and host["CapDrop"] == ["ALL"]
            and "no-new-privileges" in host["SecurityOpt"]
            and host["NetworkMode"] == "none"
        )
        probe = (
            "import http.client,json,os; c=http.client.HTTPConnection('127.0.0.1',8080,timeout=3); "
            "c.request('GET','/health/ready'); a=c.getresponse(); ready=json.loads(a.read()); "
            "c.request('GET','/version'); b=c.getresponse(); version=json.loads(b.read()); "
            "print(json.dumps({'uid':os.getuid(),'ready_status':a.status,'ready':ready,'version_status':b.status,'version':version}))"
        )
        for _ in range(30):
            response = subprocess.run(
                ["docker", "exec", container, "python", "-c", probe],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if response.returncode == 0:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("container_endpoint_did_not_become_ready")
        observed = json.loads(response.stdout)
        report["checks"]["actual_nonroot_process"] = observed["uid"] == 10001
        report["checks"]["endpoint_identity_matches"] = observed["ready_status"] == 200 and observed[
            "ready"
        ] == {"service_id": sid, "generation": 1, "status": "ready"}
        report["checks"]["baked_version_matches_source"] = observed["version_status"] == 200 and observed[
            "version"
        ] == {"service_id": sid, "generation": 1, "version": version}
    except Exception as error:
        report["failure_step"] = str(error) if isinstance(error, RuntimeError) else type(error).__name__
    finally:
        try:
            owned = docker(["ps", "-aq", "--filter", "label=Fixture=" + fixture], "cleanup-inventory")
            if owned.strip():
                actual = json.loads(docker(["inspect", container], "cleanup-owner"))[0]
                if actual["Config"]["Labels"].get("Fixture") != fixture:
                    raise RuntimeError("image_fixture_owner_changed")
                docker(["rm", "-f", container], "container-remove")
            tagged = docker(["image", "ls", "-q", "--filter", "reference=" + image], "image-inventory")
            if tagged.strip():
                actual = json.loads(docker(["image", "inspect", image], "image-cleanup-owner"))[0]
                if actual["Config"]["Labels"].get("Fixture") != fixture:
                    raise RuntimeError("image_tag_owner_changed")
                docker(["image", "rm", image], "image-tag-remove")
            remaining = docker(["ps", "-aq", "--filter", "label=Fixture=" + fixture], "absence")
            report["checks"]["owned_container_removed"] = not remaining.strip()
            journal["completed"] = report["checks"]["owned_container_removed"]
        except Exception as error:
            report["cleanup_failure_type"] = type(error).__name__
        journal_path.write_text(json.dumps(journal) + "\n")
        report["success"] = (
            len(report["checks"]) == 6
            and all(report["checks"].values())
            and "failure_step" not in report
            and "cleanup_failure_type" not in report
        )
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["limits"] = [
            "This container runs on the verification machine; it is not an AWS deployment.",
            "No image was uploaded, release result accepted or application endpoint deployed.",
            "Build timing is one sample; human effort and a comparable manual baseline are unknown.",
        ]
        (directory / "image-check.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    report = check()
    print(json.dumps({key: value for key, value in report.items() if key != "input_checksums"}, indent=2))
    raise SystemExit(0 if report["success"] else 1)
