import json
import os
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from psycopg import sql

# Tests that want the automatic check bring their own. No other test may ask an address from its data.
os.environ["HEALTH_CHECK_SECONDS"] = "0"

from platform_api.app import create_app
from platform_api.auth import TokenVerifier
from platform_core.admin import initialize, seed_local
from platform_core.config import Settings


def pytest_addoption(parser):
    parser.addoption("--part", default="1/1", help="N/M: every Mth test, beginning with the Nth")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    """Several machines share the tests. Neighbours are often equally slow, so they go to different ones."""
    part, parts = map(int, config.getoption("--part").split("/"))
    mine = items[part - 1 :: parts]
    if len(mine) != len(items):
        config.hook.pytest_deselected(items=[item for i, item in enumerate(items) if i % parts != part - 1])
        items[:] = mine


ROOT = Path(__file__).resolve().parents[1]
DEVELOPER = "a7912dd0-4c7d-4261-b61a-d31d737eb29d"
OUTSIDER = "3dc8fd79-3502-447e-9d8b-931bf6eceb63"
READER = "280b7669-83c4-440d-8daa-c3f88f3f6f99"


@pytest.fixture(scope="session")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def settings():
    return Settings.load(ROOT)


@pytest.fixture
def verifier(settings, signing_key):
    verifier = TokenVerifier(settings)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    public.update(kid="local-test-key", alg="RS256", use="sig")
    verifier.keys.fetch_data = lambda: {"keys": [public]}
    return verifier


@pytest.fixture
def token(settings, signing_key):
    def sign(**changes):
        now = int(time.time())
        claims = {
            "iss": settings.issuer,
            "sub": DEVELOPER,
            "aud": settings.audience,
            "iat": now,
            "exp": now + 300,
            "typ": "Bearer",
            "azp": settings.client_id,
            "scope": "platform:read platform:write",
        }
        claims.update(changes)
        claims = {key: value for key, value in claims.items() if value is not None}
        return jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "local-test-key"})

    return sign


@pytest.fixture(scope="session")
def catalog_settings():
    base = Settings.load(ROOT)
    name = "idp_test_" + uuid4().hex
    with psycopg.connect(base.conninfo("admin"), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    settings = replace(base, database=name)
    try:
        initialize(settings)
        seed_local(settings)
        yield settings
    finally:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def client(catalog_settings, verifier):
    # No test asks GitHub. A repository without a Dockerfile has "empty" in its name here.
    answer = httpx.MockTransport(lambda request: httpx.Response(404 if "empty" in str(request.url) else 200))
    github = httpx.Client(transport=answer)
    with TestClient(create_app(catalog_settings, verifier, github=github)) as client:
        yield client


@pytest.fixture
def headers(token):
    return {"Authorization": f"Bearer {token()}", "Idempotency-Key": str(uuid4())}
