# ruff: noqa: F401, F811
"""Actual private files and loopback HTTPS; original cloud/catalog answers simulated."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from test_writer_kubernetes import (
    ACCOUNT,
    ARN,
    KEY,
    base_files,
    case,
    certificates,
    connection,
    operator_case,
    setup,
    wired,
)
from test_writer_kubernetes import files as kube_files

from platform_core.deletion_inventory import object_pin
from platform_core.runner_contract import Rejected
from platform_core.writer_installation import GROUP, RetainedHolderInstallation, inspect_installation
from platform_core.writer_kubernetes import ACCESS, TOKEN
from platform_core.writer_operator import RetainedWriterSelection


@pytest.fixture
def files(kube_files, request):
    f = kube_files
    e = f["selected"]
    namespace = "idp-run-" + e["service_id"].replace("-", "")
    fixture = e["provisioning_operation_id"].replace("-", "")[:12]
    name = "idp-runner-pod-" + fixture
    binding = {
        "apiVersion": GROUP + "/v1",
        "kind": "ValidatingAdmissionPolicyBinding",
        "metadata": {"name": name, "labels": {"fixture": fixture}},
        "spec": {
            "policyName": name,
            "validationActions": ["Deny"],
            "matchResources": {
                "namespaceSelector": {
                    "matchLabels": {"kubernetes.io/metadata.name": namespace, "idp-runner": "controlled"}
                }
            },
        },
    }
    artifact = (
        f["root"] / ".local/cloud/requests" / e["provisioning_operation_id"] / "runner-admission-objects.json"
    )
    artifact.parent.mkdir(parents=True, mode=0o700)
    f["values"][artifact] = {"apiVersion": "v1", "kind": "List", "items": [deepcopy(binding)]}
    objects = {
        "namespace": {
            "apiVersion": "v1",
            "kind": "Namespace",
            "metadata": {
                "name": namespace,
                "labels": {"idp-runner": "controlled", "kubernetes.io/metadata.name": namespace},
            },
            "status": {"phase": "Active"},
        },
        "service_account": {
            "apiVersion": "v1",
            "kind": "ServiceAccount",
            "metadata": {"name": "terraform", "namespace": namespace},
            "automountServiceAccountToken": False,
        },
        "policy": {
            "apiVersion": GROUP + "/v1",
            "kind": "ValidatingAdmissionPolicy",
            "metadata": {"name": name},
            "spec": {
                "failurePolicy": "Fail",
                "matchConstraints": {
                    "resourceRules": [
                        {
                            "apiGroups": [""],
                            "apiVersions": ["v1"],
                            "operations": ["CREATE"],
                            "resources": ["pods"],
                        }
                    ]
                },
                "validations": [{"expression": "true", "message": "Simulated policy metadata only"}],
                "variables": [{"name": "originalImage", "expression": "'reviewed-image'"}],
            },
            "status": {"observedGeneration": 1, "typeChecking": {}},
        },
        "binding": binding,
    }
    if getattr(request, "param", None) == "server_defaults":
        objects["policy"]["spec"]["matchConstraints"].update(
            matchPolicy="Equivalent", namespaceSelector={}, objectSelector={}
        )
        objects["policy"]["spec"]["matchConstraints"]["resourceRules"][0]["scope"] = "*"
        binding["spec"]["matchResources"].update(matchPolicy="Equivalent", objectSelector={})
    if getattr(request, "param", None) == "nonempty_selector":
        objects["policy"]["spec"]["matchConstraints"]["namespaceSelector"] = {
            "matchLabels": {"foreign": "team"}
        }
    for obj in objects.values():
        obj["metadata"].update(uid=str(uuid4()), resourceVersion="1", generation=1)
    if getattr(request, "param", None) == "binding_warn":
        binding["spec"]["validationActions"] = ["Warn"]
    e["kubernetes"] = [
        object_pin(o, o["kind"], o["metadata"]["name"], o["metadata"].get("namespace"))
        for key, o in objects.items()
        if key != "service_account" or getattr(request, "param", None) is True
    ]
    for path, value in f["values"].items():
        path.write_text(json.dumps(value))
        path.chmod(0o600)
    f.update(installation_objects=objects, installation_artifact=artifact)
    return f


@pytest.fixture
def installed(connection):
    s = connection
    selection = RetainedHolderInstallation(s["identity"]["selection"])
    objects = s["identity"]["files"]["installation_objects"]
    s["objects"] = {path: objects[key] for key, path in selection.paths().items()}
    s["installation"] = selection
    return s


def test_original_readback_and_exact_reviews_need_no_deletion_action(installed):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        assert client.catalog is None
        result = inspect_installation(client)
        assert result["all_recorded_objects_match"] and result["all_reviewed_access_allowed"]
        assert result["observed_configuration_checks_passed"]
        assert result["original_pin_coverage_complete"] is result["all_original_objects_match"] is False
        assert result["objects"]["service_account"]["original_pin_recorded"] is False
        assert result["objects"]["service_account"]["original_uid_matches"] is None
        assert result["read_requests"] == 8 and result["access_review_requests"] == 5
        assert result["persistent_changes"] == result["holder_token_reviews"] == 0
        assert result["runtime_ready"] is result["shared_teardown"] is False
    assert len(s["requests"]) == 14
    assert not any(r["path"] == TOKEN for r in s["requests"])
    assert all(
        r["method"] == "GET" or r["body"]["kind"] in {"SelfSubjectReview", "SelfSubjectAccessReview"}
        for r in s["requests"]
    )
    assert all(v not in json.dumps(result) for v in (ACCOUNT, ARN, KEY))


@pytest.mark.parametrize("fault", ["uid", "spec"])
def test_changed_live_object_never_becomes_its_own_baseline(installed, fault):
    s = installed
    policy = s["objects"][s["installation"].paths()["policy"]]
    if fault == "uid":
        policy["metadata"]["uid"] = str(uuid4())
    else:
        policy["spec"]["variables"][0]["expression"] = "'foreign-image'"
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_original_objects_match"] is False
    assert result["objects"]["policy"]["original_uid_matches"] is (fault != "uid")
    assert result["objects"]["policy"]["original_definition_matches"] is (fault != "spec")


def test_missing_policy_is_an_observation_and_never_recreated(installed):
    s = installed
    s["missing"] = {s["installation"].paths()["policy"]}
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert not result["all_original_objects_match"] and not result["objects"]["policy"]["present"]
    assert all(
        r["method"] != "DELETE"
        and (
            r["method"] != "POST"
            or r["path"] in {ACCESS, "/apis/authentication.k8s.io/v1/selfsubjectreviews"}
        )
        for r in s["requests"]
    )


def test_access_denial_does_not_create_a_grant(installed):
    s = installed
    s["mode"] = "denied"
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_recorded_objects_match"] and not result["all_reviewed_access_allowed"]
    assert not any(result["access_allowed"].values())


def test_native_empty_core_group_omission_preserves_exact_response_checks(installed):
    s = installed
    s["omit_empty_group"] = True
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_reviewed_access_allowed"]
    reviews = [r["body"]["spec"]["resourceAttributes"] for r in s["requests"] if r["path"] == ACCESS]
    assert all("group" not in a for a in reviews if a["resource"] in {"pods", "secrets"})


@pytest.mark.parametrize("files", [True], indirect=True)
def test_complete_coverage_requires_an_explicit_original_service_account_pin(installed):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["original_pin_coverage_complete"] and result["all_original_objects_match"]


@pytest.mark.parametrize("files", ["binding_warn"], indirect=True)
def test_a_pinned_but_wrong_binding_is_not_canonical_deny_scope(installed):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_recorded_objects_match"]
    assert result["objects"]["binding"]["original_definition_matches"] is True
    assert result["objects"]["binding"]["canonical_deny_scope_matches"] is False
    assert result["observed_configuration_checks_passed"] is False


def test_current_policy_type_warning_is_separate_from_definition_identity(installed):
    s = installed
    s["objects"][s["installation"].paths()["policy"]]["status"]["typeChecking"] = {
        "expressionWarnings": [{"warning": "unusable expression"}]
    }
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_recorded_objects_match"]
    assert result["observed_configuration_checks_passed"] is False


def test_unpinned_service_account_absence_still_stops_configuration_checks(installed):
    s = installed
    s["missing"] = {s["installation"].paths()["service_account"]}
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_recorded_objects_match"]
    assert result["objects"]["service_account"]["original_uid_matches"] is None
    assert result["observed_configuration_checks_passed"] is False


@pytest.mark.parametrize(
    "path",
    [
        "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicies",
        "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicies/foreign",
        "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicybindings/foreign",
    ],
)
def test_policy_lists_and_siblings_refuse_before_another_token(installed, path):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        with pytest.raises(Rejected):
            client.get(path)
        assert client.authentication_calls == 1


@pytest.mark.parametrize("change", ["name", "resource", "verb"])
def test_access_reviews_cannot_be_expanded_by_callers(installed, change):
    s = installed
    body = s["installation"].access_reviews()["create_pods"]
    body["spec"]["resourceAttributes"][change] = {"name": "invented", "resource": "roles", "verb": "delete"}[
        change
    ]
    with s["make"](installation=s["installation"]) as client:
        with pytest.raises(Rejected):
            client.post(ACCESS, json=body)
        assert client.authentication_calls == 1


def test_same_bytes_in_a_replacement_file_do_not_replace_original_input(installed):
    s = installed
    path = s["identity"]["files"]["installation_artifact"]
    with s["make"](installation=s["installation"]) as client:
        raw = path.read_bytes()
        path.rename(path.with_suffix(".old"))
        path.write_bytes(raw)
        path.chmod(0o600)
        with pytest.raises(Rejected):
            client.installation_access_review("create_pods")
        assert client.authentication_calls == 1


def test_post_response_file_change_cannot_report_success(installed):
    s = installed
    path = s["identity"]["files"]["installation_artifact"]

    def change(target):
        if target == s["installation"].paths()["policy"]:
            path.write_bytes(path.read_bytes() + b" ")

    s["after"] = change
    with s["make"](installation=s["installation"]) as client:
        with pytest.raises(Rejected):
            inspect_installation(client)


def test_changed_live_definition_during_review_refuses_snapshot(installed):
    s = installed
    policy_path = s["installation"].paths()["policy"]

    def change(target):
        if target == policy_path:
            s["objects"][target]["spec"]["failurePolicy"] = "Ignore"

    s["after"] = change
    with s["make"](installation=s["installation"]) as client:
        with pytest.raises(Rejected, match="changed_during_review"):
            inspect_installation(client)


def test_installation_audit_does_not_unlock_holder_token_reviews(installed):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        with pytest.raises(Rejected):
            client.post(
                TOKEN,
                json={
                    "apiVersion": "authentication.k8s.io/v1",
                    "kind": "TokenReview",
                    "spec": {"token": "not-to-send", "audiences": ["unbound"]},
                },
            )
        assert client.authentication_calls == 1


def test_duplicate_original_pin_is_refused(files):
    files["selected"]["kubernetes"].append(deepcopy(files["selected"]["kubernetes"][-1]))
    for path, value in files["values"].items():
        path.write_text(json.dumps(value))
    with pytest.raises(Rejected, match="original_object_pin"):
        RetainedHolderInstallation(RetainedWriterSelection(files["root"]))


def test_arbitrary_retained_binding_is_not_authority(files):
    files["values"][files["installation_artifact"]]["items"][0]["spec"]["validationActions"] = ["Warn"]
    for path, value in files["values"].items():
        path.write_text(json.dumps(value))
    with pytest.raises(Rejected, match="original_binding_artifact"):
        RetainedHolderInstallation(RetainedWriterSelection(files["root"]))


@pytest.mark.parametrize("files", ["server_defaults"], indirect=True)
def test_documented_api_defaults_do_not_look_like_configuration_drift(installed):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_recorded_objects_match"]
    assert result["observed_configuration_checks_passed"]


@pytest.mark.parametrize("files", ["nonempty_selector"], indirect=True)
def test_nonempty_selector_is_not_erased_as_a_default(installed):
    s = installed
    with s["make"](installation=s["installation"]) as client:
        result = inspect_installation(client)
    assert result["all_recorded_objects_match"]
    assert result["observed_configuration_checks_passed"] is False


def test_initial_preparation_pins_its_actual_pointer_without_a_recovery_file(files):
    private = files["root"] / ".local/cloud"
    original = private / "aws-delete-preparation-recovery.json"
    initial = private / "aws-delete-preparation.json"
    initial.write_bytes(original.read_bytes())
    initial.chmod(0o600)
    original.unlink()
    selection = RetainedWriterSelection(files["root"], preparation="initial")
    installation = RetainedHolderInstallation(selection)
    assert installation.files["original_preparation_pointer"].path == initial
    selection.current()
