"""Prepare an action-specific revision of the existing runner Pod policy.

This renders reviewed in-memory proposals only. It authenticates no creator,
grants no RBAC, applies no policy and creates no original catalog action.
"""

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.runner_jobs import admission_objects, normalize_admission_defaults
from platform_core.writer_pod import (
    IDENTITY_ENV,
    IDENTITY_MOUNT,
    IDENTITY_TOKEN_MAX_SECONDS,
    IDENTITY_TOKEN_MIN_SECONDS,
    IDENTITY_VOLUME,
    RunnerHolderPod,
    admitted_holder_labels,
)

MODEL = Path(__file__).resolve().parents[2] / "deploy/writer-holder/pod-fields-v1.36.json"
MODEL_SHA256 = "a59ee4db4ecb070c67342ea496b9c783b41fddf007854c0fb438868ad06abbcf"
GROUP = "admissionregistration.k8s.io"


@dataclass(frozen=True)
class _IntegerRange:
    lower: int
    upper: int


def _literal(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _model():
    raw = MODEL.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == MODEL_SHA256, "holder_admission_reviewed_schema")
    value = json.loads(raw)
    require(value["kubernetes_minor"] == "1.36", "holder_admission_schema_version")
    return value


def _fields(expression, expected, shape, model):
    """Compare typed fields; a CEL object cannot equal a JSON map constant.

    Every known unselected structural field is absent. Unsupported selected
    fields refuse generation. This is tied to the reviewed 1.36 API schema;
    server type checking and negative admission probes remain mandatory.
    """
    if isinstance(expected, _IntegerRange):
        require(
            shape.get("type") == "integer"
            and type(expected.lower) is type(expected.upper) is int
            and expected.lower <= expected.upper,
            "holder_admission_integer_range",
        )
        return f"{expression} >= {expected.lower} && {expression} <= {expected.upper}"
    if "ref" in shape:
        fields = model["objects"][shape["ref"]]
        require(isinstance(expected, dict) and set(expected) <= set(fields), "holder_admission_fields")
        parts = []
        for key, field in fields.items():
            require(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key), "holder_admission_field_name")
            target = expression + "." + key
            if key not in expected:
                parts.append("!has(" + target + ")")
            else:
                equal = _fields(target, expected[key], field, model)
                # tty is a non-pointer bool omitted when false by the Pod API.
                if key == "tty" and expected[key] is False:
                    parts.append("(!has(" + target + ") || (" + equal + "))")
                else:
                    parts.append("(has(" + target + ") && (" + equal + "))")
        return " && ".join(parts)
    kind = shape.get("type")
    if kind == "array":
        require(isinstance(expected, list), "holder_admission_array")
        parts = [expression + ".size() == " + str(len(expected))]
        for index, item in enumerate(expected):
            parts.append("(" + _fields(expression + f"[{index}]", item, shape["items"], model) + ")")
        return " && ".join(parts)
    if kind == "map":
        require(
            isinstance(expected, dict) and shape["values"].get("type") in {"string", "boolean", "integer"},
            "holder_admission_scalar_map",
        )
    else:
        require(
            kind in {"string", "boolean", "integer"}
            and type(expected) is {"string": str, "boolean": bool, "integer": int}[kind],
            "holder_admission_selected_schema",
        )
    return expression + " == " + _literal(expected)


def admitted_holder_spec(manifest, *, identity_token_seconds=IDENTITY_TOKEN_MAX_SECONDS):
    """Expected CREATE-time EKS projection and API defaults, never a live observation."""
    spec = deepcopy(manifest["spec"])
    require(
        type(identity_token_seconds) is int
        and IDENTITY_TOKEN_MIN_SECONDS <= identity_token_seconds <= IDENTITY_TOKEN_MAX_SECONDS,
        "holder_admission_identity_lifetime",
    )
    spec["containers"][0]["env"] += deepcopy(IDENTITY_ENV)
    spec["containers"][0]["volumeMounts"].append(deepcopy(IDENTITY_MOUNT))
    spec["volumes"].insert(0, deepcopy(IDENTITY_VOLUME))
    spec["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] = (
        identity_token_seconds
    )
    spec.update(
        serviceAccount="terraform",
        preemptionPolicy="PreemptLowerPriority",
        priority=0,
        tolerations=[
            {
                "key": "node.kubernetes.io/" + key,
                "operator": "Exists",
                "effect": "NoExecute",
                "tolerationSeconds": 300,
            }
            for key in ("not-ready", "unreachable")
        ],
    )
    return spec


def _with_holder_rule(plan, policy, creator, variable):
    manifest = plan.manifest()
    expected_spec = admitted_holder_spec(manifest)
    # Only the EKS credential token varies. The separate purpose token stays exact.
    expected_spec["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] = (
        _IntegerRange(IDENTITY_TOKEN_MIN_SECONDS, IDENTITY_TOKEN_MAX_SECONDS)
    )
    model = _model()
    exact = _fields("variables.p", expected_spec, {"ref": model["root"]}, model)
    metadata = manifest["metadata"]
    identity = " && ".join(
        [
            "request.operation == 'CREATE'",
            "request.userInfo.username == " + _literal(creator),
            "request.namespace == " + _literal(plan.namespace),
            "object.metadata.namespace == " + _literal(plan.namespace),
            "object.metadata.name == " + _literal(plan.name),
            "object.metadata.labels == " + _literal(admitted_holder_labels(manifest)),
            "object.metadata.annotations == " + _literal(metadata["annotations"]),
            "(!has(object.metadata.ownerReferences) || object.metadata.ownerReferences.size() == 0)",
            "(!has(object.metadata.finalizers) || object.metadata.finalizers.size() == 0)",
            "(!has(object.metadata.generateName) || object.metadata.generateName == '')",
        ]
    )
    revised = deepcopy(policy)
    revised.pop("status", None)
    revised["spec"]["variables"].append({"name": variable, "expression": identity + " && (" + exact + ")"})
    reserved = "object.metadata.name == " + _literal(plan.name)
    for item in revised["spec"]["validations"]:
        item["expression"] = reserved + f" ? variables.{variable} : (" + item["expression"] + ")"
    return revised


def holder_admission_revision(plan, policy, binding, *, creator, reviewed_pins):
    """Keep the original branch and reserve one action name for the exact holder.

    The trusted caller reviews both existing objects and the actual IAM username.
    A supplied username is a proposed filter, not authentication evidence. No
    uploaded policy/configuration can cause this function to install anything.
    """
    require(isinstance(plan, RunnerHolderPod), "holder_admission_original_plan")
    plan._current()
    require(
        isinstance(creator, str)
        and re.fullmatch(r"arn:aws:iam::[0-9]{12}:user/[A-Za-z0-9+=,.@_/-]{1,512}", creator)
        and isinstance(reviewed_pins, dict)
        and set(reviewed_pins) == {"policy", "binding"},
        "holder_admission_review_selection",
    )
    fixture = policy.get("metadata", {}).get("labels", {}).get("fixture")
    require(isinstance(fixture, str) and bool(fixture), "holder_admission_original_fixture")
    variables = policy.get("spec", {}).get("variables", [])
    require(variables and variables[0].get("name") == "approval", "holder_admission_original_approval")
    approval = json.loads(variables[0]["expression"])
    originals = admission_objects(plan.namespace, fixture, approval)
    original_policy, original_binding = originals[2:4]
    previous = plan.preserved_replacement
    if previous is not None:
        # Reconstruct the exact installed predecessor exception. A supplied
        # pin alone cannot adopt unrelated changes to the shared policy.
        original_policy = _with_holder_rule(previous.parent.plan, original_policy, creator, "holderAllowed")
    for key, actual, expected in (
        ("policy", policy, original_policy),
        ("binding", binding, original_binding),
    ):
        require(
            actual.get("apiVersion") == expected["apiVersion"]
            and actual.get("metadata", {}).get("labels") == expected["metadata"]["labels"]
            and object_pin(actual, expected["kind"], expected["metadata"]["name"], None) == reviewed_pins[key]
            and normalize_admission_defaults(
                actual["spec"], "matchConstraints" if key == "policy" else "matchResources"
            )
            == expected["spec"],
            "holder_admission_original_policy_changed",
        )
    require(
        type(policy["metadata"].get("generation")) is int
        and policy["metadata"]["generation"] > 0
        and policy.get("status", {}).get("observedGeneration") == policy["metadata"]["generation"]
        and policy.get("status", {}).get("typeChecking") is not None
        and not policy["status"]["typeChecking"].get("expressionWarnings"),
        "holder_admission_original_typecheck_required",
    )
    revised = _with_holder_rule(
        plan, policy, creator, "successorHolderAllowed" if previous else "holderAllowed"
    )
    plan._current()
    return {
        "classification": "Unapplied original-action admission revision; creator identity and installed policy require independent live review",
        "kubernetes_minor": "1.36",
        "schema_sha256": MODEL_SHA256,
        "original_pins": deepcopy(reviewed_pins),
        "policy": revised,
        "binding_changed": False,
        "job_policy_changed": False,
        "rbac_grants_created": 0,
        "policy_change_sha256": checksum({"before": reviewed_pins["policy"], "after": revised["spec"]}),
        "installation_approved": False,
    }


def holder_access_reviews(plan, policy_name, binding_name):
    """Exact review bodies, not grants; top-level CREATE is namespace-wide RBAC."""
    require(isinstance(plan, RunnerHolderPod), "holder_access_original_plan")
    plan._current()
    require(
        all(
            isinstance(v, str) and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]|[a-z0-9]", v)
            for v in (policy_name, binding_name)
        ),
        "holder_access_policy_names",
    )
    attrs = [
        {"verb": "get", "group": "", "resource": "namespaces", "name": plan.namespace},
        *[
            {"verb": "get", "group": "", "resource": kind, "name": name, "namespace": plan.namespace}
            for kind, name in (
                ("serviceaccounts", "terraform"),
                ("pods", plan.name),
                ("secrets", plan.secret_name),
            )
        ],
        *[
            {"verb": "create", "group": "", "resource": kind, "namespace": plan.namespace}
            for kind in ("pods", "secrets")
        ],
        {
            "verb": "create",
            "group": "",
            "resource": "pods",
            "subresource": "attach",
            "name": plan.name,
            "namespace": plan.namespace,
        },
        *[
            {"verb": verb, "group": GROUP, "resource": resource, "name": name}
            for verb, resource, name in (
                ("get", "validatingadmissionpolicies", policy_name),
                ("update", "validatingadmissionpolicies", policy_name),
                ("get", "validatingadmissionpolicybindings", binding_name),
            )
        ],
    ]
    return [
        {
            "apiVersion": "authorization.k8s.io/v1",
            "kind": "SelfSubjectAccessReview",
            "spec": {
                "resourceAttributes": {
                    name: value for name, value in a.items() if name != "group" or value != ""
                }
            },
        }
        for a in attrs
    ]
