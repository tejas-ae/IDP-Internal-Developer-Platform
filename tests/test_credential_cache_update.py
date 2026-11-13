# ruff: noqa: F811
"""Real SDK configuration and simulated HTTP; no AWS requests."""

import importlib.util
import json
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import pytest
from botocore.exceptions import ReadTimeoutError
from botocore.stub import Stubber
from test_writer_connections import files, setup  # noqa: F401

from platform_core.credential_cache_update import dispatch_cache_update_once
from platform_core.runner_contract import Rejected
from platform_core.writer_connections import RetainedAwsIdentity


@pytest.fixture
def update(setup, tmp_path):
    identity = RetainedAwsIdentity(setup["selection"])
    client = identity.addon_update_client()
    folder = tmp_path / "cache"
    folder.mkdir(mode=0o700)
    request = {
        "clusterName": "idp-development",
        "addonName": "eks-pod-identity-agent",
        "addonVersion": "v1.3.10-eksbuild.3",
        "configurationValues": '{"agent":{"additionalArgs":{"--max-cache-size":"0"}}}',
        "resolveConflicts": "PRESERVE",
        "clientRequestToken": "offline-new-window-only",
    }
    yield identity, client, request, folder / "request.json"
    client.close()


def test_longer_wait_is_only_on_the_dedicated_update_client(update):
    identity, client, _, _ = update
    with closing(identity.client("eks")) as reader:
        assert reader.meta.config.read_timeout == 5
        assert client.meta.config.read_timeout == 30
        for connection in (reader, client):
            assert connection.meta.config.retries["total_max_attempts"] == 1
            assert connection.meta.config.connect_timeout == 3
            assert connection.meta.endpoint_url == "https://eks.us-east-1.amazonaws.com"
            assert connection.meta.config.proxies == {}


@pytest.mark.parametrize("restore", [False, True])
def test_reply_is_retained_but_not_marked_ready_and_cannot_be_sent_twice(update, restore):
    identity, client, request, path = update
    if restore:
        request.update(configurationValues="{}", resolveConflicts="OVERWRITE")
    with Stubber(client) as stub:
        stub.add_response("update_addon", {"update": {"id": "offline-update-id"}}, request)
        assert (
            dispatch_cache_update_once(client, request, path, identity.current)["id"] == "offline-update-id"
        )
        stub.assert_no_pending_responses()
    saved = path.read_bytes()
    record = json.loads(saved)
    assert record["state"] == "returned" and record["send_claimed"] is True
    assert record["automatic_retry"] is False and "ready" not in record and "verified" not in record
    with pytest.raises(FileExistsError):
        dispatch_cache_update_once(client, request, path, identity.current)
    assert path.read_bytes() == saved


def test_lost_http_reply_preserves_unknown_result_and_one_sdk_send(update, monkeypatch):
    identity, client, request, path = update
    sends = []

    def lose_reply(http_request):
        sends.append(http_request)
        assert json.loads(path.read_text())["state"] == "send_claimed"
        raise ReadTimeoutError(endpoint_url="private-network-error-with-secret")

    monkeypatch.setattr(client._endpoint.http_session, "send", lose_reply)
    with pytest.raises(Rejected, match="^cache_update_response_unknown_requires_review$") as error:
        dispatch_cache_update_once(client, request, path, identity.current)
    assert len(sends) == 1 and error.value.__suppress_context__
    record = json.loads(path.read_text())
    assert record["state"] == "response_unknown" and record["error_category"] == "transport_error"
    assert "update_id" not in record and "secret" not in path.read_text()
    saved = path.read_bytes()
    with pytest.raises(FileExistsError):
        dispatch_cache_update_once(client, request, path, identity.current)
    assert len(sends) == 1 and path.read_bytes() == saved


@pytest.mark.parametrize("failure_at", [1, 2])
def test_guard_drift_never_sends_and_keeps_any_claim(update, monkeypatch, failure_at):
    _, client, request, path = update
    calls = []
    monkeypatch.setattr(client, "update_addon", lambda **kw: calls.append(kw))
    guards = []

    def guard():
        guards.append(True)
        if len(guards) == failure_at:
            raise Rejected("offline-scope-drift")

    with pytest.raises(Rejected, match="offline-scope-drift"):
        dispatch_cache_update_once(client, request, path, guard)
    assert calls == []
    if failure_at == 1:
        assert not path.exists()
    else:
        record = json.loads(path.read_text())
        assert record["send_claimed"] is False and record["state"] == "claimed"


@pytest.mark.parametrize("fault", ["cluster", "addon", "version", "configuration", "conflicts", "extra"])
def test_foreign_or_expanded_request_refuses_before_claim(update, monkeypatch, fault):
    identity, client, original, path = update
    request = deepcopy(original)
    keys = {
        "cluster": "clusterName",
        "addon": "addonName",
        "version": "addonVersion",
        "configuration": "configurationValues",
        "conflicts": "resolveConflicts",
    }
    if fault == "extra":
        request["serviceAccountRoleArn"] = "unreviewed-role"
    else:
        request[keys[fault]] = "{}" if fault == "configuration" else "foreign"
    calls = []
    monkeypatch.setattr(client, "update_addon", lambda **kw: calls.append(kw))
    with pytest.raises(Rejected):
        dispatch_cache_update_once(client, request, path, identity.current)
    assert not path.exists() and not calls


def test_ordinary_short_wait_client_cannot_send_through_update_boundary(update):
    identity, _, request, path = update
    with (
        closing(identity.client("eks")) as client,
        pytest.raises(Rejected, match="cache_update_client_bounds"),
    ):
        dispatch_cache_update_once(client, request, path, identity.current)
    assert not path.exists()


@pytest.mark.parametrize("fault", ["verification", "proxy", "retries"])
def test_changed_transport_refuses_before_claim(update, fault):
    identity, client, request, path = update
    if fault == "verification":
        client._endpoint.http_session._verify = False
    elif fault == "proxy":
        client.meta.config.proxies["https"] = "http://127.0.0.1:9"
    else:
        client.meta.config.retries["total_max_attempts"] = 2
    with pytest.raises(Rejected, match="cache_update_client_bounds"):
        dispatch_cache_update_once(client, request, path, identity.current)
    assert not path.exists()


def test_guard_cannot_enable_sdk_retries_before_send(update, monkeypatch):
    _, client, request, path = update
    sends = []
    monkeypatch.setattr(client, "update_addon", lambda **kw: sends.append(kw))

    def guard():
        client.meta.config.retries["total_max_attempts"] = 2

    with pytest.raises(Rejected, match="cache_update_client_bounds"):
        dispatch_cache_update_once(client, request, path, guard)
    assert not sends and json.loads(path.read_text())["send_claimed"] is False


@pytest.mark.parametrize("reply", [{}, {"update": {}}, {"update": {"id": "private\nresponse"}}])
def test_invalid_reply_remains_unknown_and_never_reusable(update, monkeypatch, reply):
    identity, client, request, path = update
    calls = []

    def send(**kw):
        calls.append(kw)
        return reply

    monkeypatch.setattr(client, "update_addon", send)
    with pytest.raises(Rejected, match="cache_update_response_unknown_requires_review"):
        dispatch_cache_update_once(client, request, path, identity.current)
    record = json.loads(path.read_text())
    assert (
        len(calls) == 1
        and record["state"] == "response_unknown"
        and record["error_category"] == "invalid_response"
    )
    assert "update_id" not in record and "private" not in path.read_text()


def test_request_mutation_during_guard_cannot_send(update, monkeypatch):
    _, client, request, path = update
    calls = []
    monkeypatch.setattr(client, "update_addon", lambda **kw: calls.append(kw))

    def guard():
        request["clientRequestToken"] = "changed-token"

    with pytest.raises(Rejected, match="cache_update_request_changed"):
        dispatch_cache_update_once(client, request, path, guard)
    assert not calls and json.loads(path.read_text())["send_claimed"] is False


@pytest.mark.parametrize("lost", [False, True])
def test_new_cache_driver_uses_dedicated_client_and_closes_it(update, monkeypatch, lost):
    identity, client, request, path = update
    monkeypatch.setenv("IDP_WRITER_LEDGER", str(path.parent))
    monkeypatch.setenv("IDP_RETAINED_RUNTIME", str(path.parent))
    monkeypatch.setenv("IDP_CACHE_WINDOW", "writer-offline-test")
    source = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/bounded-cache-window.py"
    )
    spec = importlib.util.spec_from_file_location("bounded_cache_test", source)
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    driver.FOLDER = path.parent
    closed = []
    monkeypatch.setattr(identity, "addon_update_client", lambda: client)
    monkeypatch.setattr(client, "close", lambda: closed.append(True))

    def send(**kw):
        assert kw == request and client.meta.config.read_timeout == 30
        if lost:
            raise ReadTimeoutError(endpoint_url="private-unreturned-response")
        return {"update": {"id": "driver-update-id"}}

    monkeypatch.setattr(client, "update_addon", send)
    if lost:
        with pytest.raises(Rejected, match="cache_update_response_unknown_requires_review"):
            driver.send_update(identity, request, "apply")
    else:
        assert driver.send_update(identity, request, "apply")["id"] == "driver-update-id"
    assert closed == [True]
    saved = json.loads((path.parent / "apply-request.json").read_text())
    assert saved["state"] == ("response_unknown" if lost else "returned")


@pytest.mark.parametrize("flag", ["-O", "-OO"])
def test_new_driver_refuses_optimized_mode_before_reading_window_inputs(flag):
    source = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/bounded-cache-window.py"
    )
    reply = subprocess.run([sys.executable, flag, str(source), "apply"], env={}, capture_output=True)
    assert reply.returncode != 0 and b"cache_window_requires_assertion_checks" in reply.stderr
