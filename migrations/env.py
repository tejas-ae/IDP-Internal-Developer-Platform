"""Migrations run with the schema owner, never the API identity."""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from platform_core.config import Settings

settings = context.config.attributes.get("settings") or Settings.load()


def run_migrations(connection):
    context.configure(connection=connection, version_table_schema="catalog")
    with context.begin_transaction():
        identity = connection.exec_driver_sql("SELECT current_database(),current_user").one()
        if tuple(identity) != (settings.database, "idp_catalog_owner"):
            raise RuntimeError("migration_connection_identity_changed")
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(701284019)")
        context.run_migrations()


selected = context.config.attributes.get("connection")
if selected is not None:
    if selected.in_transaction():
        raise RuntimeError("migration_requires_idle_connection")
    run_migrations(selected)
else:
    options = settings.database_options("owner")
    url = URL.create(
        "postgresql+psycopg",
        username=options["user"],
        password=options["password"],
        host=options["host"],
        port=options["port"],
        database=options["dbname"],
    )
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={"connect_timeout": 3, "options": "-c lock_timeout=5000 -c statement_timeout=30000"},
    )
    try:
        with engine.connect() as connection:
            run_migrations(connection)
    finally:
        engine.dispose()
