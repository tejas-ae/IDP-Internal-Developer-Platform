"""External routing observations must reject private destinations and false health."""

import httpx
import pytest

from scripts import public_routing_fixture as routing

EXPECTED = {
    "service_id": "f4f61d41-83c1-4a7f-a332-28bf685b0797",
    "generation": 1,
    "version": "build-0123456789ab",
}
HOST = "idp-public-test.us-east-1.elb.amazonaws.com"


@pytest.mark.parametrize(
    "hostname", ["127.0.0.1", "idp-public-test.example.invalid", "example.us-east-1.elb.amazonaws.com"]
)
def test_external_probe_cannot_target_an_arbitrary_hostname(hostname):
    with pytest.raises(RuntimeError, match="hostname"):
        routing.public_url(hostname)


@pytest.mark.parametrize("ip", ["10.42.0.10", "169.254.169.254", "127.0.0.1"])
def test_aws_hostname_must_resolve_to_public_addresses(monkeypatch, ip):
    monkeypatch.setattr(routing.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, (ip, 80))])
    with pytest.raises(RuntimeError, match="public_addresses"):
        routing.public_url(HOST)


@pytest.mark.parametrize("fault", [None, "unavailable", "wrong_generation", "redirect"])
def test_http_observation_requires_both_exact_responses(monkeypatch, fault):
    real = httpx.Client
    options = []

    def handler(request):
        if fault == "redirect":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})
        if fault == "unavailable":
            return httpx.Response(503, text="unavailable")
        if request.url.path == "/health/ready":
            return httpx.Response(
                200, json={k: EXPECTED[k] for k in ["service_id", "generation"]} | {"status": "ready"}
            )
        return httpx.Response(200, json=EXPECTED | ({"generation": 2} if fault else {}))

    def client(**kwargs):
        options.append(kwargs)
        return real(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(routing.httpx, "Client", client)
    assert routing.verified_response("http://" + HOST, EXPECTED) is (fault is None)
    assert options == [{"timeout": 4, "trust_env": False, "follow_redirects": False}]


def test_binding_delete_sends_uid_precondition_as_request_body(monkeypatch):
    value = {"kind": "TargetGroupBinding", "metadata": {"name": "owned", "namespace": "idp-apps"}}
    calls = []
    observations = iter([value | {"metadata": value["metadata"] | {"uid": "original-uid"}}, None])
    monkeypatch.setattr(routing, "get", lambda *a: next(observations))
    monkeypatch.setattr(routing, "ensure_owned", lambda v: None)
    monkeypatch.setattr(routing, "kube", lambda args, **kwargs: calls.append((args, kwargs)))
    routing.delete_owned(value)
    assert calls[0][0][:4] == ["delete", "-f", "-", "--raw"]
    assert calls[0][1]["value"]["preconditions"] == {"uid": "original-uid"}


def test_cleanup_fence_precedes_any_external_action(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(routing.__file__).parent))
    from scripts import publisher_check

    with pytest.raises(RuntimeError, match="original_public_route"):
        publisher_check.cleanup({"public_routing_active": True})


def test_withdrawal_waits_for_data_plane_and_does_not_accept_network_error(monkeypatch):
    real = httpx.Client
    observed = iter([httpx.ConnectError("not yet observable"), 200, 503])
    waits = []

    def handler(request):
        status = next(observed)
        if isinstance(status, Exception):
            raise status
        return httpx.Response(status)

    monkeypatch.setattr(
        routing.httpx, "Client", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs)
    )
    monkeypatch.setattr(routing.time, "sleep", lambda seconds: waits.append(seconds))
    assert routing.wait_unavailable("http://" + HOST)
    assert waits == [1, 1]


@pytest.mark.parametrize(
    "code,message,expected",
    [
        (1, "Error from server (Forbidden)", True),
        (1, "failed to create service: services is forbidden", True),
        (1, "connection refused", False),
        (0, "forbidden", False),
    ],
)
def test_permission_denial_accepts_actual_cli_casing_only_with_failure(code, message, expected):
    from subprocess import CompletedProcess

    assert routing.forbidden(CompletedProcess([], code, stdout="", stderr=message)) is expected


def test_target_withdrawal_retains_states_until_empty(monkeypatch):
    responses = iter([[{"TargetHealth": {"State": "draining"}}], []])
    waits = []
    monkeypatch.setattr(routing, "target_health", lambda arn: next(responses))
    monkeypatch.setattr(routing.time, "sleep", lambda seconds: waits.append(seconds))
    observation = {}
    assert routing.wait_empty("owned-group", observation)
    assert [r["states"] for r in observation["samples"]] == [["draining"], []]
    assert waits == [1]


def test_unhealthy_target_is_not_target_absence(monkeypatch):
    clock = iter([0, 0, 1])
    monkeypatch.setattr(routing.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(routing.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(routing, "target_health", lambda arn: [{"TargetHealth": {"State": "unhealthy"}}])
    observation = {}
    assert not routing.wait_empty("owned-group", observation, timeout=1)
    assert observation["samples"][0]["states"] == ["unhealthy"]
