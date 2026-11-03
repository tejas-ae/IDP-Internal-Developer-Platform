"""Prepare one reviewed failed-helper replacement; never start its process."""

import argparse
import hashlib
import json
import os
import shutil
import stat
import time
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import aws_delete_prepare
import httpx
import psycopg
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT, write_private
from platform_core.config import Settings
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.holder_admission import admitted_holder_spec
from platform_core.holder_creation import HolderCreationJournal, HolderReplacementReview
from platform_core.publication_fence import durable_save
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_operator import RetainedWriterSelection, _private_json
from platform_core.writer_pod import (
    TOPOLOGY_LABEL_KEYS,
    RunnerHolderPod,
    admitted_holder_labels,
    identity_projection_seconds,
    validate_pending_holder,
)

SOURCE = "5a3b232970836e5e68fef636afd8ecc026b98cd5"
SOURCE_FOLDER = "creation-boundary-source"
WINDOW_FOLDER = "holder-replacement-window-2"
HERE = Path(__file__).resolve()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def deletion_request(kind, original, owner=None):
    assert kind in {"pod", "secret"}
    metadata = original["metadata"]
    assert original["apiVersion"] == "v1" and original["kind"] == {"pod": "Pod", "secret": "Secret"}[kind]
    assert not metadata.get("finalizers")
    if kind == "pod":
        assert owner is None and not metadata.get("ownerReferences")
    else:
        assert owner is not None and metadata.get("ownerReferences") == [
            {
                "apiVersion": "v1",
                "kind": "Pod",
                "name": owner["metadata"]["name"],
                "uid": owner["metadata"]["uid"],
            }
        ]
    assert not metadata.get("deletionTimestamp")
    assert isinstance(metadata["resourceVersion"], str) and 0 < len(metadata["resourceVersion"]) <= 128
    assert isinstance(metadata["uid"], str) and metadata["uid"]
    body = {
        "apiVersion": "v1",
        "kind": "DeleteOptions",
        "preconditions": {"uid": metadata["uid"], "resourceVersion": metadata["resourceVersion"]},
        "propagationPolicy": "Orphan",
    }
    if kind == "pod":
        body["gracePeriodSeconds"] = 0
    return body


def missing(status, value):
    assert status == 404 and value.get("apiVersion") == "v1" and value.get("kind") == "Status"
    assert value.get("code") == 404 and value.get("reason") == "NotFound"


def assert_delete_reply(kind, original, status, value):
    assert status in {200, 202} and value.get("apiVersion") == "v1"
    if value.get("kind") == "Status":
        assert value.get("status") == "Success" and value.get("code", status) in {200, 202}
        assert value.get("details", {}).get("uid", original["metadata"]["uid"]) == original["metadata"]["uid"]
    else:
        assert value.get("kind") == {"pod": "Pod", "secret": "Secret"}[kind]
        assert all(
            value.get("metadata", {}).get(k) == original["metadata"][k] for k in ("name", "namespace", "uid")
        )


def dispatch_once(directory, state, key, call):
    assert key in {"pod_deletions_requested", "secret_deletions_requested", "pod_creations_requested"}
    assert state[key] == 0, "consumed_request_cannot_be_repeated"
    state[key] = 1
    state["stage"] = key
    durable_save(directory / "state.json", state)
    return call()


def execute(directory, scope, approval, native, controller_sha):
    assert approval == {
        "scope_sha256": checksum(scope),
        "controller_sha256": controller_sha,
        "approved_scope_commit": native.approved_commit,
    }, "exact_unconsumed_approval_required"
    assert native.scope == scope, "fresh_native_scope_changed"
    native.guard()
    directory.mkdir(mode=0o700, exist_ok=False)
    state = {
        "started_at": datetime.now(UTC).isoformat(),
        "scope_sha256": checksum(scope),
        "stage": "replacement_window_claimed",
        "pod_deletions_requested": 0,
        "secret_deletions_requested": 0,
        "pod_creations_requested": 0,
        "secrets_created": 0,
        "process_started": False,
        "policy_updates": 0,
        "iam_changes": 0,
        "proofs_admitted": 0,
        "shared_teardown": False,
    }
    durable_save(directory / "state.json", state)
    try:
        for kind in ("secret", "pod"):
            native.guard()
            native.check_original(kind)
            status, value = dispatch_once(
                directory, state, kind + "_deletions_requested", lambda: native.delete(kind)
            )
            assert_delete_reply(kind, native.originals[kind], status, value)
            native.wait_absent(kind)
            state["stage"] = kind + "_absence_verified"
            durable_save(directory / "state.json", state)
        native.guard()
        native.prepare_child()
        dispatch_once(directory, state, "pod_creations_requested", native.create_child)
        selected = native.verify_pending()
        native.guard()
        native.verify_no_secret()
        state.update(stage="scheduled_pending_secret_absent", selected_sha256=checksum(selected))
        durable_save(directory / "state.json", state)
        return state
    except BaseException:
        state["stage"] = "stopped_requires_review"
        state["stopped_at"] = datetime.now(UTC).isoformat()
        durable_save(directory / "state.json", state)
        raise


class NativeReplacement:
    def __init__(self, ledger, output, stack, selection, catalog, identity, reads, tools, pin):
        self.ledger, self.output, self.stack = ledger, output, stack
        self.selection, self.catalog, self.identity = selection, catalog, identity
        self.reads, self.tools, self.pin = reads, tools, pin
        self.approved_commit = None
        saved, _ = _private_json(ledger / "holder-installation-execution/approved-window/selection.json")
        archived, _ = _private_json(
            ledger / "holder-installation-execution/approved-window/response-024.json"
        )
        self.plan = RunnerHolderPod(catalog, pin["image"])
        self.paths = {
            "namespace": f"/api/v1/namespaces/{self.plan.namespace}",
            "account": f"/api/v1/namespaces/{self.plan.namespace}/serviceaccounts/terraform",
            "pod": f"/api/v1/namespaces/{self.plan.namespace}/pods/{self.plan.name}",
            "secret": f"/api/v1/namespaces/{self.plan.namespace}/secrets/{self.plan.secret_name}",
        }
        installation = RetainedHolderInstallation(selection)
        self.paths.update(
            {key: value for key, value in installation.paths().items() if key in {"policy", "binding"}}
        )
        self.client = stack.enter_context(
            OriginalKubernetesClient(
                reads,
                tools["aws"],
                pin["aws_executable_sha256"],
                pin["kubeconfig_sha256"],
                catalog=catalog,
            )
        )
        self.http = stack.enter_context(
            httpx.Client(
                base_url=self.client.selected_base_url,
                transport=httpx.HTTPTransport(verify=self.client.tls, retries=0, trust_env=False),
                trust_env=False,
                follow_redirects=False,
                timeout=8,
            )
        )
        self.originals = {key: self.get(path) for key, path in self.paths.items()}
        self.plan.select(
            self.originals["namespace"],
            self.originals["account"],
            archived,
            saved["selected"]["context"]["issuer"],
            reviewed_pod_pin=saved["selected"]["pod"],
        )
        assert self.plan.selected == saved["selected"]
        self.parent = stack.enter_context(HolderCreationJournal(selection, self.plan))
        self.review = HolderReplacementReview(self.parent, self.originals["pod"], self.originals["secret"])
        executed, _ = _private_json(ledger / "holder-installation-execution/approved-window/state.json")
        policy = self.originals["policy"]
        assert policy["metadata"]["uid"] == executed["policy_uid"]
        assert (
            policy["metadata"]["generation"]
            == policy["status"]["observedGeneration"]
            == executed["policy_generation"]
        )
        assert checksum(policy["spec"]) == pin["policy_spec_sha256"] and not policy["status"][
            "typeChecking"
        ].get("expressionWarnings")
        assert (
            object_pin(self.originals["binding"], *installation.definitions()["binding"])
            == pin["reviewed_current_pins"]["binding"]
        )
        self.node_path = "/api/v1/nodes/" + self.originals["pod"]["spec"]["nodeName"]
        self.paths["node"] = self.node_path
        self.originals["node"] = self.get(self.node_path)
        self.ready_node(self.originals["node"])
        self.checks = self.access_reviews()
        self.child = HolderCreationJournal(
            selection, RunnerHolderPod(catalog, self.plan.image), replacement=self.review, create=True
        )
        assert not self.child.directory.exists() and not self.child.directory.is_symlink()
        for kind in ("pod", "secret"):
            self.delete_body(kind)
        proof, _ = _private_json(ledger / SOURCE_FOLDER / "verification.json")
        self.scope = {
            "runtime_source": SOURCE,
            "verified_source_archive_sha256": proof["source_archive_sha256"],
            "binding": deepcopy(catalog.binding),
            "predecessor_review": deepcopy(self.review.review),
            "predecessor_resource_versions": {
                kind: self.originals[kind]["metadata"]["resourceVersion"] for kind in ("pod", "secret")
            },
            "surrounding_pins": {
                kind: self.object_pin(kind, self.originals[kind])
                for kind in ("namespace", "account", "policy", "binding", "node")
            },
            "policy_generation": executed["policy_generation"],
            "new_pod_manifest": self.child.plan.manifest(),
            "canonical_child_directory": str(self.child.directory),
            "access_reviews": self.checks,
            "effects": {
                "failed_pod_deletions": 1,
                "old_configuration_deletions": 1,
                "new_pods": 1,
                "new_secrets": 0,
                "policy_updates": 0,
                "iam_changes": 0,
                "cache_changes": 0,
                "github_jobs": 0,
                "proof_admissions": 0,
                "shared_teardown": False,
            },
        }
        self.guard()

    def object_pin(self, kind, value):
        return object_pin(
            value,
            value["kind"],
            value["metadata"]["name"],
            None if kind in {"namespace", "policy", "binding", "node"} else self.plan.namespace,
        )

    def request(self, method, path, body=None):
        assert (
            path in self.paths.values()
            or method == "POST"
            and path == "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews"
        )
        assert method in {"GET", "POST", "DELETE"}
        if method == "DELETE":
            assert path in {self.paths["pod"], self.paths["secret"]}
            kind = "pod" if path == self.paths["pod"] else "secret"
            assert body == self.delete_body(kind)
        elif method == "POST":
            assert (
                path == "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews"
                and body in self.review_bodies()
            )
        else:
            assert body is None
        self.catalog.guard(self.catalog.binding)
        headers = {"Authorization": "Bearer " + self.client._token()}
        if body is not None:
            headers["Content-Type"] = "application/json"
        response = self.http.request(
            method, path, content=None if body is None else json.dumps(body).encode(), headers=headers
        )
        value = response.json()
        self.catalog.guard(self.catalog.binding)
        return response.status_code, value

    def get(self, path):
        status, value = self.request("GET", path)
        assert status == 200
        return value

    def review_bodies(self):
        attrs = [
            {"verb": "delete", "resource": "pods", "name": self.plan.name},
            {"verb": "delete", "resource": "secrets", "name": self.plan.secret_name},
            {"verb": "create", "resource": "pods"},
        ]
        return [
            {
                "apiVersion": "authorization.k8s.io/v1",
                "kind": "SelfSubjectAccessReview",
                "spec": {"resourceAttributes": {"namespace": self.plan.namespace, **row}},
            }
            for row in attrs
        ]

    def access_reviews(self):
        results = []
        for body in self.review_bodies():
            status, value = self.request(
                "POST", "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews", body
            )
            assert status == 201 and value["spec"] == body["spec"]
            assert value["status"].get("allowed") is True and not value["status"].get("denied", False)
            assert not value["status"].get("evaluationError")
            results.append({"attributes": body["spec"]["resourceAttributes"], "allowed": True})
        return results

    def ready_node(self, node):
        assert node["metadata"]["name"] == self.originals["pod"]["spec"]["nodeName"]
        assert node["metadata"]["labels"]["eks.amazonaws.com/nodegroup"] == "idp-development-main"
        assert any(
            c.get("type") == "Ready" and c.get("status") == "True" for c in node["status"]["conditions"]
        )

    def guard(self):
        self.review.unprogressed()
        for kind in ("namespace", "account", "policy", "binding", "node"):
            value = self.get(self.paths[kind])
            assert self.object_pin(kind, value) == self.object_pin(kind, self.originals[kind])
            if kind == "node":
                self.ready_node(value)
            if kind == "policy":
                assert value["status"]["observedGeneration"] == value["metadata"]["generation"]
                assert not value["status"]["typeChecking"].get("expressionWarnings")

    def check_original(self, kind):
        if kind == "pod":
            missing(*self.request("GET", self.paths["secret"]))
        else:
            pod = self.get(self.paths["pod"])
            assert self.object_pin("pod", pod) == self.object_pin("pod", self.originals["pod"])
            assert pod["status"] == self.originals["pod"]["status"]
            assert pod["metadata"]["resourceVersion"] == self.originals["pod"]["metadata"]["resourceVersion"]
        value = self.get(self.paths[kind])
        assert self.object_pin(kind, value) == self.object_pin(kind, self.originals[kind])
        assert value["metadata"]["resourceVersion"] == self.originals[kind]["metadata"]["resourceVersion"]
        assert deletion_request(
            kind, value, self.originals["pod"] if kind == "secret" else None
        ) == self.delete_body(kind)
        if kind == "pod":
            assert value["status"] == self.originals[kind]["status"]

    def delete_body(self, kind):
        return deletion_request(
            kind, self.originals[kind], self.originals["pod"] if kind == "secret" else None
        )

    def delete(self, kind):
        return self.request("DELETE", self.paths[kind], self.delete_body(kind))

    def wait_absent(self, kind):
        deadline = time.monotonic() + 45
        while True:
            assert time.monotonic() < deadline
            self.guard()
            status, value = self.request("GET", self.paths[kind])
            assert time.monotonic() < deadline
            if status == 404:
                missing(status, value)
                return
            assert status == 200 and value["metadata"]["uid"] == self.originals[kind]["metadata"]["uid"]
            time.sleep(min(0.5, max(0, deadline - time.monotonic())))

    def prepare_child(self):
        for kind in ("pod", "secret"):
            missing(*self.request("GET", self.paths[kind]))
        self.review.unprogressed()
        assert not self.child.directory.exists() and not self.child.directory.is_symlink()
        self.child.directory.mkdir(parents=True, mode=0o700, exist_ok=False)
        self.stack.enter_context(self.child)
        self.body = self.child.prepare_pod()
        self.creator = self.stack.enter_context(
            OriginalKubernetesClient(
                self.reads,
                self.tools["aws"],
                self.pin["aws_executable_sha256"],
                self.pin["kubeconfig_sha256"],
                catalog=self.catalog,
                creation=self.child,
            )
        )

    def create_child(self):
        return self.creator.create_holder("pod", self.body)

    def verify_no_secret(self):
        missing(*self.request("GET", self.paths["secret"]))
        assert self.child._read()["slots"]["secret"] is None

    def verify_pending(self):
        deadline = time.monotonic() + 45
        uid = self.child._read()["slots"]["pod"]["acknowledged"]["uid"]
        assert uid != self.originals["pod"]["metadata"]["uid"]
        while True:
            assert time.monotonic() < deadline
            pod = self.get(self.paths["pod"])
            assert pod["metadata"]["uid"] == uid
            assert time.monotonic() < deadline
            assert pod.get("status", {}).get("phase") == "Pending"
            status = pod["status"]
            assert not status.get("initContainerStatuses") and not status.get("ephemeralContainerStatuses")
            for state in status.get("containerStatuses", []):
                assert (
                    state.get("name") == "holder"
                    and type(state.get("restartCount")) is int
                    and state["restartCount"] == 0
                )
                assert (
                    not state.get("started", False)
                    and not state.get("ready", False)
                    and not state.get("containerID")
                    and not state.get("lastState")
                )
                assert set(state.get("state", {})) == {"waiting"}
            if pod["spec"].get("nodeName") and any(
                c.get("type") == "PodScheduled" and c.get("status") == "True"
                for c in status.get("conditions", [])
            ):
                validate_pending_holder(pod)
                break
            time.sleep(0.5)
        node = self.get(self.node_path)
        self.ready_node(node)
        assert pod["spec"]["nodeName"] == node["metadata"]["name"]
        expected = admitted_holder_spec(
            self.child.plan.manifest(), identity_token_seconds=identity_projection_seconds(pod["spec"])
        )
        if "tty" not in pod["spec"]["containers"][0]:
            expected["containers"][0].pop("tty")
        expected["nodeName"] = node["metadata"]["name"]
        assert pod["spec"] == expected
        topology = {key: node["metadata"]["labels"][key] for key in TOPOLOGY_LABEL_KEYS}
        assert pod["metadata"]["labels"] == admitted_holder_labels(
            self.child.plan.manifest(), topology=topology
        )
        assert not pod["metadata"].get("ownerReferences") and not pod["metadata"].get("finalizers")
        self.guard()
        selected = self.child.plan.select(
            self.get(self.paths["namespace"]),
            self.get(self.paths["account"]),
            pod,
            self.plan.selected["context"]["issuer"],
            reviewed_pod_pin=object_pin(pod, "Pod", self.plan.name, self.plan.namespace),
        )
        self.verify_no_secret()
        write_private(
            self.output / "successor-selection.json",
            {"selected": selected, "binding": self.catalog.binding, "image": self.plan.image},
        )
        write_private(self.output / "successor-pod.json", pod)
        return selected


@contextmanager
def original(ledger, output):
    proof, _ = _private_json(ledger / SOURCE_FOLDER / "verification.json")
    inputs, _ = _private_json(ledger / SOURCE_FOLDER / "input-hashes.json")
    assert proof["success"] and proof["source_commit"] == SOURCE and len(inputs) == 418
    assert all(digest(ROOT / name) == value for name, value in inputs.items())
    selection = RetainedWriterSelection(ROOT, preparation="initial")
    identity = RetainedAwsIdentity(selection)
    assert os.environ.get("AWS_PROFILE") == identity.context["profile"]
    assert not any(
        os.environ.get(k) for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
    )
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])
    tools = {name: Path(shutil.which(name)).resolve() for name in ("aws", "kubectl", "gh")}
    pin, _ = _private_json(ledger / "holder-installation-scope/proposal.json")
    assert digest(tools["aws"]) == pin["aws_executable_sha256"]
    with ExitStack() as stack:
        pool = stack.enter_context(
            ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=2, timeout=5)
        )
        catalog = selection.catalog(pool, settings)
        assert catalog.inspect()["current_action_observed"] and catalog.binding == pin["binding"]
        reads = OriginalAwsReads(identity, services=("sts", "eks"))
        stack.callback(reads.close)
        native = NativeReplacement(ledger, output, stack, selection, catalog, identity, reads, tools, pin)
        native.settings = settings
        yield native


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--apply-approved-window", action="store_true")
    parser.add_argument("--approved-scope-commit")
    args = parser.parse_args()
    ledger = args.ledger
    assert ledger.is_absolute() and ledger.resolve() == ledger
    folder = ledger / WINDOW_FOLDER
    if not args.apply_approved_window:
        folder.mkdir(mode=0o700, exist_ok=False)
    info = folder.lstat()
    assert folder.resolve() == folder and stat.S_ISDIR(info.st_mode)
    assert info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
    with original(ledger, folder) as native:
        settings = native.settings
        with psycopg.connect(settings.conninfo("owner")) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            before = aws_delete_prepare.catalog_rows(connection)
        if not args.apply_approved_window:
            assert not (folder / "proposal.json").exists() and not (folder / "execution").exists()
            for kind, value in native.originals.items():
                write_private(folder / ("original-" + kind + ".json"), value)
            write_private(folder / "catalog-before.json", before)
            write_private(
                folder / "proposal.json",
                {
                    "scope": native.scope,
                    "scope_sha256": checksum(native.scope),
                    "controller_sha256": digest(HERE),
                    "prepared_at": datetime.now(UTC).isoformat(),
                },
            )
            print(
                json.dumps(
                    {
                        "prepared": True,
                        "scope_sha256": checksum(native.scope),
                        "controller_sha256": digest(HERE),
                        "stored_cloud_changes": 0,
                        "approved": False,
                    }
                )
            )
            return
        proposal, _ = _private_json(folder / "proposal.json")
        approval, _ = _private_json(folder / "approval.json")
        assert (
            isinstance(args.approved_scope_commit, str)
            and len(args.approved_scope_commit) == 40
            and set(args.approved_scope_commit) <= set("0123456789abcdef")
        )
        native.approved_commit = args.approved_scope_commit
        assert proposal["scope_sha256"] == checksum(native.scope) and proposal["controller_sha256"] == digest(
            HERE
        )
        state = execute(folder / "execution", proposal["scope"], approval, native, digest(HERE))
        with psycopg.connect(settings.conninfo("owner")) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            after = aws_delete_prepare.catalog_rows(connection)
        assert before == after
        write_private(folder / "catalog-after.json", after)
        write_private(
            folder / "result.json",
            {
                "observed_at": datetime.now(UTC).isoformat(),
                "state": state,
                "catalog_tables_unchanged": len(after),
                "original_creation_journal_sha256": native.parent.pinned.digest,
                "child_creation_journal_sha256": native.child.pinned.digest,
                "approval_consumed": True,
                "success": True,
            },
        )
        print(
            json.dumps(
                {
                    "success": True,
                    "stage": state["stage"],
                    "catalog_tables_unchanged": len(after),
                    "helper_objects_removed": 2,
                    "new_pods": 1,
                    "secrets_created": 0,
                    "process_started": False,
                    "shared_teardown": False,
                }
            )
        )


if __name__ == "__main__":
    main()
