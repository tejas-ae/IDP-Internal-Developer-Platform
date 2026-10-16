from copy import deepcopy
from uuid import uuid4

import pytest

from platform_core.application_observer import observer_objects
from scripts import application_observer_check as fixture


def test_observer_cannot_write_or_enumerate_applications():
    sid = str(uuid4())
    account, role, binding = observer_objects(sid, "idp-observe-example")
    assert account["automountServiceAccountToken"] is False
    assert role["rules"] == [
        {
            "apiGroups": ["argoproj.io"],
            "resources": ["applications"],
            "resourceNames": ["svc-" + sid.replace("-", "")],
            "verbs": ["get"],
        }
    ]
    assert all(x["metadata"]["namespace"] == "argocd" for x in (account, role, binding))
    assert binding["roleRef"]["name"] == role["metadata"]["name"]
    assert binding["subjects"] == [
        {"kind": "ServiceAccount", "name": account["metadata"]["name"], "namespace": "argocd"}
    ]


@pytest.mark.parametrize(
    "identity",
    [
        "default",
        "idp-app-writer",
        "idp-observe-",
        "idp-observe-X",
        "idp-observe-a/other",
        "idp-observe-" + "a" * 60,
        None,
    ],
)
def test_observer_rejects_reused_or_invalid_identity(identity):
    with pytest.raises(ValueError):
        observer_objects(str(uuid4()), identity)


def test_observer_requires_canonical_service_identity():
    with pytest.raises(ValueError):
        observer_objects("../other", "idp-observe-example")


@pytest.mark.parametrize("change", ["uid", "owner", "collision"])
def test_cleanup_refuses_replaced_or_unowned_objects(monkeypatch, change):
    entry = {"kind": "Application", "name": "fixture", "uid": "original"}
    value = {"metadata": {"uid": "original", "labels": {"idp.local/observer-fixture": "example"}}}
    if change == "uid":
        value["metadata"]["uid"] = "replacement"
    elif change == "owner":
        value["metadata"]["labels"] = {}
    else:
        entry["collision"] = True
    monkeypatch.setattr(fixture, "read", lambda *_: value)
    monkeypatch.setattr(fixture, "kube", lambda *_a, **_k: pytest.fail("Unsafe deletion"))
    with pytest.raises(RuntimeError):
        fixture.remove({"fixture_id": "example"}, entry)


def test_cleanup_uses_exact_uid_precondition(monkeypatch):
    entry = {"kind": "Application", "name": "fixture", "uid": "original"}
    value = {"metadata": {"uid": "original", "labels": {"idp.local/observer-fixture": "example"}}}
    reads = iter([value, None])
    calls = []
    monkeypatch.setattr(fixture, "read", lambda *_: next(reads))
    monkeypatch.setattr(fixture, "save", lambda *_: None)
    monkeypatch.setattr(fixture, "kube", lambda *a, **k: calls.append((deepcopy(a), deepcopy(k))))
    fixture.remove({"fixture_id": "example"}, entry)
    assert entry["absent"] is True
    assert calls[0][1]["value"]["preconditions"] == {"uid": "original"}
    assert calls[0][0][0][2] == fixture.PATHS["Application"] + "fixture"


def test_existing_report_blocks_mutations(monkeypatch, tmp_path):
    report = tmp_path / "report.json"
    report.write_text("{}")
    monkeypatch.setattr(fixture, "REPORT", report)
    monkeypatch.setattr(fixture, "kube", lambda *_a, **_k: pytest.fail("Report must be preserved"))
    with pytest.raises(RuntimeError, match="preserve_original"):
        fixture.check()


def test_fixture_applications_cannot_start_deployment():
    app = fixture.paused_application(str(uuid4()), "a" * 40)
    assert app["metadata"]["annotations"]["argocd.argoproj.io/skip-reconcile"] == "true"
    assert "syncPolicy" not in app["spec"]
    assert "finalizers" not in app["metadata"]
