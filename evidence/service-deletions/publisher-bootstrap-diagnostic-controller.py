"""Review or dispatch one diagnostic job; never renew grants or start holders."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from platform_core.cloud_bootstrap import ROOT
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_operator import _private_json

FOLDER = ROOT / ".local/ci/publisher-bootstrap-diagnostic"
HERE = Path(__file__).resolve()
OLD_RUN = 41169491480
PATHS = [
    "src",
    "scripts",
    "tests",
    "migrations",
    "templates",
    "infra",
    "deploy",
    ".github",
    "Makefile",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    ".env.example",
    ".gitignore",
]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=20)
    assert result.returncode == 0, "diagnostic_source_check_failed"
    return result.stdout


def read_github(github, suffix):
    return json.loads(
        github._run(["api", "--method", "GET", f"repos/{REPOSITORY}/{suffix}", "--hostname", "github.com"])
    )


def inspect():
    anchor, _ = _private_json(FOLDER / "source.json")
    source = anchor["source_commit"]
    head = git("rev-parse", "HEAD").decode().strip()
    git("merge-base", "--is-ancestor", source, head)
    git("diff", "--exit-code", source, head, "--", *PATHS)
    git("diff", "--exit-code", "HEAD", "--", *PATHS)
    tree = git("ls-tree", "-r", source, "--", *PATHS)
    runtime_sha = hashlib.sha256(tree).hexdigest()
    assert runtime_sha == anchor["runtime_tree_sha256"]
    prior, _ = _private_json(ROOT / ".local/ci/live-writer/window-review.json")
    binding = prior["scope"]["binding"]
    binding_sha = checksum(binding)
    delivery_path = ROOT / ".local/cloud/writer-delivery" / binding_sha / "delivery.json"
    delivery, delivery_sha = _private_json(delivery_path)
    assert delivery["binding"] == binding and set(delivery["steps"]) == {"secret", "dispatch"}
    assert all(delivery["steps"][k]["state"] == "checked" for k in ("secret", "dispatch"))
    assert delivery["steps"]["dispatch"]["response"]["workflow_run_id"] == OLD_RUN
    assert datetime.fromisoformat(delivery["grant"]["expires_at"]) < datetime.now(UTC), (
        "original_grant_must_be_expired"
    )
    nonce = delivery["nonce"]
    secret_name = f"IDP_HOLDER_{binding_sha}_{nonce.replace('-', '')}".upper()
    gh = Path(shutil.which("gh")).resolve()
    github = PrivateGithubDelivery(gh, digest(gh))
    repo = github.read("")
    assert repo["id"] == REPOSITORY_ID and repo["owner"]["id"] == OWNER_ID and repo["full_name"] == REPOSITORY
    assert github.read("git/ref/heads/main")["object"]["sha"] == head, "published_main_differs"
    old = read_github(github, f"actions/runs/{OLD_RUN}")
    assert (
        old["id"] == OLD_RUN
        and old["run_attempt"] == 1
        and old["status"] == "completed"
        and old["conclusion"] == "failure"
    )
    assert (
        old["head_sha"] == delivery["scope"]["source"]
        and old["path"] == ".github/workflows/writer-probes.yml"
    )
    workflow = read_github(github, "actions/workflows/writer-probes.yml")
    assert workflow["path"] == old["path"] and workflow["state"] == "active"
    assert workflow["id"] == old["workflow_id"] == prior["scope"]["workflow_id"]
    metadata = github.read("actions/secrets?per_page=100&page=1")
    assert metadata["total_count"] == len(metadata["secrets"]) <= 100
    secrets = [s for s in metadata["secrets"] if s["name"] == secret_name]
    assert len(secrets) == 1, "original_fetch_secret_missing"
    assert secrets[0]["created_at"] == secrets[0]["updated_at"], "original_fetch_secret_was_updated"
    ci = read_github(github, f"actions/runs/{anchor['verification_run_id']}")
    assert ci["head_sha"] == source and ci["run_attempt"] == 1 and ci["event"] == "push"
    assert (
        ci["path"] == ".github/workflows/verify.yml"
        and ci["status"] == "completed"
        and ci["conclusion"] == "success"
    )
    inputs = {
        "binding_sha256": binding_sha,
        "bootstrap_nonce": nonce,
        "bootstrap_secret": secret_name,
        "diagnostic_only": "true",
    }
    scope = {
        "verified_source": source,
        "verification_run_id": anchor["verification_run_id"],
        "runtime_tree_sha256": runtime_sha,
        "original_failed_run": OLD_RUN,
        "original_delivery_sha256": delivery_sha,
        "existing_secret_metadata": secrets[0],
        "workflow_id": workflow["id"],
        "inputs": inputs,
        "gh_binary_sha256": digest(gh),
        "bounds": {
            "workflow_dispatches": 1,
            "secret_writes": 0,
            "aws_calls": 0,
            "grant_renewals": 0,
            "holder_starts": 0,
            "proof_admissions": 0,
            "resource_deletions": 0,
            "shared_teardown": False,
        },
    }
    assert _private_json(delivery_path)[1] == delivery_sha
    return scope, github, head, delivery_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("review", "run"))
    operation = parser.parse_args().operation
    scope, github, head, delivery_path = inspect()
    scope_sha = checksum(scope)
    path = FOLDER / "execution.json"
    assert not path.exists(), "diagnostic_attempt_must_not_be_replayed"
    if operation == "review":
        assert not (FOLDER / "review.json").exists()
        durable_save(
            FOLDER / "review.json",
            {
                "scope": scope,
                "scope_sha256": scope_sha,
                "controller_sha256": digest(HERE),
                "observed_at": datetime.now(UTC).isoformat(),
                "actual_read_only_preflight": True,
                "source_observed": head,
            },
        )
        print(
            json.dumps({"review": "prepared", "scope_sha256": scope_sha, "github_writes": 0, "aws_calls": 0})
        )
        return
    reviewed, _ = _private_json(FOLDER / "review.json")
    assert (
        reviewed["scope"] == scope
        and reviewed["scope_sha256"] == scope_sha
        and reviewed["controller_sha256"] == digest(HERE)
    )
    approval, _ = _private_json(FOLDER / "approval.json")
    assert approval == {
        "scope_sha256": scope_sha,
        "controller_sha256": digest(HERE),
        "explicit_owner_approval": True,
    }
    attempt = {"scope_sha256": scope_sha, "source": head, "send_claimed_at": datetime.now(UTC).isoformat()}
    assert github.read("git/ref/heads/main")["object"]["sha"] == head, "published_main_changed_before_send"
    assert _private_json(delivery_path)[1] == scope["original_delivery_sha256"]
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(json.dumps(attempt, sort_keys=True, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    directory = os.open(FOLDER, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    # One CLI invocation; an uncertain response is retained and never resent.
    result = github.dispatch(scope["inputs"])
    attempt["returned"] = result
    durable_save(path, attempt)
    rid = result.get("workflow_run_id")
    assert type(rid) is int and rid > 0
    assert result == {
        "workflow_run_id": rid,
        "run_url": f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{rid}",
        "html_url": f"https://github.com/{REPOSITORY}/actions/runs/{rid}",
    }
    run = read_github(github, f"actions/runs/{rid}")
    assert run["head_sha"] == head and run["run_attempt"] == 1 and run["event"] == "workflow_dispatch"
    assert run["workflow_id"] == scope["workflow_id"] and run["head_branch"] == "main"
    assert _private_json(delivery_path)[1] == scope["original_delivery_sha256"]
    attempt["readback_verified_at"] = datetime.now(UTC).isoformat()
    durable_save(path, attempt)
    print(
        json.dumps(
            {
                "diagnostic_run_id": rid,
                "url": result["html_url"],
                "original_delivery_unchanged": True,
                "aws_calls": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
