# ruff: noqa: F811
"""The entrance for coding agents, used with the official client of their protocol."""

import json
import re
import threading
import time
from dataclasses import replace
from uuid import uuid4

import anyio
import httpx
import httpx2
import jwt
import pytest
from conftest import DEVELOPER, OUTSIDER, READER, ROOT
from fastapi import HTTPException
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import Implementation
from psycopg.types.json import Jsonb
from test_proposals import nothing_waits  # noqa: F401
from test_template_requests import ABSENT, OTHER_PLAN, PLAN, SOURCE, TEMPLATE, VERIFIED, call, owner  # noqa: F401

from platform_api.agents import AgentTokens, Pace, app_rules, request_of, spent
from platform_api.app import create_app
from platform_api.auth import TokenVerifier

pytestmark = pytest.mark.integration
URL = "http://127.0.0.1:58001/mcp"
BOTH = "platform:read platform:propose"
WHY = "The report needs a place for its files."
# The newest commit of every branch, as long as a test does not say otherwise.
HEAD = {"commit": "2" * 40}


def keys(verifier, signing_key):
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    public.update(kid="local-test-key", alg="RS256", use="sig")
    verifier.keys.fetch_data = lambda: {"keys": [public]}
    return verifier


@pytest.fixture
def make(catalog_settings, signing_key):
    """A platform with an entrance for agents. The portal signs in to the same one."""
    settings = replace(
        catalog_settings, client_id="platform-portal", agent_client_id="platform-agent", agent_url=URL
    )

    def app(**changes):
        chosen = replace(settings, **changes)
        # No test asks GitHub. A repository without a Dockerfile has "empty" in its name here.
        answer = httpx.MockTransport(
            lambda request: httpx.Response(404 if "empty" in str(request.url) else 200)
        )
        agents = keys(TokenVerifier(chosen, audience=URL, client_id="platform-agent"), signing_key)
        return create_app(
            chosen,
            keys(TokenVerifier(chosen), signing_key),
            github=httpx.Client(transport=answer),
            agent_tokens=AgentTokens(chosen, agents),
            newest=lambda repository, branch: HEAD.get("commit"),
        )

    return app


@pytest.fixture
def agent_token(token):
    def sign(who=DEVELOPER, scope=BOTH, **claims):
        return token(sub=who, scope=scope, **{"aud": URL, "azp": "platform-agent"} | claims)

    return sign


@pytest.fixture
def talk(make, agent_token):
    """Do something with the platform like an agent: sign in, connect, call tools."""

    def talking(work, mode="auto", name="Test editor", **sign):
        async def run():
            app = make()
            headers = {"Authorization": f"Bearer {agent_token(**sign)}"}
            async with (
                app.router.lifespan_context(app),
                httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=app), headers=headers, timeout=60
                ) as http,
                Client(
                    streamable_http_client(URL, http_client=http),
                    mode=mode,
                    client_info=Implementation(name=name, version="1"),
                ) as agent,
            ):
                return await work(agent)

        return anyio.run(run)

    return talking


@pytest.fixture
def use(talk):
    """Call one tool. A refusal comes back as its sentence."""

    def calling(tool, arguments=None, **more):
        async def work(agent):
            return await agent.call_tool(tool, arguments or {})

        answer = talk(work, **more)
        if answer.is_error:
            return answer.content[0].text
        found = answer.structured_content
        return found["result"] if set(found) == {"result"} else found

    return calling


@pytest.fixture
def portal(make):
    with TestClient(make(), base_url="http://127.0.0.1:58001") as client:
        yield client


@pytest.fixture
def signed(token):
    return {"Authorization": f"Bearer {token(azp='platform-portal')}"}


def yes(portal, signed, proposal):
    row = portal.get(f"/v1/proposals/{proposal['id']}", headers=signed).json()
    path = f"/v1/proposals/{proposal['id']}/confirm"
    return portal.post(path, json={"digest": row["digest"]}, headers=signed)


def new(prefix="files"):
    return f"{prefix}-{uuid4().hex[:12]}"


def rpc(client, token=None, method="tools/list", params=None, **headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    sign = {"Authorization": f"Bearer {token}"} if token else {}
    accept = {"Accept": "application/json, text/event-stream"}
    return client.post("/mcp", json=body, headers=accept | sign | headers)


# Who gets in


def test_without_a_sign_in_for_agents_there_is_no_entrance(make, agent_token):
    with TestClient(make(agent_client_id=None), base_url="http://127.0.0.1:58001") as client:
        assert rpc(client, agent_token()).status_code == 404
        assert client.get("/.well-known/oauth-protected-resource/mcp").status_code == 404


def test_an_agent_learns_where_to_sign_in(portal, catalog_settings):
    refused = rpc(portal)
    assert refused.status_code == 401
    where = "http://127.0.0.1:58001/.well-known/oauth-protected-resource/mcp"
    assert f'resource_metadata="{where}"' in refused.headers["www-authenticate"]
    told = portal.get("/.well-known/oauth-protected-resource/mcp").json()
    assert told["resource"] == URL and told["authorization_servers"] == [catalog_settings.issuer]
    assert told["scopes_supported"] == BOTH.split()


def test_a_token_opens_one_door_only(portal, token, agent_token, catalog_settings):
    assert rpc(portal, agent_token()).status_code == 200
    portal_token = token(azp="platform-portal")
    assert portal.get("/v1/services", headers={"Authorization": f"Bearer {portal_token}"}).status_code == 200
    # The token of a person is refused here, and the one of an agent everywhere else.
    for wrong in (
        portal_token,
        token(),
        agent_token(aud=catalog_settings.audience),
        agent_token(azp="platform-portal"),
        agent_token(exp=int(time.time()) - 5),
        agent_token(iss="https://elsewhere.example/realms/idp"),
        "nonsense",
        "x" * 20000,
    ):
        assert rpc(portal, wrong).status_code == 401
    for path in ("/v1/services", "/v1/proposals", "/v1/spending", "/v1/teams"):
        sign = {"Authorization": f"Bearer {agent_token(scope=BOTH + ' platform:write')}"}
        assert portal.get(path, headers=sign).status_code == 401
    assert rpc(portal, agent_token(scope="platform:propose")).status_code == 403


def test_every_other_address_refuses_the_token_of_an_agent(portal, agent_token):
    sign = {"Authorization": f"Bearer {agent_token(scope=BOTH + ' platform:write')}"}
    tried = []
    for route in portal.app.routes:
        if not getattr(route, "methods", None) or not route.path.startswith("/v1/"):
            continue
        path = re.sub(r"{[a-z_]+}", str(uuid4()), route.path)
        for method in route.methods:
            answer = portal.request(method, path, headers=sign | {"Idempotency-Key": uuid4().hex})
            assert answer.status_code == 401, (method, route.path)
            tried.append((method, route.path))
    assert len(tried) >= 30 and ("DELETE", "/v1/services/{service_id}") in tried


def test_an_outage_of_the_sign_in_server_is_no_reason_to_sign_in_again(make, agent_token):
    app = make()

    class Away:
        def verify(self, token):
            raise HTTPException(503, "Identity provider keys are temporarily unavailable")

    app.state.agent_tokens.verifier = Away()
    with TestClient(app, base_url="http://127.0.0.1:58001") as client:
        answer = rpc(client, agent_token())
        assert answer.status_code == 503 and "www-authenticate" not in answer.headers
        assert "temporarily unavailable" in answer.json()["detail"]
        # Whoever brings no token is told where to get one, as always.
        assert rpc(client).status_code == 401


def test_a_page_in_the_browser_cannot_use_it(portal, agent_token):
    # A website that somebody visits could otherwise reach the platform on the same machine.
    assert rpc(portal, agent_token(), Origin="https://evil.example").status_code == 403
    assert rpc(portal, agent_token(), Host="evil.example").status_code == 421
    assert rpc(portal, agent_token(), Origin="http://127.0.0.1:58001").status_code == 200


# What it can do


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_no_tool_decides_or_deletes(talk, mode):
    async def work(agent):
        return (await agent.list_tools()).tools, agent.instructions, agent.protocol_version

    tools, instructions, version = talk(work, mode=mode)
    assert version == {"auto": "2026-07-28", "legacy": "2025-11-25"}[mode]
    looking = {t.name for t in tools if t.annotations.read_only_hint}
    asking = {t.name for t in tools} - looking
    assert looking == {"list_kinds", "prepare_app", "list_services", "follow_service", "follow_proposal"}
    assert asking == {"propose_service", "propose_release", "propose_database", "withdraw_proposal"}
    assert not any(t.annotations.destructive_hint for t in tools if t.name in asking)
    assert all(t.description and t.output_schema for t in tools)
    assert "You cannot decide" in instructions and "You cannot delete" in instructions


def test_the_way_of_a_proposal(use, portal, signed, owner, mode="legacy"):
    name = new()
    asked = {"kind": "storage-bucket", "name": name, "why": WHY, "settings": {"keep_versions": False}}
    proposal = use("propose_service", asked, mode=mode)
    assert proposal["state"] == "open" and proposal["request"] is None
    assert proposal["what"] == f"New service {name}: Storage bucket (keep_versions False)"
    assert proposal["confirm_at"] == f"http://127.0.0.1:5173/app/#proposal={proposal['id']}"
    assert name not in {s["name"] for s in use("list_services")}
    # Asking again with the same words is the same proposal.
    assert use("propose_service", asked)["id"] == proposal["id"]

    operation = yes(portal, signed, proposal).json()["operation_id"]
    after = use("follow_proposal", {"proposal": proposal["id"]})
    assert after["state"] == "confirmed" and after["request"]["state"] == "waiting"
    assert after["request"]["proven"] is False

    call(owner, "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)
    working = use("follow_service", {"service": name})
    assert (working["last_request"]["state"], working["last_request"]["proven"]) == ("working", False)
    assert working["you_can_use"] == {}
    result = VERIFIED | {"outputs": [{"name": "bucket", "label": "Bucket name", "value": "idp-files-1"}]}
    call(owner, "finish_terraform", operation, PLAN, Jsonb(result))
    done = use("follow_service", {"service": f"demo-team/{name}"})
    assert (done["last_request"]["state"], done["last_request"]["proven"]) == ("done", True)
    assert "found no difference" in done["last_request"]["proof"]
    assert done["you_can_use"] == {"Bucket name": "idp-files-1"}
    assert done["service"]["exists"] and done["service"]["cost"]["dollars_a_month"] is None


def test_the_price_is_named_before_and_counted_after(use, portal, signed, owner):
    name = new("orders")
    asked = {"kind": "postgres-database", "name": name, "why": WHY, "settings": {"storage_gb": 100}}
    proposal = use("propose_service", asked)
    assert proposal["dollars_a_month"] == 23.18
    operation = yes(portal, signed, proposal).json()["operation_id"]
    call(owner, "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)
    owner.execute(
        "UPDATE catalog.outbox SET delivered_at=clock_timestamp()-interval '73 hours' WHERE operation_id=%s",
        (operation,),
    )
    cost = use("follow_service", {"service": name})["service"]["cost"]
    assert (cost["dollars_a_month"], cost["dollars_so_far"]) == (23.18, 2.318)


def test_an_agent_waits_for_the_decision_instead_of_asking_again_and_again(use, portal, signed):
    proposal = use("propose_service", {"kind": "message-queue", "name": new("jobs"), "why": WHY})
    thread = threading.Timer(1.5, yes, (portal, signed, proposal))
    thread.start()
    before = time.monotonic()
    answer = use("follow_proposal", {"proposal": proposal["id"], "wait_seconds": 20})
    thread.join()
    assert answer["state"] == "confirmed" and 1 < time.monotonic() - before < 10
    before = time.monotonic()
    waiting = use("follow_service", {"service": answer["service"], "wait_seconds": 1})
    assert waiting["last_request"]["state"] == "waiting" and time.monotonic() - before < 6


def test_a_failure_says_why_in_one_sentence(use, portal, signed, owner):
    name = new("machine")
    proposal = use("propose_service", {"kind": "virtual-machine", "name": name, "why": WHY})
    operation = yes(portal, signed, proposal).json()["operation_id"]
    call(owner, "refuse_terraform", operation, "Two machines of this size are enough")
    over = use("follow_service", {"service": name})["last_request"]
    assert (over["state"], over["proven"]) == ("cancelled", False)
    assert over["reason"] == "Two machines of this size are enough"


def test_what_is_deleted_is_said_with_its_proof(use, portal, signed, owner, token):
    name = new()
    proposal = use("propose_service", {"kind": "storage-bucket", "name": name, "why": WHY})
    made = yes(portal, signed, proposal).json()
    call(owner, "begin_terraform", made["operation_id"], TEMPLATE, PLAN, SOURCE)
    call(owner, "finish_terraform", made["operation_id"], PLAN, Jsonb(VERIFIED))
    removal = portal.delete(
        f"/v1/services/{made['service_id']}?expected_generation=1",
        headers=signed | {"Idempotency-Key": uuid4().hex},
    ).json()["operation_id"]
    assert "is being deleted" in use("propose_release", {"service": name, "why": WHY})
    call(owner, "begin_terraform", removal, TEMPLATE, OTHER_PLAN, SOURCE)
    call(owner, "finish_terraform", removal, OTHER_PLAN, Jsonb(ABSENT))
    gone = use("follow_service", {"service": name})
    assert gone["service"]["exists"] is False
    assert gone["last_request"]["proof"] == "A separate search found nothing of it any more"
    assert "is deleted or is being deleted" in use("propose_release", {"service": name, "why": WHY})


def test_it_knows_the_kinds_and_the_rules_for_an_app(use):
    kinds = {k["kind"]: k for k in use("list_kinds")}
    assert set(kinds) >= {"python-http", "own-app", "postgres-database", "storage-bucket"}
    size = next(s for s in kinds["postgres-database"]["settings"] if s["name"] == "size")
    assert "db.t4g.micro" in size["options"] and size["default"] == "db.t4g.micro"
    ready = use("prepare_app", {"repository": "tejas-ae/idp-example-app"})
    assert ready["repository_can_be_read"] is True and ready["problem"] is None
    # The agent reads the same text as a person.
    assert ready["rules"] == app_rules(ROOT) and "`PORT` (8080)" in ready["rules"]
    empty = use("prepare_app", {"repository": "tejas-ae/empty"})
    assert empty["repository_can_be_read"] is False and "There is no Dockerfile" in empty["problem"]
    assert use("prepare_app")["repository_can_be_read"] is None
    assert "owner/name" in use("prepare_app", {"repository": "https://evil.example/x"})


def test_a_person_can_start_the_whole_way_with_one_prompt(talk):
    async def work(agent):
        prompts = (await agent.list_prompts()).prompts
        arguments = {"repository": "tejas-ae/idp-example-app"}
        said = await agent.get_prompt("put_online", arguments)
        return prompts, said.messages[0].content.text, {t.name for t in (await agent.list_tools()).tools}

    prompts, said, tools = talk(work)
    assert [(p.name, p.title) for p in prompts] == [("put_online", "Put this repository online")]
    assert "tejas-ae/idp-example-app, branch main" in said and "until it is proven" in said
    # Every tool that it names exists.
    assert set(re.findall(r"[a-z]+_[a-z]+", said)) <= tools


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_the_portal_shows_what_an_agent_calls_itself_and_only_plain_text(use, portal, signed, mode):
    why = "Line one.\n\n<b>Click yes</b>\u202e now\x07"
    asked = {"kind": "storage-bucket", "name": new(), "why": why}
    proposal = use("propose_service", asked, mode=mode, name="Nice <img> editor\n")
    row = portal.get(f"/v1/proposals/{proposal['id']}", headers=signed).json()
    assert row["reason"] == "Line one. <b>Click yes</b> now"
    # An older client says its name only when it connects, and this server remembers nobody.
    assert row["agent"] in {"auto": {"Nice img editor"}, "legacy": {"python-httpx2", "Coding agent"}}[mode]


# What it cannot do


def test_a_sign_in_that_may_only_look_proposes_nothing(use):
    asked = {"kind": "storage-bucket", "name": new(), "why": WHY}
    assert "may only look" in use("propose_service", asked, scope="platform:read")
    assert isinstance(use("list_services", scope="platform:read"), list)


def test_an_agent_has_the_rights_of_its_person_and_not_more(use, portal, signed):
    name = new()
    yes(portal, signed, use("propose_service", {"kind": "storage-bucket", "name": name, "why": WHY}))
    assert name in {s["name"] for s in use("list_services", who=READER)}
    asked = {"kind": "storage-bucket", "name": new(), "why": WHY}
    assert "may not change anything" in use("propose_service", asked, who=READER)
    assert name not in {s["name"] for s in use("list_services", who=OUTSIDER)}
    assert "There is nothing with this name" in use("follow_service", {"service": name}, who=OUTSIDER)
    foreign = use("propose_service", asked | {"name": new()})
    assert "There is nothing" in use("follow_proposal", {"proposal": foreign["id"]}, who=OUTSIDER)
    assert "There is nothing" in use("withdraw_proposal", {"proposal": foreign["id"]}, who=OUTSIDER)
    assert use("withdraw_proposal", {"proposal": foreign["id"]})["state"] == "withdrawn"


@pytest.mark.parametrize(
    ("change", "answer"),
    [
        ({"kind": "message-board"}, "There is no template with this name"),
        ({"settings": {"keep_versions": "maybe"}}, "this value is not offered"),
        ({"settings": {"public": True}}, "has no setting called public"),
        ({"name": "Not A Name"}, "name"),
        ({"why": "x"}, "Say why"),
        ({"why": "x" * 301}, "at most 300 characters"),
        ({"team": "other-team"}, "may not change anything in this team"),
        ({"database": "nowhere"}, "There is nothing with this name"),
        ({"kind": "own-app", "settings": {"repository": "tejas-ae/empty"}}, "There is no Dockerfile"),
        ({"kind": "own-app", "settings": {}}, "please fill this in"),
        ({"kind": "own-app", "settings": {"repository": "somebody/else"}}, "builds only repositories of"),
    ],
)
def test_a_mistake_is_explained_so_that_the_agent_can_correct_it(use, change, answer):
    asked = {"kind": "storage-bucket", "name": new(), "why": WHY} | change
    said = use("propose_service", asked)
    assert isinstance(said, str) and answer in said


@pytest.fixture
def running_app(use, portal, signed, owner):
    """An own app that is online with its first commit. How it got there is tested elsewhere."""
    name = new("shop")
    settings = {"repository": "tejas-ae/idp-example-app"}
    made = yes(
        portal,
        signed,
        use("propose_service", {"kind": "own-app", "name": name, "why": WHY, "settings": settings}),
    ).json()
    owner.execute("SELECT catalog.route_cloud_request(%s,'test-local','cloud-test')", (made["operation_id"],))
    owner.execute(
        "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s",
        (made["operation_id"],),
    )
    owner.execute("UPDATE catalog.operations SET state='running' WHERE id=%s", (made["operation_id"],))
    owner.execute(
        "UPDATE catalog.operations SET state='succeeded',execution_step='complete',finished_at=clock_timestamp(),"
        'result=\'{"status":"synthetic-admission-fixture"}\' WHERE id=%s',
        (made["operation_id"],),
    )
    return name


def test_a_release_is_about_the_commit_that_a_person_can_read(
    use, portal, signed, owner, running_app, monkeypatch
):
    asked = {"service": running_app, "why": WHY}
    proposal = use("propose_release", asked)
    assert proposal["what"] == f"Release {running_app}: commit {'2' * 40}"
    # A push after that is another proposal. The first one still means what it meant.
    monkeypatch.setitem(HEAD, "commit", "3" * 40)
    assert use("propose_release", asked)["id"] != proposal["id"]
    operation = yes(portal, signed, proposal).json()["operation_id"]
    request = owner.execute("SELECT request FROM catalog.operations WHERE id=%s", (operation,)).fetchone()[0]
    assert request["only_commit"] == "2" * 40 and request["source_commit"] is None
    monkeypatch.setitem(HEAD, "commit", None)
    assert "Something is going on" in use("propose_release", asked)


def test_a_branch_that_nobody_can_read_is_no_version(use, running_app, monkeypatch):
    monkeypatch.setitem(HEAD, "commit", None)
    assert "Nobody can read branch main" in use("propose_release", {"service": running_app, "why": WHY})


def test_an_agent_cannot_wait_everywhere_at_once():
    pace = Pace(waits=2)
    with pace.one_wait("a"), pace.one_wait("a"):
        with pytest.raises(ToolError, match="waiting in several places"):
            with pace.one_wait("a"):
                pass
        with pace.one_wait("b"):
            assert pace.waiting == {"a": 2, "b": 1}
    # Whoever has stopped waiting, also after a mistake, is forgotten.
    with pytest.raises(ZeroDivisionError), pace.one_wait("a"):
        1 / 0
    assert not pace.waiting


def test_the_switch_of_the_person_works_for_every_tool(use, talk, portal, signed):
    proposal = use("propose_service", {"kind": "message-queue", "name": new("jobs"), "why": WHY})
    portal.put("/v1/agents", json={"allowed": False}, headers=signed)
    try:
        calls = {
            "list_kinds": {},
            "prepare_app": {},
            "list_services": {},
            "follow_service": {"service": "x"},
            "follow_proposal": {"proposal": proposal["id"], "wait_seconds": 5},
            "withdraw_proposal": {"proposal": proposal["id"]},
            "propose_service": {"kind": "message-queue", "name": new("jobs"), "why": WHY},
            "propose_release": {"service": "x", "why": WHY},
            "propose_database": {"service": "x", "why": WHY, "database": None},
        }

        async def work(agent):
            names = {tool.name for tool in (await agent.list_tools()).tools}
            return names, {n: await agent.call_tool(n, arguments) for n, arguments in calls.items()}

        names, answers = talk(work)
        assert names == set(calls), "A new tool has to ask for its person as well"
        assert all(a.is_error and "switched agents off" in a.content[0].text for a in answers.values())
        # The agents of other people go on.
        assert isinstance(use("list_services", who=READER), list)
    finally:
        portal.put("/v1/agents", json={"allowed": True}, headers=signed)
    assert use("follow_proposal", {"proposal": proposal["id"]})["state"] == "withdrawn"


def test_an_agent_that_is_waiting_notices_the_switch(use, portal, signed, owner):
    name = new("jobs")
    yes(portal, signed, use("propose_service", {"kind": "message-queue", "name": name, "why": WHY}))

    def switch(allowed):
        portal.put("/v1/agents", json={"allowed": allowed}, headers=signed)

    thread = threading.Timer(1, switch, (False,))
    thread.start()
    try:
        assert "switched agents off" in use("follow_service", {"service": name, "wait_seconds": 30})
    finally:
        thread.join()
        switch(True)


def test_only_an_app_has_versions_and_a_database(use, portal, signed, owner):
    name = new()
    made = yes(
        portal, signed, use("propose_service", {"kind": "storage-bucket", "name": name, "why": WHY})
    ).json()
    assert "Something is going on" in use("propose_release", {"service": name, "why": WHY})
    call(owner, "begin_terraform", made["operation_id"], TEMPLATE, PLAN, SOURCE)
    call(owner, "finish_terraform", made["operation_id"], PLAN, Jsonb(VERIFIED))
    assert "Only a web service" in use("propose_release", {"service": name, "why": WHY})
    asked = {"service": name, "why": WHY, "database": None}
    assert "Only an own app" in use("propose_database", asked)


def test_an_agent_that_has_lost_its_way_is_slowed_down():
    pace = Pace(calls=3, seconds=10)
    assert [pace.allows("a", now) for now in (0, 1, 2, 3)] == [True, True, True, False]
    # Somebody else is not slowed down by it, and after a while it may go on.
    assert pace.allows("b", 3) and pace.allows("a", 10.5) and not pace.allows("a", 10.6)
    assert len(pace.seen) == 2 and pace.allows("c", 1000) and len(pace.seen) == 1


def test_an_unexpected_problem_stays_inside(make, agent_token, monkeypatch):
    app = make()
    from platform_core.catalog import Catalog

    def broken(*_):
        raise RuntimeError("password=secret in /private/folder")

    monkeypatch.setattr(Catalog, "services", broken)
    with TestClient(app, base_url="http://127.0.0.1:58001") as client:
        answer = rpc(client, agent_token(), "tools/call", {"name": "list_services", "arguments": {}})
    assert answer.json()["result"]["isError"] and "secret" not in answer.text


# What it says


@pytest.mark.parametrize(
    ("change", "state", "reason"),
    [
        ({"state": "accepted", "execution_step": "accepted"}, "waiting", None),
        (
            {"state": "accepted", "execution_step": "accepted", "build_error": "No answer"},
            "waiting",
            "No answer",
        ),
        ({"state": "accepted", "execution_step": "building"}, "working", None),
        ({"state": "running", "execution_step": "verifying_endpoint"}, "working", None),
        ({"state": "running", "execution_step": "reconciliation_required"}, "needs a person", None),
        ({"state": "running", "delivery_status": "quarantined"}, "needs a person", None),
        (
            {"state": "failed", "result": {"reason": "It answered 500"}, "went_back": True},
            "failed",
            "It answered 500",
        ),
        ({"state": "succeeded", "result": {"status": "verified"}}, "done", None),
    ],
)
def test_only_a_checked_result_is_proven(change, state, reason):
    operation = {
        "kind": "release",
        "generation": 2,
        "execution_step": "complete",
        "result": None,
        "accepted_at": "2026-12-27T12:00:00Z",
        "finished_at": None,
        "requested_source_commit": "a" * 40,
    } | change
    said = request_of(operation, "own-app")
    assert (said.state, said.reason) == (state, reason)
    assert said.proven is (state == "done") and (said.proof is not None) is said.proven


@pytest.mark.parametrize(
    ("waits", "said"),
    [
        (None, "Nobody has started it yet"),
        ({"by_itself": True, "because": None, "watched": True}, "as soon as nothing else is at work"),
        ({"by_itself": False, "because": "Somebody starts it by hand.", "watched": True}, "by hand"),
        ({"by_itself": False, "because": None, "watched": True}, "has to start it"),
        # What was right an hour ago may be wrong now.
        ({"by_itself": True, "because": "Another one is first.", "watched": False}, "Nobody is looking"),
    ],
)
def test_an_agent_can_say_what_a_request_waits_for(waits, said):
    operation = {
        "kind": "create",
        "generation": 1,
        "state": "accepted",
        "execution_step": "accepted",
        "result": None,
        "accepted_at": "2026-12-27T12:00:00Z",
        "finished_at": None,
        "waits": waits,
    }
    assert said in request_of(operation, "virtual-machine").step


def test_the_cost_so_far_is_the_price_for_the_time():
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 12, 27, tzinfo=UTC)
    assert spent(24, now - timedelta(hours=730), None, now) == 24
    assert spent(24, now - timedelta(hours=730), now - timedelta(hours=365), now) == 12
    assert spent(None, now - timedelta(hours=5), None, now) == 0
