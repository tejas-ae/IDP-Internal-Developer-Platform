"""Build one commit of a developer's repository and start it once, without any access to the cloud.

The code is foreign. This job therefore has no secrets and no identity for AWS. The container gets the same
limits as later in the cluster, so an app that cannot live with them fails here, before anything is created.

The outcome is a small report, and the image if the app answered. The publishing job treats both as data.
"""

import contextlib
import gzip
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import UUID

from platform_core.own_app import (
    ARCHIVE_BYTES,
    COMMIT,
    IMAGE,
    PORT,
    READY_SECONDS,
    REPORT,
    USER,
    image_identity,
    sentence,
    source_url,
)
from platform_core.templates import OWN_APP, check_inputs, load_templates

ROOT = Path(__file__).resolve().parents[1]
BUILD_SECONDS = 600
SOURCE_BYTES = 500_000_000
IMAGE_BYTES = 1_000_000_000
# Asks the app from another container, like the load balancer does. An app that only listens on 127.0.0.1
# does not get an answer through.
ASK = """import http.client, sys
c = http.client.HTTPConnection(sys.argv[1], int(sys.argv[2]), timeout=3)
c.request("GET", sys.argv[3], headers={"Host": "app"})
print(c.getresponse().status)
"""


class NotAccepted(RuntimeError):
    """The app does not do what it has to do. The text is for its developer."""


def docker(*arguments, seconds=60, check=True):
    result = subprocess.run(["docker", *arguments], capture_output=True, text=True, timeout=seconds)
    if check and result.returncode:
        raise RuntimeError("docker_step_failed_" + arguments[0])
    return result


@contextlib.contextmanager
def foreign_output():
    """GitHub reads commands from the log. Between these two lines it does not, whatever a build prints."""
    word = secrets.token_hex(16)
    print(f"::stop-commands::{word}", flush=True)
    try:
        yield
    finally:
        print(f"\n::{word}::", flush=True)


def fetch(repository, commit, folder):
    """Exactly this commit, without its history and without running anything from it."""
    environment = {
        "PATH": os.environ["PATH"],
        "HOME": str(folder.parent),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_LFS_SKIP_SMUDGE": "1",
    }

    def git(*arguments):
        return subprocess.run(
            ["git", "-C", str(folder), *arguments],
            env=environment,
            capture_output=True,
            text=True,
            timeout=180,
        )

    folder.mkdir()
    git("init", "--quiet", "--template=")
    if git("fetch", "--quiet", "--depth", "1", source_url(repository) + ".git", commit).returncode:
        raise NotAccepted(f"Commit {commit[:12]} could not be read from {source_url(repository)}.")
    git("checkout", "--quiet", "--detach", "FETCH_HEAD")
    if git("rev-parse", "HEAD").stdout.strip() != commit:
        raise RuntimeError("fetched_another_commit")
    shutil.rmtree(folder / ".git")


def check_source(folder):
    size = sum(path.lstat().st_size for path in folder.rglob("*"))
    if size > SOURCE_BYTES:
        raise NotAccepted("The files of this commit are larger than 500 MB.")
    recipe = folder / "Dockerfile"
    if recipe.is_symlink() or not recipe.is_file():
        raise NotAccepted("There is no Dockerfile at the top of the repository.")


def build(folder, tag, labels):
    command = ["docker", "build", "--pull", "--platform", "linux/amd64", "--progress", "plain", "--tag", tag]
    # One plain image. A list with attestations would have another identity in the registry.
    command += ["--provenance=false", "--sbom=false"]
    for name, value in labels.items():
        command += ["--label", f"{name}={value}"]
    lines = []
    with foreign_output():
        process = subprocess.Popen(
            [*command, str(folder)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        # A build that says nothing any more has to end too.
        late = threading.Timer(BUILD_SECONDS, process.kill)
        late.start()
        for line in process.stdout:
            print(line, end="", flush=True)
            lines = [*lines[-200:], line]
        code = process.wait()
    if not late.is_alive():
        raise NotAccepted("The build took longer than 10 minutes.")
    late.cancel()
    if code:
        errors = [line for line in lines if line.startswith("ERROR:")] or lines or ["no output"]
        raise NotAccepted(f"The image was not built. {sentence(errors[-1])}")
    image = json.loads(docker("image", "inspect", tag).stdout)[0]
    if (image["Os"], image["Architecture"]) != ("linux", "amd64"):
        raise NotAccepted("The image is not made for Linux on amd64.")
    if image["Size"] > IMAGE_BYTES:
        raise NotAccepted("The image is larger than 1 GB.")


def helper_image():
    """The image that asks the app. It is the fixed one that the platform's own web service starts from."""
    first = (ROOT / "templates/python-http/Dockerfile").read_text().splitlines()[0]
    return re.fullmatch(r"FROM (python:[0-9a-z.-]+@sha256:[0-9a-f]{64})", first)[1]


def ended(state, memory, output):
    """Why a container is not running any more, in words that help."""
    if state["OOMKilled"] or state["ExitCode"] == 137:
        return f"The app needed more than {memory} MB of memory."
    last = next((line for line in reversed(output.splitlines()) if line.strip()), "")
    said = f" Its last line was: {sentence(last)}" if last else ""
    return (
        f"The app ended with exit code {state['ExitCode']}. It runs as user {USER.split(':')[0]}, "
        f"and only /tmp can be written.{said}"
    )


def start(name, settings, identity, wait=READY_SECONDS):
    """Start the image with the limits of the cluster and wait for the answer that makes it ready.

    The image, the container and its network have the same name.
    """
    memory = settings["memory"]
    network = ["network", "create", "--label", "OwnApp=" + name]
    # Without the switch there is no way out of this network, exactly like later in the cluster.
    docker(*network, *([] if settings["internet"] else ["--internal"]), name)
    try:
        limits = ["--network", name, "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges"]
        ask = name + "-ask"
        docker(
            *["run", "-d", "--name", ask, *limits, "--user", USER, "--memory=128m", "--pids-limit=64"],
            *["--entrypoint", "sleep", helper_image(), "900"],
            seconds=180,
        )
        settings_of_app = {"PORT": PORT, **identity}
        run = docker(
            *["run", "-d", "--name", name, *limits, "--user", USER, "--tmpfs", "/tmp:rw,size=128m,mode=1777"],
            *[f"--memory={memory}m", f"--memory-swap={memory}m", "--cpus=0.5", "--pids-limit=256"],
            *[part for key, value in settings_of_app.items() for part in ("-e", f"{key}={value}")],
            name,
            check=False,
        )
        if run.returncode:
            said = next((line for line in run.stderr.splitlines() if "rror" in line), "")
            raise NotAccepted(f"The container did not start. {sentence(said)}")
        began, answer = time.monotonic(), None
        while time.monotonic() - began < wait:
            state = json.loads(docker("inspect", name).stdout)[0]["State"]
            if not state["Running"]:
                output = docker("logs", "--tail", "50", name)
                raise NotAccepted(ended(state, memory, output.stdout + output.stderr))
            asked = docker(
                *["exec", ask, "python", "-c", ASK, name, str(PORT), settings["health_path"]], check=False
            )
            answer = asked.stdout.strip() if asked.returncode == 0 else answer
            if answer == "200":
                return round(time.monotonic() - began, 1)
            time.sleep(0.5)
        if answer:
            raise NotAccepted(f"GET {settings['health_path']} answered {answer}. It has to answer 200.")
        raise NotAccepted(
            f"Nothing answered on port {PORT} within {wait} seconds. The app has to listen on 0.0.0.0 "
            "and on the port that the variable PORT names."
        )
    finally:
        output = docker("logs", "--tail", "200", name, check=False)
        with foreign_output():
            print(output.stdout + output.stderr)
        docker("rm", "-f", name, name + "-ask", check=False)
        docker("network", "rm", name, check=False)


def save(image, path):
    """The image as one file, its checksum, and the identity of the image inside."""
    process = subprocess.Popen(["docker", "save", image], stdout=subprocess.PIPE)
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1, mtime=0) as packed:
        shutil.copyfileobj(process.stdout, packed, 1 << 20)
    if process.wait(timeout=60):
        raise RuntimeError("image_was_not_saved")
    if path.stat().st_size > ARCHIVE_BYTES:
        raise NotAccepted("The image is larger than 1 GB.")
    with path.open("rb") as packed:
        checksum = hashlib.file_digest(packed, "sha256").hexdigest()
    return "sha256:" + checksum, image_identity(path)[1]


def attempt(report, settings, commit, folder, wait=READY_SECONDS):
    """One build and one start. The report says how far it came, and why it ended if it did not pass."""
    name = "own-app-" + secrets.token_hex(6)
    try:
        with tempfile.TemporaryDirectory(prefix="own-app-") as temporary:
            source = Path(temporary) / "source"
            fetch(settings["repository"], commit, source)
            check_source(source)
            began = time.monotonic()
            build(
                source,
                name,
                {
                    "org.opencontainers.image.source": source_url(settings["repository"]),
                    "org.opencontainers.image.revision": commit,
                    "idp.operation": report["operation_id"],
                },
            )
            report["build_seconds"] = round(time.monotonic() - began, 1)
        identity = {
            "SERVICE_ID": report["service_id"],
            "SERVICE_GENERATION": report["generation"],
            "APP_COMMIT": commit,
        }
        report["ready_seconds"] = start(name, settings, identity, wait)
        report["archive_sha256"], report["image_config_digest"] = save(name, folder / (IMAGE + ".tar.gz"))
        report.update(passed=True, reason=None)
    except NotAccepted as error:
        report["reason"] = sentence(str(error), 300)
    finally:
        docker("image", "rm", "-f", name, check=False)
    return report


def main():
    """Everything comes from the form in the portal. The form of this commit checks it once more."""
    values = {
        key: os.environ["APP_" + key.upper()] for key in ("repository", "branch", "health_path", "memory")
    }
    settings = check_inputs(
        load_templates(ROOT)[OWN_APP], values | {"internet": os.environ["APP_INTERNET"] == "true"}
    )
    commit = os.environ["APP_COMMIT"]
    if not re.fullmatch(COMMIT, commit):
        raise RuntimeError("a_complete_commit_is_required")
    folder = ROOT / ".local/ci/own-app"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    report = {
        "service_id": str(UUID(os.environ["IDP_SERVICE_ID"])),
        "operation_id": str(UUID(os.environ["IDP_OPERATION_ID"])),
        "generation": int(os.environ["IDP_GENERATION"]),
        "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "source_commit": os.environ["GITHUB_SHA"],
        "repository": settings["repository"],
        "app_commit": commit,
        "passed": False,
        "reason": "The build did not finish.",
    }
    try:
        attempt(report, settings, commit, folder)
    finally:
        (folder / (REPORT + ".json")).write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            what = f"`{commit[:12]}` of [{settings['repository']}]({source_url(settings['repository'])})"
            Path(summary).write_text(
                f"{what} answered {report['ready_seconds']} seconds after its start.\n"
                if report["passed"]
                else f"{what} was not accepted.\n\n> {report['reason']}\n"
            )
    return report["passed"]


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
