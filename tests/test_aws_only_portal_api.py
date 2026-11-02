import importlib
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from platform_api.auth import Principal
from platform_core.config import Settings


@pytest.fixture
def observer(monkeypatch, tmp_path):
    module = importlib.import_module("platform_api.app")
    settings = Settings(tmp_path, "127.0.0.1", 54321, "unused", "admin", "https://idp.test", "api", "portal")
    calls = []

    class PrimaryPool:
        check_connection = staticmethod(lambda connection: None)

        def __init__(self, *args, **kwargs):
            pass

        def open(self):
            pytest.fail("AWS-only API opened the unrelated primary catalog")

        def connection(self):
            pytest.fail("AWS-only API queried the unrelated primary catalog")

    class ObserverPool:
        def open(self):
            calls.append("open")

        def wait(self, **kwargs):
            pass

        def close(self):
            calls.append("close")

    class Observer:
        def __init__(self, binding):
            self.pool = ObserverPool()

        def check(self):
            calls.append("check")
            return SimpleNamespace(
                teams=lambda *args: [{"slug": "demo-team", "role": "writer"}], services=lambda *args: []
            )

    monkeypatch.setattr(Settings, "conninfo", lambda self, role="api": "fixture")
    monkeypatch.setattr(module, "ConnectionPool", PrimaryPool)
    monkeypatch.setattr(module.RetainedBinding, "load", lambda *args: object())
    monkeypatch.setattr(module, "RetainedCatalog", Observer)
    monkeypatch.setenv("PORTAL_AWS_ONLY", "1")
    monkeypatch.setenv("PORTAL_AWS_BINDING", "fixture")
    for name in ["PORTAL_HISTORY_MANIFEST", "PORTAL_ARTIFACT_MANIFEST"]:
        monkeypatch.delenv(name, raising=False)
    verifier = SimpleNamespace(
        verify=lambda token: Principal(settings.issuer, "developer", frozenset({"platform:read"}))
    )
    return module, settings, verifier, calls


def test_observer_lifespan_and_reads_never_open_primary_catalog(observer):
    module, settings, verifier, calls = observer
    with TestClient(module.create_app(settings, verifier)) as client:
        assert client.get("/health/ready").json() == {"status": "ready"}
        headers = {"Authorization": "Bearer fixture"}
        assert client.get("/v1/workspaces", headers=headers).json()[-1] == {"id": "aws", "read_only": True}
        assert client.get("/v1/workspaces/aws/services", headers=headers).json() == []
        assert client.get("/v1/workspaces/aws/services").status_code == 401
    assert calls[0] == "open" and calls[-1] == "close"


@pytest.mark.parametrize(
    "method,path,status",
    [("GET", "/v1/teams", 404), ("POST", "/v1/services", 404), ("POST", "/v1/workspaces/aws/services", 405)],
)
def test_observer_refuses_local_routes_and_all_writes(observer, method, path, status):
    module, settings, verifier, _ = observer
    with TestClient(module.create_app(settings, verifier)) as client:
        assert client.request(method, path, headers={"Authorization": "Bearer fixture"}).status_code == status


def test_observer_requires_a_configured_binding(observer, monkeypatch):
    module, settings, verifier, _ = observer
    monkeypatch.delenv("PORTAL_AWS_BINDING")
    with pytest.raises(RuntimeError, match="requires a reviewed"):
        module.create_app(settings, verifier)


def test_unknown_mode_fails_closed(observer, monkeypatch):
    module, settings, verifier, _ = observer
    monkeypatch.setenv("PORTAL_AWS_ONLY", "false")
    with pytest.raises(RuntimeError, match="requires a reviewed"):
        module.create_app(settings, verifier)
