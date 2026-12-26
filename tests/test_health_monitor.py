"""The automatic health check: what counts as healthy, and what a passing problem may change."""

import json
import socket
import threading
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from platform_api.app import create_app
from platform_api.health_monitor import HealthMonitor, configured_seconds

SERVICE = "b9a05f34-a8c4-4956-a116-b9d83e319b3f"
ENDPOINT = "http://idp-test-1.us-east-1.elb.amazonaws.com/health/ready"
READY = {"service_id": SERVICE, "generation": 2, "status": "ready"}


class World:
    """The catalog's rows and the answer of the service. Tests change them between two rounds."""

    def __init__(self):
        self.rows = [
            {"id": SERVICE, "template": "python-http", "endpoint": ENDPOINT, "generation": 2},
        ]
        self.answer = httpx.Response(200, json=READY)
        self.asked = []
        self.address = "93.184.216.34"

    def connection(self):
        if isinstance(self.rows, Exception):
            raise self.rows
        rows = SimpleNamespace(fetchall=lambda: self.rows)
        return nullcontext(SimpleNamespace(execute=lambda statement: rows))

    def respond(self, request):
        self.asked.append((str(request.url), request.headers["host"], dict(request.headers)))
        if isinstance(self.answer, Exception):
            raise self.answer
        return httpx.Response(
            self.answer.status_code, headers=self.answer.headers, content=self.answer.content
        )

    def resolve(self, host, port, **_):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (self.address, port))]


@pytest.fixture
def world():
    return World()


@pytest.fixture
def monitor(world):
    client = httpx.Client(transport=httpx.MockTransport(world.respond))
    return HealthMonitor(world, 30, client, world.resolve)


def test_a_ready_answer_of_the_right_service_is_healthy(monitor, world):
    assert monitor.state(SERVICE) is None
    monitor.round()
    first = monitor.state(SERVICE)
    assert (first["status"], first["generation"]) == ("healthy", 2) and first["since"] == first["checked_at"]
    monitor.round()
    second = monitor.state(SERVICE)
    assert second["checked_at"] > first["checked_at"] and second["since"] == first["since"]
    # The address was checked before the connection, and no credentials go out.
    url, host, headers = world.asked[0]
    assert url == "http://93.184.216.34/health/ready" and host == "idp-test-1.us-east-1.elb.amazonaws.com"
    assert not {"authorization", "cookie"} & set(headers)


def test_an_app_of_a_developer_is_healthy_when_it_answers_at_its_own_path(monitor, world):
    world.rows[0] |= {
        "template": "own-app",
        "endpoint": ENDPOINT.replace("/health/ready", "/"),
        "generation": 3,
    }
    world.answer = httpx.Response(200, text="<h1>Hello</h1>")
    monitor.round()
    # It does not tell its version, so the newest proven one is shown.
    assert (monitor.state(SERVICE)["status"], monitor.state(SERVICE)["generation"]) == ("healthy", 3)
    assert world.asked[0][0] == "http://93.184.216.34/"
    world.answer = httpx.Response(302, headers={"location": "http://169.254.169.254/"})
    monitor.round()
    monitor.round()
    assert monitor.state(SERVICE)["status"] == "unhealthy"
    assert all("169.254" not in url for url, *_ in world.asked)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(503, json=READY),
        httpx.Response(302, headers={"location": "http://169.254.169.254/latest"}),
        httpx.Response(200, json=READY | {"service_id": str(uuid4())}),
        httpx.Response(200, json=READY | {"status": "starting"}),
        httpx.Response(200, json=READY | {"generation": "2"}),
        httpx.Response(200, text="ready"),
        httpx.Response(200, text=json.dumps(READY | {"padding": "x" * 40000})),
        httpx.ConnectError("no route"),
        httpx.ReadTimeout("slow"),
    ],
    ids=[
        "503",
        "redirect",
        "other service",
        "starting",
        "odd generation",
        "no json",
        "too long",
        "down",
        "slow",
    ],
)
def test_two_wrong_answers_in_a_row_are_told_and_one_is_not(monitor, world, answer):
    monitor.round()
    healthy = monitor.state(SERVICE)
    world.answer = answer
    monitor.round()
    assert monitor.state(SERVICE) == healthy
    monitor.round()
    broken = monitor.state(SERVICE)
    assert broken["status"] == "unhealthy" and broken["generation"] is None
    assert broken["since"] > healthy["checked_at"]
    assert all("169.254" not in url for url, *_ in world.asked)
    world.answer = httpx.Response(200, json=READY)
    monitor.round()
    assert monitor.state(SERVICE)["status"] == "healthy"


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://169.254.169.254/health/ready",
        "http://internal.example.com/health/ready",
        "https://idp-test-1.us-east-1.elb.amazonaws.com/health/ready",
        "http://idp-test-1.us-east-1.elb.amazonaws.com/admin",
        "http://user:secret@idp-test-1.us-east-1.elb.amazonaws.com/health/ready",
        "http://127.0.0.1/health/ready",
    ],
)
def test_other_addresses_are_never_called(monitor, world, endpoint):
    world.rows = [{"id": SERVICE, "template": "python-http", "endpoint": endpoint, "generation": 2}]
    monitor.round()
    monitor.round()
    assert monitor.state(SERVICE)["status"] == "unhealthy" and world.asked == []


def test_a_public_name_that_leads_inside_is_never_called(monitor, world):
    world.address = "10.42.0.5"
    monitor.round()
    assert world.asked == []


def test_a_removed_service_is_forgotten(monitor, world):
    monitor.round()
    world.rows = []
    monitor.round()
    assert monitor.state(SERVICE) is None and monitor.misses == {}


def test_the_last_answers_survive_a_catalog_that_is_away(monitor, world):
    monitor.round()
    known = monitor.state(SERVICE)
    world.rows = PoolTimeout("away")
    monitor.stopping.wait = lambda seconds: monitor.stopping.set()
    monitor._run()
    assert monitor.state(SERVICE) == known


@pytest.mark.parametrize("value,seconds", [("0", 0), ("5", 5), ("60", 60)])
def test_the_pause_can_be_set(monkeypatch, value, seconds):
    monkeypatch.setenv("HEALTH_CHECK_SECONDS", value)
    assert configured_seconds() == seconds


@pytest.mark.parametrize("value", ["1", "-5", "86400", "often"])
def test_an_odd_pause_is_refused(monkeypatch, value):
    monkeypatch.setenv("HEALTH_CHECK_SECONDS", value)
    with pytest.raises((RuntimeError, ValueError)):
        configured_seconds()


@pytest.fixture
def running_service():
    """A real little web server on this machine."""
    answer = {"status": "ready", "generation": 1}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(answer).encode()
            self.send_response(200 if self.path == "/health/ready" else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield answer, server.server_address[1]
    server.shutdown()


@pytest.mark.integration
def test_the_api_adds_the_answer_and_the_catalog_stays_as_it_is(
    catalog_settings, verifier, headers, token, running_service
):
    answer, port = running_service
    with TestClient(create_app(catalog_settings, verifier)) as client:
        body = {"team": "demo-team", "name": "health-" + uuid4().hex[:8]}
        accepted = client.post("/v1/services", json=body, headers=headers).json()
        service = accepted["service_id"]
        assert client.get(f"/v1/services/{service}", headers=headers).json()["health_check"] is None
    with psycopg.connect(catalog_settings.conninfo("owner")) as c:
        c.execute("UPDATE catalog.operations SET state='running' WHERE id=%s", (accepted["operation_id"],))
        c.execute(
            "UPDATE catalog.operations SET state='succeeded',execution_step='complete',"
            "finished_at=clock_timestamp(),result=%s WHERE id=%s",
            (Jsonb({"endpoint": f"http://127.0.0.1:{port}/health/ready"}), accepted["operation_id"]),
        )
        before = c.execute("SELECT to_jsonb(s) FROM catalog.services s WHERE id=%s", (service,)).fetchone()
    answer["service_id"] = service
    with TestClient(create_app(catalog_settings, verifier)) as client:
        pool = client.app.state.monitor.pool
        client.app.state.monitor.round()
        found = client.get(f"/v1/services/{service}", headers=headers).json()["health_check"]
        assert found["status"] == "healthy" and found["generation"] == 1
        listed = client.get("/v1/services?limit=100", headers=headers).json()
        assert next(s for s in listed if s["id"] == service)["health_check"] == found
        # Another team cannot see the service, so it cannot see its health either.
        outsider = {"Authorization": f"Bearer {token(sub='3dc8fd79-3502-447e-9d8b-931bf6eceb63')}"}
        assert client.get(f"/v1/services/{service}", headers=outsider).status_code == 404
        assert not pool.closed
    with psycopg.connect(catalog_settings.conninfo("owner")) as c:
        assert (
            c.execute("SELECT to_jsonb(s) FROM catalog.services s WHERE id=%s", (service,)).fetchone()
            == before
        )


@pytest.mark.integration
def test_the_list_names_the_current_request_of_every_service(client, headers):
    body = {"team": "demo-team", "name": "listed-" + uuid4().hex[:8]}
    accepted = client.post("/v1/services", json=body, headers=headers).json()
    listed = client.get("/v1/services?limit=100", headers=headers).json()
    row = next(s for s in listed if s["id"] == accepted["service_id"])
    assert row["operation_id"] == accepted["operation_id"] and row["operation_kind"] == "create"
    assert (row["operation_state"], row["operation_delivery"]) == ("accepted", "pending")
    assert row["operation_accepted_at"] and row["operation_finished_at"] is None
