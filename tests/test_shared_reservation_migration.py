"""Upgrade a disposable old-revision catalog; no retained schema is migrated."""

from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from alembic import op
from conftest import DEVELOPER, ROOT
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import platform_core.admin as admin
from platform_core.catalog import Catalog
from platform_core.catalog_objects import REVIEWED_CHANGES, catalog_objects, require_original_objects
from platform_core.catalog_snapshot import NEW_TABLES
from platform_core.config import CATALOG_REVISION, Settings

pytestmark = pytest.mark.integration


def snapshot(settings):
    with psycopg.connect(settings.conninfo("owner")) as c:
        names = c.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='catalog' "
            "AND tablename<>'alembic_version' AND NOT tablename=ANY(%s) ORDER BY tablename",
            (sorted(NEW_TABLES),),
        ).fetchall()
        return {
            name: c.execute(
                sql.SQL(
                    "SELECT coalesce(jsonb_agg(to_jsonb(r) ORDER BY to_jsonb(r)::text),'[]'::jsonb) FROM catalog.{} r"
                ).format(sql.Identifier(name))
            ).fetchone()[0]
            for (name,) in names
        }


@pytest.mark.parametrize("source_revision", ["catalog_delete_execution", "catalog_state_reservations"])
@pytest.mark.parametrize("inject_failure", [False, True])
def test_shared_reservation_additive_upgrade_preserves_every_prior_table(
    monkeypatch, inject_failure, source_revision
):
    base = Settings.load(ROOT)
    name = "idp_reservation_migration_" + uuid4().hex
    settings = replace(base, database=name)
    with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        upgrade = admin.command.upgrade
        with monkeypatch.context() as patch:
            patch.setattr(admin.command, "upgrade", lambda cfg, _: upgrade(cfg, source_revision))
            admin.initialize(settings)
        admin.seed_local(settings)
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).create(
                settings.issuer,
                DEVELOPER,
                "migration-check-" + uuid4().hex,
                {
                    "team": "demo-team",
                    "name": "upgrade-check",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        before = snapshot(settings)
        with psycopg.connect(settings.conninfo("owner")) as c:
            original_objects = catalog_objects(c)
        assert len(before) == 23 and len(before["services"]) == len(before["operations"]) == 1
        if inject_failure:
            execute = op.execute

            def fail_after_ddl(statement, *args, **kwargs):
                execute(statement, *args, **kwargs)
                raise RuntimeError("injected after new journal DDL")

            with monkeypatch.context() as patch:
                patch.setattr(op, "execute", fail_after_ddl)
                with pytest.raises(RuntimeError, match="injected after"):
                    admin.migrate(settings)
            assert snapshot(settings) == before
            with psycopg.connect(settings.conninfo("owner")) as c:
                assert (
                    c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]
                    == source_revision
                )
                assert (
                    c.execute("SELECT to_regclass('catalog.operator_launch_journals')").fetchone()[0] is None
                )
                if source_revision == "catalog_delete_execution":
                    assert (
                        c.execute("SELECT to_regclass('catalog.state_reservation_journals')").fetchone()[0]
                        is None
                    )
                else:
                    assert (
                        c.execute("SELECT count(*) FROM catalog.state_reservation_journals").fetchone()[0]
                        == 0
                    )
        admin.migrate(settings)
        assert snapshot(settings) == before
        with psycopg.connect(settings.conninfo("owner")) as c:
            upgraded = catalog_objects(c)
            require_original_objects(original_objects, upgraded)
            assert REVIEWED_CHANGES.keys() == {
                (kind, name)
                for kind, objects in original_objects.items()
                for name, value in objects.items()
                if upgraded[kind].get(name) != value
            }
            assert (
                c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] == CATALOG_REVISION
            )
            assert c.execute("SELECT count(*) FROM catalog.state_reservation_journals").fetchone()[0] == 0
            assert str(c.execute("SELECT id FROM catalog.operations").fetchone()[0]) == str(
                accepted["operation_id"]
            )
        admin.migrate(settings)
        assert snapshot(settings) == before
    finally:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
