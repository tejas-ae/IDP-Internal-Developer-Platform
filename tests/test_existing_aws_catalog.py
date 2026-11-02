import importlib
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import pytest

from platform_core.config import Settings


@pytest.fixture
def selected(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("aws_release_check")
    settings = Settings(tmp_path, "127.0.0.1", 12345, "catalog", "admin", "https://idp.test", "api", "cli")
    identity = {"host": settings.host, "port": settings.port, "database": "catalog", "oid": 42}
    monkeypatch.setattr(module, "operator_catalog", lambda: settings)
    monkeypatch.setattr(Settings, "conninfo", lambda self, role: role)
    monkeypatch.setattr(module, "ConnectionPool", lambda *a, **kw: nullcontext(object()))
    monkeypatch.setattr(module, "catalog_identity", lambda pool, settings: dict(identity))
    return module, settings, identity


@pytest.mark.parametrize("database", [None, "", "UPPER", "a;drop", "a" * 64])
def test_invalid_existing_name_is_rejected_before_connection(selected, monkeypatch, database):
    module, settings, _ = selected
    monkeypatch.setattr(module, "operator_catalog", lambda: pytest.fail("Invalid name reached operator"))
    with pytest.raises(RuntimeError, match="invalid_existing_catalog_name"):
        module.select_existing_catalog(settings, database)


@pytest.mark.parametrize("change", [{"host": "other"}, {"port": 5432}, {"database": "other"}])
def test_operator_destination_mismatch_stops_before_connection(selected, monkeypatch, change):
    module, settings, _ = selected
    monkeypatch.setattr(module, "operator_catalog", lambda: replace(settings, **change))
    monkeypatch.setattr(module, "ConnectionPool", lambda *a, **kw: pytest.fail("Mismatched connection"))
    with pytest.raises(RuntimeError, match="must_match_operator_admission"):
        module.select_existing_catalog(settings, "catalog")


def test_matching_catalog_is_bound_to_observed_identity(selected):
    module, settings, identity = selected
    result, observed = module.select_existing_catalog(settings, "catalog")
    assert result == settings and observed == identity


def test_recreated_database_oid_cannot_replace_original(selected):
    module, settings, identity = selected
    with pytest.raises(RuntimeError, match="original_existing_catalog_identity_changed"):
        module.select_existing_catalog(settings, "catalog", expected={**identity, "oid": 99})


def test_existing_catalog_never_runs_initializer_or_admin_ddl(selected, monkeypatch):
    module, settings, identity = selected
    for name in ["initialize", "seed_local", "save"]:
        monkeypatch.setattr(module, name, lambda *a: pytest.fail("Existing catalog was reinitialized"))
    monkeypatch.setattr(module.psycopg, "connect", lambda *a, **kw: pytest.fail("Admin DDL connection"))
    journal = {"database": "catalog", "existing_catalog": dict(identity)}
    module.prepare_create_catalog(settings, settings, journal)
    assert journal == {"database": "catalog", "existing_catalog": identity}


def test_retained_selection_rechecks_original_oid(selected):
    module, settings, identity = selected
    journal = {"database": "catalog", "existing_catalog": identity}
    assert module.retained_catalog_settings(settings, journal) == settings
    with pytest.raises(RuntimeError, match="preserve_original_existing_catalog_selection"):
        module.retained_catalog_settings(settings, journal, "other")


def test_old_fixture_cannot_be_converted_to_existing_catalog(selected):
    module, settings, _ = selected
    with pytest.raises(RuntimeError, match="cannot_rebind_original_fixture_catalog"):
        module.retained_catalog_settings(settings, {"database": "original"}, "catalog")
    assert module.retained_catalog_settings(settings, {"database": "original"}).database == "original"


def test_existing_revision_or_owner_guard_failure_is_preserved(selected, monkeypatch):
    module, settings, _ = selected

    def refuse(*args):
        raise RuntimeError("operator_catalog_revision_or_owner")

    monkeypatch.setattr(module, "catalog_identity", refuse)
    with pytest.raises(RuntimeError, match="revision_or_owner"):
        module.select_existing_catalog(settings, "catalog")


@pytest.mark.parametrize("entry", [None, "missing"])
def test_retained_catalog_cannot_accept_missing_original_identity(selected, entry):
    module, settings, _ = selected
    journal = {"database": "catalog", "existing_catalog": entry}
    with pytest.raises(RuntimeError, match="original_existing_catalog_identity_missing"):
        module.retained_catalog_settings(settings, journal)
    with pytest.raises(RuntimeError, match="original_existing_catalog_identity_missing"):
        module.prepare_create_catalog(settings, settings, journal)
