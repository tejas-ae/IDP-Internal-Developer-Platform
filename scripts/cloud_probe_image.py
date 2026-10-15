"""Mirror the pinned probe into an owned temporary ECR repository; never log login tokens."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, run, write_private
from platform_core.cloud_foundation import committed

SOURCE = "docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4"
RUNNER_SOURCE = (
    "docker.io/amazon/aws-cli@sha256:41136f00f52927ed439e226cae8893eb76c0748444a9dae3ce27a6821977727a"
)


def paths(purpose):
    if purpose not in {"runtime", "runner"}:
        raise ValueError("Select a reviewed probe purpose.")
    prefix = "" if purpose == "runtime" else "runner-"
    return (
        PRIVATE / ("runtime-image.json" if purpose == "runtime" else "runner-image.json"),
        ROOT / f"evidence/aws-foundations/{prefix}probe-registry.json",
        SOURCE if purpose == "runtime" else RUNNER_SOURCE,
    )


def prepare(purpose="runtime"):
    private_path, report_path, source_image = paths(purpose)
    source = "scripts/cloud_probe_image.py"
    snapshot = {source: hashlib.sha256((ROOT / source).read_bytes()).hexdigest()}
    revision = committed(snapshot)
    selected = config()
    identity(selected["account_id"])
    fixture = uuid.uuid4().hex[:12]
    name = "idp-check/" + fixture
    response = aws(
        [
            "ecr",
            "create-repository",
            "--repository-name",
            name,
            "--image-tag-mutability",
            "IMMUTABLE",
            "--encryption-configuration",
            "encryptionType=AES256",
            "--tags",
            "Key=Project,Value=idp-check",
            "Key=Fixture,Value=" + fixture,
            "Key=ExpiresAt,Value=" + (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        ],
        name="probe-ecr-create",
    )["repository"]
    private = {
        "fixture_id": fixture,
        "repository_name": name,
        "repository_uri": response["repositoryUri"],
        "repository_arn": response["repositoryArn"],
    }
    write_private(private_path, private)
    report = {
        "source_commit": revision,
        "input_checksums": snapshot,
        "source_image": source_image,
        "fixture_id": fixture,
        "repository_name": name,
        "region": "us-east-1",
        "created_at": datetime.now(UTC).isoformat(),
        "repository_removed": False,
        "image_pushed": False,
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    auth_directory = Path(tempfile.mkdtemp(prefix="idp-ecr-auth-", dir="/private/tmp"))
    try:
        host = json.loads(
            run(
                ["docker", "context", "inspect", "--format", "{{json .Endpoints.docker.Host}}"],
                name="probe-docker-endpoint",
            )
        )
        if not host.startswith("unix://"):
            raise RuntimeError("Use the local Docker Desktop daemon for this fixture.")
        env = dict(os.environ)
        env.pop("DOCKER_CONTEXT", None)
        env["DOCKER_HOST"] = host
        docker = ["docker", "--config", str(auth_directory)]
        password = subprocess.run(
            ["aws", "ecr", "get-login-password", "--region", "us-east-1"],
            cwd=ROOT,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if password.returncode:
            raise RuntimeError("ECR login token retrieval failed; no token was logged.")
        registry = response["repositoryUri"].split("/")[0]
        login = subprocess.run(
            docker + ["login", "--username", "AWS", "--password-stdin", registry],
            cwd=ROOT,
            env=env,
            input=password.stdout,
            capture_output=True,
            check=False,
            timeout=30,
        )
        del password
        if login.returncode:
            raise RuntimeError("Private fixture registry login failed.")
        for path in auth_directory.rglob("*"):
            if path.is_file():
                path.chmod(0o600)
        run(docker + ["pull", "--platform", "linux/amd64", source_image], env=env, name="probe-image-pull")
        target = response["repositoryUri"] + ":probe"
        run(docker + ["tag", source_image, target], env=env, name="probe-image-tag")
        run(docker + ["push", target], env=env, name="probe-image-push")
        detail = aws(
            ["ecr", "describe-images", "--repository-name", name, "--image-ids", "imageTag=probe"],
            name="probe-ecr-image",
        )["imageDetails"][0]
        if (
            not re.fullmatch(r"sha256:[a-f0-9]{64}", detail["imageDigest"])
            or detail["imageDigest"] != source_image.split("@", 1)[1]
        ):
            raise RuntimeError("The regional manifest does not match the reviewed source digest.")
        private["image_digest"] = detail["imageDigest"]
        write_private(private_path, private)
        report.update({"image_pushed": True, "regional_manifest_digest": detail["imageDigest"]})
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        return report
    finally:
        shutil.rmtree(auth_directory)


def cleanup(purpose="runtime"):
    private_path, report_path, _ = paths(purpose)
    selected = config()
    identity(selected["account_id"])
    private = json.loads(private_path.read_text())
    if private["repository_name"] != "idp-check/" + private["fixture_id"]:
        raise RuntimeError("The repository does not match the owned fixture.")
    repo = aws(
        ["ecr", "describe-repositories", "--repository-names", private["repository_name"]],
        name="probe-ecr-owner",
    )["repositories"][0]
    if repo["repositoryArn"] != private["repository_arn"]:
        raise RuntimeError("Fixture repository identity changed.")
    tags = aws(
        ["ecr", "list-tags-for-resource", "--resource-arn", repo["repositoryArn"]], name="probe-ecr-tags"
    )["tags"]
    actual = {tag["Key"]: tag["Value"] for tag in tags}
    if actual.get("Project") != "idp-check" or actual.get("Fixture") != private["fixture_id"]:
        raise RuntimeError("Fixture repository ownership changed; cleanup stopped.")
    aws(
        ["ecr", "delete-repository", "--repository-name", private["repository_name"], "--force"],
        name="probe-ecr-delete",
    )
    report = json.loads(report_path.read_text())
    report.update({"repository_removed": True, "removed_at": datetime.now(UTC).isoformat()})
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    return {"fixture_repository_removed": True, "repository_name": private["repository_name"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["prepare", "cleanup"])
    parser.add_argument("--purpose", choices=["runtime", "runner"], default="runtime")
    args = parser.parse_args()
    print(json.dumps(prepare(args.purpose) if args.command == "prepare" else cleanup(args.purpose), indent=2))
