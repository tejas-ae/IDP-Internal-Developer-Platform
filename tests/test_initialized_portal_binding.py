import hashlib
import json

import pytest

from platform_api.retained import RetainedBinding, RetainedUnavailable
from platform_core.config import CATALOG_REVISION, Settings


@pytest.fixture
def selection(tmp_path):
    settings = Settings(
        tmp_path, "127.0.0.1", 54321, "portal_local", "admin", "https://idp.test", "api", "cli"
    )
    private = tmp_path / ".local"
    cloud = private / "cloud"
    cloud.mkdir(parents=True)
    inputs = {"src/platform_core/admin.py": "a" * 64}
    records = {
        "catalog-initialization.json": {
            "success": True,
            "revision": CATALOG_REVISION,
            "fresh_database_only": True,
            "expected_physical_server_verified": True,
            "old_database_connected_or_modified": False,
            "runtime_role_logins_verified": 12,
            "counts": {"services": 0, "operations": 0},
            "source_hashes": inputs,
        },
        "catalog-initialization-selection.json": {
            "database": "platform_catalog",
            "physical_identity_sha256": "b" * 64,
            "source_hashes": inputs,
        },
        "context.json": {
            "account_id": "123456789012",
            "principal_arn": "arn:aws:iam::123456789012:user/operator",
            "region": "us-east-1",
        },
        "aws-release-fixture.json": {
            "database": "platform_catalog",
            "existing_catalog": {
                "host": "127.0.0.1",
                "port": 54321,
                "database": "platform_catalog",
                "oid": 42,
            },
            "create_verified": True,
            "release_verified": True,
            "generation": 2,
            "create_source_commit": "c" * 40,
            "release_source_commit": "d" * 40,
        },
    }
    binding = {
        "schema": 2,
        "kind": "initialized_cloud_catalog",
        "database": "platform_catalog",
        "database_oid": 42,
        "database_owner": "admin",
    }
    names = dict(
        zip(
            records,
            ["initialization_sha256", "initialization_selection_sha256", "context_sha256", "journal_sha256"],
        )
    )

    def write():
        for name, record in records.items():
            raw = json.dumps(record).encode()
            (cloud / name).write_bytes(raw)
            binding[names[name]] = hashlib.sha256(raw).hexdigest()
        path = private / "portal-binding.json"
        path.write_text(json.dumps(binding))
        return path

    return settings, records, binding, write


def test_initialized_catalog_uses_real_initialization_without_adoption_receipt(selection):
    settings, _, _, write = selection
    result = RetainedBinding.load(settings, str(write()))
    assert result.settings.database == "platform_catalog"
    assert result.settings.port == 54321 and result.database_oid == 42
    assert len(result.files) == 5
    assert not (settings.root / ".local/catalog-cutover").exists()
    result.check()


@pytest.mark.parametrize(
    "name,field,value",
    [
        ("aws-release-fixture.json", "release_verified", False),
        ("aws-release-fixture.json", "create_verified", False),
        ("aws-release-fixture.json", "generation", 3),
        ("catalog-initialization.json", "fresh_database_only", False),
        ("catalog-initialization.json", "revision", "obsolete"),
        ("catalog-initialization.json", "old_database_connected_or_modified", True),
        ("catalog-initialization.json", "source_hashes", {"other": "e" * 64}),
        ("catalog-initialization-selection.json", "database", "other"),
        ("context.json", "principal_arn", "arn:aws:iam::999999999999:user/other"),
    ],
)
def test_changed_provenance_cannot_select_another_catalog(selection, name, field, value):
    settings, records, _, write = selection
    records[name][field] = value
    with pytest.raises(RetainedUnavailable):
        RetainedBinding.load(settings, str(write()))


@pytest.mark.parametrize("field,value", [("database_oid", True), ("database_oid", 99), ("kind", "adopted")])
def test_invalid_binding_identity_is_rejected(selection, field, value):
    settings, _, binding, write = selection
    binding[field] = value
    with pytest.raises(RetainedUnavailable):
        RetainedBinding.load(settings, str(write()))


def test_journal_drift_invalidates_an_already_loaded_binding(selection):
    settings, _, _, write = selection
    binding = RetainedBinding.load(settings, str(write()))
    path = settings.root / ".local/cloud/aws-release-fixture.json"
    path.write_text(path.read_text() + "\n")
    with pytest.raises(RetainedUnavailable):
        binding.check()


def test_cloud_and_local_cannot_alias_the_same_database(selection):
    from dataclasses import replace

    settings, _, _, write = selection
    with pytest.raises(RetainedUnavailable):
        RetainedBinding.load(replace(settings, database="platform_catalog"), str(write()))
