import json
import time
from uuid import uuid4

import httpx
import pytest
from typer.testing import CliRunner

from platform_cli import main


def test_retry_identity_remains_visible_after_lost_response(monkeypatch, tmp_path):
    monkeypatch.setenv("IDP_TOKEN_FILE", str(tmp_path / "session.json"))
    main.save_session(
        {"access_token": "test-access-token", "api_url": main.api_url(), "expires_at": time.time() + 60}
    )
    original = httpx.Client

    def offline(request):
        raise httpx.ConnectError("controlled disconnection")

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(offline), **kwargs)
    )
    result = CliRunner().invoke(
        main.app, ["create", "sample", "--team", "demo-team", "--request-key", "retry-the-same-key"]
    )
    assert result.exit_code == 1
    assert "retry-the-same-key" in result.output
    assert "test-access-token" not in result.output


def test_private_session_and_api_binding(monkeypatch, tmp_path):
    path = tmp_path / "session.json"
    monkeypatch.setenv("IDP_TOKEN_FILE", str(path))
    main.save_session(
        {"access_token": "test-token", "api_url": main.api_url(), "expires_at": time.time() + 60}
    )
    assert path.stat().st_mode & 0o077 == 0
    monkeypatch.setenv("IDP_API_URL", "https://another-api.example")
    with pytest.raises(ValueError, match="this API address"):
        main.access_token()
    path.chmod(0o644)
    with pytest.raises(ValueError, match="private"):
        main.access_token()


def test_device_login_respects_pending_and_slow_down(monkeypatch):
    issuer = "https://identity.example/realms/idp"
    polls, sleeps = [], []

    def respond(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": issuer,
                    "device_authorization_endpoint": issuer + "/device",
                    "token_endpoint": issuer + "/token",
                },
            )
        if request.url.path.endswith("device"):
            return httpx.Response(
                200,
                json={
                    "device_code": "private-device-code",
                    "user_code": "ABCD",
                    "verification_uri": issuer + "/verify",
                    "expires_in": 60,
                    "interval": 1,
                },
            )
        polls.append(request)
        if len(polls) == 1:
            return httpx.Response(400, json={"error": "authorization_pending"})
        if len(polls) == 2:
            return httpx.Response(400, json={"error": "slow_down"})
        return httpx.Response(
            200, json={"access_token": "test-token", "token_type": "Bearer", "expires_in": 300}
        )

    monkeypatch.setattr(main.time, "sleep", sleeps.append)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        tokens = main.device_login(client, issuer, "platform-cli", lambda *args: None)
    assert tokens["access_token"] == "test-token"
    assert sleeps == [1, 1, 6]


def test_login_does_not_follow_foreign_discovery_endpoints():
    issuer = "https://identity.example/realms/idp"
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "issuer": issuer,
                    "device_authorization_endpoint": "https://untrusted.example/device",
                    "token_endpoint": issuer + "/token",
                },
            )
        )
    ) as client:
        with pytest.raises(ValueError, match="configured issuer host"):
            main.device_login(client, issuer, "platform-cli", lambda *args: None)


@pytest.mark.parametrize("error", ["access_denied", "expired_token"])
def test_device_login_rejection_is_not_saved(monkeypatch, error):
    issuer = "https://identity.example/realms/idp"

    def respond(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": issuer,
                    "device_authorization_endpoint": issuer + "/device",
                    "token_endpoint": issuer + "/token",
                },
            )
        if request.url.path.endswith("device"):
            return httpx.Response(
                200,
                json={
                    "device_code": "private-code",
                    "user_code": "ABCD",
                    "verification_uri": issuer + "/verify",
                    "expires_in": 60,
                    "interval": 1,
                },
            )
        return httpx.Response(400, json={"error": error})

    monkeypatch.setattr(main.time, "sleep", lambda _: None)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ValueError, match="declined or expired"):
            main.device_login(client, issuer, "platform-cli", lambda *args: None)


def test_device_poll_timeout_backs_off(monkeypatch):
    issuer = "https://identity.example/realms/idp"
    polls, sleeps = [], []

    def respond(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": issuer,
                    "device_authorization_endpoint": issuer + "/device",
                    "token_endpoint": issuer + "/token",
                },
            )
        if request.url.path.endswith("device"):
            return httpx.Response(
                200,
                json={
                    "device_code": "private-code",
                    "user_code": "ABCD",
                    "verification_uri": issuer + "/verify",
                    "expires_in": 60,
                    "interval": 1,
                },
            )
        polls.append(request)
        if len(polls) == 1:
            raise httpx.ReadTimeout("controlled timeout")
        return httpx.Response(
            200, json={"token_type": "Bearer", "access_token": "test-token", "expires_in": 300}
        )

    monkeypatch.setattr(main.time, "sleep", sleeps.append)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        main.device_login(client, issuer, "platform-cli", lambda *args: None)
    assert sleeps == [1, 2]


def test_follow_timeout_does_not_report_success_or_cancel(monkeypatch):
    monkeypatch.setattr(main, "request", lambda *args: {"state": "accepted"})
    monkeypatch.setattr(main.time, "sleep", lambda _: None)
    values = iter([0, 0, 2])
    monkeypatch.setattr(main.time, "monotonic", lambda: next(values))
    result = CliRunner().invoke(
        main.app, ["follow", "937fc735-a8d1-4f66-9b24-f1f353349d55", "--timeout", "1"]
    )
    assert result.exit_code == 2
    assert "not cancelled" in result.output


def test_follow_displays_progress_changes_within_running_state(monkeypatch):
    observations = iter(
        [
            {"state": "running", "execution_step": "preparing"},
            {"state": "running", "execution_step": "waiting_deployment"},
            {"state": "succeeded", "execution_step": "complete"},
        ]
    )
    monkeypatch.setattr(main, "request", lambda *args: next(observations))
    monkeypatch.setattr(main.time, "sleep", lambda _: None)
    monkeypatch.setattr(main.time, "monotonic", lambda: 0)
    result = CliRunner().invoke(main.app, ["follow", "937fc735-a8d1-4f66-9b24-f1f353349d55"])
    assert result.exit_code == 0
    assert "preparing" in result.output
    assert "waiting_deployment" in result.output
    assert "complete" in result.output


def test_expired_session_requires_login(monkeypatch, tmp_path):
    monkeypatch.setenv("IDP_TOKEN_FILE", str(tmp_path / "session.json"))
    main.save_session({"access_token": "expired-test-token", "api_url": main.api_url(), "expires_at": 0})
    result = CliRunner().invoke(main.app, ["list"])
    assert result.exit_code == 1
    assert "expired" in result.output.lower()
    assert "expired-test-token" not in result.output


@pytest.mark.parametrize(
    "command,commit", [("release", ["--source-commit", "a" * 40]), ("release", []), ("delete", [])]
)
def test_lifecycle_command_preserves_key_after_lost_response(monkeypatch, tmp_path, command, commit):
    monkeypatch.setenv("IDP_TOKEN_FILE", str(tmp_path / "session.json"))
    main.save_session(
        {"access_token": "test-access-token", "api_url": main.api_url(), "expires_at": time.time() + 60}
    )
    original = httpx.Client
    seen = []

    def offline(request):
        seen.append(request)
        raise httpx.ReadTimeout("controlled lost response")

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(offline), **kwargs)
    )
    args = [
        command,
        "937fc735-a8d1-4f66-9b24-f1f353349d55",
        "--expected-generation",
        "3",
        "--request-key",
        "keep-this-change-key",
    ]
    if command == "release":
        args += commit
    result = CliRunner().invoke(main.app, args)
    assert result.exit_code == 1 and "keep-this-change-key" in result.output
    assert "test-access-token" not in result.output
    assert seen[0].headers["Idempotency-Key"] == "keep-this-change-key"
    if command == "delete":
        assert seen[0].method == "DELETE" and seen[0].url.params["expected_generation"] == "3"
    else:
        assert seen[0].method == "POST" and b'"expected_generation":3' in seen[0].content
        # Without a commit, the newest checked version is released.
        assert (b"source_commit" in seen[0].content) == bool(commit)


def test_create_sends_the_template_and_its_settings_in_their_own_types(monkeypatch):
    sent = []

    def accept(method, path, **kwargs):
        sent.append((method, path, kwargs.get("json")))
        return {"service_id": "s"}

    monkeypatch.setattr(main, "request", accept)
    command = ["create", "build", "--team", "demo-team"]
    runner = CliRunner()
    machine = ["--template", "virtual-machine", "--set", "size=t4g.small", "--set", "disk_gb=50"]
    assert runner.invoke(main.app, command + machine).exit_code == 0
    bucket = ["--template", "storage-bucket", "--set", "keep_versions=false"]
    assert runner.invoke(main.app, command + bucket).exit_code == 0
    # Without a template the request keeps the form that every version of the API accepts.
    assert runner.invoke(main.app, command).exit_code == 0
    base = {"name": "build", "team": "demo-team"}
    assert [body for _, _, body in sent] == [
        base | {"template": "virtual-machine", "inputs": {"size": "t4g.small", "disk_gb": 50}},
        base | {"template": "storage-bucket", "inputs": {"keep_versions": False}},
        base,
    ]
    for broken in ("disk_gb", "=50", "disk_gb="):
        assert runner.invoke(main.app, command + ["--set", broken]).exit_code == 2
    assert len(sent) == 3


def test_an_app_gets_a_database_or_none_but_never_by_accident(monkeypatch):
    sent = []

    def accept(method, path, **kwargs):
        sent.append((method, path, kwargs["json"]))
        return {"service_id": "s"}

    monkeypatch.setattr(main, "request", accept)
    app, database, runner = str(uuid4()), str(uuid4()), CliRunner()
    command = ["use-database", app, "--expected-generation", "3"]
    assert runner.invoke(main.app, command + ["--database", database]).exit_code == 0
    assert runner.invoke(main.app, command + ["--none"]).exit_code == 0
    path = f"/v1/services/{app}/database"
    assert sent == [
        ("PUT", path, {"expected_generation": 3, "database": database}),
        ("PUT", path, {"expected_generation": 3, "database": None}),
    ]
    for unclear in ([], ["--none", "--database", database]):
        assert runner.invoke(main.app, command + unclear).exit_code == 2
    create = ["create", "shop", "--team", "demo-team", "--template", "own-app", "--database", database]
    assert runner.invoke(main.app, create).exit_code == 0
    assert sent[2:] == [
        (
            "POST",
            "/v1/services",
            {"name": "shop", "team": "demo-team", "template": "own-app", "database": database},
        )
    ]


def test_the_costs_come_as_the_api_tells_them(monkeypatch):
    answer = {"as_of": "2026-12-27T12:00:00+00:00", "items": [{"name": "orders", "monthly": 13.98}]}
    sent = []
    monkeypatch.setattr(main, "request", lambda *asked: sent.append(asked) or answer)
    result = CliRunner().invoke(main.app, ["spending"])
    assert result.exit_code == 0 and json.loads(result.output) == answer
    assert sent == [("GET", "/v1/spending")]


def test_the_archive_is_a_list_of_its_own(monkeypatch):
    sent = []
    monkeypatch.setattr(
        main, "request", lambda method, path, **more: sent.append((method, path, more)) or {"moved": 2}
    )
    runner, one, two = CliRunner(), str(uuid4()), str(uuid4())
    for command in (["list"], ["list", "--archived"], ["archive", one, two], ["archive", one, "--back"]):
        assert runner.invoke(main.app, command).exit_code == 0
    page = {"limit": 50, "offset": 0}
    assert sent == [
        ("GET", "/v1/services", {"params": page}),
        ("GET", "/v1/services", {"params": page | {"archived": True}}),
        ("PUT", "/v1/archive", {"json": {"services": [one, two], "archived": True}}),
        ("PUT", "/v1/archive", {"json": {"services": [one], "archived": False}}),
    ]
    assert runner.invoke(main.app, ["archive"]).exit_code == 2
