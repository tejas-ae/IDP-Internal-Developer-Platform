"""Publish one immutable Git candidate; unresolved outcomes keep service intent fenced."""

import fcntl
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from platform_core.local_manifests import manifests, own_app
from platform_core.own_app import source_url

REPOSITORY = "https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git"


def branch_name(value):
    if value != "delivery-development" and not re.fullmatch(r"delivery-check-[a-f0-9]{12}", value):
        raise ValueError("An operator-selected delivery branch is required")
    return value


def oid(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{40}", value):
        raise ValueError("A complete Git commit ID is required")
    return value


def bundle(snapshot):
    service = str(UUID(snapshot["service_id"]))
    operation = str(UUID(snapshot["operation_id"]))
    generation = snapshot["generation"]
    source = oid(snapshot["source_commit"])
    digest = snapshot["image_digest"]
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("An admitted immutable image digest is required")
    # Reuse the fixed security/resource template; local image validation is kept separate.
    resources = manifests(service, generation, "idp-python-http:" + "0" * 64)
    deployment = resources["deployment.json"]
    annotations = {
        "idp.local/operation-id": operation,
        "idp.local/generation": str(generation),
        "idp.local/source-commit": source,
        "idp.local/image-digest": digest,
    }
    app = snapshot.get("app")
    if app:
        annotations["idp.local/app-source"] = source_url(app["repository"])
        annotations["idp.local/app-commit"] = oid(app["commit"])
    deployment["metadata"]["annotations"] = annotations
    deployment["spec"]["template"]["metadata"]["annotations"] = annotations
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    container["image"] = "service-image@" + digest
    container["imagePullPolicy"] = "IfNotPresent"
    deployment["spec"]["progressDeadlineSeconds"] = 120
    if app:
        own_app(deployment, app)
    resources["kustomization.yaml"] = {
        "apiVersion": "kustomize.config.k8s.io/v1beta1",
        "kind": "Kustomization",
        "resources": sorted(resources),
    }
    resources["release.json"] = {
        "service_id": service,
        "operation_id": operation,
        "generation": generation,
        "source_commit": source,
        "image_digest": digest,
        "registry_binding": "operator-selected Argo application configuration required",
    }
    if app:
        resources["release.json"]["app"] = {"repository": app["repository"], "commit": app["commit"]}
        if database := app.get("database"):
            resources["release.json"]["app"]["database"] = database["service_id"]
    return {
        f"services/{service}/{name}": json.dumps(value, sort_keys=True, indent=2) + "\n"
        for name, value in sorted(resources.items())
    }


def bundle_sha256(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# A new cache fetches the whole history of the repository, about 60 MB. On a slow line that is a minute.
NETWORK_SECONDS = 300


class GitStore:
    """Private object cache. Caller serializes cache access for the entire publication."""

    def __init__(self, directory: Path, branch: str, remote=REPOSITORY):
        self.directory = directory
        self.branch = branch_name(branch)
        self.remote = remote
        # File remotes support real local Git race tests; the product CLI fixes REPOSITORY.
        if remote != REPOSITORY and not Path(remote).is_absolute():
            raise ValueError("Unsupported Git destination")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_", "GIT_"))} | {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
        }

    def run(self, *args, data=None, check=True, env=None):
        result = subprocess.run(
            [
                "git",
                "-c",
                "credential.helper=",
                "-c",
                "credential.helper=!gh auth git-credential",
                "--git-dir=" + str(self.directory / "objects.git"),
                *args,
            ],
            input=data,
            capture_output=True,
            text=True,
            env=self.env | (env or {}),
            timeout=NETWORK_SECONDS if args[0] in {"fetch", "push", "ls-remote"} else 60,
        )
        if check and result.returncode:
            raise RuntimeError("git_delivery_step_failed_outcome_requires_reconciliation")
        return result

    @contextmanager
    def locked(self):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.directory / "cache.lock").open("a+") as lock:
            os.chmod(lock.name, 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (self.directory / "objects.git").exists():
                self.run("init", "--bare", str(self.directory / "objects.git"))
            yield

    def head(self):
        self.run("fetch", "--no-tags", self.remote, "refs/heads/" + self.branch)
        return oid(self.run("rev-parse", "FETCH_HEAD").stdout.strip())

    def prepare(self, parent, files, message, identity):
        oid(parent)
        index = self.directory / "candidate.index"
        index.unlink(missing_ok=True)
        env = {"GIT_INDEX_FILE": str(index)}
        self.run("read-tree", parent, env=env)
        for path, contents in files.items():
            blob = self.run("hash-object", "-w", "--stdin", data=contents).stdout.strip()
            self.run("update-index", "--add", "--cacheinfo", "100644," + blob + "," + path, env=env)
        tree = self.run("write-tree", env=env).stdout.strip()
        now = datetime.now(UTC).isoformat()
        author = {
            "GIT_AUTHOR_NAME": identity["name"],
            "GIT_AUTHOR_EMAIL": identity["email"],
            "GIT_COMMITTER_NAME": identity["name"],
            "GIT_COMMITTER_EMAIL": identity["email"],
            "GIT_AUTHOR_DATE": now,
            "GIT_COMMITTER_DATE": now,
        }
        return oid(
            self.run("commit-tree", tree, "-p", parent, data=message + "\n", env=author).stdout.strip()
        )

    def verify(self, publication, files, message):
        candidate, expected = oid(publication["candidate_commit"]), oid(publication["expected_commit"])
        parents = self.run("show", "-s", "--format=%P", candidate).stdout.strip().split()
        if (
            parents != [expected]
            or self.run("show", "-s", "--format=%B", candidate).stdout != message + "\n\n"
        ):
            raise RuntimeError("git_candidate_identity_mismatch")
        changed = self.run("diff-tree", "--no-commit-id", "--name-only", "-r", candidate).stdout.splitlines()
        if (
            not changed
            or not set(changed).issubset(files)
            or publication["bundle_sha256"] != bundle_sha256(files)
        ):
            raise RuntimeError("git_candidate_bundle_mismatch")
        for path, value in files.items():
            if self.run("show", candidate + ":" + path).stdout != value:
                raise RuntimeError("git_candidate_content_mismatch")

    def publish(self, publication):
        candidate, expected = oid(publication["candidate_commit"]), oid(publication["expected_commit"])
        # Exact lease performs compare-and-swap; candidate must be a direct child of expected.
        self.run(
            "push",
            "--porcelain",
            "--force-with-lease=refs/heads/" + self.branch + ":" + expected,
            self.remote,
            candidate + ":refs/heads/" + self.branch,
            check=False,
        )

    def retired_refs(self):
        """Where the delivery branch and its archive tag point now. None means that the ref is absent."""
        branch, archive = "refs/heads/" + self.branch, "refs/tags/archive/" + self.branch
        listed = self.run("ls-remote", self.remote, branch, archive).stdout.splitlines()
        refs = {name: oid(value) for value, name in (line.split("\t") for line in listed)}
        return {"branch": refs.get(branch), "archive": refs.get(archive)}

    def retire(self, parent):
        """Delete one service's delivery branch and keep its history under a tag.

        Both changes travel in one atomic push. It is refused as a whole if the branch moved or if
        the tag already names another commit, so sending it again after a lost reply is safe.
        """
        if self.branch == "delivery-development":
            raise ValueError("The shared delivery branch does not belong to one service")
        with self.locked():
            refs = self.retired_refs()
            if refs == {"branch": None, "archive": oid(parent)}:
                return
            if refs["branch"] != parent or refs["archive"] not in {None, parent}:
                raise RuntimeError("git_branch_or_archive_changed")
            self.head()
            self.run(
                "push",
                "--atomic",
                "--force-with-lease=refs/heads/" + self.branch + ":" + parent,
                self.remote,
                parent + ":refs/tags/archive/" + self.branch,
                ":refs/heads/" + self.branch,
                check=False,
            )

    def contains(self, candidate, head):
        result = self.run("merge-base", "--is-ancestor", oid(candidate), oid(head), check=False)
        if result.returncode not in (0, 1):
            raise RuntimeError("git_ancestry_unavailable")
        return result.returncode == 0


class DeliveryCatalog:
    def __init__(self, pool):
        self.pool = pool

    def snapshot(self, operation):
        with self.pool.connection() as c:
            value = c.execute("SELECT catalog.git_snapshot(%s)", (operation,)).fetchone()[0]
        if value is None:
            raise RuntimeError("operator_selected_admitted_build_required")
        return value

    def reserve(self, operation, expected, candidate, checksum):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.reserve_git_publication(%s,%s,%s,%s)",
                (operation, expected, candidate, checksum),
            ).fetchone()[0]

    def resolve(self, operation, publication, head, state):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.resolve_git_publication(%s,%s,%s,%s)",
                (operation, publication["candidate_commit"], head, state),
            ).fetchone()[0]


def publish_desired(catalog, operation, store, identity):
    with store.locked():
        snapshot = catalog.snapshot(operation)
        if store.branch != snapshot["branch"]:
            raise RuntimeError("git_target_mismatch")
        files = bundle(snapshot)
        message = f"Deploy service {snapshot['service_id']} generation {snapshot['generation']}"
        publication = snapshot["publication"]
        if publication is None:
            expected = store.head()
            candidate = store.prepare(expected, files, message, identity)
            # Commits the durable gate and rechecks current intent AFTER preparation.
            publication = catalog.reserve(operation, expected, candidate, bundle_sha256(files))
        store.verify(publication, files, message)
        if publication["state"] != "writing":
            return publication
        head = store.head()
        if head == publication["expected_commit"]:
            store.publish(publication)
            head = store.head()
        if store.contains(publication["candidate_commit"], head):
            return catalog.resolve(operation, publication, head, "published")
        if head != publication["expected_commit"]:
            # The changed branch head fences every delayed push carrying the old exact lease.
            return catalog.resolve(operation, publication, head, "conflicted")
        raise RuntimeError("git_writer_unresolved_keep_intent_blocked")
