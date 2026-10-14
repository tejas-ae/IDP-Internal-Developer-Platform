import jwt
import pytest
from fastapi import HTTPException
from jwt.exceptions import PyJWKClientConnectionError

from platform_core.config import secure_url


def test_unknown_signing_key_is_rejected(verifier, settings, signing_key):
    value = jwt.encode({"iss": settings.issuer}, signing_key, algorithm="RS256", headers={"kid": "unknown"})
    with pytest.raises(HTTPException) as error:
        verifier.verify(value)
    assert error.value.status_code == 401


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": 1},
        {"exp": None},
        {"iat": None},
        {"iat": 9999999999},
        {"aud": "another-api"},
        {"iss": "https://another-issuer.example"},
        {"sub": None},
        {"sub": ""},
        {"typ": "ID"},
        {"azp": "other-client"},
        {"scope": None},
    ],
)
def test_untrusted_claims_rejected(verifier, token, changes):
    with pytest.raises(HTTPException) as error:
        verifier.verify(token(**changes))
    assert error.value.status_code == 401


def test_valid_token_and_scope(verifier, token):
    user = verifier.verify(token(scope="platform:read"))
    assert user.scopes == {"platform:read"}


def test_wrong_signature_and_algorithm_rejected(verifier, token, signing_key):
    forged = jwt.encode(
        {"sub": "forged"},
        "untrusted-test-secret-with-32-characters",
        algorithm="HS256",
        headers={"kid": "local-test-key"},
    )
    for value in (forged, token()[:-10] + "AAAAAAAAAA", "broken-token"):
        with pytest.raises(HTTPException) as error:
            verifier.verify(value)
        assert error.value.status_code == 401


def test_provider_outage_is_retriable(verifier, token):
    def offline():
        raise PyJWKClientConnectionError("offline")

    verifier.keys.fetch_data = offline
    with pytest.raises(HTTPException) as error:
        verifier.verify(token())
    assert error.value.status_code == 503


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example",
        "ftp://localhost",
        "https://user:password@example.test",
        "https://example.test?token=secret",
    ],
)
def test_credentials_need_secure_transport(url):
    with pytest.raises(ValueError):
        secure_url(url)
