"""Actual one-use files and simulated API outcomes; no real resource deletion."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

SPEC = importlib.util.spec_from_file_location(
    "replace_pending", Path(__file__).with_name("replace-pending.py")
)
window = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(window)


def pod():
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "holder", "namespace": "selected", "uid": "old-pod", "resourceVersion": "17"},
    }


def secret():
    return {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": "configuration",
            "namespace": "selected",
            "uid": "old-secret",
            "resourceVersion": "29",
            "ownerReferences": [{"apiVersion": "v1", "kind": "Pod", "name": "holder", "uid": "old-pod"}],
        },
        "immutable": True,
    }


class FakeNative:
    def __init__(self, tmp_path, fault=None):
        self.scope = {"binding": "original-action", "effects": {"new_pods": 1, "new_secrets": 0}}
        self.approved_commit = "a" * 40
        self.originals = {"pod": pod(), "secret": secret()}
        self.directory = tmp_path / "execution"
        self.events = []
        self.fault = fault

    def guard(self):
        self.events.append("guard")
        if self.fault == "guard":
            raise RuntimeError("changed_original_guard")

    def check_original(self, kind):
        self.events.append("check_" + kind)
        if self.fault == "check_" + kind:
            raise RuntimeError("changed_original_resource")

    def delete(self, kind):
        state = json.loads((self.directory / "state.json").read_text())
        assert state[kind + "_deletions_requested"] == 1
        self.events.append("delete_" + kind)
        if self.fault == "delete_" + kind:
            raise RuntimeError("lost_native_reply")
        return 200, deepcopy(self.originals[kind])

    def wait_absent(self, kind):
        self.events.append("absent_" + kind)
        if self.fault == "absent_" + kind:
            raise RuntimeError("absence_not_proved")

    def prepare_child(self):
        self.events.append("prepare_child")
        if self.fault == "prepare_child":
            raise RuntimeError("child_already_claimed")

    def create_child(self):
        state = json.loads((self.directory / "state.json").read_text())
        assert state["pod_creations_requested"] == 1
        self.events.append("create_child")
        if self.fault == "create_child":
            raise RuntimeError("lost_child_reply")

    def verify_pending(self):
        self.events.append("pending")
        if self.fault == "pending":
            raise RuntimeError("not_unstarted_pending")
        return {"pod_uid": "new-pod"}

    def verify_no_secret(self):
        self.events.append("no_secret")
        if self.fault == "no_secret":
            raise RuntimeError("unexpected_configuration")


def approval(native):
    return {
        "scope_sha256": window.checksum(native.scope),
        "controller_sha256": "b" * 64,
        "approved_scope_commit": native.approved_commit,
    }


def run(native, approved=None):
    return window.execute(
        native.directory, native.scope, approval(native) if approved is None else approved, native, "b" * 64
    )


def test_exact_scope_removes_owned_configuration_before_failed_pod_and_stops_unstarted(tmp_path):
    native = FakeNative(tmp_path)
    state = run(native)
    assert [e for e in native.events if e != "guard"] == [
        "check_secret",
        "delete_secret",
        "absent_secret",
        "check_pod",
        "delete_pod",
        "absent_pod",
        "prepare_child",
        "create_child",
        "pending",
        "no_secret",
    ]
    assert state["stage"] == "scheduled_pending_secret_absent"
    assert all(
        state[k] == 1
        for k in ["pod_deletions_requested", "secret_deletions_requested", "pod_creations_requested"]
    )
    assert (
        state["secrets_created"]
        == state["iam_changes"]
        == state["policy_updates"]
        == state["proofs_admitted"]
        == 0
    )
    assert state["process_started"] is state["shared_teardown"] is False
    previous = list(native.events)
    with pytest.raises(FileExistsError):
        run(native)
    assert [e for e in native.events[len(previous) :] if e != "guard"] == []


@pytest.mark.parametrize("key", ["scope_sha256", "controller_sha256", "approved_scope_commit", "extra"])
def test_changed_approval_cannot_claim_or_write(tmp_path, key):
    native = FakeNative(tmp_path)
    approved = approval(native)
    approved[key] = "changed"
    with pytest.raises(AssertionError, match="approval"):
        run(native, approved)
    assert not native.directory.exists() and native.events == []


def test_fresh_scope_mismatch_precedes_intent(tmp_path):
    native = FakeNative(tmp_path)
    scope = deepcopy(native.scope)
    scope["binding"] = "another-action"
    approved = approval(native)
    approved["scope_sha256"] = window.checksum(scope)
    with pytest.raises(AssertionError, match="scope_changed"):
        window.execute(native.directory, scope, approved, native, "b" * 64)
    assert not native.directory.exists() and native.events == []


@pytest.mark.parametrize(
    "fault",
    [
        "check_secret",
        "delete_secret",
        "absent_secret",
        "check_pod",
        "delete_pod",
        "absent_pod",
        "prepare_child",
        "create_child",
        "pending",
        "no_secret",
    ],
)
def test_failed_or_unknown_stage_stops_and_cannot_be_replayed(tmp_path, fault):
    native = FakeNative(tmp_path, fault)
    with pytest.raises(RuntimeError):
        run(native)
    state = json.loads((native.directory / "state.json").read_text())
    assert state["stage"] == "stopped_requires_review"
    previous = list(native.events)
    with pytest.raises(FileExistsError):
        run(native)
    assert native.events[len(previous) :] == ["guard"]
    assert all(
        state[k] <= 1
        for k in ["secret_deletions_requested", "pod_deletions_requested", "pod_creations_requested"]
    )
    if fault in {"check_secret", "delete_secret", "absent_secret"}:
        assert "delete_pod" not in native.events and "prepare_child" not in native.events
    if fault in {"check_pod", "delete_pod", "absent_pod"}:
        assert "prepare_child" not in native.events


def test_guard_failure_precedes_claim(tmp_path):
    native = FakeNative(tmp_path, "guard")
    with pytest.raises(RuntimeError):
        run(native)
    assert not native.directory.exists()


@pytest.mark.parametrize("kind", ["pod", "secret"])
def test_delete_options_pin_uid_and_resource_version_without_cascading(kind):
    original = pod() if kind == "pod" else secret()
    body = window.deletion_request(kind, original, pod() if kind == "secret" else None)
    assert body["preconditions"] == {k: original["metadata"][k] for k in ["uid", "resourceVersion"]}
    assert (
        body["propagationPolicy"] == "Orphan"
        and "ignoreStoreReadErrorWithClusterBreakingPotential" not in body
    )
    assert body.get("gracePeriodSeconds") == (0 if kind == "pod" else None)


@pytest.mark.parametrize(
    "fault", ["finalizer", "deleting", "wrong_owner", "missing_owner", "empty_version", "pod_owner"]
)
def test_unreviewed_metadata_does_not_render_a_delete(fault):
    original, kind, owner = secret(), "secret", pod()
    if fault == "finalizer":
        original["metadata"]["finalizers"] = ["retained"]
    elif fault == "deleting":
        original["metadata"]["deletionTimestamp"] = "already-deleting"
    elif fault == "wrong_owner":
        original["metadata"]["ownerReferences"][0]["uid"] = "other-pod"
    elif fault == "missing_owner":
        owner = None
    elif fault == "empty_version":
        original["metadata"]["resourceVersion"] = ""
    else:
        original, kind, owner = pod(), "pod", None
        original["metadata"]["ownerReferences"] = [{"uid": "other-owner"}]
    with pytest.raises(AssertionError):
        window.deletion_request(kind, original, owner)


@pytest.mark.parametrize(
    "status,value",
    [
        (403, {"kind": "Status", "reason": "Forbidden", "code": 403}),
        (404, {"apiVersion": "v1", "kind": "Status", "reason": "Forbidden", "code": 404}),
        (404, {"apiVersion": "v1", "kind": "Status", "reason": "NotFound", "code": 404}),
    ],
)
def test_only_authenticated_not_found_response_counts_as_absence(status, value):
    if value.get("reason") == "NotFound":
        window.missing(status, value)
    else:
        with pytest.raises(AssertionError):
            window.missing(status, value)


def test_delete_reply_cannot_acknowledge_another_incarnation():
    changed = pod()
    changed["metadata"]["uid"] = "other-pod"
    with pytest.raises(AssertionError):
        window.assert_delete_reply("pod", pod(), 200, changed)


def test_native_contract_uses_named_access_questions_and_exact_paths():
    native = object.__new__(window.NativeReplacement)
    native.plan = SimpleNamespace(namespace="selected", name="holder", secret_name="configuration")
    bodies = native.review_bodies()
    assert [b["spec"]["resourceAttributes"] for b in bodies] == [
        {"namespace": "selected", "verb": "delete", "resource": "pods", "name": "holder"},
        {
            "namespace": "selected",
            "verb": "delete",
            "resource": "secrets",
            "name": "configuration",
        },
        {"namespace": "selected", "verb": "create", "resource": "pods"},
    ]


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/v1/namespaces/selected", {}),
        ("DELETE", "/api/v1/namespaces/selected/pods/holder", {"kind": "DeleteOptions"}),
        ("POST", "/api/v1/namespaces/selected/secrets/configuration", {}),
        ("PATCH", "/api/v1/namespaces/selected/pods/holder", {}),
        ("GET", "/api/v1/namespaces/selected/pods/holder?anything=1", None),
    ],
)
def test_native_request_filter_rejects_unscoped_writes_before_authentication(method, path, body):
    native = object.__new__(window.NativeReplacement)
    native.paths = {
        "pod": "/api/v1/namespaces/selected/pods/holder",
        "secret": "/api/v1/namespaces/selected/secrets/configuration",
    }
    native.originals = {"pod": pod(), "secret": secret()}
    with pytest.raises(AssertionError):
        native.request(method, path, body)


@pytest.mark.parametrize("field", ["uid", "resourceVersion"])
def test_native_delete_precheck_refuses_changed_object_before_dispatch(field):
    native = object.__new__(window.NativeReplacement)
    native.plan = SimpleNamespace(namespace="selected")
    native.paths = {"pod": "pod-route", "secret": "secret-route"}
    native.originals = {"pod": pod(), "secret": secret()}
    native.originals["pod"]["status"] = {"phase": "Failed"}
    changed = secret()
    changed["metadata"][field] = "changed"
    native.get = lambda path: deepcopy(native.originals["pod"]) if path == "pod-route" else changed
    with pytest.raises(AssertionError):
        native.check_original("secret")


@pytest.mark.parametrize("fault", [None, "group", "name", "verb", "denied", "evaluation_error"])
def test_canonical_core_access_review_keeps_exact_response_and_scope_checks(fault):
    native = object.__new__(window.NativeReplacement)
    native.plan = SimpleNamespace(namespace="selected", name="holder", secret_name="configuration")

    def request(method, path, body):
        assert method == "POST" and path.endswith("/selfsubjectaccessreviews")
        assert "group" not in body["spec"]["resourceAttributes"]
        value = {"spec": deepcopy(body["spec"]), "status": {"allowed": True}}
        if fault in {"group", "name", "verb"}:
            value["spec"]["resourceAttributes"][fault] = "different"
        elif fault == "denied":
            value["status"]["allowed"] = False
        elif fault == "evaluation_error":
            value["status"]["evaluationError"] = "unresolved"
        return 201, value

    native.request = request
    if fault is None:
        assert len(native.access_reviews()) == 3
    else:
        with pytest.raises(AssertionError):
            native.access_reviews()
