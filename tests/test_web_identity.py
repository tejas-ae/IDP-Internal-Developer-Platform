from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest

from platform_core import web_identity as identity


@pytest.fixture
def respond(monkeypatch):
    original = httpx.Client

    def configure(status, body):
        requests = []

        def handle(request):
            requests.append(request)
            return httpx.Response(status, content=body)

        def client(**options):
            assert options == {"timeout": 30, "follow_redirects": False, "trust_env": False}
            return original(**options, transport=httpx.MockTransport(handle))

        monkeypatch.setattr(identity.httpx, "Client", client)
        return requests

    return configure


def result(expiry=None, credentials=True):
    expiry = expiry or (datetime.now(UTC) + timedelta(seconds=899)).isoformat()
    value = (
        f"<Credentials><AccessKeyId>fixture-access</AccessKeyId><SecretAccessKey>fixture-secret</SecretAccessKey><SessionToken>fixture-session</SessionToken><Expiration>{expiry}</Expiration></Credentials>"
        if credentials
        else ""
    )
    return f'<AssumeRoleWithWebIdentityResponse xmlns="{identity.NS[1:-1]}"><AssumeRoleWithWebIdentityResult>{value}</AssumeRoleWithWebIdentityResult></AssumeRoleWithWebIdentityResponse>'


def test_post_keeps_token_in_body_and_requests_short_regional_session(respond):
    requests = respond(200, result())
    credentials = identity.exchange_token("fixture-token", "fixture-role", "fixture-run")
    request = requests[0]
    assert str(request.url) == identity.ENDPOINT and request.method == "POST"
    assert "fixture-token" not in str(request.url) and "Authorization" not in request.headers
    assert parse_qs(request.content.decode()) == {
        "Action": ["AssumeRoleWithWebIdentity"],
        "Version": ["2011-06-15"],
        "RoleArn": ["fixture-role"],
        "RoleSessionName": ["fixture-run"],
        "WebIdentityToken": ["fixture-token"],
        "DurationSeconds": ["900"],
    }
    assert credentials["SessionToken"] == "fixture-session"


@pytest.mark.parametrize("code", ["AccessDenied", "InvalidIdentityToken", "ParamValidation"])
def test_only_service_error_code_is_exposed(respond, code):
    respond(
        403,
        f'<ErrorResponse xmlns="{identity.NS[1:-1]}"><Error><Code>{code}</Code><Message>fixture-private-message</Message></Error></ErrorResponse>',
    )
    with pytest.raises(identity.AwsFailure) as failure:
        identity.exchange_token("fixture-token", "fixture-role", "fixture-run")
    assert failure.value.code == code
    assert "fixture-private-message" not in str(failure.value)


@pytest.mark.parametrize(
    "status,body",
    [
        (302, "redirect"),
        (403, "not XML"),
        (403, "<ErrorResponse><Error><Code>AccessDenied</Code></Error></ErrorResponse>"),
        (200, "<!DOCTYPE fixture><body/>"),
        (200, "<body/>"),
        (200, result(credentials=False)),
        (200, result("2000-01-01T00:00:00Z")),
        (200, result((datetime.now(UTC) + timedelta(hours=1)).isoformat())),
    ],
    ids=[
        "redirect",
        "non-xml",
        "missing-namespace",
        "doctype",
        "unexpected-body",
        "missing-credentials",
        "expired",
        "outside-session-bound",
    ],
)
def test_invalid_response_is_not_permission_denial_or_credentials(respond, status, body):
    respond(status, body)
    with pytest.raises(RuntimeError) as failure:
        identity.exchange_token("fixture-token", "fixture-role", "fixture-run")
    assert not isinstance(failure.value, identity.AwsFailure)
    assert "fixture-token" not in str(failure.value)
