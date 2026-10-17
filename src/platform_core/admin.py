"""Operator-only catalog initialization and membership management."""

from pathlib import Path
from uuid import uuid4

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

from platform_core.config import Settings


def initialize(settings: Settings) -> None:
    with psycopg.connect(settings.conninfo("admin")) as connection:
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
        ):
            options = settings.database_options(role)
            name = options["user"]
            if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone():
                connection.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(name)))
            connection.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT"
                ).format(sql.Identifier(name), sql.Literal(options["password"]))
            )
            connection.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(settings.database), sql.Identifier(name)
                )
            )
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        connection.execute("CREATE SCHEMA IF NOT EXISTS catalog AUTHORIZATION idp_catalog_owner")
    migrate(settings)


def migrate(settings: Settings, *, connection=None) -> None:
    config = Config(str(settings.root / "alembic.ini"))
    config.attributes["settings"] = settings
    if connection is not None:
        config.attributes["connection"] = connection
    command.upgrade(config, "head")


def grant_member(settings: Settings, team: str, issuer: str, subject: str, role: str) -> None:
    if role not in {"reader", "writer"}:
        raise ValueError("Role must be reader or writer")
    with psycopg.connect(settings.conninfo("owner")) as connection:
        row = connection.execute(
            """INSERT INTO catalog.teams (id, slug) VALUES (%s, %s)
               ON CONFLICT (slug) DO UPDATE SET slug = EXCLUDED.slug RETURNING id""",
            (uuid4(), team),
        ).fetchone()
        connection.execute(
            """INSERT INTO catalog.memberships (team_id, issuer, subject, role) VALUES (%s, %s, %s, %s)
               ON CONFLICT (team_id, issuer, subject) DO UPDATE SET role = EXCLUDED.role""",
            (row[0], issuer, subject, role),
        )


def seed_local(settings: Settings) -> None:
    import json

    realm = json.loads((Path(settings.root) / "deploy/local/realm.json").read_text())
    for user in realm["users"]:
        team = "other-team" if user["username"] == "outsider" else "demo-team"
        role = "reader" if user["username"] == "reader" else "writer"
        grant_member(settings, team, settings.issuer, user["id"], role)
