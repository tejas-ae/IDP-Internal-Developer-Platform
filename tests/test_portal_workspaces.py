"""Workspace isolation is exercised with disposable local catalogs."""

import hashlib
import json
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from conftest import OUTSIDER, READER
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_api.app import create_app
from platform_api.retained import RetainedBinding, RetainedCatalog, RetainedUnavailable
from platform_core.admin import initialize, seed_local
from platform_core.catalog import Catalog
from platform_core.config import CATALOG_REVISION


@pytest.fixture
def binding_files(settings, tmp_path):
    settings = replace(settings, root=tmp_path, database="platform_catalog")
    private = tmp_path / ".local"
    report = {
        "success": True,
        "target_revision": CATALOG_REVISION,
        "canonical_catalog": "idp_aws_release_012345abcdef",
        "source_commit": "a" * 40,
        "workers": {"cloud": {"running": True}, "release": {"running": True}},
    }

    def write(path, data):
        path = private / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return hashlib.sha256(path.read_bytes()).hexdigest()

    report_hash = write("receipt.json", report)
    selection_hash = write(
        "catalog-cutover/current.json",
        {
            "report": ".local/receipt.json",
            "report_sha256": report_hash,
            "source_commit": report["source_commit"],
            "workers": report["workers"],
        },
    )
    journal_hash = write(
        "cloud/aws-release-fixture.json",
        {
            "database": report["canonical_catalog"],
            "fixture": "012345abcdef",
            "generation": 2,
            "create_verified": True,
            "release_verified": True,
        },
    )
    binding = {
        "schema": 1,
        "database": report["canonical_catalog"],
        "database_oid": 123,
        "database_owner": "fixture-owner",
        "selection_sha256": selection_hash,
        "report_sha256": report_hash,
        "journal_sha256": journal_hash,
    }
    write("binding.json", binding)
    return settings, private / "binding.json"


def test_binding_pins_files_and_refuses_rebinding(binding_files):
    settings, path = binding_files
    binding = RetainedBinding.load(settings, str(path))
    binding.check()
    assert binding.settings.database == "idp_aws_release_012345abcdef"
    path.write_text(path.read_text() + "\n")
    with pytest.raises(RetainedUnavailable):
        binding.check()


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema", 2),
        ("database", "platform_catalog"),
        ("report_sha256", "0" * 64),
        ("selection_sha256", "0" * 64),
        ("journal_sha256", "0" * 64),
        ("database_oid", "123"),
    ],
)
def test_binding_refuses_invalid_selection(binding_files, field, value):
    settings, path = binding_files
    data = json.loads(path.read_text())
    data[field] = value
    path.write_text(json.dumps(data))
    with pytest.raises(RetainedUnavailable):
        RetainedBinding.load(settings, str(path))


def test_binding_cannot_reference_a_receipt_outside_private_directory(binding_files):
    settings, path = binding_files
    selection_path = settings.root / ".local/catalog-cutover/current.json"
    data = json.loads(selection_path.read_text())
    data["report"] = "../outside.json"
    selection_path.write_text(json.dumps(data))
    binding = json.loads(path.read_text())
    binding["selection_sha256"] = hashlib.sha256(selection_path.read_bytes()).hexdigest()
    path.write_text(json.dumps(binding))
    with pytest.raises(RetainedUnavailable):
        RetainedBinding.load(settings, str(path))


@pytest.fixture
def other_catalog(settings):
    name = "idp_test_" + uuid4().hex
    with psycopg.connect(settings.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    other = replace(settings, database=name)
    try:
        initialize(other)
        seed_local(other)
        with psycopg.connect(other.conninfo("owner")) as c:
            identity = c.execute(
                "SELECT oid,pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()"
            ).fetchone()
        yield RetainedBinding(other, (), *identity)
    finally:
        with psycopg.connect(settings.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.mark.integration
def test_retained_pool_rejects_writes_and_changed_identity(other_catalog):
    retained = RetainedCatalog(other_catalog)
    retained.pool.open()
    try:
        retained.pool.wait(timeout=10)
        retained.check()
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction), retained.pool.connection() as c:
            c.execute("DELETE FROM catalog.memberships WHERE false")
        retained.binding = replace(other_catalog, database_oid=0)
        with pytest.raises(RetainedUnavailable):
            retained.check()
    finally:
        retained.pool.close()


@pytest.mark.integration
def test_workspace_routes_isolate_catalogs_and_enforce_read_only(
    catalog_settings, other_catalog, verifier, headers, token, monkeypatch
):
    monkeypatch.setenv("PORTAL_AWS_BINDING", "test-only-binding")
    monkeypatch.setattr(RetainedBinding, "load", lambda *args: other_catalog)
    with TestClient(create_app(catalog_settings, verifier)) as client:
        local = client.post(
            "/v1/services", headers=headers, json={"name": "local-" + uuid4().hex[:12], "team": "demo-team"}
        ).json()
        # Create synthetic fixture rows directly in the disposable second catalog.
        with ConnectionPool(other_catalog.settings.conninfo(), kwargs={"row_factory": dict_row}) as pool:
            aws = Catalog(pool).create(
                catalog_settings.issuer,
                verifier.verify(token()).subject,
                str(uuid4()),
                {
                    "name": "aws-" + uuid4().hex[:12],
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        prefix = "/v1/workspaces/aws"
        assert client.get("/v1/workspaces", headers=headers).json() == [
            {"id": "local", "read_only": False},
            {"id": "aws", "read_only": True},
        ]
        assert client.get(prefix + "/services/" + local["service_id"], headers=headers).status_code == 404
        assert client.get("/v1/services/" + str(aws["service_id"]), headers=headers).status_code == 404
        paths = [
            "/teams",
            "/services",
            "/services/" + str(aws["service_id"]),
            "/services/" + str(aws["service_id"]) + "/operations",
            "/operations/" + str(aws["operation_id"]),
            "/operations/" + str(aws["operation_id"]) + "/evidence",
            "/operations/" + str(aws["operation_id"]) + "/events",
            "/operations/" + str(aws["operation_id"]) + "/artifacts",
        ]
        for path in paths:
            assert client.get(prefix + path, headers=headers).status_code == 200
            assert client.get(prefix + path).status_code == 401
            assert (
                client.get(
                    prefix + path, headers={"Authorization": "Bearer " + token(scope="platform:write")}
                ).status_code
                == 403
            )
        for path in paths[2:]:
            assert (
                client.get(
                    prefix + path, headers={"Authorization": "Bearer " + token(sub=READER)}
                ).status_code
                == 200
            )
            assert (
                client.get(
                    prefix + path, headers={"Authorization": "Bearer " + token(sub=OUTSIDER)}
                ).status_code
                == 404
            )
        for method in ["POST", "DELETE", "PATCH", "PUT"]:
            for path in ["/services", "/services/" + str(aws["service_id"])]:
                assert client.request(method, prefix + path, headers=headers, json={}).status_code == 405
        operation = client.get(prefix + paths[4], headers=headers).json()
        assert not {"result", "request", "issuer", "subject", "idempotency_key"} & operation.keys()
