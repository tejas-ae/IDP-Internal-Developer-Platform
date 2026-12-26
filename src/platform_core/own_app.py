"""Code that a developer brings along: what it has to do, and how a build of it is recognized.

The build job on GitHub, the publishing job and the operator's program share these rules. The build job has
no access to the cloud. Whatever it hands over is treated as data from a stranger.
"""

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile

import httpx

from platform_core.runner_contract import Rejected
from platform_core.templates import FORMATS

WORKFLOW = ".github/workflows/build-app.yml"
REPORT = "app-build"
IMAGE = "app-image"
PORT = 8080
USER = "10001:10001"
# How long an app may take until it answers. The cluster waits as long as the test run on GitHub.
READY_SECONDS = 90
# How long a new version has to be ready without a break before the old one goes. Many mistakes show by then.
STEADY_SECONDS = 10
# How long an old version still answers after the new one is ready. Half of the time Kubernetes gives a Pod to end.
MOVE_SECONDS = 15
ARCHIVE_BYTES = 1_000_000_000
SHA256 = r"sha256:[a-f0-9]{64}"
COMMIT = r"[a-f0-9]{40}"


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def source_url(repository):
    """Where the source of a version can be read. The repository is public."""
    return "https://github.com/" + repository


def cannot_be_built(repository, branch, client):
    """What is wrong with a request, as far as one look from outside tells. None if nothing is, or nobody answers.

    A typing mistake is told at once, instead of minutes later. The build finds out about everything else.
    """
    address = f"https://raw.githubusercontent.com/{repository}/refs/heads/{branch}/Dockerfile"
    try:
        missing = client.head(address, timeout=4, follow_redirects=False).status_code == 404
    except httpx.HTTPError:
        return None
    if missing:
        return (
            f"There is no Dockerfile at the top of {repository} on branch {branch}. "
            "The repository has to be public."
        )
    return None


def newest_commit(repository, branch, run=subprocess.run):
    """The commit at the head of a branch, or None if nobody can read it without signing in."""
    require(
        re.fullmatch(FORMATS["repository"], repository) and re.fullmatch(FORMATS["branch"], branch),
        "own_app_repository_or_branch",
    )
    ref = "refs/heads/" + branch
    answer = run(
        ["git", "-c", "credential.helper=", "ls-remote", source_url(repository) + ".git", ref],
        env={
            "PATH": os.environ["PATH"],
            "HOME": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "true",
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    for line in answer.stdout.splitlines():
        commit, _, name = line.partition("\t")
        if name == ref and re.fullmatch(COMMIT, commit):
            return commit
    return None


def sentence(text, limit=160):
    """One harmless line of what a foreign program printed."""
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in text)).strip()[:limit]


def members(data, name, limit):
    """The only file of an artifact. A path that leads elsewhere, or a second file, is refused."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = [entry for entry in archive.infolist() if not entry.is_dir()]
            require(len(files) == 1 and files[0].filename == name, "own_app_unexpected_artifact")
            require(files[0].file_size <= limit, "own_app_artifact_too_large")
            return archive.read(files[0])
    except zipfile.BadZipFile:
        raise Rejected("own_app_unreadable_artifact") from None


def image_identity(path):
    """The name and the configuration of the one image in a saved file, without unpacking it to the disk.

    Docker names an image differently, depending on how it stores images. The checksum of its
    configuration is the same everywhere, also in the registry.
    """

    def content(archive, name, limit):
        entry = archive.getmember(name)
        require(entry.isfile() and entry.size <= limit, "own_app_unexpected_image_file")
        return archive.extractfile(entry).read()

    try:
        with tarfile.open(path, "r:gz") as archive:
            listed = json.loads(content(archive, "manifest.json", 1_000_000))
            require(len(listed) == 1 and len(listed[0]["RepoTags"]) == 1, "own_app_one_image_expected")
            configuration = content(archive, listed[0]["Config"], 5_000_000)
    except tarfile.TarError, KeyError, TypeError, OSError:
        raise Rejected("own_app_unreadable_image") from None
    return listed[0]["RepoTags"][0], "sha256:" + hashlib.sha256(configuration).hexdigest(), configuration


def artifact(inventory, run, kind, limit):
    """The one artifact of this kind that the finished attempt left behind."""
    require(inventory["total_count"] == len(inventory["artifacts"]), "own_app_incomplete_artifact_list")
    name = f"{kind}-{run['id']}-{run['run_attempt']}"
    found = [row for row in inventory["artifacts"] if row["name"] == name and row["expired"] is False]
    require(len(found) == 1, "own_app_artifact_missing")
    require(
        found[0]["size_in_bytes"] <= limit
        and found[0]["workflow_run"]["id"] == run["id"]
        and found[0]["workflow_run"]["head_sha"] == run["head_sha"]
        and re.fullmatch(SHA256, found[0].get("digest") or ""),
        "own_app_artifact_of_another_run",
    )
    return found[0]


def build_report(run, record, data, request, repository_id):
    """What the build job found out, if it really was our job on main and worked on this request."""
    require(
        run["path"] == WORKFLOW
        and run["event"] == "workflow_dispatch"
        and run["head_branch"] == "main"
        and str(run["repository"]["id"]) == str(run["head_repository"]["id"]) == repository_id
        and run["status"] == "completed",
        "own_app_untrusted_build_run",
    )
    require("sha256:" + hashlib.sha256(data).hexdigest() == record["digest"], "own_app_report_changed")
    try:
        report = json.loads(members(data, REPORT + ".json", 64_000))
    except ValueError as error:
        raise (error if isinstance(error, Rejected) else Rejected("own_app_unreadable_report")) from None
    require(
        isinstance(report, dict)
        and all(report.get(key) == value for key, value in request.items())
        and report.get("run_id") == str(run["id"])
        and report.get("run_attempt") == str(run["run_attempt"])
        and report.get("source_commit") == run["head_sha"]
        and isinstance(report.get("repository"), str)
        and re.fullmatch(FORMATS["repository"], report["repository"])
        and re.fullmatch(COMMIT, str(report.get("app_commit"))),
        "own_app_report_of_another_request",
    )
    if report.get("passed") is True:
        require(
            run["conclusion"] == "success"
            and re.fullmatch(SHA256, str(report.get("image_config_digest")))
            and re.fullmatch(SHA256, str(report.get("archive_sha256")))
            and report.get("reason") is None,
            "own_app_incomplete_report",
        )
    else:
        reason = report.get("reason")
        require(isinstance(reason, str) and 3 <= len(sentence(reason, 300)), "own_app_incomplete_report")
        report["reason"] = sentence(reason, 300)
    return report
