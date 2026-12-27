# ruff: noqa: F811
"""An agent proposes, a person decides, and exactly what was proposed becomes a request."""

import json
from dataclasses import replace
from uuid import UUID, uuid4

import httpx
import jwt
import psycopg
import pytest
from conftest import DEVELOPER, OUTSIDER, READER
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from test_template_requests import owner  # noqa: F401

from platform_api.app import create_app
from platform_api.auth import TokenVerifier
from platform_core.catalog import Catalog, Conflict, Forbidden, NotFound, explained

pytestmark = pytest.mark.integration
WHY = "The report needs a place for its files."


@pytest.fixture
def issuer(catalog_settings):
    return catalog_settings.issuer


@pytest.fixture
def catalog(catalog_settings):
    with ConnectionPool(
        catalog_settings.conninfo(), min_size=1, max_size=4, kwargs={"row_factory": dict_row}
    ) as pool:
        yield Catalog(pool)


@pytest.fixture(autouse=True)
def nothing_waits(owner):
    """The tests share one catalog, and a person has at most five open proposals."""
    yield
    owner.execute(
        "UPDATE catalog.proposals SET decision='withdrawn',decided_at=clock_timestamp() WHERE decision IS NULL"
    )


@pytest.fixture
def portal(catalog_settings, signing_key):
    """The API as the portal sees it: it accepts only the sign-ins of the portal."""
    settings = replace(catalog_settings, client_id="platform-portal")
    verifier = TokenVerifier(settings)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    public.update(kid="local-test-key", alg="RS256", use="sig")
    verifier.keys.fetch_data = lambda: {"keys": [public]}
    github = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200)))
    with TestClient(create_app(settings, verifier, github=github)) as client:
        yield client


@pytest.fixture
def signed(token):
    def headers(who=DEVELOPER, **claims):
        return {"Authorization": f"Bearer {token(sub=who, azp='platform-portal', **claims)}"}

    return headers


def bucket(name=None):
    return {
        "name": name or "files-" + uuid4().hex[:12],
        "team": "demo-team",
        "template": "storage-bucket",
        "environment": "dev",
        "inputs": {"keep_versions": True},
    }


def propose(catalog, issuer, request=None, who=DEVELOPER, why=WHY):
    request = request or bucket()
    return catalog.propose(issuer, who, "Test agent", "create", request["team"], request, why)


def confirm(portal, signed, proposal, digest=None, who=DEVELOPER, **claims):
    return portal.post(
        f"/v1/proposals/{proposal['id']}/confirm",
        json={"digest": digest or proposal["digest"]},
        headers=signed(who, **claims),
    )


def services(owner, name):
    return owner.execute("SELECT count(*) FROM catalog.services WHERE name=%s", (name,)).fetchone()[0]


def test_nothing_happens_before_the_yes_and_then_exactly_what_was_proposed(
    catalog, issuer, portal, signed, owner
):
    request = bucket()
    made = propose(catalog, issuer, request)
    assert (made["state"], made["yours"], made["agent"]) == ("open", True, "Test agent")
    assert services(owner, request["name"]) == 0
    listed = portal.get("/v1/proposals", headers=signed()).json()
    assert listed[0]["id"] == str(made["id"]) and listed[0]["request"] == request
    assert listed[0]["monthly"] == 0 and listed[0]["reason"] == WHY

    accepted = confirm(portal, signed, made)
    assert accepted.status_code == 202 and accepted.json()["replayed"] is False
    operation = accepted.json()["operation_id"]
    saved, subject, state = owner.execute(
        "SELECT request,subject,state FROM catalog.operations WHERE id=%s", (operation,)
    ).fetchone()
    assert (saved, subject, state) == (request, DEVELOPER, "accepted")
    # Whoever looks at the request later sees that an agent asked for it.
    shown = portal.get(f"/v1/operations/{operation}", headers=signed()).json()
    assert shown["proposed_by"] == "Test agent"
    proof = portal.get(f"/v1/operations/{operation}/evidence", headers=signed()).json()["records"]
    assert [r["value"] for r in proof if r["label"] == "Proposed by an agent"] == ["Test agent"]

    # A second click, or a lost answer, does not make a second one.
    again = confirm(portal, signed, made)
    assert again.status_code == 202 and again.json()["operation_id"] == operation and again.json()["replayed"]
    assert services(owner, request["name"]) == 1
    after = portal.get(f"/v1/proposals/{made['id']}", headers=signed()).json()
    assert (after["state"], after["operation_id"]) == ("confirmed", operation)


def test_a_yes_counts_only_for_what_the_person_has_read(catalog, issuer, portal, signed):
    made, other = propose(catalog, issuer), propose(catalog, issuer)
    wrong = confirm(portal, signed, made, digest=other["digest"])
    assert wrong.status_code == 409 and "not the proposal that you have read" in wrong.json()["detail"]
    assert catalog.proposal(issuer, DEVELOPER, made["id"])["state"] == "open"
    assert confirm(portal, signed, made).status_code == 202


def test_a_no_is_final(catalog, issuer, portal, signed, owner):
    made = propose(catalog, issuer)
    answer = portal.post(f"/v1/proposals/{made['id']}/decline", headers=signed())
    assert answer.status_code == 200 and answer.json()["state"] == "declined"
    assert portal.post(f"/v1/proposals/{made['id']}/decline", headers=signed()).status_code == 200
    late = confirm(portal, signed, made)
    assert late.status_code == 409 and late.json()["detail"] == "This proposal is not open any more"
    assert services(owner, made["request"]["name"]) == 0
    with pytest.raises(Conflict):
        catalog.turn_down(issuer, DEVELOPER, made["id"], "withdrawn")


def test_it_ends_by_itself_and_can_be_proposed_again(catalog, issuer, portal, signed, owner):
    made = propose(catalog, issuer)
    owner.execute(
        "UPDATE catalog.proposals SET expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",
        (made["id"],),
    )
    assert catalog.proposal(issuer, DEVELOPER, made["id"])["state"] == "expired"
    assert confirm(portal, signed, made).status_code == 409
    again = propose(catalog, issuer, made["request"])
    assert again["id"] != made["id"] and again["state"] == "open"
    assert catalog.proposal(issuer, DEVELOPER, made["id"])["state"] == "expired"


def test_the_same_proposal_is_there_once_and_a_lost_agent_cannot_flood_the_portal(catalog, issuer):
    first = propose(catalog, issuer)
    assert propose(catalog, issuer, first["request"])["id"] == first["id"]
    for _ in range(4):
        propose(catalog, issuer)
    with pytest.raises(Conflict, match="Five proposals are waiting"):
        propose(catalog, issuer)
    # A place is free as soon as somebody decides, or the agent takes one back.
    catalog.turn_down(issuer, DEVELOPER, first["id"], "withdrawn")
    assert propose(catalog, issuer)["state"] == "open"


def test_a_name_that_is_taken_is_found_at_once_and_again_at_the_end(catalog, issuer, portal, signed, owner):
    request = bucket()
    made = propose(catalog, issuer, request)
    # Somebody else is faster.
    catalog.create(issuer, DEVELOPER, uuid4().hex, request | {"inputs": {"keep_versions": False}})
    with pytest.raises(Conflict, match="already reserved"):
        propose(catalog, issuer, bucket(request["name"]) | {"inputs": {"keep_versions": False}})
    refused = confirm(portal, signed, made)
    assert refused.status_code == 409 and "already reserved" in refused.json()["detail"]
    # The decision was not saved without its request, so the person can still say no.
    assert catalog.proposal(issuer, DEVELOPER, made["id"])["state"] == "open"
    assert services(owner, request["name"]) == 1


def test_only_writers_of_the_team_decide_and_only_in_the_portal(
    catalog, issuer, portal, client, signed, headers
):
    made = propose(catalog, issuer)
    assert confirm(portal, signed, made, who=READER).status_code == 403
    assert confirm(portal, signed, made, scope="platform:read").status_code == 403
    assert confirm(portal, signed, made, who=OUTSIDER).status_code == 404
    assert portal.get(f"/v1/proposals/{made['id']}", headers=signed(OUTSIDER)).status_code == 404
    assert made["id"] not in {p["id"] for p in portal.get("/v1/proposals", headers=signed(OUTSIDER)).json()}
    # A reader sees it, like every request of the team.
    assert portal.get(f"/v1/proposals/{made['id']}", headers=signed(READER)).json()["yours"] is False
    # The command line signs in with another program. An agent could use that one.
    path = f"/v1/proposals/{made['id']}"
    for answer in (
        client.post(path + "/confirm", json={"digest": made["digest"]}, headers=headers),
        client.post(path + "/decline", headers=headers),
    ):
        assert answer.status_code == 403 and answer.json()["detail"] == "Decide about agents in the portal"
    assert portal.post(path + "/confirm", json={"digest": made["digest"]}).status_code == 401
    assert catalog.proposal(issuer, DEVELOPER, made["id"])["state"] == "open"


def test_whoever_may_not_ask_has_no_agent_that_asks(catalog, issuer, owner):
    with pytest.raises(Forbidden):
        propose(catalog, issuer, who=READER)
    with pytest.raises(Forbidden):
        propose(catalog, issuer, who=OUTSIDER)
    foreign = catalog.create(issuer, OUTSIDER, uuid4().hex, bucket() | {"team": "other-team"})["service_id"]
    with pytest.raises(NotFound):
        catalog.propose(
            issuer,
            DEVELOPER,
            "Test agent",
            "release",
            "demo-team",
            {"expected_generation": 1, "version_of": None},
            WHY,
            service_id=UUID(str(foreign)),
        )


def test_only_the_person_of_the_agent_can_take_it_back(catalog, issuer, owner):
    colleague = str(uuid4())
    owner.execute(
        "INSERT INTO catalog.memberships(team_id,issuer,subject,role) "
        "SELECT id,%s,%s,'writer' FROM catalog.teams WHERE slug='demo-team'",
        (issuer, colleague),
    )
    try:
        made = propose(catalog, issuer)
        with pytest.raises(NotFound):
            catalog.turn_down(issuer, colleague, made["id"], "withdrawn")
        # But every writer of the team may decide, as everybody could have asked for it.
        assert catalog.proposal(issuer, colleague, made["id"])["yours"] is False
        accepted = catalog.confirm(issuer, colleague, made["id"], made["digest"])
        subject = owner.execute(
            "SELECT subject FROM catalog.operations WHERE id=%s", (accepted["operation_id"],)
        ).fetchone()[0]
        assert subject == colleague
    finally:
        owner.execute("DELETE FROM catalog.memberships WHERE subject=%s", (colleague,))


def test_a_person_can_stop_all_agents_at_once(catalog, issuer, portal, client, signed, headers, owner):
    made = propose(catalog, issuer)
    told = portal.get("/v1/agents", headers=signed()).json()
    # This platform has no entrance for agents, but the switch belongs to the person.
    assert told == {"address": None, "client_id": None, "allowed": True}
    off = portal.put("/v1/agents", json={"allowed": False}, headers=signed())
    assert off.json() == {"allowed": False}
    try:
        assert catalog.proposal(issuer, DEVELOPER, made["id"])["state"] == "withdrawn"
        assert confirm(portal, signed, made).status_code == 409
        with pytest.raises(Conflict, match="switched agents off"):
            propose(catalog, issuer)
        # Nobody but this person in the portal can switch them on again.
        assert client.put("/v1/agents", json={"allowed": True}, headers=headers).status_code == 403
        portal.put("/v1/agents", json={"allowed": True}, headers=signed(READER))
        assert catalog.agents_allowed(issuer, DEVELOPER) is False
        assert portal.put("/v1/agents", json={"allowed": "yes"}, headers=signed()).status_code == 422
    finally:
        portal.put("/v1/agents", json={"allowed": True}, headers=signed())
    assert propose(catalog, issuer)["state"] == "open"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE catalog.proposals SET decision='confirmed',decided_at=now()",
        "UPDATE catalog.proposals SET request='{}'",
        "DELETE FROM catalog.proposals",
        "INSERT INTO catalog.agent_access(issuer,subject,allowed) VALUES('a','b',true)",
        "INSERT INTO catalog.proposals(team_id) SELECT id FROM catalog.teams",
    ],
)
def test_the_api_cannot_change_one_directly(catalog, issuer, catalog_settings, statement):
    propose(catalog, issuer)
    with psycopg.connect(catalog_settings.conninfo()) as connection:
        with pytest.raises(InsufficientPrivilege):
            connection.execute(statement)


def test_another_request_cannot_pass_itself_off_as_the_result(catalog, issuer, owner):
    made = propose(catalog, issuer)
    other = catalog.create(issuer, DEVELOPER, uuid4().hex, bucket())["operation_id"]
    owner.execute(
        "UPDATE catalog.proposals SET decision='confirmed',decided_at=clock_timestamp() WHERE id=%s",
        (made["id"],),
    )
    with pytest.raises(Conflict, match="not open"):
        with catalog.pool.connection() as connection:
            with explained():
                connection.execute("SELECT catalog.fulfil_proposal(%s,%s)", (made["id"], other))
