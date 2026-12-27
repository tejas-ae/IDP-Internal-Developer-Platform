"""The realm that a new local login server imports, and what an existing one learns about agents."""

import json
import shutil
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import identity_local

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    for name in (
        "deploy/local/realm.json",
        "deploy/local/platform-agent.json",
        "portal/identity/platform-portal.example.json",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    secrets = tmp_path / ".local/secrets"
    secrets.mkdir(parents=True)
    for user in ("developer", "outsider", "reader"):
        (secrets / (user + "-password")).write_text("local-" + user)
    monkeypatch.setattr(identity_local, "ROOT", tmp_path)
    return tmp_path


def test_a_new_realm_knows_the_cli_the_portal_and_agents(checkout, monkeypatch):
    monkeypatch.setenv("AGENT_URL", "https://platform.example/mcp")
    identity_local.prepare()
    imported = checkout / ".local/keycloak/idp-realm.json"
    realm = json.loads(imported.read_text())
    clients = {client["clientId"]: client for client in realm["clients"]}
    assert (
        set(clients) == {"platform-cli", "platform-portal", "platform-agent"} and len(realm["clients"]) == 3
    )
    portal, agent = clients["platform-portal"], clients["platform-agent"]
    # The browser gets a public client: login page with PKCE only, and one exact address to return to.
    assert portal["redirectUris"] == ["http://127.0.0.1:5173/"]
    for client in (portal, agent):
        assert client["publicClient"] is client["standardFlowEnabled"] is True
        assert client["attributes"]["pkce.code.challenge.method"] == "S256"
        assert not any(
            client[k] for k in ("implicitFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled")
        )
    scopes = {scope["name"] for scope in realm["clientScopes"]}
    assert all(set(client["defaultClientScopes"]) <= scopes for client in clients.values())
    assert imported.stat().st_mode & 0o777 == 0o600


def test_an_agent_never_gets_the_rights_of_the_portal(checkout, monkeypatch):
    monkeypatch.setenv("AGENT_URL", "https://platform.example/mcp")
    agent = identity_local.agent_client("https://platform.example/mcp")
    given = {*agent["defaultClientScopes"], *agent["optionalClientScopes"]}
    # Agents ask to stay signed in. They still only look and propose, and the person can end it.
    assert given == {"basic", "platform:read", "platform:propose", "offline_access"}
    # A person is asked before, and the token is made for this one address.
    assert agent["consentRequired"] is True
    audiences = [m["config"]["included.custom.audience"] for m in agent["protocolMappers"]]
    assert audiences == ["https://platform.example/mcp"]
    assert all(uri.startswith(("http://127.0.0.1/", "http://localhost/")) for uri in agent["redirectUris"])
    # No other client can ask for proposals, and no text on the page promises less than what happens.
    realm = json.loads((ROOT / "deploy/local/realm.json").read_text())
    assert not any("platform:propose" in json.dumps(client) for client in realm["clients"])


class Server:
    """As much of the sign-in server as the setup uses."""

    def __init__(self, careless=False):
        self.careless, self.accounts = careless, {"setup-1": "secret"}
        self.settings, self.roles = {"accessTokenLifespan": 300}, []
        self.parts = {
            "clients": [{"id": "1", "clientId": "platform-cli", "protocolMappers": []}],
            "client-scopes": [{"id": "2", "name": "platform:read"}],
            "users": [{"id": "3", "username": "developer"}],
        }

    def __call__(self, request):
        path = request.url.path
        if path.endswith("/token"):
            form = dict(httpx.QueryParams(request.content.decode()))
            fits = self.accounts.get(form["username"]) == form["password"]
            return httpx.Response(200 if fits else 401, json={"access_token": "t"})
        what = path.removeprefix("/admin/realms/")
        if what == "master/users":
            return httpx.Response(200, json=[{"id": "9", "username": "setup-1"}])
        if request.method == "DELETE":
            self.accounts.clear()
            return httpx.Response(204)
        if what == "idp":
            self.settings |= json.loads(request.content)
            return httpx.Response(204)
        if what == "idp/roles/offline_access":
            return httpx.Response(200, json={"id": "7", "name": "offline_access"})
        if what.endswith("3/role-mappings/realm"):
            if request.method == "POST":
                self.roles += json.loads(request.content)
            return httpx.Response(200, json=self.roles)
        part = what.split("/")[1]
        body = json.loads(request.content) if request.content else None
        if request.method == "POST":
            mappers = [m | {"id": "m"} for m in body.get("protocolMappers", [])]
            # The server turns lists around, as the real one does.
            body = {k: v[::-1] if isinstance(v, list) else v for k, v in body.items()}
            self.parts[part].append(
                body | {"id": str(len(self.parts[part]) + 10), "protocolMappers": mappers}
            )
            if self.careless:
                self.parts["users"][0]["enabled"] = False
            return httpx.Response(201)
        if request.method == "PUT":
            self.parts[part][-1]["protocolMappers"] = [body]
            return httpx.Response(204)
        return httpx.Response(200, json=json.loads(json.dumps(self.parts[part])))


def setup(server, url):
    http = httpx.Client(transport=httpx.MockTransport(server), base_url="http://127.0.0.1:58080")
    admin = identity_local.Admin(http, "idp", "setup-1", "secret")
    return admin, admin.add_agents(identity_local.agent_client(url))


def test_an_existing_server_gets_only_what_is_missing(checkout):
    server = Server()
    admin, done = setup(server, "http://127.0.0.1:58001/mcp")
    assert done == "Agents can sign in now."
    assert [c["clientId"] for c in server.parts["clients"]] == ["platform-cli", "platform-agent"]
    assert [s["name"] for s in server.parts["client-scopes"]] == ["platform:read", "platform:propose"]
    # Signed in for a week without use and a month at most. Everything else about the realm stays.
    assert (
        server.settings["accessTokenLifespan"] == 300
        and server.settings["offlineSessionMaxLifespan"] == 2592000
    )
    assert "Nothing was changed" in setup(server, "http://127.0.0.1:58001/mcp")[1]
    assert [role["name"] for role in server.roles] == ["offline_access"]
    assert "another address" in setup(server, "https://platform.example/mcp")[1]
    config = server.parts["clients"][1]["protocolMappers"][0]["config"]
    assert config["included.custom.audience"] == "https://platform.example/mcp"
    # The account for the setup is gone afterwards, and that is tried out.
    admin.leave()
    assert server.accounts == {}


def test_it_stops_if_anything_else_has_changed(checkout):
    with pytest.raises(RuntimeError, match="the_setup_changed_other_users"):
        setup(Server(careless=True), "http://127.0.0.1:58001/mcp")
