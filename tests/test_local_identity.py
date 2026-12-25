"""The realm that a new local login server imports."""

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import identity_local

ROOT = Path(__file__).resolve().parents[1]


def test_a_new_realm_knows_the_cli_and_the_portal(tmp_path, monkeypatch):
    for name in ("deploy/local/realm.json", "portal/identity/platform-portal.example.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    secrets = tmp_path / ".local/secrets"
    secrets.mkdir(parents=True)
    for user in ("developer", "outsider", "reader"):
        (secrets / (user + "-password")).write_text("local-" + user)
    monkeypatch.setattr(identity_local, "ROOT", tmp_path)
    identity_local.prepare()
    imported = tmp_path / ".local/keycloak/idp-realm.json"
    realm = json.loads(imported.read_text())
    clients = {client["clientId"]: client for client in realm["clients"]}
    assert set(clients) == {"platform-cli", "platform-portal"} and len(realm["clients"]) == 2
    portal = clients["platform-portal"]
    # The browser gets a public client: login page with PKCE only, and one exact address to return to.
    assert portal["publicClient"] is portal["standardFlowEnabled"] is True
    assert portal["attributes"]["pkce.code.challenge.method"] == "S256"
    assert portal["redirectUris"] == ["http://127.0.0.1:5173/"]
    assert not any(
        portal[k] for k in ("implicitFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled")
    )
    scopes = {scope["name"] for scope in realm["clientScopes"]}
    assert all(set(client["defaultClientScopes"]) <= scopes for client in clients.values())
    assert imported.stat().st_mode & 0o777 == 0o600
