"""Users and databases of apps on one server, with an administrator that has no more rights than on AWS."""

import secrets
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, UndefinedTable

from platform_core import app_database as access

ADDRESS = "idp-1.abc.us-east-1.rds.amazonaws.com"


def test_the_app_finds_everything_in_its_environment():
    user, password = access.user_of("f4f61d41-83c1-4a7f-a332-28bf685b0797"), access.new_password()
    assert user == "app_f4f61d4183c14a7fa33228bf685b0797"
    found = access.settings(ADDRESS, user, password)
    assert tuple(found) == access.VARIABLES
    known = psycopg.conninfo.conninfo_to_dict(found["DATABASE_URL"])
    assert known == {
        "host": found["PGHOST"],
        "port": found["PGPORT"],
        "user": found["PGUSER"],
        "password": found["PGPASSWORD"],
        "dbname": found["PGDATABASE"],
        "sslmode": found["PGSSLMODE"],
        "sslrootcert": found["PGSSLROOTCERT"],
    }
    # An encrypted connection to somebody else would still give the password away.
    assert known["sslmode"] == "verify-full" and known["password"] == password


def test_a_password_needs_no_quoting_and_is_never_the_same():
    several = {access.new_password() for _ in range(50)}
    assert len(several) == 50
    assert all(len(p) >= 43 and p.replace("-", "").replace("_", "").isalnum() for p in several)


def test_git_gets_the_name_of_the_secret_and_nothing_else():
    pod, container = {}, {"env": [{"name": "PORT", "value": "8080"}]}
    access.attach(pod, container, access.secret_name("f4f61d41-83c1-4a7f-a332-28bf685b0797"))
    name = "database-f4f61d4183c14a7fa33228bf685b0797"
    added = container["env"][1:]
    assert [e["name"] for e in added] == list(access.VARIABLES) and all("value" not in e for e in added)
    assert {e["valueFrom"]["secretKeyRef"]["name"] for e in added} == {name}
    [volume], [mount] = pod["volumes"], container["volumeMounts"]
    # The certificates come as a file. The password does not.
    assert volume["secret"] == {
        "secretName": name,
        "items": [{"key": "database-ca.pem", "path": "database-ca.pem"}],
    }
    assert mount["name"] == volume["name"] and mount["readOnly"]


@pytest.fixture(scope="module")
def server():
    """A server like the one of the template: its administrator is no superuser."""
    from conftest import ROOT

    from platform_core.config import Settings

    settings = Settings.load(ROOT)
    password = secrets.token_urlsafe(24)
    options = {"host": settings.host, "port": settings.port}

    def connect(user, password, database=None):
        place = options | {"user": user, "password": password, "dbname": database or user}
        return psycopg.connect(**place, autocommit=True, connect_timeout=5)

    with psycopg.connect(settings.conninfo("admin"), autocommit=True) as top:

        def clean():
            names = "SELECT datname FROM pg_database WHERE datname='app' OR datname ~ '^app_[0-9a-f]{32}$'"
            for (name,) in top.execute(names).fetchall():
                top.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
            names = "SELECT rolname FROM pg_roles WHERE rolname ~ '^app_[0-9a-f]{32}$'"
            for (name,) in [*top.execute(names).fetchall(), ("app",)]:
                top.execute(f'DROP ROLE IF EXISTS "{name}"')

        clean()
        top.execute(f"CREATE ROLE app LOGIN CREATEDB CREATEROLE PASSWORD '{password}'")
        # On AWS the administrator may end the connections of others, and otherwise has these two rights.
        top.execute("GRANT pg_signal_backend TO app")
        top.execute("CREATE DATABASE app OWNER app")
        with connect("app", password) as administrator:
            yield SimpleNamespace(connect=connect, administrator=administrator, top=top)
        clean()


@pytest.fixture
def opened(server):
    def make():
        user, password = access.user_of(uuid4()), access.new_password()
        access.open_user(server.administrator, user, password)
        return user, password

    return make


@pytest.mark.integration
def test_an_app_can_do_everything_in_its_own_database(server, opened):
    user, password = opened()
    with server.connect(user, password) as app:
        app.execute("CREATE TABLE notes (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, text text)")
        app.execute("CREATE SCHEMA more")
        app.execute("INSERT INTO notes(text) VALUES ('kept')")
        assert app.execute("SELECT schemaname FROM pg_tables WHERE tablename='notes'").fetchone() == (
            "public",
        )


@pytest.mark.integration
def test_an_app_can_do_nothing_anywhere_else(server, opened):
    (user, password), (other, _) = opened(), opened()
    for database in (other, "app"):
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            server.connect(user, password, database)
    with server.connect(user, password) as app:
        for statement in (
            f'DROP DATABASE "{other}"',
            "CREATE DATABASE mine",
            "CREATE ROLE somebody",
            f"ALTER ROLE \"{other}\" PASSWORD 'x'",
            f'SET ROLE "{other}"',
            "SET ROLE app",
            f'ALTER ROLE "{user}" CREATEDB',
            "SELECT passwd FROM pg_shadow",
        ):
            with pytest.raises(InsufficientPrivilege):
                app.execute(statement)


@pytest.mark.integration
def test_the_administrator_is_no_superuser_and_still_makes_them(server, opened):
    row = "SELECT rolsuper,rolcreaterole,rolcreatedb FROM pg_roles WHERE rolname=%s"
    assert server.administrator.execute(row, ("app",)).fetchone() == (False, True, True)
    user, _ = opened()
    assert server.administrator.execute(row, (user,)).fetchone() == (False, False, False)
    limit = server.top.execute("SELECT rolconnlimit FROM pg_roles WHERE rolname=%s", (user,)).fetchone()
    assert limit == (access.CONNECTIONS,)


@pytest.mark.integration
def test_the_server_never_sees_the_password(server, monkeypatch):
    user, password, sent = access.user_of(uuid4()), access.new_password(), []

    class Listening:
        pgconn = server.administrator.pgconn

        def execute(self, statement, values=None):
            sent.append(f"{statement} {values}")
            return server.administrator.execute(statement, values)

    access.open_user(Listening(), user, password)
    assert any("SCRAM-SHA-256$" in s for s in sent) and not any(password in s for s in sent)
    server.connect(user, password).close()


@pytest.mark.integration
def test_doing_it_again_changes_only_the_password(server, opened):
    user, first = opened()
    with server.connect(user, first) as app:
        app.execute("CREATE TABLE notes AS SELECT 'kept'::text AS text")
    second = access.new_password()
    access.open_user(server.administrator, user, second)
    with pytest.raises(psycopg.OperationalError, match="password authentication failed"):
        server.connect(user, first)
    with server.connect(user, second) as app:
        assert app.execute("SELECT text FROM notes").fetchone() == ("kept",)


@pytest.mark.integration
def test_a_stop_after_any_statement_can_be_made_good(server):
    """The program may end at any point. The next attempt starts at the top and gets to the same end."""
    count = len(access.making("app_" + "0" * 32, "x"))
    for stop in range(1, count):
        user, password = access.user_of(uuid4()), access.new_password()
        for statement in access.making(user, access.new_password())[:stop]:
            server.administrator.execute(statement)
        server.administrator.execute("RESET ROLE")
        access.open_user(server.administrator, user, password)
        with server.connect(user, password) as app:
            app.execute("CREATE TABLE notes (text text)")
        with pytest.raises(psycopg.OperationalError):
            server.connect(*server_user(server), user)


def server_user(server):
    """Some other user of the same server, with its password."""
    user, password = access.user_of(uuid4()), access.new_password()
    access.open_user(server.administrator, user, password)
    return user, password


@pytest.mark.integration
def test_a_locked_user_is_out_at_once_and_its_data_stays(server, opened):
    (user, password), (other, others) = opened(), opened()
    inside, neighbour = server.connect(user, password), server.connect(other, others)
    inside.execute("CREATE TABLE notes AS SELECT 'kept'::text AS text")
    assert access.lock_user(server.administrator, user) is True
    with pytest.raises(psycopg.OperationalError):
        inside.execute("SELECT 1")
    with pytest.raises(psycopg.OperationalError, match="not permitted to log in"):
        server.connect(user, password)
    assert neighbour.execute("SELECT 1").fetchone() == (1,)
    # Locking twice is no problem, and neither is a user that never came to be.
    assert access.lock_user(server.administrator, user) is True
    assert access.lock_user(server.administrator, access.user_of(uuid4())) is False
    # Whoever connects again finds the data.
    again = access.new_password()
    access.open_user(server.administrator, user, again)
    with server.connect(user, again) as app:
        assert app.execute("SELECT text FROM notes").fetchone() == ("kept",)


@pytest.mark.integration
def test_the_trial_leaves_nothing_and_insists_on_encryption(server, opened):
    user, password = opened()
    with server.connect(user, password) as app:
        # The server of the tests has no certificate, so this connection is not encrypted.
        assert access.works(app, user) is False
        with pytest.raises(UndefinedTable):
            app.execute("SELECT * FROM platform_check")
