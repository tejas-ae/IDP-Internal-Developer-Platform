"""One explicitly approved policy update and distinct successor Pod creation."""

import time
from copy import deepcopy
from pathlib import Path

import httpx

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.publication_fence import durable_save
from platform_core.writer_acknowledged_window import _exclusive_json, _private_directory
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_messages import _json
from platform_core.writer_pod import validate_pending_holder
from platform_core.writer_preserved_launch import PreservedLaunchPreparation, _absent, _read, _require_absence
from platform_core.writer_successor_secret_review import (
    failed_holder_termination,
    review_failed_successor_holder,
)

GROUP = "/apis/admissionregistration.k8s.io/v1/"


def _checked_policy(value, pin, generation):
    require(
        object_pin(value, pin["kind"], pin["name"], None) == pin
        and value["metadata"]["generation"] == generation,
        "preserved_installation_policy_response_changed",
    )


def _typed_policy(value, generation):
    status = value.get("status", {})
    checking = status.get("typeChecking")
    return (
        status.get("observedGeneration") == generation
        and isinstance(checking, dict)
        and not checking.get("expressionWarnings")
    )


def _wait(read, ready, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if ready(value) and time.monotonic() < deadline:
            return value
        time.sleep(min(0.5, max(0, deadline - time.monotonic())))
    require(False, "preserved_installation_readback_deadline")


def _private_parent(child):
    base = child.selection.root / ".local/cloud"
    _private_directory(base)
    parent = base
    for name in child.directory.parent.relative_to(base).parts:
        parent = parent / name
        parent.mkdir(mode=0o700, exist_ok=True)
        _private_directory(parent)


def _pod_client(stack, reader, child):
    client = stack.enter_context(
        OriginalKubernetesClient(
            reader.reads,
            reader.aws.path,
            reader.aws.digest,
            reader.config.digest,
            catalog=reader.catalog,
            creation=child,
            local_signing=reader.local_signing,
        )
    )
    require(
        client.selected_base_url == reader.selected_base_url and client.ca_hashes == reader.ca_hashes,
        "preserved_installation_creator_origin_changed",
    )
    return client


def install_preserved_helper(stack, code, reviewed, client, *, approval_path, approval_sha256):
    """Install the reviewed successor and stop at scheduled Pending without a Secret."""
    from platform_core.writer_acknowledged_native import VerifiedWorkingCode

    require(
        type(code) is VerifiedWorkingCode
        and type(client) is OriginalKubernetesClient
        and client.authenticated is True
        and not client.is_closed
        and not client.poisoned
        and client.creation is None
        and client.startup is None
        and client.release is None,
        "preserved_installation_original_client",
    )
    child, revision, scope = reviewed
    revision, scope = deepcopy(revision), deepcopy(scope)
    require(
        type(child) is HolderCreationJournal
        and child.create is True
        and child.fd is None
        and not child.used
        and child.plan.preserved_replacement is child.replacement
        and child.replacement is not None
        and type(child.replacement.writer_preparation) is PreservedLaunchPreparation
        and client.catalog is child.plan.catalog
        and client.identity.selection is child.selection
        and client.identity.context["principal_arn"] == scope["creator"],
        "preserved_installation_original_child",
    )
    code.current()
    require(
        code.file("src/platform_core/writer_preserved_installation.py") == Path(__file__).resolve()
        and scope["source_commit"] == code.source_commit,
        "preserved_installation_original_source",
    )
    approval = _PinnedFile(Path(approval_path), approval_sha256)
    scope_sha256 = checksum(scope)
    require(
        _read(approval)
        == {
            "scope_sha256": scope_sha256,
            "source_commit": code.source_commit,
            "explicit_owner_approval": True,
        },
        "preserved_installation_explicit_approval_required",
    )
    plan, replacement = child.plan, child.replacement
    preparation = replacement.writer_preparation
    ack = preparation.acknowledgment
    policy, pins = revision["policy"], revision["original_pins"]
    policy_pin, binding_pin = pins["policy"], pins["binding"]
    require(
        scope["execution_authorized"] is False
        and scope["policy_updates"] == scope["successor_pod_creates"] == 1
        and scope["configuration_sends"] == 0
        and scope["helper_removals"] == scope["cache_changes"] == 0
        and scope["shared_teardown"] is False
        and scope["binding"] == child.binding
        and scope["creation_scope_sha256"] == child.scope
        and scope["preparation_scope_sha256"] == preparation.scope
        and scope["preserved_objects"]
        == {"pod": replacement.review["pod"], "secret": replacement.review["secret"]}
        and scope["successor_names"] == {"Pod": plan.name, "Secret": plan.secret_name}
        and scope["policy_resource_version"] == policy["metadata"]["resourceVersion"]
        and scope["admission_pins"] == pins
        and scope["policy_change_sha256"]
        == revision["policy_change_sha256"]
        == checksum({"before": policy_pin, "after": policy["spec"]})
        and scope["pod_manifest_sha256"] == checksum(plan.manifest()),
        "preserved_installation_review_changed",
    )
    policy_path = GROUP + "validatingadmissionpolicies/" + policy_pin["name"]
    binding_path = GROUP + "validatingadmissionpolicybindings/" + binding_pin["name"]
    prefix = f"/api/v1/namespaces/{plan.namespace}"
    original_pod_path = prefix + "/pods/" + ack.creation.plan.name
    original_secret_path = prefix + "/secrets/" + ack.creation.plan.secret_name
    pod_path = prefix + "/pods/" + plan.name
    secret_path = prefix + "/secrets/" + plan.secret_name
    account_path = prefix + "/serviceaccounts/terraform"
    receipt_path = child.directory.with_name(child.directory.name + ".installation.json")

    def current():
        approval.read()
        replacement.unprogressed()
        client._current()

    current()
    http = stack.enter_context(
        httpx.Client(
            base_url=client.selected_base_url,
            transport=httpx.HTTPTransport(verify=client.tls, retries=0, trust_env=False),
            trust_env=False,
            follow_redirects=False,
            timeout=8.0,
        )
    )

    def request(method, path, body=None):
        current()
        response = http.request(
            method, path, json=body, headers={"Authorization": "Bearer " + client._token()}
        )
        return response.status_code, _json(response.content)

    def get(path):
        status, value = request("GET", path)
        require(status == 200, "preserved_installation_read_unavailable")
        return value

    def preserved():
        pod, secret = get(original_pod_path), get(original_secret_path)
        review_failed_successor_holder(ack, pod, secret)
        require(
            object_pin(pod, "Pod", ack.creation.plan.name, plan.namespace) == replacement.review["pod"]
            and failed_holder_termination(pod, plan.catalog.clock()) == replacement.review["termination"]
            and object_pin(get(binding_path), binding_pin["kind"], binding_pin["name"], None) == binding_pin,
            "preserved_installation_predecessor_changed",
        )

    def vacant():
        _require_absence(*request("GET", pod_path), "pods", plan.name)
        _require_absence(*request("GET", secret_path), "secrets", plan.secret_name)

    def surroundings():
        namespace, account = get(prefix), get(account_path)
        require(
            object_pin(namespace, "Namespace", plan.namespace, None) == ack.selected["namespace"]
            and object_pin(account, "ServiceAccount", "terraform", plan.namespace)
            == ack.selected["service_account"],
            "preserved_installation_surroundings_changed",
        )
        return namespace, account

    def baseline():
        existing = get(policy_path)
        require(
            object_pin(existing, policy_pin["kind"], policy_pin["name"], None) == policy_pin
            and existing["metadata"]["resourceVersion"] == scope["policy_resource_version"]
            and existing["metadata"]["generation"] == policy["metadata"]["generation"]
            and _typed_policy(existing, policy["metadata"]["generation"]),
            "preserved_installation_policy_drift",
        )
        return existing

    require(_absent(receipt_path) and _absent(child.directory), "preserved_installation_consumed")
    preserved()
    vacant()
    surroundings()
    baseline()
    current()
    _private_parent(child)
    state = {
        "scope_sha256": scope_sha256,
        "approval_sha256": approval.digest,
        "stage": "claimed",
        "policy_updates": 0,
        "pod_creates": 0,
    }
    _exclusive_json(receipt_path, state)
    try:
        child.directory.mkdir(mode=0o700)
        stack.enter_context(child)
        manifest = child.prepare_pod()
        require(checksum(manifest) == scope["pod_manifest_sha256"], "preserved_installation_pod_changed")
        preserved()
        vacant()
        existing = baseline()
        body = {key: deepcopy(existing[key]) for key in ("apiVersion", "kind", "metadata")}
        body["metadata"].pop("managedFields", None)
        body["spec"] = policy["spec"]
        expected_policy = object_pin(body, policy_pin["kind"], policy_pin["name"], None)
        state.update(stage="policy_send_claimed", policy_updates=1)
        durable_save(receipt_path, state)
        # Only spec is changed. The reviewed resourceVersion makes this a
        # conditional replacement even if another editor races the last read.
        status, applied = request("PUT", policy_path, body)
        require(status == 200, "preserved_installation_policy_unacknowledged")
        generation = policy["metadata"]["generation"] + 1
        _checked_policy(applied, expected_policy, generation)

        def policy_ready(value):
            _checked_policy(value, expected_policy, generation)
            return _typed_policy(value, generation)

        _wait(lambda: get(policy_path), policy_ready, 30)
        preserved()
        vacant()
        surroundings()
        require(policy_ready(get(policy_path)), "preserved_installation_policy_not_ready")
        creator = _pod_client(stack, client, child)
        state.update(stage="pod_send_claimed", pod_creates=1)
        durable_save(receipt_path, state)
        creator.create_holder("pod", manifest)
        uid = child._read()["slots"]["pod"]["acknowledged"]["uid"]

        def scheduled(pod):
            require(
                pod["metadata"]["uid"] == uid and pod["status"]["phase"] == "Pending",
                "preserved_installation_successor_changed",
            )
            return bool(pod["spec"].get("nodeName")) and any(
                item.get("type") == "PodScheduled" and item.get("status") == "True"
                for item in pod["status"].get("conditions", [])
            )

        pod = _wait(lambda: get(pod_path), scheduled, 45)
        validate_pending_holder(pod)
        namespace, account = surroundings()
        selected = plan.select(
            namespace,
            account,
            pod,
            ack.selected["context"]["issuer"],
            reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace, uid),
        )
        preserved()
        _require_absence(*request("GET", secret_path), "secrets", plan.secret_name)
        require(policy_ready(get(policy_path)), "preserved_installation_policy_not_ready")
        require(child._read()["slots"]["secret"] is None, "preserved_installation_unexpected_secret")
        state.update(stage="scheduled_pending_secret_absent", selected=selected)
        durable_save(receipt_path, state)
        return deepcopy(state)
    except BaseException:
        state["failed_stage"] = state["stage"]
        state["stage"] = "stopped_requires_review"
        durable_save(receipt_path, state)
        raise
