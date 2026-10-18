"""Current identity-state and deployment reads for an original delete action.

These observations do not revoke credentials, reconcile accepted remote effects,
hold a native lock or admit deletion proof. No live command is enabled here.
"""

import json
import os
import re
import subprocess
import tempfile
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from platform_core.delete_guard import canonical_uuid, fresh, validate_binding, validate_snapshot
from platform_core.deletion_inventory import checksum, object_pin, require, state_resources
from platform_core.git_delivery import REPOSITORY, branch_name
from platform_core.local_manifests import service_name
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import _backend_scope
from platform_core.state_reservation import MAX_OBJECT_BYTES, _object


def current(binding, guard):
    validate_binding(binding)
    require(
        binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
        "writer_reader_live_action_required",
    )
    snapshot = guard(deepcopy(binding))
    validate_snapshot(binding, snapshot)
    return snapshot


class RunnerIdentityStateReader:
    """GET only the current selected identity state, bracketed by lock reads.

    The fixed regional S3 endpoint and expected owner apply to every request.
    No version selector, PUT, DELETE or credential export is provided. The
    catalog owner supplies guard from the explicitly selected canonical catalog.
    """

    def __init__(self, binding, backend, guard):
        validate_binding(binding)
        accounts = backend.get("allowed_account_ids", []) if isinstance(backend, dict) else []
        require(isinstance(accounts, list) and len(accounts) == 1, "writer_reader_account")
        _backend_scope(backend, binding["service_id"], accounts[0])
        self.binding, self.backend, self.guard = deepcopy(binding), deepcopy(backend), guard
        self.scope = checksum({"binding": self.binding, "backend": self.backend})
        current(self.binding, self.guard)

    def _get(self, key, directory, *, lock=False):
        path = Path(directory) / "object"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_ENDPOINT_URL", "TF_"))}
        env.update(AWS_MAX_ATTEMPTS="1", AWS_RETRY_MODE="standard", AWS_PAGER="")
        response = subprocess.run(
            [
                "aws",
                "--region",
                "us-east-1",
                "--endpoint-url",
                "https://s3.us-east-1.amazonaws.com",
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
                "s3api",
                "get-object",
                "--bucket",
                self.backend["bucket"],
                "--key",
                key,
                "--expected-bucket-owner",
                self.backend["allowed_account_ids"][0],
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=env,
        )
        if response.returncode:
            if lock and re.search(
                r"An error occurred \(NoSuchKey\) when calling the GetObject operation", response.stderr
            ):
                return None
            raise Rejected("writer_reader_state_read_failed")
        try:
            metadata = json.loads(response.stdout)
        except ValueError:
            raise Rejected("writer_reader_state_response_invalid") from None
        require(
            isinstance(metadata, dict)
            and metadata.get("ServerSideEncryption") == "AES256"
            and metadata.get("DeleteMarker", False) is False
            and type(metadata.get("ContentLength")) is int
            and 0 < metadata["ContentLength"] <= MAX_OBJECT_BYTES,
            "writer_reader_state_metadata",
        )
        body = path.read_bytes()
        require(len(body) == metadata["ContentLength"], "writer_reader_state_length")
        path.unlink()
        value = {"body": body, "version_id": metadata.get("VersionId"), "etag": metadata.get("ETag")}
        _object(value)
        return value

    def _current(self):
        require(
            checksum({"binding": self.binding, "backend": self.backend}) == self.scope,
            "writer_reader_identity_scope_changed",
        )
        current(self.binding, self.guard)

    def collect(self):
        started = datetime.now(UTC).isoformat()
        self._current()
        key = self.backend["key"]
        with tempfile.TemporaryDirectory(prefix="idp-identity-state-") as directory:
            require(self._get(key + ".tflock", directory, lock=True) is None, "writer_reader_identity_locked")
            first = self._get(key, directory)
            second = self._get(key, directory)
            require(self._get(key + ".tflock", directory, lock=True) is None, "writer_reader_identity_locked")
        state, pin = _object(first)
        require(first == second, "writer_reader_identity_state_changed")
        state_resources(state, "identity")
        require(
            state.get("terraform_version") == "1.15.8"
            and canonical_uuid(state.get("lineage"))
            and state["serial"] >= 0,
            "writer_reader_identity_state_format",
        )
        self._current()
        now = datetime.now(UTC)
        fresh(started, now)
        return state, {
            "backend_sha256": checksum(self.backend),
            "state_sha256": pin["content_sha256"],
            "version_id": pin["version_id"],
            "started_at": started,
            "observed_at": now.isoformat(),
        }

    def observation(self):
        """Supply a fresh receipt to RunnerFence.state_reader on every call."""
        return self.collect()[1]


class DeploymentWriterReader:
    """Bracket one exact Application GET with the fixed repository's branch head.

    client is an authenticated Kubernetes client for the reviewed cluster. No
    local object cache is read or changed. This is a bounded observation, not
    a transaction across Git and Kubernetes or an exclusion lease.
    """

    def __init__(self, binding, selected, client, guard):
        validate_binding(binding)
        require(
            isinstance(selected, dict) and set(selected) == {"branch", "head", "application"},
            "writer_reader_deployment_selection",
        )
        branch_name(selected["branch"])
        require(
            isinstance(selected["head"], str)
            and re.fullmatch(r"[a-f0-9]{40}", selected["head"])
            and selected["head"] != "0" * 40,
            "writer_reader_git_head",
        )
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.scope = checksum({"binding": self.binding, "selected": self.selected})
        self.client, self.guard = client, guard
        snapshot = current(self.binding, self.guard)
        pin = selected["application"]
        require(
            isinstance(pin, dict)
            and set(pin) == {"kind", "name", "namespace", "uid", "definition_sha256"}
            and pin["kind"] == "Application"
            and pin["namespace"] == "argocd"
            and isinstance(pin["uid"], str)
            and bool(pin["uid"])
            and isinstance(pin["definition_sha256"], str)
            and re.fullmatch(r"[a-f0-9]{64}", pin["definition_sha256"])
            and pin["name"] == service_name(binding["service_id"])
            and pin["uid"] == snapshot["execution"]["plan"]["ownership"].get("application_uid")
            and selected["branch"] == snapshot["execution"]["plan"]["ownership"].get("branch"),
            "writer_reader_deployment_ownership",
        )

    def _head(self):
        ref = "refs/heads/" + self.selected["branch"]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_", "GIT_"))}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
        with tempfile.TemporaryDirectory(prefix="idp-branch-read-") as directory:
            result = subprocess.run(
                [
                    "git",
                    "-c",
                    "credential.helper=",
                    "-c",
                    "credential.helper=!gh auth git-credential",
                    "ls-remote",
                    "--exit-code",
                    "--refs",
                    REPOSITORY,
                    ref,
                ],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                env=env,
            )
        require(result.returncode == 0, "writer_reader_git_unavailable")
        require(
            result.stdout == self.selected["head"] + "\t" + ref + "\n",
            "writer_reader_git_head_changed",
        )
        return self.selected["head"]

    def _current(self):
        require(
            checksum({"binding": self.binding, "selected": self.selected}) == self.scope,
            "writer_reader_deployment_scope_changed",
        )
        current(self.binding, self.guard)

    def collect(self):
        started = datetime.now(UTC).isoformat()
        self._current()
        head = self._head()
        pin = self.selected["application"]
        path = "/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/" + pin["name"]
        response = self.client.get(path, follow_redirects=False)
        require(
            response.status_code == 200
            and response.request.method == "GET"
            and response.request.url.path == path
            and not response.request.url.query,
            "writer_reader_application_unavailable",
        )
        application = response.json()
        require(
            isinstance(application, dict)
            and application.get("apiVersion") == "argoproj.io/v1alpha1"
            and object_pin(application, "Application", pin["name"], "argocd", pin["uid"]) == pin,
            "writer_reader_application_changed",
        )
        require(self._head() == head, "writer_reader_git_head_changed")
        self._current()
        now = datetime.now(UTC)
        fresh(started, now)
        return {
            "observed_at": now.isoformat(),
            "branch": self.selected["branch"],
            "head": head,
            "application": application,
        }
