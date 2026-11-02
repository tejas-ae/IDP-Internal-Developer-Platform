"""Check the native probe boundary without importing runtime configuration."""

import ast
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def module():
    tree = ast.parse(Path(__file__).with_name("review-installation.py").read_text())
    names = {"ReviewRoutes", "exact_policy_denial"}
    definitions = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    namespace = {"holder_access_reviews": lambda *args: [{"review": "fixed"}]}
    exec(compile(ast.Module(body=definitions, type_ignores=[]), "native-review-boundary", "exec"), namespace)
    return SimpleNamespace(**namespace)


@pytest.fixture
def routes(module):
    installation = SimpleNamespace(
        policy_name="selected",
        paths=lambda: {
            "policy": "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicies/selected"
        },
    )
    plan = SimpleNamespace(
        namespace="selected",
        name="holder",
        secret_name="profile",
        manifest=lambda: {"kind": "Pod", "metadata": {"name": "holder"}},
    )
    result = module.ReviewRoutes(installation, plan)
    result.policy = {"kind": "ValidatingAdmissionPolicy", "spec": {"fixed": True}}
    return result


@pytest.mark.parametrize("probe", ["object_read", "access_review", "policy_dry_run", "pod_dry_run"])
def test_only_review_requests_are_allowed(routes, probe):
    requests = {
        "object_read": ("GET", routes.paths["policy"], None),
        "access_review": (
            "POST",
            "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews",
            {"review": "fixed"},
        ),
        "policy_dry_run": ("PUT", routes.paths["policy"] + "?dryRun=All", routes.policy),
        "pod_dry_run": ("POST", routes.pods + "?dryRun=All", routes.manifest),
    }
    assert routes.allowed(*requests[probe])


@pytest.mark.parametrize(
    "probe",
    [
        "stored_policy",
        "stored_pod",
        "secret",
        "delete",
        "patch",
        "extra_query",
        "foreign_object",
        "changed_pod",
        "changed_policy",
        "foreign_review",
    ],
)
def test_native_review_refuses_writes_and_expansion(routes, probe):
    requests = {
        "stored_policy": ("PUT", routes.paths["policy"], routes.policy),
        "stored_pod": ("POST", routes.pods, routes.manifest),
        "secret": ("POST", routes.secrets, {"kind": "Secret"}),
        "delete": ("DELETE", routes.pods + "/holder", None),
        "patch": ("PATCH", routes.paths["policy"], routes.policy),
        "extra_query": ("PUT", routes.paths["policy"] + "?dryRun=All&other=true", routes.policy),
        "foreign_object": ("GET", routes.pods + "/other", None),
        "changed_pod": ("POST", routes.pods + "?dryRun=All", {"kind": "Pod", "metadata": {"name": "other"}}),
        "changed_policy": ("PUT", routes.paths["policy"] + "?dryRun=All", {"spec": {"changed": True}}),
        "foreign_review": (
            "POST",
            "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews",
            {"review": "other"},
        ),
    }
    assert not routes.allowed(*requests[probe])


def denial(status=422, reason="Invalid"):
    message = "ValidatingAdmissionPolicy 'selected' with binding 'selected' denied request: restricted"
    return {
        "kind": "Status",
        "apiVersion": "v1",
        "status": "Failure",
        "code": status,
        "reason": reason,
        "message": message,
        "details": {"kind": "pods", "name": "holder", "causes": [{"message": message}]},
    }


@pytest.mark.parametrize("status,reason", [(422, "Invalid"), (403, "Forbidden")])
def test_exact_policy_denial_accepts_observed_status_contract(module, status, reason):
    assert module.exact_policy_denial(status, denial(status, reason), "selected", "holder")


@pytest.mark.parametrize(
    "change",
    ["missing_policy", "foreign_binding", "wrong_pod", "wrong_code", "no_causes", "auth_failure", "success"],
)
def test_arbitrary_failures_do_not_count_as_admission_denial(module, change):
    value = deepcopy(denial())
    if change == "missing_policy":
        value["message"] = "unrelated validation failure"
    elif change == "foreign_binding":
        value["message"] = value["message"].replace("binding 'selected'", "binding 'other'")
    elif change == "wrong_pod":
        value["details"]["name"] = "other"
    elif change == "wrong_code":
        value["code"] = 403
    elif change == "no_causes":
        value["details"]["causes"] = []
    elif change == "auth_failure":
        value["reason"] = "Unauthorized"
    elif change == "success":
        value["status"] = "Success"
    assert not module.exact_policy_denial(422, value, "selected", "holder")
