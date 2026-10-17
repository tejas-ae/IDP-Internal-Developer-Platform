"""Exact local database and session gates for a coordinated catalog update."""

import re
from dataclasses import replace

import psycopg
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from platform_core.catalog_objects import catalog_objects
from platform_core.catalog_snapshot import consistent_catalog, snapshot_catalog

OLD_REVISION = "catalog_delete_execution"


def maintenance_control(settings):
    """Keep admission control outside either database whose connections it changes."""
    return psycopg.connect(replace(settings, database="postgres").conninfo("admin"), autocommit=True)


def selected_databases(settings, journal):
    if settings.host not in {"127.0.0.1", "localhost", "::1"} or settings.port != 55432:
        raise RuntimeError("local_catalog_required")
    if not (
        journal.get("create_verified") is True
        and journal.get("release_verified") is True
        and journal.get("generation") == 2
        and re.fullmatch(r"[a-f0-9]{12}", journal.get("fixture", ""))
        and journal.get("database") == "idp_aws_release_" + journal["fixture"]
        and settings.database == "platform_catalog"
    ):
        raise RuntimeError("original_retained_catalogs_required")
    return {"local": settings.database, "aws": journal["database"]}


def database_identity(control, name):
    return control.execute(
        "SELECT oid,pg_get_userbyid(datdba),datallowconn FROM pg_database WHERE datname=%s", (name,)
    ).fetchone()


def set_connections(control, name, identity, allowed):
    if control.execute("SELECT current_database()").fetchone()[0] == name:
        raise RuntimeError("admission_control_requires_separate_database")
    current = database_identity(control, name)
    if current is None or tuple(current) != tuple(identity):
        raise RuntimeError("database_identity_or_admission_changed")
    if not isinstance(allowed, bool) or current[2] == allowed:
        raise RuntimeError("database_admission_transition_refused")
    control.execute(
        sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS {}").format(sql.Identifier(name), sql.Literal(allowed))
    )
    if database_identity(control, name) != (*identity[:2], allowed):
        raise RuntimeError("database_admission_readback_failed")


def require_sessions(control, name, expected_pids):
    observed = control.execute(
        "SELECT pid FROM pg_stat_activity WHERE datname=%s AND backend_type='client backend'", (name,)
    ).fetchall()
    if {r[0] for r in observed} != set(expected_pids):
        raise RuntimeError("uncoordinated_catalog_session")


def verify_admission_denial(error, control, name, identity):
    # Startup failures from libpq may omit SQLSTATE and structured diagnostics.
    message = f'database "{name}" is not currently accepting connections'
    if not isinstance(error, psycopg.OperationalError) or message not in str(error):
        raise RuntimeError("unexpected_catalog_connection_failure")
    if database_identity(control, name) != (*identity[:2], False):
        raise RuntimeError("database_admission_denial_not_bound")
    return {"sqlstate": error.sqlstate, "specific_refusal_matched": True, "admission_readback_closed": True}


def require_quiet(connection):
    with consistent_catalog(connection):
        if (
            connection.execute(
                "SELECT count(*) FROM catalog.operations WHERE state IN ('accepted','running')"
            ).fetchone()[0]
            or connection.execute(
                "SELECT count(*) FROM catalog.outbox WHERE delivered_at IS NULL"
            ).fetchone()[0]
        ):
            raise RuntimeError("unfinished_catalog_operation")
        return snapshot_catalog(connection), catalog_objects(connection)


def owner_engine(settings):
    return create_engine(
        "postgresql+psycopg://",
        creator=lambda: psycopg.connect(settings.conninfo("owner")),
        poolclass=NullPool,
    )
