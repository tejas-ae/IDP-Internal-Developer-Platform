# ruff: noqa: F401, F811
"""Original Python guards with simulated catalog and reviewed policy observations."""

import json
from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_writer_operator import present
from test_writer_pod import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_pod import setup as pod_case

from platform_core import holder_admission as admission
from platform_core.deletion_inventory import object_pin
from platform_core.runner_contract import Rejected
from platform_core.runner_jobs import admission_objects, job_manifest, role_objects

CREATOR = "arn:aws:iam::111122223333:user/holder-test"


@pytest.fixture
def setup(pod_case):
    plan = pod_case["plan"]
    fixture = uuid4().hex[:12]
    job, contract = job_manifest(
        plan.namespace,
        "example.invalid/runner@sha256:" + "a" * 64,
        {"service_id": plan.binding["service_id"], "operation_id": str(uuid4()), "generation": 1},
        "a" * 64,
    )
    policies = admission_objects(plan.namespace, fixture, contract["data"])
    policy, binding = deepcopy(policies[2:4])
    for obj in (policy, binding):
        obj["metadata"].update(uid=str(uuid4()), resourceVersion="1", generation=1)
    policy["status"] = {"observedGeneration": 1, "typeChecking": {}}

    def pins():
        return {
            k: object_pin(o, o["kind"], o["metadata"]["name"], None)
            for k, o in (("policy", policy), ("binding", binding))
        }

    def render(**kw):
        return admission.holder_admission_revision(
            plan, policy, binding, **({"creator": CREATOR, "reviewed_pins": pins()} | kw)
        )

    return {
        "original": pod_case,
        "plan": plan,
        "fixture": fixture,
        "job": job,
        "roles": role_objects(plan.namespace),
        "policies": policies,
        "policy": policy,
        "binding": binding,
        "pins": pins,
        "render": render,
    }


def test_revision_preserves_original_rules_and_exports_local_probe(setup, tmp_path):
    s = setup
    before = deepcopy(s["policy"])
    result = s["render"]()
    revised = result["policy"]
    assert s["policy"] == before
    assert revised["metadata"] == before["metadata"]
    assert revised["spec"]["variables"][:-1] == before["spec"]["variables"]
    assert revised["spec"]["failurePolicy"] == "Fail"
    assert (
        result["binding_changed"] is result["job_policy_changed"] is result["installation_approved"] is False
    )
    for old, new in zip(before["spec"]["validations"], revised["spec"]["validations"], strict=True):
        assert new["expression"].endswith(": (" + old["expression"] + ")")
        assert new["message"] == old["message"]
    expression = revised["spec"]["variables"][-1]["expression"]
    assert CREATOR in expression and s["plan"].name in expression
    assert "!has(variables.p.hostNetwork)" in expression
    assert "!has(variables.p.containers[0].envFrom)" in expression
    assert list(s["original"]["directory"].iterdir()) == []
    # This is only a synthetic local API fixture, never a retained action/profile.
    (tmp_path / "review-fixture.json").write_text(
        json.dumps(
            {
                "classification": "Synthetic local admission probe; no AWS authority or real catalog action",
                "namespace": s["plan"].namespace,
                "fixture": s["fixture"],
                "creator": CREATOR,
                "holder": s["plan"].manifest(),
                "admitted_holder_spec": admission.admitted_holder_spec(s["plan"].manifest()),
                "job": s["job"],
                "roles": s["roles"],
                "original_policies": s["policies"],
                "revised_policy": revised,
                "access_reviews": admission.holder_access_reviews(
                    s["plan"], s["policy"]["metadata"]["name"], s["binding"]["metadata"]["name"]
                ),
            }
        )
    )


@pytest.mark.parametrize(
    "creator",
    ["system:masters", "x' || true", "arn:aws:sts::111122223333:assumed-role/test/session", "", None],
)
def test_creator_filter_requires_a_literal_reviewed_iam_user(setup, creator):
    with pytest.raises(Rejected, match="review_selection"):
        setup["render"](creator=creator)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda s: s["policy"]["spec"].update(failurePolicy="Ignore"),
        lambda s: s["policy"]["spec"]["matchConstraints"]["resourceRules"][0]["operations"].append("UPDATE"),
        lambda s: s["policy"]["spec"]["validations"].pop(),
        lambda s: s["binding"]["spec"].update(validationActions=["Warn"]),
        lambda s: s["binding"]["spec"].update(policyName="foreign"),
        lambda s: s["binding"]["spec"]["matchResources"]["namespaceSelector"]["matchLabels"].pop(
            "idp-runner"
        ),
    ],
)
def test_independent_review_does_not_allow_loosening_the_original_baseline(setup, mutate):
    mutate(setup)
    with pytest.raises(Rejected, match="original_policy_changed"):
        setup["render"]()


@pytest.mark.parametrize(
    "change",
    [
        {"observedGeneration": 0},
        {"typeChecking": {"expressionWarnings": [{"warning": "wrong type"}]}},
        {"typeChecking": None},
    ],
)
def test_unobserved_or_warned_original_policy_refuses(setup, change):
    setup["policy"]["status"].update(change)
    with pytest.raises(Rejected, match="original_typecheck_required"):
        setup["render"]()


def test_independently_pinned_objects_cannot_be_replaced(setup):
    pins = setup["pins"]()
    setup["policy"]["metadata"]["uid"] = str(uuid4())
    with pytest.raises(Rejected, match="original_policy_changed"):
        setup["render"](reviewed_pins=pins)


def test_equivalent_api_defaults_are_preserved(setup):
    setup["policy"]["spec"]["matchConstraints"]["matchPolicy"] = "Equivalent"
    setup["binding"]["spec"]["matchResources"]["matchPolicy"] = "Equivalent"
    result = setup["render"]()
    assert result["policy"]["spec"]["matchConstraints"]["matchPolicy"] == "Equivalent"


def test_unreviewed_field_model_refuses(setup, tmp_path, monkeypatch):
    model = tmp_path / "model.json"
    model.write_text("{}")
    monkeypatch.setattr(admission, "MODEL", model)
    with pytest.raises(Rejected, match="reviewed_schema"):
        setup["render"]()


def test_missing_original_action_stops_policy_and_access_proposals(setup):
    present({"value": setup["original"]["value"]})
    with pytest.raises(Rejected, match="original_binding_required"):
        setup["render"]()
    with pytest.raises(Rejected, match="original_binding_required"):
        admission.holder_access_reviews(setup["plan"], "policy", "binding")


def test_create_access_review_is_honest_about_namespace_scope(setup):
    s = setup
    reviews = admission.holder_access_reviews(
        s["plan"], s["policy"]["metadata"]["name"], s["binding"]["metadata"]["name"]
    )
    assert len(reviews) == 10
    creates = [
        r["spec"]["resourceAttributes"]
        for r in reviews
        if r["spec"]["resourceAttributes"]["verb"] == "create"
    ]
    assert len(creates) == 3
    assert all("name" not in a for a in creates if "subresource" not in a)
    attach = next(a for a in creates if a.get("subresource") == "attach")
    assert attach["name"] == s["plan"].name
    assert not any(
        r["spec"]["resourceAttributes"]["resource"] in {"roles", "rolebindings", "clusterroles"}
        for r in reviews
    )


def test_core_resource_reviews_use_native_omitted_group_form(setup):
    s = setup
    reviews = admission.holder_access_reviews(
        s["plan"], s["policy"]["metadata"]["name"], s["binding"]["metadata"]["name"]
    )
    attrs = [r["spec"]["resourceAttributes"] for r in reviews]
    core = [a for a in attrs if a["resource"] in {"namespaces", "serviceaccounts", "pods", "secrets"}]
    assert len(core) == 7 and all("group" not in a for a in core)
    assert all(a["group"] == admission.GROUP for a in attrs if a not in core)


@pytest.mark.parametrize(
    "kind,namespace", [("Role", "default"), ("RoleBinding", "default"), ("Namespace", "foreign")]
)
def test_local_probe_refuses_foreign_scope_before_any_request(setup, tmp_path, kind, namespace):
    tool = import_module("holder_admission_check")
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    probe.get = lambda _: pytest.fail("Foreign scope must refuse before an API read")
    body = {"apiVersion": "v1", "kind": kind, "metadata": {"name": "foreign"}}
    if kind != "Namespace":
        body["metadata"]["namespace"] = namespace
    with pytest.raises(Rejected, match="owned_scope_required"):
        probe.create(body)
    assert probe.owned == []


def test_local_probe_never_adopts_a_colliding_namespace(setup, tmp_path):
    tool = import_module("holder_admission_check")
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    probe.get = lambda _: {"metadata": {"uid": str(uuid4())}}
    with pytest.raises(Rejected, match="name_collision"):
        probe.create({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": probe.namespace}})
    assert probe.owned == []


@pytest.mark.parametrize("change", ["owner", "uid"])
def test_local_probe_cleanup_refuses_changed_policy_without_a_delete(setup, tmp_path, change):
    tool = import_module("holder_admission_check")
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    value = deepcopy(setup["policy"])
    value["metadata"]["labels"]["idp.local/holder-review"] = probe.owner
    pin = object_pin(value, value["kind"], value["metadata"]["name"], None)
    probe.owned = [{"kind": value["kind"], "name": value["metadata"]["name"], "namespace": None, "pin": pin}]
    value["metadata"]["labels"]["idp.local/holder-review"] = "other" if change == "owner" else probe.owner
    if change == "uid":
        value["metadata"]["uid"] = str(uuid4())
    probe.get = lambda _: value
    probe.call = lambda *a, **kw: pytest.fail("Changed ownership must never send DELETE")
    with pytest.raises(Rejected, match="cleanup_.*changed"):
        probe.cleanup()


def test_local_probe_stops_all_cleanup_if_a_workload_appears(setup, tmp_path):
    tool = import_module("holder_admission_check")
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    value = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": probe.namespace,
            "uid": str(uuid4()),
            "resourceVersion": "1",
            "labels": {"idp.local/holder-review": probe.owner},
        },
    }
    probe.owned = [
        {
            "kind": "Namespace",
            "name": probe.namespace,
            "namespace": None,
            "pin": object_pin(value, "Namespace", probe.namespace, None),
        }
    ]
    probe.get = lambda _: value
    calls = []

    def call(args, **kw):
        calls.append(args)
        if args[0] == "api-resources":
            return SimpleNamespace(stdout="pods\n")
        return SimpleNamespace(
            stdout=json.dumps(
                {"items": [{"metadata": {"name": "foreign-pod", "namespace": probe.namespace}}]}
            )
        )

    probe.call = call
    with pytest.raises(Rejected, match="namespace_in_use"):
        probe.cleanup()
    assert calls == [
        ["api-resources", "--namespaced=true", "--verbs=list", "-o", "name"],
        ["get", "pods", "-n", probe.namespace, "-o", "json"],
    ]


@pytest.mark.parametrize("change", ["server", "proxy", "exec"])
def test_local_probe_rejects_other_networks_or_executable_credentials(setup, tmp_path, monkeypatch, change):
    tool = import_module("holder_admission_check")
    config = {
        "contexts": [{"name": "kind-idp-local", "context": {"cluster": "kind", "user": "kind"}}],
        "clusters": [
            {
                "name": "kind",
                "cluster": {"server": "https://127.0.0.1:6443", "certificate-authority-data": "test"},
            }
        ],
        "users": [{"name": "kind", "user": {"client-certificate-data": "test", "client-key-data": "test"}}],
    }
    if change == "server":
        config["clusters"][0]["cluster"]["server"] = "https://example.eks.amazonaws.com"
    elif change == "proxy":
        config["clusters"][0]["cluster"]["proxy-url"] = "https://example.invalid"
    else:
        config["users"][0]["user"]["exec"] = {"command": "aws"}
    (tmp_path / ".local").mkdir()
    (tmp_path / ".local/kubeconfig").write_text(json.dumps(config))
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    probe.call = lambda *a, **kw: pytest.fail("Unsafe configuration must refuse before an API request")
    with pytest.raises(Rejected, match="loopback_only|local_certificate_configuration"):
        probe.run()
    assert probe.owned == []


@pytest.mark.parametrize("change", ["policy", "namespace", "actions", "selector"])
def test_local_binding_cannot_target_a_foreign_policy_or_scope(setup, tmp_path, change):
    tool = import_module("holder_admission_check")
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    probe.owned = [
        {
            "kind": "ValidatingAdmissionPolicy",
            "name": setup["policy"]["metadata"]["name"],
            "namespace": None,
            "pin": {"uid": "reviewed-test-uid"},
        }
    ]
    binding = deepcopy(setup["binding"])
    if change == "policy":
        binding["spec"]["policyName"] = "foreign"
    elif change == "namespace":
        binding["spec"]["matchResources"]["namespaceSelector"]["matchLabels"][
            "kubernetes.io/metadata.name"
        ] = "default"
    elif change == "actions":
        binding["spec"]["validationActions"] = ["Warn"]
    else:
        binding["spec"]["matchResources"]["objectSelector"] = {"matchLabels": {"other": "value"}}
    probe.get = lambda _: pytest.fail("Binding scope must refuse before any API request")
    with pytest.raises(Rejected, match="binding_scope_required"):
        probe.create(binding)
    assert len(probe.owned) == 1


def cleanup_fixture(setup, tmp_path):
    tool = import_module("holder_admission_check")
    probe = tool.LocalProbe({"namespace": setup["plan"].namespace}, tmp_path)
    value = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": probe.namespace,
            "uid": str(uuid4()),
            "resourceVersion": "1",
            "labels": {"idp.local/holder-review": probe.owner},
        },
    }
    probe.owned = [
        {
            "kind": "Namespace",
            "name": probe.namespace,
            "namespace": None,
            "pin": object_pin(value, "Namespace", probe.namespace, None),
        }
    ]
    probe.get = lambda _: value
    return probe


@pytest.mark.parametrize("resource", ["applications.argoproj.io", "ingresses.networking.k8s.io"])
def test_discovered_foreign_resources_stop_all_cleanup(setup, tmp_path, resource):
    probe = cleanup_fixture(setup, tmp_path)
    calls = []

    def call(args, **kw):
        calls.append(args)
        if args[0] == "api-resources":
            return SimpleNamespace(stdout=resource + "\n")
        return SimpleNamespace(
            stdout=json.dumps(
                {
                    "items": [
                        {"metadata": {"name": "foreign", "namespace": probe.namespace, "uid": str(uuid4())}}
                    ]
                }
            )
        )

    probe.call = call
    with pytest.raises(Rejected, match="namespace_in_use"):
        probe.cleanup()
    assert all(args[0] != "delete" for args in calls)


def test_incomplete_inventory_retains_all_objects(setup, tmp_path):
    probe = cleanup_fixture(setup, tmp_path)
    calls = []

    def call(args, **kw):
        calls.append(args)
        raise Rejected("inventory_unavailable")

    probe.call = call
    with pytest.raises(Rejected, match="inventory_unavailable"):
        probe.cleanup()
    assert len(calls) == 1 and calls[0][0] == "api-resources"


def test_empty_owned_namespace_is_retained_without_cascade(setup, tmp_path):
    probe = cleanup_fixture(setup, tmp_path)
    calls = []

    def call(args, **kw):
        calls.append(args)
        return SimpleNamespace(stdout="pods\n" if args[0] == "api-resources" else json.dumps({"items": []}))

    probe.call = call
    probe.cleanup()
    assert probe.checks["owned_namespace_retained_without_cascade"] is True
    assert all(args[0] != "delete" for args in calls)


@pytest.mark.parametrize("change", ["scope", "selector"])
def test_nondefault_match_constraints_are_not_normalized_away(setup, change):
    match = setup["policy"]["spec"]["matchConstraints"]
    if change == "scope":
        match["resourceRules"][0]["scope"] = "Cluster"
    else:
        match["namespaceSelector"] = {"matchLabels": {"foreign": "team"}}
    with pytest.raises(Rejected, match="original_policy_changed"):
        setup["render"]()


def test_only_the_credential_projection_has_a_bounded_lifetime(setup):
    policy = setup["render"]()["policy"]
    expression = policy["spec"]["variables"][-1]["expression"]
    assert (
        "variables.p.volumes[0].projected.sources[0].serviceAccountToken.expirationSeconds >= 79200"
        in expression
    )
    assert (
        "variables.p.volumes[0].projected.sources[0].serviceAccountToken.expirationSeconds <= 86400"
        in expression
    )
    assert (
        "variables.p.volumes[1].projected.sources[0].serviceAccountToken.expirationSeconds == 600"
        in expression
    )
    assert (
        "/var/run/secrets/pods.eks.amazonaws.com/serviceaccount/"
        not in expression.split("volumeMounts")[1].split("volumes")[0]
    )


@pytest.mark.parametrize("seconds", [79200, 82346, 86400])
def test_expected_admitted_spec_retains_the_reviewed_credential_lifetime(setup, seconds):
    result = admission.admitted_holder_spec(setup["plan"].manifest(), identity_token_seconds=seconds)
    assert (
        result["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] == seconds
    )
    assert result["volumes"][1]["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] == 600


@pytest.mark.parametrize("seconds", [79199, 86401, True, None, "82346"])
def test_expected_spec_cannot_relax_the_credential_lifetime_bound(setup, seconds):
    with pytest.raises(Rejected, match="identity_lifetime"):
        admission.admitted_holder_spec(setup["plan"].manifest(), identity_token_seconds=seconds)


def test_create_rule_expects_the_captured_provider_label_before_scheduling(setup):
    expression = setup["render"]()["policy"]["spec"]["variables"][-1]["expression"]
    assert '"eks.amazonaws.com/pod-identity":"enabled"' in expression
    assert "topology.kubernetes.io" not in expression
    manifest = setup["plan"].manifest()
    assert "eks.amazonaws.com/pod-identity" not in manifest["metadata"]["labels"]
    assert [v["name"] for v in manifest["spec"]["volumes"]] == ["holder-purpose", "holder-config", "tmp"]
