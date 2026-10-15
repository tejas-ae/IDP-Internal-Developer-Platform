"""Verify GitHub's signed identity; retain only selected claims, never the token."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
import jwt

from platform_core.ci_contract import identity_receipt

ROOT = Path(__file__).resolve().parents[1]


def verified_identity(contract):
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or not (parsed.hostname or "").endswith(".actions.githubusercontent.com")
        or parsed.username
        or parsed.password
        or parsed.fragment
        or parsed.port not in (None, 443)
    ):
        raise RuntimeError("unexpected_github_token_endpoint")
    with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
        response = client.get(
            url,
            params={"audience": contract["audience"]},
            headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]},
        )
        if response.status_code != 200:
            raise RuntimeError("github_token_request_failed_no_response_logged")
        token = response.json()["value"]
    keys = jwt.PyJWKClient(contract["issuer"] + "/.well-known/jwks")
    key = keys.get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        key.key,
        algorithms=["RS256"],
        audience=contract["audience"],
        issuer=contract["issuer"],
        options={"require": ["exp", "iat", "nbf", "sub"]},
        leeway=5,
    )
    receipt = identity_receipt(
        claims,
        contract,
        os.environ["GITHUB_SHA"],
        os.environ["GITHUB_RUN_ID"],
        os.environ["GITHUB_RUN_ATTEMPT"],
    )
    return token, receipt


def check():
    contract = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    token, receipt = verified_identity(contract)
    del token
    names = ["deploy/ci/trust.json", "scripts/github_identity_check.py", "src/platform_core/ci_contract.py"]
    report = {
        "classification": "Actual GitHub OIDC signature and execution identity verification; no AWS role assumed",
        "source_commit": os.environ["GITHUB_SHA"],
        "input_checksums": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names},
        "observed_at": datetime.now(UTC).isoformat(),
        "selected_claims": receipt,
        "signature_issuer_audience_and_time_verified": True,
        "aws_role_assumed": False,
        "raw_token_stored": False,
        "success": True,
    }
    destination = ROOT / ".local/ci/github-identity.json"
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        check()
    except Exception:
        raise SystemExit(
            "GitHub identity verification failed; token and raw responses were not logged"
        ) from None
