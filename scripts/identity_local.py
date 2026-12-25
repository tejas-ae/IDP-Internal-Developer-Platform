"""Prepare a private realm import and wait for the local login server."""

import argparse
import json
import subprocess
import time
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


def prepare() -> None:
    realm = json.loads((ROOT / "deploy/local/realm.json").read_text())
    # Keycloak imports a realm only once, so an existing realm keeps the clients it has.
    realm["clients"].append(json.loads((ROOT / "portal/identity/platform-portal.example.json").read_text()))
    for user in realm["users"]:
        password = (ROOT / ".local/secrets" / f"{user['username']}-password").read_text().strip()
        user["credentials"] = [{"type": "password", "value": password, "temporary": False}]
    folder = ROOT / ".local/keycloak"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / "idp-realm.json"
    target.touch(mode=0o600, exist_ok=True)
    target.chmod(0o600)
    target.write_text(json.dumps(realm))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["up", "down", "prepare"])
    action = parser.parse_args().action
    if action != "prepare":
        require_own_project(ROOT)
    if action == "down":
        subprocess.run(COMPOSE + ["stop", "keycloak"], check=True)
        return
    prepare()
    if action == "prepare":
        print("Private local realm import prepared.")
        return
    subprocess.run(COMPOSE + ["up", "-d", "keycloak"], check=True)
    discovery = Settings.load(ROOT).issuer + "/.well-known/openid-configuration"
    deadline = time.monotonic() + 120
    with httpx.Client(timeout=3) as client:
        while time.monotonic() < deadline:
            try:
                response = client.get(discovery)
                if response.status_code == 200:
                    print("Local identity provider is ready. Credentials remain in .local/secrets.")
                    return
            except httpx.RequestError:
                pass
            time.sleep(1)
    raise RuntimeError("Local identity provider did not become ready within 120 seconds")


if __name__ == "__main__":
    main()
