import importlib.util
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from uuid import uuid4

import httpx
import pytest

from platform_core.local_manifests import manifests, service_name

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("template_app", ROOT / "templates/python-http/app.py")
template = importlib.util.module_from_spec(spec)
spec.loader.exec_module(template)


@contextmanager
def endpoint(service_id, generation=1, version="1.0.0"):
    server = ThreadingHTTPServer(("127.0.0.1", 0), template.handler(service_id, generation, version))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_real_http_identity_and_baked_version():
    service_id = str(uuid4())
    with endpoint(service_id, 3, "1.1.0") as url:
        with httpx.Client() as client:
            response = client.get(url + "/health/ready")
            assert response.status_code == 200
            assert response.json() == {"service_id": service_id, "generation": 3, "status": "ready"}
            assert client.get(url + "/version").json() == {
                "service_id": service_id,
                "generation": 3,
                "version": "1.1.0",
            }
            assert client.get(url + "/unknown").status_code == 404
            assert client.post(url + "/health/ready").status_code == 501


@pytest.mark.parametrize("generation", [0, -1, True, "1"])
def test_rejects_invalid_deployment_generations(generation):
    with pytest.raises(ValueError):
        manifests(uuid4(), generation, "idp-python-http:" + "a" * 64)


@pytest.mark.parametrize(
    "image",
    [
        "nginx:latest",
        "idp-python-http:latest",
        "idp-python-http:abc",
        "external.example/image@sha256:" + "a" * 64,
    ],
)
def test_rejects_uncontrolled_image_references(image):
    with pytest.raises(ValueError):
        manifests(uuid4(), 1, image)


def test_invalid_service_identity_is_rejected_before_rendering():
    with pytest.raises(ValueError):
        service_name("../another-service")


def test_startup_rejects_invalid_generation(monkeypatch):
    monkeypatch.setenv("SERVICE_ID", str(uuid4()))
    monkeypatch.setenv("SERVICE_GENERATION", "0")
    with pytest.raises(ValueError):
        template.configuration()
