"""The rules for code that a developer brings along. Nothing here needs a catalog, Docker or GitHub."""

import hashlib
import io
import json
import socket
import sys
import tarfile
import zipfile
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from test_build_admission import TRUST, fixture, replace_receipt
from test_endpoint_protocol import dns, snapshot

from platform_core.build_admission import APP_CHECKS, verify_selected_build
from platform_core.endpoint_verification import (
    EndpointRejected,
    base_address,
    probe_release,
    target_address,
    verify_release,
)
from platform_core.git_delivery import bundle
from platform_core.own_app import (
    IMAGE,
    READY_SECONDS,
    REPORT,
    WORKFLOW,
    artifact,
    build_report,
    cannot_be_built,
    image_identity,
    newest_commit,
    sentence,
)
from platform_core.runner_contract import Rejected

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import publish_service_image as publishing  # noqa: E402

REPOSITORY, COMMIT, RECIPE = "tejas-ae/idp-example-app", "1" * 40, "a" * 40
SERVICE, OPERATION = "f4f61d41-83c1-4a7f-a332-28bf685b0797", "0d6f0a4e-6bd5-4f0e-9a55-0a6cf0f1a001"
WANTED = {"service_id": SERVICE, "operation_id": OPERATION, "generation": 1}


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def packed(name, content):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(name, content)
    return data.getvalue()


def saved_image(path, system="linux", tags=("own-app-1:latest",), configuration=None):
    """A file as `docker save` writes it, as far as anything here reads it."""
    content = json.dumps({"os": system, "architecture": "amd64"}).encode()
    name = "blobs/sha256/" + hashlib.sha256(content).hexdigest()
    listed = [{"Config": configuration or name, "RepoTags": list(tags), "Layers": []}]
    with tarfile.open(path, "w:gz") as archive:
        for entry, data in ((name, content), ("manifest.json", json.dumps(listed).encode())):
            info = tarfile.TarInfo(entry)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return digest(content)


class GitHub:
    """One finished build run with its report and its image."""

    def __init__(self, folder, **report):
        self.run = {
            "id": 77,
            "run_attempt": 1,
            "path": WORKFLOW,
            "event": "workflow_dispatch",
            "head_branch": "main",
            "head_sha": RECIPE,
            "status": "completed",
            "conclusion": "success",
            "repository": {"id": int(TRUST["repository_id"])},
            "head_repository": {"id": int(TRUST["repository_id"])},
        }
        self.image = folder / (IMAGE + ".tar.gz")
        self.report = WANTED | {
            "run_id": "77",
            "run_attempt": "1",
            "source_commit": RECIPE,
            "repository": REPOSITORY,
            "app_commit": COMMIT,
            "passed": True,
            "reason": None,
            "image_config_digest": saved_image(self.image),
            "archive_sha256": digest(self.image.read_bytes()),
        }
        self.report |= report
        self.pack()

    def pack(self):
        self.files = {
            1: packed(REPORT + ".json", json.dumps(self.report)),
            2: packed(self.image.name, self.image.read_bytes()),
        }
        self.artifacts = [
            {
                "id": number,
                "name": f"{kind}-77-1",
                "expired": False,
                "size_in_bytes": len(self.files[number]),
                "digest": digest(self.files[number]),
                "workflow_run": {"id": 77, "head_sha": RECIPE},
            }
            for number, kind in ((1, REPORT), (2, IMAGE))
        ]

    def read(self, path, output=None):
        if output:
            output.write_bytes(self.files[int(path.split("/")[2])])
        elif path.endswith("artifacts?per_page=100"):
            return {"total_count": len(self.artifacts), "artifacts": self.artifacts}
        else:
            return self.run

    def accept(self):
        record = artifact(self.read("/artifacts?per_page=100"), self.run, REPORT, 100_000)
        return build_report(self.run, record, self.files[1], WANTED, TRUST["repository_id"])


@pytest.fixture
def github(tmp_path):
    return GitHub(tmp_path)


def test_the_report_of_our_own_job_is_accepted(github, tmp_path):
    assert github.accept()["app_commit"] == COMMIT
    broken = GitHub(
        tmp_path, passed=False, reason="GET / answered 404.\n\n::error::x", image_config_digest=None
    )
    broken.run["conclusion"] = "failure"
    assert broken.accept()["reason"] == "GET / answered 404. ::error::x"


@pytest.mark.parametrize(
    "field,value",
    [
        ("path", ".github/workflows/other.yml"),
        ("event", "pull_request"),
        ("head_branch", "feature"),
        ("head_sha", "b" * 40),
        ("status", "in_progress"),
        ("conclusion", "failure"),
        ("repository", {"id": 1}),
        ("head_repository", {"id": 1}),
    ],
)
def test_a_report_of_another_run_is_refused(github, field, value):
    github.run[field] = value
    with pytest.raises(Rejected):
        github.accept()


@pytest.mark.parametrize(
    "change",
    [
        {"operation_id": SERVICE},
        {"generation": 2},
        {"run_id": "78"},
        {"source_commit": "b" * 40},
        {"repository": "../../etc"},
        {"app_commit": "main"},
        {"image_config_digest": "latest"},
        {"archive_sha256": None},
        {"reason": "and yet something was wrong"},
        {"passed": False},
    ],
)
def test_a_report_that_does_not_fit_is_refused(tmp_path, change):
    with pytest.raises(Rejected):
        GitHub(tmp_path, **change).accept()


def test_a_changed_missing_or_doubled_report_is_refused(github):
    original = github.artifacts[0]["digest"]
    github.artifacts[0]["digest"] = digest(b"another")
    with pytest.raises(Rejected, match="report_changed"):
        github.accept()
    github.artifacts[0]["digest"] = original
    github.artifacts.append(dict(github.artifacts[0]))
    with pytest.raises(Rejected, match="artifact_missing"):
        github.accept()
    github.artifacts = []
    with pytest.raises(Rejected, match="artifact_missing"):
        github.accept()


@pytest.fixture
def publish(github, tmp_path, monkeypatch):
    """The part of the publishing job that takes over the image. Docker only notes what it was told."""
    monkeypatch.setattr(publishing, "github", github.read)
    private = tmp_path / "private"
    private.mkdir()
    report, told = {"checks": {}}, []

    def run(run_id="77"):
        docker = lambda words: told.append(words)  # noqa: E731
        return publishing.tested_app(run_id, WANTED, TRUST["repository_id"], private, docker, report)

    return SimpleNamespace(run=run, report=report, told=told)


def test_the_publishing_job_loads_the_tested_image_and_never_starts_it(github, publish):
    assert publish.run() == "own-app-1:latest"
    assert [words[0] for words in publish.told] == ["load"]
    assert publish.report["image_config_digest"] == github.report["image_config_digest"]
    assert (publish.report["app_commit"], publish.report["app_run_id"]) == (COMMIT, "77")
    assert set(publish.report["checks"]) == {
        "app_build_run_verified",
        "app_image_is_the_tested_one",
        "linux_amd64_image",
    }


def test_another_image_than_the_tested_one_is_never_loaded(github, publish):
    saved_image(github.image, tags=("own-app-2:latest",))
    github.pack()
    with pytest.raises(RuntimeError, match="app_image_is_the_tested_one"):
        publish.run()
    assert publish.told == []


def test_an_image_for_another_system_and_a_failed_build_are_not_published(github, publish):
    github.report["image_config_digest"] = saved_image(github.image, system="windows")
    github.report["archive_sha256"] = digest(github.image.read_bytes())
    github.pack()
    with pytest.raises(RuntimeError, match="linux_amd64_image"):
        publish.run()
    github.report |= {"passed": False, "reason": "It did not answer."}
    github.pack()
    with pytest.raises(RuntimeError, match="app_build_run_verified"):
        publish.run()
    with pytest.raises(RuntimeError, match="app_run_required"):
        publish.run("77/../78")
    assert publish.told == []


def test_a_saved_image_that_is_none_or_more_than_one_is_refused(tmp_path):
    path = tmp_path / "image.tar.gz"
    path.write_bytes(b"no archive")
    with pytest.raises(Rejected, match="unreadable_image"):
        image_identity(path)
    saved_image(path, configuration="../../etc/passwd")
    with pytest.raises(Rejected, match="unreadable_image"):
        image_identity(path)
    saved_image(path, tags=("one:1", "two:2"))
    with pytest.raises(Rejected, match="one_image_expected"):
        image_identity(path)


def accepted_app():
    selected, receipt, reader = fixture()
    image = receipt["image_config_digest"]
    selected["app"] = {
        "repository": REPOSITORY,
        "commit": COMMIT,
        "run_id": "77",
        "image_config_digest": image,
    }
    receipt |= {"checks": dict.fromkeys(APP_CHECKS, True), "app_repository": REPOSITORY}
    receipt |= {"app_commit": COMMIT, "app_run_id": "77"}
    replace_receipt(reader, receipt)
    return selected, receipt, reader


def test_a_published_app_names_its_commit_and_its_test_run():
    selected, _, reader = accepted_app()
    proof = verify_selected_build(selected, reader, TRUST)
    assert (proof["app_repository"], proof["app_commit"], proof["app_run_id"]) == (REPOSITORY, COMMIT, "77")


@pytest.mark.parametrize("field", ["app_repository", "app_commit", "app_run_id", "checks", "image"])
def test_a_published_app_that_was_not_tested_is_refused(field):
    selected, receipt, reader = accepted_app()
    if field == "image":
        selected["app"]["image_config_digest"] = "sha256:" + "0" * 64
    elif field == "checks":
        receipt["checks"].pop("app_image_is_the_tested_one")
    else:
        receipt[field] = "another"
    replace_receipt(reader, receipt)
    with pytest.raises(Rejected):
        verify_selected_build(selected, reader, TRUST)


def test_the_newest_commit_is_read_without_any_sign_in():
    seen = []

    def git(command, **options):
        seen.append((command, options["env"]))
        return SimpleNamespace(stdout=f"{COMMIT}\trefs/heads/main\n{'2' * 40}\trefs/heads/main-old\n")

    assert newest_commit(REPOSITORY, "main", git) == COMMIT
    command, environment = seen[0]
    assert command[-2:] == [f"https://github.com/{REPOSITORY}.git", "refs/heads/main"]
    assert environment["GIT_TERMINAL_PROMPT"] == "0" and "credential.helper=" in command
    assert not any("TOKEN" in name or name.startswith("AWS") for name in environment)
    assert newest_commit(REPOSITORY, "gone", git) is None
    for repository, branch in (("tejas-ae/app --upload-pack=x", "main"), (REPOSITORY, "--all")):
        with pytest.raises(Rejected):
            newest_commit(repository, branch, git)


@pytest.mark.parametrize("answer,told", [(200, False), (404, True), (500, False), (None, False)])
def test_a_missing_dockerfile_is_told_at_once(answer, told):
    def handle(request):
        assert (
            str(request.url) == f"https://raw.githubusercontent.com/{REPOSITORY}/refs/heads/main/Dockerfile"
        )
        assert "authorization" not in request.headers
        if answer is None:
            raise httpx.ConnectError("offline")
        return httpx.Response(answer)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        problem = cannot_be_built(REPOSITORY, "main", client)
    assert ("no Dockerfile" in problem) if told else problem is None


def test_what_a_foreign_program_says_stays_one_harmless_line():
    assert sentence("a\x1b[31m\n\n  b\t\u202ec") == "a [31m b c" and len(sentence("x" * 900)) == 160


APP = {"repository": REPOSITORY, "commit": COMMIT, "health_path": "/healthz", "memory": "512"}


def test_an_app_gets_its_path_and_memory_and_keeps_every_restriction():
    base = WANTED | {"source_commit": RECIPE, "image_digest": "sha256:" + "b" * 64}
    plain, own = bundle(base), bundle(base | {"app": APP})
    assert plain.keys() == own.keys()
    # The other objects differ only in the notes that say which version this is.
    for name in ("service.json", "service-account.json"):
        before, after = (json.loads(files[f"services/{SERVICE}/{name}"]) for files in (plain, own))
        assert after["metadata"].pop("annotations").items() > before["metadata"].pop("annotations").items()
        assert before == after
    assert json.loads(own[f"services/{SERVICE}/release.json"])["app"]["commit"] == COMMIT
    before, after = (
        json.loads(files[f"services/{SERVICE}/deployment.json"])["spec"]["template"]["spec"]
        for files in (plain, own)
    )
    assert after["securityContext"] == before["securityContext"]
    assert after["automountServiceAccountToken"] is False and after["enableServiceLinks"] is False
    old, new = before["containers"][0], after["containers"][0]
    assert new["securityContext"] == old["securityContext"]
    for probe in ("startupProbe", "readinessProbe", "livenessProbe"):
        assert new[probe]["httpGet"] == {"path": "/healthz", "port": "http"}
    # What it asks for and what it may use is the same, so it never takes memory from others.
    assert new["resources"]["requests"]["memory"] == new["resources"]["limits"]["memory"] == "512Mi"
    assert {"name": "PORT", "value": "8080"} in new["env"]
    assert [m["mountPath"] for m in new["volumeMounts"]] == ["/tmp"]
    # An app that ends at once when it is asked to still answers until the load balancer has moved on,
    # and then has as much time again to finish what it is doing.
    assert new["lifecycle"] == {"preStop": {"sleep": {"seconds": 15}}} and "lifecycle" not in old
    assert "terminationGracePeriodSeconds" not in after
    after, before = (
        json.loads(files[f"services/{SERVICE}/deployment.json"])["spec"] for files in (own, plain)
    )
    # It has to be ready ten seconds in a row before the old one goes. A slow start still leaves time for that.
    assert after["minReadySeconds"] == 10 and "minReadySeconds" not in before
    assert READY_SECONDS + 10 < after["progressDeadlineSeconds"]


@pytest.fixture
def online():
    selected = snapshot() | {
        "profile": "aws_app",
        "endpoint": "http://idp-check.us-east-1.elb.amazonaws.com/healthz",
        "state": "running",
        "desired_state": "present",
        "service_generation": 1,
        "application_write_state": "applied",
        "app": APP,
    }
    manifest = selected["manifest"]
    application = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {
            "name": manifest["metadata"]["name"],
            "namespace": "argocd",
            "uid": selected["anchor_uid"],
            "resourceVersion": "opaque",
            "labels": {"idp.local/owner": "aws-delivery"},
            "annotations": manifest["metadata"]["annotations"]
            | {"idp.local/application-write-id": selected["application_write_id"]},
        },
        "spec": deepcopy(manifest["spec"]),
        "status": {
            "sync": {"status": "Synced", "revision": selected["git_commit"]},
            "health": {"status": "Healthy"},
        },
    }

    def pod(digest):
        return {"status": {"containerStatuses": [{"imageID": "registry/idp/services/x@" + digest}]}}

    world = SimpleNamespace(selected=selected, status=200, asked=[], proof=None, pod=pod)
    world.pods = [pod(selected["image_digest"])]

    def answer(request):
        world.asked.append((request.url.path, request.headers["host"]))
        return httpx.Response(
            world.status, headers={"location": "http://169.254.169.254/"}, text="<h1>Hi</h1>"
        )

    def admit(operation, proof, observed):
        world.proof = proof
        return {"id": "seen"}

    def verify():
        catalog = SimpleNamespace(snapshot=lambda operation: selected, admit=admit)
        api = SimpleNamespace(name=manifest["metadata"]["name"], read=lambda: deepcopy(application))
        with httpx.Client(transport=httpx.MockTransport(answer)) as client:
            return verify_release(catalog, "operation", api, client, dns, lambda: world.pods)

    world.verify = verify
    return world


def test_an_app_is_proven_by_its_image_and_an_answer(online):
    assert online.verify() == {"id": "seen"}
    assert online.proof["answer"] == {"path": "/healthz", "status": 200}
    assert online.proof["images"] == [online.selected["image_digest"]]
    assert online.proof["app_commit"] == COMMIT and "version" not in online.proof
    assert online.asked == [("/healthz", "idp-check.us-east-1.elb.amazonaws.com")]


@pytest.mark.parametrize("status", [204, 302, 404, 503])
def test_only_a_plain_yes_counts(online, status):
    online.status = status
    with pytest.raises(EndpointRejected, match="not_ready"):
        online.verify()
    assert online.proof is None and len(online.asked) == 1


def test_the_version_from_before_has_to_be_gone(online):
    """It is still ending, or the new one has not reported its image yet."""
    ours = list(online.pods)
    for pods in (ours + [online.pod("sha256:" + "0" * 64)], [{"status": {}}], []):
        online.pods = pods
        with pytest.raises(EndpointRejected, match="another_image_is_still_running"):
            online.verify()
    # Two Pods of the same version are one version.
    online.pods = ours * 2
    assert online.verify() == {"id": "seen"}


def test_only_an_app_may_choose_its_path():
    host = "http://idp-check.us-east-1.elb.amazonaws.com"
    assert target_address(host + "/", "aws_app", dns)[0] == "http://93.184.216.34:80"
    assert base_address(host + "/healthz") == host
    for endpoint, profile in ((host + "/healthz", "aws_http"), (host + "/x?token=1", "aws_app")):
        with pytest.raises(EndpointRejected):
            target_address(endpoint, profile, dns)
    inside = lambda *_, **__: [(socket.AF_INET, None, None, None, ("10.42.0.1", 80))]  # noqa: E731
    with pytest.raises(EndpointRejected):
        target_address(host + "/", "aws_app", inside)


def test_the_platforms_own_service_still_shows_its_identity():
    selected = snapshot()

    def handle(request):
        body = {"service_id": selected["service_id"], "generation": 1}
        ready = request.url.path == "/health/ready"
        return httpx.Response(
            200, json=body | ({"status": "ready"} if ready else {"version": "build-" + "a" * 12})
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert set(probe_release(selected, client, dns)) == {"ready", "version"}
