"""Admission must protect the migration, including its failure path."""

from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql

from platform_core.admin import migrate
from platform_core.catalog_maintenance import (
    database_identity,
    owner_engine,
    require_sessions,
    selected_databases,
    set_connections,
)
from platform_core.config import CATALOG_REVISION


def journal(**changes):
    return {
        "create_verified": True,
        "release_verified": True,
        "generation": 2,
        "fixture": "123456abcdef",
        "database": "idp_aws_release_123456abcdef",
        **changes,
    }


def test_original_catalog_selection(settings):
    assert selected_databases(settings, journal()) == {
        "local": "platform_catalog",
        "aws": "idp_aws_release_123456abcdef",
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"create_verified": False},
        {"release_verified": False},
        {"generation": 3},
        {"fixture": "../other"},
        {"database": "platform_catalog"},
    ],
)
def test_unverified_or_rebound_catalog_refused(settings, changes):
    with pytest.raises(RuntimeError, match="original_retained"):
        selected_databases(settings, journal(**changes))


@pytest.mark.parametrize("changes", [{"host": "remote"}, {"port": 5432}, {"database": "another"}])
def test_other_catalog_endpoint_refused(settings, changes):
    with pytest.raises(RuntimeError):
        selected_databases(replace(settings, **changes), journal())


@pytest.fixture
def empty_catalog(settings, request):
    # Reuse configured roles; initialize only a fresh test server that lacks them.
    with psycopg.connect(settings.conninfo("admin")) as check:
        roles = {
            r[0] for r in check.execute("SELECT rolname FROM pg_roles WHERE rolname LIKE 'idp_catalog_%'")
        }
    expected_roles = {
        settings.database_options(role)["user"]
        for role in (
            "owner",
            "api",
            "dispatcher",
            "worker",
            "cloud_worker",
            "release_worker",
            "delete_worker",
            "delete_verifier",
            "build_verifier",
            "git_publisher",
            "app_publisher",
            "endpoint_verifier",
        )
    }
    if not expected_roles <= roles:
        request.getfixturevalue("catalog_settings")
    name = "idp_cutover_test_" + uuid4().hex
    selected = replace(settings, database=name)
    with psycopg.connect(settings.conninfo("admin"), autocommit=True) as control:
        control.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        identity = database_identity(control, name)
        with psycopg.connect(selected.conninfo("admin")) as c:
            c.execute("CREATE SCHEMA catalog AUTHORIZATION idp_catalog_owner")
        config = Config(str(settings.root / "alembic.ini"))
        config.attributes["settings"] = selected
        command.upgrade(config, "catalog_delete_execution")
        try:
            yield selected, control, identity
        finally:
            current = database_identity(control, name)
            assert current[:2] == identity[:2]
            if not current[2]:
                set_connections(control, name, current, True)
            control.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.mark.integration
def test_preopened_owner_migrates_while_every_new_connection_is_denied(empty_catalog):
    settings, control, identity = empty_catalog
    engine = owner_engine(settings)
    try:
        with engine.connect() as c:
            raw = c.connection.driver_connection
            require_sessions(control, settings.database, {raw.info.backend_pid})
            set_connections(control, settings.database, identity, False)
            for role in ("owner", "api", "admin"):
                with pytest.raises(psycopg.OperationalError, match="not currently accepting connections"):
                    psycopg.connect(settings.conninfo(role))
            migrate(settings, connection=c)
            migrate(settings, connection=c)
            with raw.transaction():
                assert (
                    raw.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]
                    == CATALOG_REVISION
                )
                assert (
                    raw.execute("SELECT count(*) FROM catalog.state_reservation_journals").fetchone()[0] == 0
                )
            assert not database_identity(control, settings.database)[2]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_failed_migration_rolls_back_without_opening_admission(empty_catalog):
    settings, control, identity = empty_catalog
    engine = owner_engine(settings)
    try:
        with engine.connect() as c:
            raw = c.connection.driver_connection
            with raw.transaction():
                raw.execute("CREATE TABLE catalog.state_reservation_journals (conflict text)")
            set_connections(control, settings.database, identity, False)
            with pytest.raises(Exception, match="already exists"):
                migrate(settings, connection=c)
            with raw.transaction():
                assert (
                    raw.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]
                    == "catalog_delete_execution"
                )
                assert (
                    raw.execute(
                        "SELECT to_regprocedure('catalog.read_state_reservation(jsonb,jsonb)')"
                    ).fetchone()[0]
                    is None
                )
            assert not database_identity(control, settings.database)[2]
    finally:
        engine.dispose()


@pytest.mark.integration
def test_wrong_migration_destination_is_refused_without_changing_schema(empty_catalog):
    settings, control, identity = empty_catalog
    engine = owner_engine(settings)
    try:
        with engine.connect() as c:
            with pytest.raises(RuntimeError, match="migration_connection_identity_changed"):
                migrate(replace(settings, database="unselected"), connection=c)
            raw = c.connection.driver_connection
            with raw.transaction():
                assert (
                    raw.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]
                    == "catalog_delete_execution"
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_active_transaction_is_refused(empty_catalog):
    settings, _, _ = empty_catalog
    engine = owner_engine(settings)
    try:
        with engine.connect() as c, c.begin():
            with pytest.raises(RuntimeError, match="migration_requires_idle_connection"):
                migrate(settings, connection=c)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_replaced_database_identity_and_unknown_session_are_refused(empty_catalog):
    settings, control, identity = empty_catalog
    with pytest.raises(RuntimeError, match="identity_or_admission_changed"):
        set_connections(control, settings.database, (identity[0] + 1, *identity[1:]), False)
    with psycopg.connect(settings.conninfo("owner")):
        with pytest.raises(RuntimeError, match="uncoordinated_catalog_session"):
            require_sessions(control, settings.database, set())
    assert database_identity(control, settings.database) == identity


@pytest.mark.integration
def test_admission_control_cannot_disable_its_own_database(empty_catalog):
    settings, _, identity = empty_catalog
    with psycopg.connect(settings.conninfo("admin"), autocommit=True) as same_database:
        with pytest.raises(RuntimeError, match="admission_control_requires_separate_database"):
            set_connections(same_database, settings.database, identity, False)
        assert database_identity(same_database, settings.database) == identity


@pytest.mark.integration
def test_controller_uses_separate_maintenance_database_for_admission(empty_catalog):
    from platform_core.catalog_maintenance import maintenance_control

    settings, _, identity = empty_catalog
    engine = owner_engine(settings)
    try:
        with maintenance_control(settings) as control, engine.connect() as c:
            assert control.execute("SELECT current_database()").fetchone()[0] == "postgres"
            raw = c.connection.driver_connection
            require_sessions(control, settings.database, {raw.info.backend_pid})
            set_connections(control, settings.database, identity, False)
            try:
                with pytest.raises(psycopg.OperationalError, match="not currently accepting connections"):
                    psycopg.connect(settings.conninfo("admin"))
                migrate(settings, connection=c)
                with raw.transaction():
                    assert (
                        raw.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]
                        == CATALOG_REVISION
                    )
            finally:
                set_connections(control, settings.database, (*identity[:2], False), True)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_real_startup_denial_is_bound_without_requiring_sqlstate(empty_catalog):
    from platform_core.catalog_maintenance import verify_admission_denial

    settings, control, identity = empty_catalog
    set_connections(control, settings.database, identity, False)
    with pytest.raises(psycopg.OperationalError) as caught:
        psycopg.connect(settings.conninfo("admin"))
    evidence = verify_admission_denial(caught.value, control, settings.database, identity)
    assert evidence["specific_refusal_matched"] and evidence["admission_readback_closed"]
    assert evidence["sqlstate"] == caught.value.sqlstate
    with pytest.raises(RuntimeError, match="denial_not_bound"):
        verify_admission_denial(caught.value, control, settings.database, (identity[0] + 1, *identity[1:]))


@pytest.mark.integration
@pytest.mark.parametrize("message", ["password authentication failed", "connection timed out"])
def test_other_connection_failure_is_not_admission_evidence(empty_catalog, message):
    from platform_core.catalog_maintenance import verify_admission_denial

    settings, control, identity = empty_catalog
    set_connections(control, settings.database, identity, False)
    with pytest.raises(RuntimeError, match="unexpected_catalog_connection_failure"):
        verify_admission_denial(psycopg.OperationalError(message), control, settings.database, identity)
