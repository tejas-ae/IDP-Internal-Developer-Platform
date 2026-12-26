"""An app and a database of its team: who may sign in, and what the app finds in its environment.

One server serves several apps. Each of them gets a user and a database of its own there, both with the same
name. The user owns this database and can do nothing outside of it. The test run on GitHub, the operator's
program and the version in Git share these rules, so an app is tested with exactly the rights that it gets.
"""

import secrets
from uuid import UUID

PORT = 5432
# The administrator of a server, and the database that belongs to it. The template creates both.
ADMINISTRATOR = "app"
# While a version is replaced, the old one and the new one share these.
CONNECTIONS = 20
FOLDER = "/etc/platform"
CERTIFICATES = "database-ca.pem"
VARIABLES = (
    "DATABASE_URL",
    "PGHOST",
    "PGPORT",
    "PGUSER",
    "PGPASSWORD",
    "PGDATABASE",
    "PGSSLMODE",
    "PGSSLROOTCERT",
)


def user_of(service_id) -> str:
    """The name of the user of this app, and of its database."""
    return "app_" + UUID(str(service_id)).hex


def secret_name(operation_id) -> str:
    """Every request that connects an app has a Secret of its own, so an older version keeps its settings."""
    return "database-" + UUID(str(operation_id)).hex


def new_password() -> str:
    """Letters, digits, - and _ only. It fits into an address as it is."""
    return secrets.token_urlsafe(32)


def settings(address: str, user: str, password: str) -> dict[str, str]:
    """What the app finds in its environment. It checks the certificate before it sends its password."""
    file = f"{FOLDER}/{CERTIFICATES}"
    place = f"{address}:{PORT}/{user}?sslmode=verify-full&sslrootcert={file}"
    values = (
        f"postgresql://{user}:{password}@{place}",
        *(address, str(PORT), user, password, user, "verify-full", file),
    )
    return dict(zip(VARIABLES, values, strict=True))


def making(user: str, password: str, known: bool = False, exists: bool = False) -> list[str]:
    """The statements that make a user with its database. A known user only gets another password.

    `password` may be the checksum of one. The server takes both.
    """
    return [
        # Without this, the user of every app could look into the database of the administrator.
        f'REVOKE ALL ON DATABASE "{ADMINISTRATOR}" FROM PUBLIC',
        f'{"ALTER" if known else "CREATE"} ROLE "{user}" LOGIN NOCREATEDB NOCREATEROLE '
        f"CONNECTION LIMIT {CONNECTIONS} PASSWORD '{password}'",
        # Only who may act as a user can give it a database. An administrator on AWS is no superuser.
        f'GRANT "{user}" TO CURRENT_USER WITH INHERIT FALSE, SET TRUE',
        *([] if exists else [f'CREATE DATABASE "{user}" OWNER "{user}"']),
        # Who may enter a database is decided by its owner.
        f'SET ROLE "{user}"',
        f'REVOKE ALL ON DATABASE "{user}" FROM PUBLIC',
        "RESET ROLE",
    ]


def open_user(connection, user: str, password: str) -> None:
    """Make the user with its database, or give an existing one a new password. Its data stays as it is.

    The server gets a checksum of the password. So whatever it writes into its log, the password is not in it.
    """
    checksum = connection.pgconn.encrypt_password(password.encode(), user.encode(), b"scram-sha-256").decode()

    def found(query):
        return connection.execute(query, (user,)).fetchone() is not None

    known = found("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=%s")
    exists = found("SELECT 1 FROM pg_catalog.pg_database WHERE datname=%s")
    for statement in making(user, checksum, known, exists):
        connection.execute(statement)


def lock_user(connection, user: str) -> bool:
    """Nobody can sign in as this user any more, and its open connections end. Its data stays."""
    if not connection.execute("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=%s", (user,)).fetchone():
        return False
    connection.execute(f'ALTER ROLE "{user}" NOLOGIN')
    connection.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_catalog.pg_stat_activity WHERE usename=%s", (user,)
    )
    return True


def works(connection, user: str) -> bool:
    """Signed in as the app: whether this is its own database, encrypted, and a table can be made there."""
    found = connection.execute(
        "SELECT current_user::text,current_database()::text,"
        "(SELECT ssl FROM pg_catalog.pg_stat_ssl WHERE pid=pg_backend_pid())"
    ).fetchone()
    with connection.transaction(force_rollback=True):
        connection.execute("CREATE TABLE platform_check (works boolean)")
    return tuple(found) == (user, user, True)


def attach(pod: dict, container: dict, secret: str) -> None:
    """Let the container read its address and its password from a Secret. Git knows only the name of it."""
    pod.setdefault("volumes", []).append(
        {
            "name": "database",
            "secret": {"secretName": secret, "items": [{"key": CERTIFICATES, "path": CERTIFICATES}]},
        }
    )
    container.setdefault("volumeMounts", []).append(
        {"name": "database", "mountPath": FOLDER, "readOnly": True}
    )
    container["env"] += [
        {"name": name, "valueFrom": {"secretKeyRef": {"name": secret, "key": name}}} for name in VARIABLES
    ]
