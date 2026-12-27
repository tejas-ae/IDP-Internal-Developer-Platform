"""Run the local sign-in server, and teach one that is already in use about coding agents.

up           import the realm if the server is new, and wait until it answers
down         stop it
prepare      only write the private file that a new server imports
add-agents   give an existing server the sign-in for agents. It restarts once and keeps everything it has
"""

import argparse
import json
import os
import secrets
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from platform_core.config import Settings
from platform_core.local_environment import require_own_project

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = [
    "docker",
    "compose",
    "--project-directory",
    str(ROOT),
    "--env-file",
    str(ROOT / ".env"),
    "-f",
    str(ROOT / "deploy/local/compose.yaml"),
    "--profile",
    "identity",
]
PROPOSE, STAY = "platform:propose", "offline_access"
# How long an agent stays signed in: a week without any use, and a month at most.
STAYS = ("offlineSessionIdleTimeout", "offlineSessionMaxLifespanEnabled", "offlineSessionMaxLifespan")


def original() -> dict:
    return json.loads((ROOT / "deploy/local/realm.json").read_text())


def agent_client(url: str) -> dict:
    """The sign-in for agents. Its tokens are made for the one address at which they connect."""
    client = json.loads((ROOT / "deploy/local/platform-agent.json").read_text())
    client["protocolMappers"][0]["config"]["included.custom.audience"] = url
    return client


def prepare() -> None:
    realm = original()
    # Keycloak imports a realm only once, so an existing realm keeps the clients it has.
    realm["clients"].append(json.loads((ROOT / "portal/identity/platform-portal.example.json").read_text()))
    realm["clients"].append(agent_client(Settings.load(ROOT).agent_url))
    for user in realm["users"]:
        password = (ROOT / ".local/secrets" / f"{user['username']}-password").read_text().strip()
        user["credentials"] = [{"type": "password", "value": password, "temporary": False}]
    folder = ROOT / ".local/keycloak"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / "idp-realm.json"
    target.touch(mode=0o600, exist_ok=True)
    target.chmod(0o600)
    target.write_text(json.dumps(realm))


def start() -> None:
    subprocess.run(COMPOSE + ["up", "-d", "keycloak"], check=True)
    discovery = Settings.load(ROOT).issuer + "/.well-known/openid-configuration"
    deadline = time.monotonic() + 120
    with httpx.Client(timeout=3) as client:
        while time.monotonic() < deadline:
            try:
                if client.get(discovery).status_code == 200:
                    return
            except httpx.RequestError:
                pass
            time.sleep(1)
    raise RuntimeError("Local identity provider did not become ready within 120 seconds")


def back_up() -> Path:
    """A copy of the server's database. It has to stand still for that."""
    folder = ROOT / ".local/keycloak/backups" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    folder.mkdir(parents=True, mode=0o700)
    subprocess.run(COMPOSE + ["cp", "keycloak:/opt/keycloak/data/h2", str(folder)], check=True)
    if not any(path.stat().st_size for path in folder.rglob("*.db")):
        raise RuntimeError("the_backup_of_the_sign_in_server_is_empty")
    return folder


def as_set(value):
    return set(value) if isinstance(value, list) else value


class Admin:
    """The administration of the realm, for as long as the account for the setup exists."""

    def __init__(self, http: httpx.Client, realm: str, name: str, password: str):
        self.http, self.realm, self.name = http, realm, name
        self.form = {
            "client_id": "admin-cli",
            "grant_type": "password",
            "username": name,
            "password": password,
        }

    def sign_in(self) -> httpx.Response:
        return self.http.post("/realms/master/protocol/openid-connect/token", data=self.form)

    def ask(self, method: str, path: str, **more) -> httpx.Response:
        sign = {"Authorization": "Bearer " + self.sign_in().raise_for_status().json()["access_token"]}
        return self.http.request(method, "/admin/realms/" + path, headers=sign, **more).raise_for_status()

    def seen(self) -> dict:
        """Everything that the setup must not change, by name."""
        parts = {"clients": "clientId", "client-scopes": "name", "users": "username"}
        return {
            p: {x[key]: x for x in self.ask("GET", f"{self.realm}/{p}").json()} for p, key in parts.items()
        }

    def add_agents(self, client: dict) -> str:
        """Add what is missing, and nothing else. If agents connect at another address now, tell the server."""
        before, name = self.seen(), client["clientId"]
        scope = next(s for s in original()["clientScopes"] if s["name"] == PROPOSE)
        if PROPOSE not in before["client-scopes"]:
            self.ask("POST", f"{self.realm}/client-scopes", json=scope)
        known, audience = before["clients"].get(name), client["protocolMappers"][0]["config"]
        done = "Agents could sign in already. Nothing was changed."
        if known is None:
            self.ask("POST", f"{self.realm}/clients", json=client)
            done = "Agents can sign in now."
        elif not audience.items() <= known["protocolMappers"][0]["config"].items():
            mapper = known["protocolMappers"][0]
            path = f"{self.realm}/clients/{known['id']}/protocol-mappers/models/{mapper['id']}"
            self.ask("PUT", path, json=mapper | {"config": mapper["config"] | audience})
            done = "Agents connect at another address now."
        # An agent signs in once and not every ten minutes. New users may do that anyway.
        self.ask("PUT", self.realm, json={key: original()[key] for key in STAYS})
        role = self.ask("GET", f"{self.realm}/roles/{STAY}").json()
        for user in before["users"].values():
            path = "/".join((self.realm, "users", user["id"], "role-mappings", "realm"))
            if STAY not in {one["name"] for one in self.ask("GET", path).json()}:
                self.ask("POST", path, json=[role])
        after = self.seen()
        for part, things in before.items():
            others = things.keys() - {name}
            changed = {one for one in others if after[part].get(one) != things[one]}
            if changed or after[part].keys() - things.keys() - {name, PROPOSE}:
                raise RuntimeError(f"the_setup_changed_other_{part}")
        # The server gives lists in an order of its own, and adds values that nobody chose.
        made, special = after["clients"][name], {"attributes", "protocolMappers"}
        other = [key for key in client.keys() - special if as_set(made.get(key)) != as_set(client[key])]
        if other or not audience.items() <= made["protocolMappers"][0]["config"].items():
            raise RuntimeError("the_sign_in_for_agents_is_different: " + ", ".join(sorted(other)))
        return done

    def leave(self) -> None:
        """Remove the account for the setup, and make sure that it opens nothing any more."""
        found = self.ask("GET", "master/users", params={"username": self.name, "exact": "true"}).json()
        self.ask("DELETE", "/".join(("master", "users", found[0]["id"])))
        if self.sign_in().status_code == 200:
            raise RuntimeError("the_account_for_the_setup_still_works")


def add_agents() -> None:
    """The server has no administrator. So one is made for this setup, while the server stands still."""
    settings = Settings.load(ROOT)
    name, password = "setup-" + secrets.token_hex(6), secrets.token_urlsafe(32)
    subprocess.run(COMPOSE + ["stop", "keycloak"], check=True)
    try:
        print(f"Saved the sign-in server to {back_up().relative_to(ROOT)}")
        once = ["run", "--rm", "--no-deps", "-T", "-e", "SETUP_PASSWORD", "keycloak"]
        make = [
            "bootstrap-admin",
            "user",
            "--username",
            name,
            "--password:env",
            "SETUP_PASSWORD",
            "--no-prompt",
        ]
        # The password is not part of the command, so nobody sees it in the list of processes.
        environment = os.environ | {"SETUP_PASSWORD": password}
        answer = subprocess.run(COMPOSE + once + make, env=environment, capture_output=True, text=True)
        if answer.returncode:
            raise RuntimeError("the_account_for_the_setup_was_not_made: " + answer.stdout[-600:])
    finally:
        start()
    origin, realm = settings.issuer.split("/realms/")
    with httpx.Client(base_url=origin, timeout=15) as http:
        admin = Admin(http, realm, name, password)
        try:
            done = admin.add_agents(agent_client(settings.agent_url))
        finally:
            admin.leave()
    print(done)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["up", "down", "prepare", "add-agents"])
    action = parser.parse_args().action
    if action != "prepare":
        require_own_project(ROOT)
    if action == "down":
        subprocess.run(COMPOSE + ["stop", "keycloak"], check=True)
    elif action == "add-agents":
        add_agents()
    else:
        prepare()
        if action == "prepare":
            print("Private local realm import prepared.")
            return
        start()
        print("Local identity provider is ready. Credentials remain in .local/secrets.")


if __name__ == "__main__":
    main()
