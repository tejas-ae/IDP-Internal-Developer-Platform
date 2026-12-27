# ruff: noqa: F811
"""An app that uses a database of its team, in a real catalog. The app is the one of test_own_app_catalog."""

import json
import threading
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import DEVELOPER, OUTSIDER, READER
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.rows import dict_row
from test_application_delivery import api, apps, configured  # noqa: F401
from test_automatic_releases import BAD, Steps, earlier, go_back, push, switch  # noqa: F401
from test_build_catalog import builds, database  # noqa: F401
from test_endpoint_catalog import verifier, worker  # noqa: F401
from test_git_delivery import delivery, store  # noqa: F401
from test_own_app_catalog import (  # noqa: F401
    FIRST,
    INPUTS,
    SECOND,
    asked,
    created,
    operation,
    selected,
    shown,
    target,
)
from test_release_execution import close, release_worker, request_change  # noqa: F401

from platform_core.app_database import secret_name
from platform_core.catalog import Catalog, Conflict, Forbidden, NotFound
from platform_core.git_delivery import bundle
from platform_core.operation_evidence import operation_evidence

pytestmark = pytest.mark.integration
STORAGE = {"size": "db.t4g.micro", "storage_gb": 20, "backup_days": 7}


@pytest.fixture
def steps(database, created, selected, builds, delivery, store, apps, api, verifier, release_worker, worker):
    return Steps(**locals())


def make(steps, name="orders", template="postgres-database", ready=True, inputs=STORAGE, team="demo-team"):
    """A service that Terraform made, or is about to make."""
    request = {"name": name, "team": team, "template": template, "environment": "dev"}
    with steps.api_catalog() as pool:
        accepted = Catalog(pool).create(
            steps.database.issuer, DEVELOPER, str(uuid4()), request | {"inputs": inputs}
        )
    if ready:
        op, plan = accepted["operation_id"], "b" * 64
        steps.sql("SELECT catalog.begin_terraform(%s,%s,%s,%s)", op, "a" * 64, plan, "c" * 40)
        result = {"status": "verified", "resources": 4, "outputs": []}
        steps.sql("SELECT catalog.finish_terraform(%s,%s,%s::jsonb)", op, plan, json.dumps(result))
    return str(accepted["service_id"])


@pytest.fixture
def orders(steps):
    return make(steps)


def use(steps, chosen, generation=1, who=DEVELOPER, key=None, service=None):
    with steps.api_catalog() as pool:
        return Catalog(pool).use_database(
            steps.database.issuer,
            who,
            UUID(service or steps.service),
            key or str(uuid4()),
            generation,
            UUID(chosen) if chosen else None,
        )


def view(steps, service=None):
    with steps.api_catalog() as pool:
        return Catalog(pool).service(steps.database.issuer, DEVELOPER, UUID(service or steps.service))


def opened(steps, operation):
    return steps.sql("SELECT catalog.open_app_database(%s) AS made", operation)["made"]


def deploy(steps, operation):
    """The steps of a release that builds nothing, until the cluster has it."""
    steps.begin(operation)
    opened(steps, operation)
    steps.sql("SELECT catalog.reuse_build(%s)", operation)
    return steps.deploy(operation)


def connected(steps, chosen, generation=1):
    operation = use(steps, chosen, generation)["operation_id"]
    steps.prove(operation, deploy(steps, operation))
    return operation


def unused(steps, service=None):
    """What the operator's program would take away now: which request, lock the user, close the way."""
    with psycopg.connect(steps.database.conninfo("owner")) as c:
        rows = c.execute("SELECT * FROM catalog.unused_app_databases(%s)", (service,)).fetchall()
    return [(str(row[0]), row[3], row[4]) for row in rows]


def forget(steps, operation):
    steps.sql(
        "UPDATE catalog.app_databases SET closed_at=clock_timestamp() WHERE operation_id=%s RETURNING closed_at",
        operation,
    )


def remove(steps, service, generation=1):
    return request_change(steps.database, service, kind="delete", generation=generation)


def test_an_app_is_connected_by_a_release_of_the_same_version(steps, orders):
    assert view(steps)["database"] is None and view(steps, orders)["used_by"] == []
    accepted = use(steps, orders)
    operation, first = accepted["operation_id"], steps.created["operation"]
    assert (accepted["kind"], accepted["generation"]) == ("release", 2)
    request = shown(steps.database, operation)
    assert (request["trigger"], request["version_of"], request["chosen_database"]) == (
        "database",
        first,
        "orders",
    )
    assert request["requested_source_commit"] == FIRST
    # From this moment on, the database is spoken for.
    with pytest.raises(Conflict, match="sample uses this database"):
        remove(steps, orders)

    write = deploy(steps, operation)
    found = steps.delivery.snapshot(operation)
    assert found["app"]["database"] == {"service_id": orders, "secret": secret_name(operation)}
    files = bundle(found)
    deployment = files[f"services/{steps.service}/deployment.json"]
    assert secret_name(operation) in deployment and "postgresql://" not in "".join(files.values())
    assert json.loads(files[f"services/{steps.service}/release.json"])["app"]["database"] == orders
    # Its Secret may be in use from now on, so nobody makes another password.
    assert opened(steps, operation) is None
    result = steps.prove(operation, write)
    assert (result["app_commit"], result["generation"]) == (FIRST, 2)
    assert view(steps)["database"] == {"id": orders, "name": "orders"}
    assert view(steps, orders)["used_by"] == [{"id": steps.service, "name": "sample"}]
    assert unused(steps) == []
    labels = {r["label"]: r["value"] for r in operation_evidence(shown(steps.database, operation))["records"]}
    assert labels["Database"] == "orders"


def test_every_later_version_keeps_it(steps, orders):
    connection = connected(steps, orders)
    kept = {"service_id": orders, "secret": secret_name(connection)}
    pushed, _ = steps.released(SECOND, 2)
    assert steps.delivery.snapshot(pushed)["app"]["database"] == kept
    # Also an earlier version that somebody wants back. It goes back in the code, not in the settings.
    before = earlier(steps, steps.created["operation"], 3)["operation_id"]
    deploy(steps, before)
    assert steps.delivery.snapshot(before)["app"]["database"] == kept
    assert unused(steps) == []


def test_an_app_that_is_not_healthy_with_it_goes_back_without_it(steps, orders):
    operation = use(steps, orders)["operation_id"]
    deploy(steps, operation)
    back = go_back(steps, operation)["operation_id"]
    # Until the way back is finished, nothing is taken from the version that still runs.
    assert unused(steps) == []
    write = deploy(steps, back)
    assert "database" not in steps.delivery.snapshot(back)["app"]
    steps.prove(back, write)
    assert view(steps)["database"] is None and shown(steps.database, operation)["result"]["reason"] == BAD
    assert unused(steps) == [(operation, True, True)]
    forget(steps, operation)
    assert unused(steps) == []
    remove(steps, orders)


def test_a_request_that_stops_early_leaves_nothing_behind_either(steps, orders):
    operation = use(steps, orders)["operation_id"]
    steps.begin(operation)
    assert opened(steps, operation) == {"service_id": steps.service, "database_id": orders}
    # A second attempt finds what the first one has written down.
    assert opened(steps, operation) == {"service_id": steps.service, "database_id": orders}
    close(steps.database, operation, "The database did not answer.")
    assert unused(steps) == [(operation, True, True)] and view(steps)["database"] is None
    # The next try is a request of its own, and the first one stays forgotten.
    again = connected(steps, orders, 2)
    assert unused(steps) == [(operation, False, False)]
    assert steps.delivery.snapshot(again)["app"]["database"]["secret"] == secret_name(again)


def test_disconnecting_is_a_release_too(steps, orders):
    connection = connected(steps, orders)
    operation = use(steps, None, 2)["operation_id"]
    request = shown(steps.database, operation)
    assert (request["changes_database"], request["chosen_database"]) == (True, None)
    write = deploy(steps, operation)
    assert opened(steps, operation) is None and "database" not in steps.delivery.snapshot(operation)["app"]
    # The version before still runs and still needs it.
    assert unused(steps) == []
    with pytest.raises(Conflict, match="sample uses this database"):
        remove(steps, orders)
    steps.prove(operation, write)
    assert view(steps)["database"] is None and unused(steps) == [(connection, True, True)]
    remove(steps, orders)


def test_another_database_takes_the_place_of_the_first_one(steps, orders):
    first = connected(steps, orders)
    second = connected(steps, make(steps, "archive"), 2)
    assert view(steps)["database"]["name"] == "archive"
    # The user of the first one is locked. The app still needs its way out for the second one.
    assert unused(steps) == [(first, True, False)]
    # Back to the first one, before anybody has cleaned up. Then its user is in use again.
    third = connected(steps, orders, 3)
    assert unused(steps) == [(first, False, False), (second, True, False)]
    forget(steps, first)
    forget(steps, second)
    assert unused(steps) == [] and view(steps)["database"]["name"] == "orders" and third


def test_an_app_can_begin_with_a_database(steps, orders):
    def ask(chosen, name):
        request = {"name": name, "team": "demo-team", "template": "own-app", "environment": "dev"}
        with steps.api_catalog() as pool:
            return Catalog(pool).create(
                steps.database.issuer,
                DEVELOPER,
                str(uuid4()),
                request | {"inputs": INPUTS, "database": chosen},
            )

    accepted = ask(orders, "shop")
    service, operation = str(accepted["service_id"]), str(accepted["operation_id"])
    found = steps.sql("SELECT catalog.database_of(%s) AS r", operation)["r"]
    assert found == {"database": {"service_id": orders, "secret": secret_name(operation)}}
    assert opened(steps, operation) == {"service_id": service, "database_id": orders}
    with pytest.raises(Conflict, match="shop uses this database. Disconnect it there first"):
        remove(steps, orders)
    # It is not connected before it runs.
    assert view(steps, service)["database"] is None
    # Nothing is left of a request with a wrong choice, not even its name.
    with pytest.raises(Conflict, match="same team that is ready"):
        ask(str(uuid4()), "bakery")
    ask(orders, "bakery")
    with pytest.raises(Conflict, match="bakery and shop use this database"):
        remove(steps, orders)
    # Cancelled before anybody began. Then the database is free again.
    remove(steps, service)
    with pytest.raises(Conflict) as refused:
        remove(steps, orders)
    assert str(refused.value).startswith("bakery uses")


@pytest.mark.parametrize("wrong", ["unknown", "not ready", "no database", "going away", "another team"])
def test_only_a_ready_database_of_the_team_can_be_chosen(steps, orders, wrong):
    chosen = orders
    if wrong == "unknown":
        chosen = str(uuid4())
    if wrong == "not ready":
        chosen = make(steps, "later", ready=False)
    if wrong == "no database":
        chosen = make(steps, "files", "storage-bucket", inputs={})
    if wrong == "going away":
        remove(steps, orders)
    if wrong == "another team":
        # Even for somebody who may write in both of them.
        steps.sql(
            "WITH made AS (INSERT INTO catalog.teams(id,slug) VALUES(gen_random_uuid(),'others') RETURNING id) "
            "INSERT INTO catalog.memberships(team_id,issuer,subject,role) "
            "SELECT id,%s,%s,'writer' FROM made RETURNING role",
            *(steps.database.issuer, DEVELOPER),
        )
        chosen = make(steps, "theirs", team="others")
    with pytest.raises(Conflict, match="same team that is ready"):
        use(steps, chosen)
    assert view(steps)["generation"] == 1


def test_a_choice_has_to_change_something(steps, orders):
    with pytest.raises(Conflict, match="uses already"):
        use(steps, None)
    connected(steps, orders)
    with pytest.raises(Conflict, match="uses already"):
        use(steps, orders, 2)
    request = {"name": "plain", "team": "demo-team", "template": "python-http", "environment": "dev"}
    with steps.api_catalog() as pool:
        plain = Catalog(pool).create(steps.database.issuer, DEVELOPER, str(uuid4()), request)
    with pytest.raises(Conflict, match="does not support that change"):
        use(steps, orders, service=str(plain["service_id"]))


def test_whoever_asks_again_gets_the_first_answer(steps, orders):
    key = str(uuid4())
    first = use(steps, orders, key=key)
    steps.prove(first["operation_id"], deploy(steps, first["operation_id"]))
    steps.released(SECOND, 2)
    # Another version runs by now. That was no part of the question.
    again = use(steps, orders, key=key)
    assert (again["operation_id"], again["replayed"]) == (first["operation_id"], True)
    with pytest.raises(Conflict, match="different inputs"):
        use(steps, None, key=key)


def test_only_the_team_can_choose(steps, orders):
    with pytest.raises(NotFound):
        use(steps, orders, who=OUTSIDER)
    with pytest.raises(Forbidden):
        use(steps, orders, who=READER)


def test_a_push_waits_while_the_app_is_being_connected(steps, orders):
    switch(steps)
    operation = use(steps, orders)["operation_id"]
    assert push(steps, SECOND) is None
    steps.prove(operation, deploy(steps, operation))
    assert push(steps, SECOND)["generation"] == 3


def test_a_deleted_app_gives_everything_back(steps, orders):
    connection = connected(steps, orders)
    deletion = remove(steps, steps.service, 2)["operation_id"]
    # Its deletion runs. The watch leaves the app alone, and only the deletion itself may take the user away.
    assert unused(steps) == [] and unused(steps, steps.service) == [(connection, True, True)]
    with pytest.raises(Conflict, match="sample uses this database"):
        remove(steps, orders)
    forget(steps, connection)
    with psycopg.connect(steps.database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.operations SET state='running' WHERE id=%s", (deletion,))
        c.execute(
            "UPDATE catalog.operations SET state='succeeded',finished_at=clock_timestamp(),result='{}' "
            "WHERE id=%s",
            (deletion,),
        )
        c.execute("UPDATE catalog.services SET observed_health='absent' WHERE id=%s", (steps.service,))
    assert unused(steps, steps.service) == [] and view(steps, orders)["used_by"] == []
    remove(steps, orders)


@pytest.mark.parametrize("first", ["connect", "delete"])
def test_two_requests_in_the_same_moment(steps, orders, first):
    """Somebody connects an app and somebody else deletes the database. The second one hears a no."""
    issuer, statements = (
        steps.database.issuer,
        {
            "connect": ("SELECT catalog.accept_database_change(%s,%s,%s,%s,1,%s)", [steps.service], [orders]),
            "delete": ("SELECT catalog.accept_service_change(%s,%s,%s,%s,'delete',1,NULL)", [orders], []),
        },
    )
    second, outcome = next(name for name in statements if name != first), []

    def ask(connection, name):
        statement, service, more = statements[name]
        connection.execute(statement, [issuer, DEVELOPER, *service, str(uuid4()), *more])

    def wait():
        try:
            with psycopg.connect(steps.database.conninfo("api")) as other:
                ask(other, second)
            outcome.append("accepted")
        except RaiseException as error:
            outcome.append(error.diag.message_primary)

    with psycopg.connect(steps.database.conninfo("api")) as connection:
        ask(connection, first)
        thread = threading.Thread(target=wait)
        thread.start()
        thread.join(0.7)
        # It waits for the first one, and does not decide with what it saw before.
        assert outcome == []
        connection.commit()
        thread.join(5)
    assert outcome == [{"connect": "DATABASE_IN_USE", "delete": "DATABASE_NOT_AVAILABLE"}[first]]


@pytest.mark.parametrize("role", ["api", "worker", "release_worker", "dispatcher", "git_publisher"])
def test_only_the_operator_makes_and_forgets(steps, orders, role):
    operation = use(steps, orders)["operation_id"]
    for statement, values in [
        ("SELECT catalog.open_app_database(%s)", [operation]),
        ("SELECT * FROM catalog.unused_app_databases(NULL)", []),
        ("SELECT * FROM catalog.app_databases", []),
        ("SELECT catalog.database_of(%s)", [operation]),
    ]:
        with psycopg.connect(steps.database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
            c.execute(statement, values)


def test_the_choice_of_a_request_stays_as_it_was(steps, orders):
    operation = use(steps, orders)["operation_id"]
    with pytest.raises(psycopg.Error):
        steps.sql(
            "UPDATE catalog.operations SET request=request-'database' WHERE id=%s RETURNING id", operation
        )
    with psycopg.connect(steps.database.conninfo("owner"), row_factory=dict_row) as c:
        saved = c.execute("SELECT request FROM catalog.operations WHERE id=%s", (operation,)).fetchone()
    assert saved["request"]["database"] == orders
