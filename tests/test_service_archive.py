"""Deleted services leave the lists and can come back. Nothing about them is erased."""

from uuid import uuid4

import psycopg
import pytest
from conftest import OUTSIDER, READER
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb
from test_template_requests import (  # noqa: F401
    ABSENT,
    OTHER_PLAN,
    PLAN,
    SOURCE,
    TEMPLATE,
    VERIFIED,
    ask,
    call,
    owner,
)

pytestmark = pytest.mark.integration


def put(client, headers, services, archived=True):
    return client.put("/v1/archive", json={"services": services, "archived": archived}, headers=headers)


def listed(client, headers, archived=False):
    """The whole list. The tests share one catalog, so nobody knows how long it is."""
    rows, query = [], {"limit": 100} | ({"archived": True} if archived else {})
    while len(
        page := client.get("/v1/services", params=query | {"offset": len(rows)}, headers=headers).json()
    ):
        rows += page
    return {row["id"]: row for row in rows}


@pytest.fixture
def cancelled(client, headers, owner):  # noqa: F811
    """A request that nobody has started. Nothing was ever made for it."""
    accepted = ask(client, headers).json()
    call(owner, "refuse_terraform", accepted["operation_id"], "Nobody needs it any more")
    return accepted["service_id"]


@pytest.fixture
def deleted(client, headers, owner):  # noqa: F811
    accepted = ask(client, headers).json()
    service = accepted["service_id"]
    call(owner, "begin_terraform", accepted["operation_id"], TEMPLATE, PLAN, SOURCE)
    call(owner, "finish_terraform", accepted["operation_id"], PLAN, Jsonb(VERIFIED))
    key = headers | {"Idempotency-Key": uuid4().hex}
    removal = client.delete(f"/v1/services/{service}?expected_generation=1", headers=key).json()
    call(owner, "begin_terraform", removal["operation_id"], TEMPLATE, OTHER_PLAN, SOURCE)
    call(owner, "finish_terraform", removal["operation_id"], OTHER_PLAN, Jsonb(ABSENT))
    return service


def test_what_is_gone_leaves_the_list_and_comes_back(client, headers, deleted, cancelled):
    before = listed(client, headers)
    assert before[deleted]["archived_at"] is None
    both = [deleted, cancelled]
    assert put(client, headers, both).json() == {"archived": True, "moved": 2}
    assert not listed(client, headers).keys() & set(both)
    kept = listed(client, headers, archived=True)
    # The same rows as before. Only the time is new.
    assert all(kept[one]["archived_at"] and kept[one] | {"archived_at": None} == before[one] for one in both)
    # Doing it again changes nothing, not even who did it first or when.
    assert put(client, headers, both).json()["moved"] == 0
    assert listed(client, headers, archived=True) == kept

    assert put(client, headers, [deleted], archived=False).json() == {"archived": False, "moved": 1}
    assert listed(client, headers)[deleted] == before[deleted]
    assert cancelled in listed(client, headers, archived=True)
    assert put(client, headers, [deleted], archived=False).json()["moved"] == 0


def test_a_page_of_the_list_has_no_holes(client, headers, deleted, cancelled):
    # They are left out before the API counts. Otherwise a page could look empty with new services behind it.
    before = list(listed(client, headers))
    assert before[-2:] == [deleted, cancelled]
    put(client, headers, [deleted])
    left = [one for one in before if one != deleted]
    last = client.get("/v1/services", params={"limit": 2, "offset": len(left) - 2}, headers=headers)
    assert [row["id"] for row in last.json()] == left[-2:]


def test_nothing_about_it_is_erased(client, headers, deleted, owner):  # noqa: F811
    paths = [f"/v1/services/{deleted}/operations", "/v1/spending"]

    def seen():
        history, costs = (client.get(path, headers=headers).json() for path in paths)
        return history["items"], [row for row in costs["items"] if row["service_id"] == deleted]

    before = seen()
    assert len(before[0]) == 2 and before[1]
    put(client, headers, [deleted])
    assert seen() == before
    service = client.get(f"/v1/services/{deleted}", headers=headers).json()
    assert service["archived_at"] and service["observed_health"] == "absent"
    # Its name stays reserved, as after every deletion.
    again = ask(client, headers, name=service["name"])
    assert again.status_code == 409 and "already reserved" in again.json()["detail"]


@pytest.mark.parametrize("state", ["waiting", "created", "being deleted"])
def test_what_exists_or_could_stays_in_sight(client, headers, owner, deleted, state):  # noqa: F811
    accepted = ask(client, headers).json()
    service, operation = accepted["service_id"], accepted["operation_id"]
    if state != "waiting":
        call(owner, "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)
        call(owner, "finish_terraform", operation, PLAN, Jsonb(VERIFIED))
    if state == "being deleted":
        key = headers | {"Idempotency-Key": uuid4().hex}
        client.delete(f"/v1/services/{service}?expected_generation=1", headers=key)
    refused = put(client, headers, [deleted, service])
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Only a deleted or cancelled service can go into the archive"
    # All of them or none.
    assert {deleted, service} <= listed(client, headers).keys()


def test_only_writers_of_the_team_decide(client, headers, token, deleted):
    def as_user(**claims):
        return {"Authorization": f"Bearer {token(**claims)}"}

    assert put(client, as_user(sub=READER), [deleted]).status_code == 403
    assert put(client, as_user(scope="platform:read"), [deleted]).status_code == 403
    # Another team does not even learn that it exists.
    assert put(client, as_user(sub=OUTSIDER), [deleted]).status_code == 404
    assert put(client, headers, [deleted, str(uuid4())]).status_code == 404
    assert client.put("/v1/archive", json={"services": [deleted], "archived": True}).status_code == 401
    assert deleted in listed(client, headers)
    put(client, headers, [deleted])
    assert put(client, as_user(sub=READER), [deleted], archived=False).status_code == 403
    assert deleted in listed(client, as_user(sub=READER), archived=True)
    assert deleted not in listed(client, as_user(sub=OUTSIDER), archived=True)


@pytest.mark.parametrize(
    "body",
    [
        {"services": [], "archived": True},
        {"services": [str(uuid4())] * 101, "archived": True},
        {"services": ["everything"], "archived": True},
        {"services": [str(uuid4())], "archived": "yes"},
        {"services": [str(uuid4())]},
        {"services": [str(uuid4())], "archived": True, "erase": True},
    ],
)
def test_an_unclear_request_is_refused(client, headers, body):
    assert client.put("/v1/archive", json=body, headers=headers).status_code == 422


def test_naming_a_service_twice_moves_it_once(client, headers, deleted):
    assert put(client, headers, [deleted, deleted]).json()["moved"] == 1


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM catalog.archived_services",
        "UPDATE catalog.archived_services SET archived_at=now()",
        "SELECT subject FROM catalog.archived_services",
    ],
)
def test_the_api_cannot_write_it_directly_or_read_who_it_was(catalog_settings, statement):
    with psycopg.connect(catalog_settings.conninfo()) as connection:
        with pytest.raises(InsufficientPrivilege):
            connection.execute(statement)
