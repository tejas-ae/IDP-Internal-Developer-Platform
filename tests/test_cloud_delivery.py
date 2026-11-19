import json
from copy import deepcopy
from subprocess import CompletedProcess
from uuid import uuid4

import pytest

from platform_core import cloud_delivery as d


@pytest.fixture
def selected():
    sid, op = str(uuid4()), str(uuid4())
    return {
        "service_id": sid,
        "operation_id": op,
        "generation": 1,
        "source_commit": "a" * 40,
        "image_digest": "sha256:" + "b" * 64,
        "branch": "delivery-check-0123456789ab",
        "publication": {
            "state": "published",
            "service_id": sid,
            "operation_id": op,
            "generation": 1,
            "branch": "delivery-check-0123456789ab",
            "candidate_commit": "c" * 40,
        },
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("state", "writing"),
        ("service_id", str(uuid4())),
        ("operation_id", str(uuid4())),
        ("generation", 2),
        ("branch", "delivery-development"),
        ("candidate_commit", "main"),
    ],
    ids=["state", "service", "operation", "generation", "branch", "commit"],
)
def test_application_rejects_unpublished_or_mismatched_result(selected, field, value):
    selected["publication"][field] = value
    with pytest.raises(ValueError):
        d.application(selected, "123456789012")


@pytest.mark.parametrize("account", ["1234", "https://example.invalid", "123456789012.evil"])
def test_registry_cannot_be_chosen_by_an_arbitrary_url(selected, account):
    with pytest.raises(ValueError):
        d.application(selected, account)


def test_application_tracks_selected_branch_and_only_overrides_registry_name(selected):
    app = d.application(selected, "123456789012")
    source = app["spec"]["source"]
    assert source["targetRevision"] == selected["branch"]
    assert source["path"] == "services/" + selected["service_id"]
    assert source["kustomize"]["images"] == [
        "service-image=123456789012.dkr.ecr.us-east-1.amazonaws.com/idp/services/" + selected["service_id"]
    ]
    assert app["spec"]["destination"]["namespace"] == "idp-apps"


def test_renderer_stream_supports_kubectl_documents_and_rejects_duplicates():
    item = {"kind": "Service", "metadata": {"name": "service"}}
    assert d.parse_documents(
        json.dumps(item)
        + "\n"
        + json.dumps({"kind": "List", "items": [{"kind": "Role", "metadata": {"name": "reader"}}]})
    ) == [item, {"kind": "Role", "metadata": {"name": "reader"}}]
    with pytest.raises(ValueError, match="Duplicate"):
        d.parse_documents(json.dumps(item) + json.dumps(item))


def test_target_controller_role_has_no_secret_rbac_or_cluster_permissions():
    objects = d.configuration()
    role = next(o for o in objects if o["kind"] == "Role")
    assert role["metadata"]["namespace"] == "idp-apps"
    assert all("*" not in rule["verbs"] + rule["resources"] + rule["apiGroups"] for rule in role["rules"])
    assert not {"secrets", "roles", "rolebindings", "nodes", "namespaces"} & {
        r for rule in role["rules"] for r in rule["resources"]
    }
    assert not any(o["kind"] in {"ClusterRole", "ClusterRoleBinding"} for o in objects)
    project = next(
        o for o in objects if o["kind"] == "AppProject" and o["metadata"]["name"] == "aws-delivery"
    )
    assert project["spec"]["clusterResourceWhitelist"] == []
    assert {r["kind"] for r in project["spec"]["namespaceResourceWhitelist"]} == {
        "Deployment",
        "Service",
        "ServiceAccount",
    }


def test_repository_network_has_no_metadata_or_private_api_egress():
    p = next(o for o in d.network() if o["metadata"]["name"] == "idp-repository")["spec"]
    internet = [x for rule in p["egress"] for x in rule.get("to", []) if "ipBlock" in x]
    assert internet == [
        {
            "ipBlock": {
                "cidr": "0.0.0.0/0",
                "except": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8"],
            }
        }
    ]
    deny = [o for o in d.network() if o["spec"]["podSelector"] == {"matchLabels": {}}]
    assert len(deny) == 2 and all(o["spec"]["ingress"] == o["spec"]["egress"] == [] for o in deny)


@pytest.mark.parametrize(
    "args,value",
    [
        (["get", "Secret", "key"], None),
        (["get", "secrets"], None),
        (["apply", "-f", "-"], {"kind": "Secret", "stringData": {"key": "private-marker"}}),
        (
            ["apply", "-f", "-"],
            {"kind": "List", "items": [{"kind": "Secret", "data": {"key": "private-marker"}}]},
        ),
    ],
)
def test_private_secret_responses_never_enter_diagnostic_logs(monkeypatch, args, value):
    logs = []
    monkeypatch.setattr(
        d.subprocess, "run", lambda *a, **k: CompletedProcess(a, 0, "private-marker", "private-marker")
    )
    monkeypatch.setattr(d, "write_private", lambda path, text: logs.append(text))
    result = d.kube(args, value=deepcopy(value))
    assert result.stdout == "private-marker" and all("private-marker" not in log for log in logs)
