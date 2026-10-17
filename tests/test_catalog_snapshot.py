"""Compare disposable catalogs and actually restore their private archive."""

import hashlib
import json
import subprocess
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from conftest import DEVELOPER, ROOT
from psycopg import sql
from psycopg.errors import InsufficientPrivilege, ReadOnlySqlTransaction
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_core.admin import migrate, seed_local
from platform_core.catalog import Catalog
from platform_core.catalog_snapshot import CatalogChanged, consistent_catalog, snapshot_catalog
from platform_core.config import CATALOG_REVISION

pytestmark = pytest.mark.integration


@pytest.fixture
def old_catalog(catalog_settings):
    settings = replace(catalog_settings, database="idp_rollout_" + uuid4().hex)
    with psycopg.connect(catalog_settings.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
    try:
        with psycopg.connect(settings.conninfo("admin")) as c:
            c.execute("CREATE SCHEMA catalog AUTHORIZATION idp_catalog_owner")
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes["settings"] = settings
        command.upgrade(config, "catalog_delete_execution")
        seed_local(settings)
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).create(
                settings.issuer,
                DEVELOPER,
                "restore-" + uuid4().hex,
                {
                    "team": "demo-team",
                    "name": "restore-check",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        yield settings, accepted
    finally:
        with psycopg.connect(catalog_settings.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(settings.database)))


def read(settings, **kwargs):
    with psycopg.connect(settings.conninfo("owner")) as c, consistent_catalog(c):
        return snapshot_catalog(c, **kwargs)


def test_read_only_snapshot_and_duplicate_rows(old_catalog):
    settings, _ = old_catalog
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute('CREATE TABLE catalog."odd name" ("quoted column" text, value jsonb)')
        c.execute(
            "INSERT INTO catalog.\"odd name\" VALUES ('same', '{\"n\":1}'),('same','{\"n\":1}'),(NULL,NULL)"
        )
    original = read(settings)
    assert original["tables"]["odd name"]["rows"] == 3
    assert read(settings) == original
    with psycopg.connect(settings.conninfo("owner")) as c:
        with pytest.raises(ReadOnlySqlTransaction), consistent_catalog(c):
            c.execute('DELETE FROM catalog."odd name"')
        assert read(settings) == original


@pytest.mark.parametrize(
    "change,reason",
    [
        ("UPDATE catalog.snapshot_probe SET v='different'", "original_rows_changed"),
        (
            "DELETE FROM catalog.snapshot_probe WHERE ctid=(SELECT ctid FROM catalog.snapshot_probe LIMIT 1)",
            "original_rows_changed",
        ),
        ("ALTER TABLE catalog.snapshot_probe ALTER COLUMN v TYPE varchar(100)", "original_column_changed"),
        ("ALTER TABLE catalog.snapshot_probe ALTER COLUMN v SET NOT NULL", "original_column_changed"),
        ("ALTER TABLE catalog.snapshot_probe ALTER COLUMN v SET DEFAULT 'later'", "original_column_changed"),
        ("ALTER TABLE catalog.snapshot_probe RENAME COLUMN v TO renamed", "original_column_changed"),
        ("DROP TABLE catalog.snapshot_probe", "catalog_table_set_changed"),
        ("CREATE TABLE catalog.unexpected (v text)", "catalog_table_set_changed"),
    ],
)
def test_original_mutation_is_refused(old_catalog, change, reason):
    settings, _ = old_catalog
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("CREATE TABLE catalog.snapshot_probe (v text)")
        c.execute("INSERT INTO catalog.snapshot_probe VALUES ('original'),('original')")
    original = read(settings)
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute(change)
    with pytest.raises(CatalogChanged, match=reason):
        read(settings, original=original)


def test_additive_columns_are_projected_without_claiming_new_values(old_catalog):
    settings, _ = old_catalog
    original = read(settings)
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("ALTER TABLE catalog.services ADD COLUMN rollout_note text DEFAULT 'new'")
    assert read(settings, original=original) == original
    assert (
        len(read(settings)["tables"]["services"]["columns"])
        == len(original["tables"]["services"]["columns"]) + 1
    )


def test_active_or_wrong_isolation_connections_refuse(old_catalog):
    settings, _ = old_catalog
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("SELECT 1")
        with pytest.raises(CatalogChanged, match="idle_connection"):
            with consistent_catalog(c):
                pass
        with pytest.raises(CatalogChanged, match="read_only_repeatable"):
            snapshot_catalog(c)


def test_concurrent_commit_does_not_change_open_snapshot(old_catalog):
    settings, _ = old_catalog
    with psycopg.connect(settings.conninfo("owner")) as c, consistent_catalog(c):
        original = snapshot_catalog(c)
        with psycopg.connect(settings.conninfo("owner")) as writer:
            writer.execute("INSERT INTO catalog.teams (id,slug) VALUES (gen_random_uuid(),'concurrent-team')")
        assert snapshot_catalog(c) == original
    with pytest.raises(CatalogChanged, match="original_rows_changed"):
        read(settings, original=original)


def test_forced_row_security_refuses_partial_inventory(old_catalog):
    settings, _ = old_catalog
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("CREATE TABLE catalog.hidden_rows (v text)")
        c.execute("INSERT INTO catalog.hidden_rows VALUES ('hidden')")
        c.execute("ALTER TABLE catalog.hidden_rows ENABLE ROW LEVEL SECURITY")
        c.execute("ALTER TABLE catalog.hidden_rows FORCE ROW LEVEL SECURITY")
    with pytest.raises(InsufficientPrivilege, match="row-level security"):
        read(settings)


def test_session_formatting_does_not_change_row_hashes(old_catalog):
    settings, _ = old_catalog
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute(
            "CREATE TABLE catalog.format_probe (t timestamptz,d date,i interval,b bytea,f double precision)"
        )
        c.execute(
            "INSERT INTO catalog.format_probe VALUES ('2026-10-17T12:00:00Z','2026-10-17','1 day 2 hours',decode('00ff','hex'),1.2345678901234567)"
        )
    original = read(settings)
    with psycopg.connect(settings.conninfo("owner"), autocommit=True) as c:
        c.execute("SET timezone='Asia/Kolkata'")
        c.execute("SET datestyle='SQL, DMY'")
        c.execute("SET intervalstyle='sql_standard'")
        c.execute("SET bytea_output='escape'")
        c.execute("SET extra_float_digits=0")
        with consistent_catalog(c):
            assert snapshot_catalog(c) == original


def test_dump_restore_and_additive_upgrade_preserve_original_columns_and_rows(old_catalog, tmp_path):
    settings, accepted = old_catalog
    assert settings.host in {"localhost", "127.0.0.1", "::1"} and settings.port == 55432
    assert settings.database.startswith("idp_rollout_")
    compose = [
        "docker",
        "compose",
        "--project-directory",
        str(ROOT),
        "--env-file",
        str(ROOT / ".env"),
        "-f",
        str(ROOT / "deploy/local/compose.yaml"),
        "exec",
        "-T",
        "postgres",
    ]
    archive = tmp_path / "catalog.dump"
    with psycopg.connect(settings.conninfo("owner")) as c, consistent_catalog(c):
        original = snapshot_catalog(c)
        assert len(original["tables"]) == 23
        exported = c.execute("SELECT pg_export_snapshot()").fetchone()[0]
        with archive.open("xb") as output:
            archive.chmod(0o600)
            subprocess.run(
                compose
                + [
                    "pg_dump",
                    "-U",
                    settings.admin_user,
                    "-d",
                    settings.database,
                    "-Fc",
                    "--snapshot",
                    exported,
                ],
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=60,
                check=True,
            )
    raw = archive.read_bytes()
    assert raw.startswith(b"PGDMP") and len(raw) > 0
    archive_digest = hashlib.sha256(raw).hexdigest()
    listing = subprocess.run(
        compose + ["pg_restore", "--list"], input=raw, capture_output=True, timeout=30, check=True
    )
    assert b"catalog services" in listing.stdout and b"catalog operations" in listing.stdout
    target = replace(settings, database="idp_restore_" + uuid4().hex)
    with psycopg.connect(settings.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(target.database)))
    try:
        restore_command = compose + [
            "pg_restore",
            "-U",
            settings.admin_user,
            "-d",
            target.database,
            "--single-transaction",
            "--exit-on-error",
        ]
        damaged = subprocess.run(restore_command, input=raw[:64], capture_output=True, timeout=60)
        assert damaged.returncode != 0
        with psycopg.connect(target.conninfo("admin")) as c:
            assert c.execute("SELECT to_regnamespace('catalog')").fetchone()[0] is None
        subprocess.run(
            restore_command,
            input=raw,
            capture_output=True,
            timeout=60,
            check=True,
        )
        assert read(target) == original
        with psycopg.connect(target.conninfo("owner")) as c:
            assert c.execute("SELECT id FROM catalog.operations").fetchone()[0] == accepted["operation_id"]
        migrate(target)
        after = read(
            target,
            original=original,
            allowed_new_tables={"state_reservation_journals", "operator_launch_journals"},
        )
        assert after["revision"] == CATALOG_REVISION
        assert {n: v for n, v in after["tables"].items() if n in original["tables"]} == original["tables"]
        assert after["tables"]["state_reservation_journals"]["rows"] == 0
        migrate(target)
        assert (
            read(
                target,
                original=original,
                allowed_new_tables={"state_reservation_journals", "operator_launch_journals"},
            )
            == after
        )
        assert read(settings) == original
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == archive_digest
        receipt = {
            "classification": "Actual disposable local catalog archive restoration and additive upgrade; not retained restoration or rollout",
            "archive_sha256": archive_digest,
            "archive_bytes": len(raw),
            "source_revision": original["revision"],
            "restored_revision": original["revision"],
            "upgraded_revision": after["revision"],
            "original_table_count": len(original["tables"]),
            "original_column_count": sum(len(v["columns"]) for v in original["tables"].values()),
            "original_row_count": sum(v["rows"] for v in original["tables"].values()),
            "checks": {
                "exported_snapshot_dump": True,
                "archive_listing": True,
                "truncated_archive_refused": damaged.returncode != 0,
                "failed_restore_target_has_no_catalog": True,
                "original_columns_and_rows_restored": True,
                "original_operation_preserved": True,
                "upgrade_preserves_every_original_column_and_row": True,
                "new_journal_empty": after["tables"]["state_reservation_journals"]["rows"] == 0,
                "repeat_upgrade_unchanged": True,
                "source_fixture_unchanged": True,
                "archive_bytes_unchanged": True,
            },
            "limits": [
                "The source and destination are generated disposable databases on one local PostgreSQL server, sharing existing roles.",
                "No retained catalog archive was read or restored; no retained schema/runtime or cloud rollout occurs.",
                "The comparator covers original column definitions and row multisets, not complete function/constraint/grant equivalence or global roles.",
                "Truncation fails before catalog creation; this does not inject a mid-restore server or host crash.",
                "No worker image compatibility, retained credential recovery, native lock handoff or removal is established.",
            ],
        }
        proof = tmp_path / "restore-receipt.json"
        proof.write_text(json.dumps(receipt, indent=2) + "\n")
        proof.chmod(0o600)
    finally:
        with psycopg.connect(settings.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target.database)))
