"""Offline signature parity using dummy keys, never an AWS request."""

import base64
import hashlib
import json
from datetime import datetime
from urllib.parse import parse_qsl, urlsplit

import pytest
from botocore.credentials import ReadOnlyCredentials

from platform_core.runner_contract import Rejected
from platform_core.writer_token_signing import local_operator_credential


def test_matches_independently_generated_aws_cli_signature(monkeypatch):
    # Captured with the installed AWS CLI using these dummy static keys.
    # Hash covers every URL query field, including the complete signature.
    monkeypatch.setattr("botocore.auth.get_current_datetime", lambda: datetime(2026, 11, 5, 3, 0, 56))
    value = local_operator_credential(ReadOnlyCredentials("AKIA" + "A" * 16, "b" * 40, None))
    token = value["status"]["token"]
    raw = base64.urlsafe_b64decode(token[11:] + "=" * (-len(token[11:]) % 4)).decode()
    url = urlsplit(raw)
    query = dict(parse_qsl(url.query))
    assert url.scheme == "https" and url.netloc == "sts.us-east-1.amazonaws.com"
    assert url.path == "/" and not url.fragment
    assert (
        hashlib.sha256(json.dumps(query, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        == "ffb31a943e993d3fa931a5be1d0f4ec9c4e8ccbfa2ebdc131378782787605613"
    )
    assert query["X-Amz-SignedHeaders"] == "host;x-k8s-aws-id"
    assert query["X-Amz-Expires"] == "60"


@pytest.mark.parametrize(
    "credentials",
    [
        None,
        {},
        ReadOnlyCredentials("", "secret", None),
        ReadOnlyCredentials("key", "", None),
        ReadOnlyCredentials("key", "secret", "session"),
    ],
)
def test_requires_explicit_static_frozen_credentials(credentials):
    with pytest.raises(Rejected):
        local_operator_credential(credentials)
