"""Build a pinned, offline-provider runner image and publish only an owned temporary fixture."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, run, write_private
from platform_core.cloud_foundation import committed
from platform_core.runner_image import receipt_path, selected_receipt

REPORT = ROOT / "evidence/aws-foundations/terraform-runner-image.json"
SELECTION = PRIVATE / "terraform-runner-image.json"
ARCHIVES = [
    ("terraform", "1.15.8", "terraform", "d25ce7b6902013ad905db3d2eab0be4cd905887fe88b81a6171b8d5503c31f3d"),
    (
        "terraform-provider-aws",
        "6.68.0",
        "terraform-provider-aws_v6.68.0_x5",
        "b2511842cb6b23036c72babbaf12b4984835bb2824f938882330b51c68bdaecd",
    ),
]


def inputs():
    names = [
        "scripts/terraform_runner_image.py",
        "src/platform_core/runner_image.py",
        "deploy/runner/Dockerfile",
        "deploy/runner/entry.py",
        "deploy/runner/terraform.rc",
        "src/platform_core/runner_contract.py",
        "src/platform_core/writer_samples.py",
        "infra/service/main.tf",
        "infra/service/.terraform.lock.hcl",
    ]
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def build():
    if SELECTION.exists():
        previous = json.loads(SELECTION.read_text())
        if not selected_receipt(ROOT, previous, require_image=False).get("repository_removed"):
            raise RuntimeError("reconcile_selected_runner_image_before_building_another")
    snapshot = inputs()
    revision = committed(snapshot)
    selected = config()
    identity(selected["account_id"])
    context = PRIVATE / ("runner-build-" + uuid.uuid4().hex[:12])
    context.mkdir(mode=0o700)
    cache = PRIVATE / "runner-build-cache"
    cache.mkdir(exist_ok=True, mode=0o700)
    for product, version, member, checksum in ARCHIVES:
        filename = f"{product}_{version}_linux_amd64.zip"
        archive = cache / filename
        if not archive.exists():
            with (
                urllib.request.urlopen(
                    f"https://releases.hashicorp.com/{product}/{version}/{filename}", timeout=120
                ) as response,
                archive.open("wb") as output,
            ):
                shutil.copyfileobj(response, output)
        with archive.open("rb") as incoming:
            if hashlib.file_digest(incoming, "sha256").hexdigest() != checksum:
                raise RuntimeError("A pinned release archive checksum does not match.")
        destination = context / (
            "bin/terraform"
            if product == "terraform"
            else "providers/registry.terraform.io/hashicorp/aws/6.68.0/linux_amd64/" + member
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        with (
            zipfile.ZipFile(archive) as zipped,
            zipped.open(member) as incoming,
            destination.open("wb") as output,
        ):
            shutil.copyfileobj(incoming, output)
        destination.chmod(0o755)
        if product == "terraform-provider-aws":
            with (
                zipfile.ZipFile(archive) as zipped,
                zipped.open("LICENSE.txt") as incoming,
                (destination.parent / "LICENSE.txt").open("wb") as output,
            ):
                shutil.copyfileobj(incoming, output)
    for source, target in [
        ("deploy/runner/Dockerfile", "Dockerfile"),
        ("deploy/runner/entry.py", "entry.py"),
        ("deploy/runner/terraform.rc", "terraform.rc"),
        ("src/platform_core/runner_contract.py", "contract.py"),
        ("src/platform_core/writer_samples.py", "samples.py"),
        ("infra/service/main.tf", "service/main.tf"),
        ("infra/service/.terraform.lock.hcl", "service/.terraform.lock.hcl"),
    ]:
        destination = context / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, destination)
    if inputs() != snapshot:
        raise RuntimeError("Runner source changed during image assembly.")
    (context / "build.json").write_text(json.dumps({"source_commit": revision, "input_checksums": snapshot}))
    local_tag = "idp-terraform-runner:" + revision[:12]
    run(
        [
            "docker",
            "build",
            "--platform=linux/amd64",
            "--provenance=false",
            "--sbom=false",
            "--label",
            "org.opencontainers.image.revision=" + revision,
            "-t",
            local_tag,
            str(context),
        ],
        name="terraform-runner-build",
    )
    smoke = "import os,shutil,subprocess;from pathlib import Path;[shutil.copyfile(p,Path('/work')/p.name) for p in Path('/opt/service').iterdir()];os.environ.update(TF_CLI_CONFIG_FILE='/opt/runner/terraform.rc',TF_DATA_DIR='/work/data');subprocess.run(['aws','--version'],check=True);subprocess.run(['terraform','version'],check=True);subprocess.run(['terraform','init','-backend=false','-input=false','-lockfile=readonly'],check=True);subprocess.run(['terraform','validate','-no-color'],check=True)"
    run(
        [
            "docker",
            "run",
            "--rm",
            "--platform=linux/amd64",
            "--read-only",
            "--network=none",
            "--tmpfs",
            "/work:size=64m,uid=10000,gid=10000",
            "--tmpfs",
            "/tmp:size=64m,uid=10000,gid=10000",
            "--entrypoint",
            "/usr/local/bin/python",
            local_tag,
            "-c",
            smoke,
        ],
        name="terraform-runner-smoke",
    )
    fixture = uuid.uuid4().hex[:12]
    report_path = receipt_path(
        ROOT, {"receipt_file": "evidence/continuous-delivery/runner-images/" + fixture + ".json"}
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    if report_path.exists():
        raise RuntimeError("preserve_existing_runner_receipt")
    repository = "idp-check/" + fixture
    response = aws(
        [
            "ecr",
            "create-repository",
            "--repository-name",
            repository,
            "--image-tag-mutability",
            "IMMUTABLE",
            "--encryption-configuration",
            "encryptionType=AES256",
            "--tags",
            "Key=Project,Value=idp-check",
            "Key=Fixture,Value=" + fixture,
            "Key=ExpiresAt,Value=" + (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
        ],
        name="terraform-runner-registry-create",
    )["repository"]
    selection = {
        "fixture_id": fixture,
        "repository_name": repository,
        "repository_arn": response["repositoryArn"],
        "repository_uri": response["repositoryUri"],
        "local_tag": local_tag,
        "source_commit": revision,
        "receipt_file": str(report_path.relative_to(ROOT)),
    }
    write_private(SELECTION, selection)
    report = {
        "source_commit": revision,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "repository_name": repository,
        "created_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "platform": "linux/amd64",
        "terraform_version": "1.15.8",
        "aws_provider_version": "6.68.0",
        "release_archives_verified": True,
        "offline_nonroot_readonly_smoke_passed": True,
        "repository_removed": False,
        "image_pushed": False,
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    directory = Path(tempfile.mkdtemp(prefix="idp-runner-auth-", dir="/private/tmp"))
    try:
        host = json.loads(
            run(
                ["docker", "context", "inspect", "--format", "{{json .Endpoints.docker.Host}}"],
                name="terraform-runner-docker-endpoint",
            )
        )
        if not host.startswith("unix://"):
            raise RuntimeError("Use the local Docker Desktop daemon.")
        env = dict(os.environ)
        env.pop("DOCKER_CONTEXT", None)
        env["DOCKER_HOST"] = host
        docker = ["docker", "--config", str(directory)]
        password = subprocess.run(
            ["aws", "ecr", "get-login-password", "--region", "us-east-1"],
            capture_output=True,
            timeout=30,
            check=True,
        )
        login = subprocess.run(
            docker
            + ["login", "--username", "AWS", "--password-stdin", response["repositoryUri"].split("/")[0]],
            env=env,
            input=password.stdout,
            capture_output=True,
            timeout=30,
            check=False,
        )
        del password
        if login.returncode:
            raise RuntimeError("Registry login failed; no login token was logged.")
        for file in directory.rglob("*"):
            if file.is_file():
                file.chmod(0o600)
        target = response["repositoryUri"] + ":runner"
        run(docker + ["tag", local_tag, target], env=env, name="terraform-runner-tag")
        run(docker + ["push", target], env=env, name="terraform-runner-push")
        details = aws(
            ["ecr", "describe-images", "--repository-name", repository, "--image-ids", "imageTag=runner"],
            name="terraform-runner-image-details",
        )["imageDetails"][0]
        selection["image_digest"] = details["imageDigest"]
        write_private(SELECTION, selection)
        report.update(image_pushed=True, image_digest=details["imageDigest"])
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        return report
    finally:
        shutil.rmtree(directory)


def cleanup():
    selected = config()
    identity(selected["account_id"])
    selection = json.loads(SELECTION.read_text())
    report = selected_receipt(ROOT, selection, require_image=False)
    report_path = receipt_path(ROOT, selection)
    if selection["repository_name"] != "idp-check/" + selection["fixture_id"]:
        raise RuntimeError("Unexpected repository target.")
    repository = aws(
        ["ecr", "describe-repositories", "--repository-names", selection["repository_name"]],
        name="terraform-runner-registry-owner",
    )["repositories"][0]
    tags = aws(
        ["ecr", "list-tags-for-resource", "--resource-arn", repository["repositoryArn"]],
        name="terraform-runner-registry-tags",
    )["tags"]
    actual = {tag["Key"]: tag["Value"] for tag in tags}
    if (
        repository["repositoryArn"] != selection["repository_arn"]
        or actual.get("Project") != "idp-check"
        or actual.get("Fixture") != selection["fixture_id"]
    ):
        raise RuntimeError("Repository ownership changed; cleanup stopped.")
    aws(
        ["ecr", "delete-repository", "--repository-name", selection["repository_name"], "--force"],
        name="terraform-runner-registry-delete",
    )
    run(
        ["docker", "image", "rm", selection["repository_uri"] + ":runner"],
        name="terraform-runner-private-tag-remove",
    )
    report.update(repository_removed=True, removed_at=datetime.now(UTC).isoformat())
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    return {"owned_runner_registry_removed": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["build", "cleanup"])
    args = parser.parse_args()
    print(json.dumps(build() if args.command == "build" else cleanup(), indent=2))
