"""Developer commands with browser-based login and explicit retry identities."""

import json
import os
import re
import tempfile
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
import typer

from platform_core.config import secure_url

app = typer.Typer(no_args_is_help=True, help="Request and inspect internal services.")


def api_url() -> str:
    return secure_url(os.getenv("IDP_API_URL", "http://127.0.0.1:58000"))


def token_file() -> Path:
    return Path(os.getenv("IDP_TOKEN_FILE", "~/.config/internal-platform/session.json")).expanduser()


def save_session(session: dict) -> None:
    target = token_file()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, delete=False) as output:
        temporary = Path(output.name)
        json.dump(session, output)
    try:
        temporary.chmod(0o600)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def access_token() -> str:
    target = token_file()
    if not target.exists():
        raise ValueError("Sign in with idp login first")
    if target.is_symlink() or target.stat().st_mode & 0o077:
        raise ValueError("Session file must be private and must not be a symbolic link")
    session = json.loads(target.read_text())
    if session["api_url"] != api_url():
        raise ValueError("Sign in again for this API address")
    if time.time() >= session["expires_at"]:
        raise ValueError("Session expired; sign in again")
    return session["access_token"]


def request(method: str, path: str, **kwargs):
    try:
        headers = {"Authorization": f"Bearer {access_token()}", **kwargs.pop("headers", {})}
        with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as client:
            response = client.request(method, api_url() + path, headers=headers, **kwargs)
        if response.is_error:
            detail = response.json().get("detail", "Request failed")
            raise ValueError(f"API returned {response.status_code}: {detail}")
        if response.is_redirect:
            raise ValueError("The API redirected the request; verify its configured address")
        return response.json()
    except (httpx.RequestError, ValueError, KeyError, OSError) as error:
        message = (
            "The API did not respond; inspect or retry with the same request key"
            if isinstance(error, httpx.RequestError)
            else str(error)
        )
        typer.echo(message, err=True)
        raise typer.Exit(1) from error


def device_login(client: httpx.Client, issuer: str, client_id: str, show_code) -> dict:
    metadata_response = client.get(f"{issuer}/.well-known/openid-configuration")
    metadata_response.raise_for_status()
    metadata = metadata_response.json()
    if metadata.get("issuer") != issuer:
        raise ValueError("Identity provider issuer does not match configuration")
    endpoints = {}
    for key in ("device_authorization_endpoint", "token_endpoint"):
        endpoints[key] = secure_url(metadata[key])
        if urlparse(endpoints[key]).netloc != urlparse(issuer).netloc:
            raise ValueError("Identity provider endpoint must use the configured issuer host")
    response = client.post(
        endpoints["device_authorization_endpoint"],
        data={
            "client_id": client_id,
            "scope": "openid platform:read platform:write",
        },
    )
    response.raise_for_status()
    device = response.json()
    verification_uri = device.get("verification_uri_complete", device["verification_uri"])
    secure_url(device["verification_uri"])
    secure_url(urlparse(verification_uri)._replace(query="", fragment="").geturl())
    if urlparse(verification_uri).netloc != urlparse(issuer).netloc:
        raise ValueError("Verification address must use the configured issuer host")
    interval = max(float(device.get("interval", 5)), 1)
    deadline = time.monotonic() + min(float(device["expires_in"]), 600)
    show_code(verification_uri, device["user_code"])
    while time.monotonic() < deadline:
        time.sleep(min(interval, max(0, deadline - time.monotonic())))
        if time.monotonic() >= deadline:
            break
        try:
            response = client.post(
                endpoints["token_endpoint"],
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "client_id": client_id,
                    "device_code": device["device_code"],
                },
            )
        except httpx.TimeoutException:
            interval *= 2
            continue
        result = response.json()
        if response.status_code == 200:
            if result.get("token_type", "").lower() != "bearer":
                raise ValueError("Identity provider did not return a bearer token")
            return result
        if result.get("error") == "authorization_pending":
            continue
        if result.get("error") == "slow_down":
            interval += 5
            continue
        if result.get("error") in {"access_denied", "expired_token"}:
            raise ValueError("Login was declined or expired; start login again")
        raise ValueError("Identity provider rejected the login request")
    raise ValueError("Login expired; start login again")


@app.command()
def login(
    issuer: str = typer.Option("http://127.0.0.1:58080/realms/idp", envvar="OIDC_ISSUER"),
    client_id: str = typer.Option("platform-cli", envvar="OIDC_CLIENT_ID"),
    browser: bool = typer.Option(True, "--browser/--no-browser"),
):
    """Approve a device code in the identity provider's browser page."""

    def show_code(uri, code):
        typer.echo(f"Open {uri}\nConfirm code: {code}")
        if browser:
            webbrowser.open(uri)

    try:
        issuer = secure_url(issuer)
        with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as client:
            tokens = device_login(client, issuer, client_id, show_code)
            verified = client.get(
                api_url() + "/v1/teams", headers={"Authorization": f"Bearer {tokens['access_token']}"}
            )
            if verified.status_code != 200:
                raise ValueError("The API did not accept this login; check issuer, audience, and scopes")
        save_session(
            {
                "access_token": tokens["access_token"],
                "expires_at": time.time() + tokens["expires_in"],
                "api_url": api_url(),
                "issuer": issuer,
            }
        )
        typer.echo("Signed in. The session file is private; tokens were not printed.")
    except (httpx.HTTPError, ValueError, KeyError, OSError) as error:
        message = "Identity provider is unavailable" if isinstance(error, httpx.HTTPError) else str(error)
        typer.echo(message, err=True)
        raise typer.Exit(1) from error


@app.command()
def logout():
    """Remove this local session. Provider sessions expire independently."""
    token_file().unlink(missing_ok=True)
    typer.echo("Local session removed.")


@app.command()
def teams():
    typer.echo(json.dumps(request("GET", "/v1/teams"), indent=2))


@app.command()
def templates():
    """Show what can be created, with its settings and cost."""
    typer.echo(json.dumps(request("GET", "/v1/templates"), indent=2))


def setting(text: str):
    """Turn name=value into what the API expects: a switch, a whole number or a word."""
    name, _, value = text.partition("=")
    if not name or not value:
        raise typer.BadParameter("Use name=value, for example disk_gb=50")
    if value in {"true", "false"}:
        return name, value == "true"
    return name, int(value) if re.fullmatch(r"[0-9]{1,9}", value) else value


@app.command()
def create(
    name: str,
    team: str = typer.Option(...),
    template: str = typer.Option(None, help="One of the names that idp templates shows"),
    settings: list[str] = typer.Option([], "--set", help="A setting of the template, such as disk_gb=50"),
    database: UUID = typer.Option(None, help="ID of a database of your team, for your own app"),
    request_key: str = typer.Option(None),
):
    """Ask for a service. Without a template it is a Python web service. An operator carries it out."""
    body = {"name": name, "team": team}
    if template:
        body["template"] = template
    if settings:
        body["inputs"] = dict(setting(text) for text in settings)
    if database:
        body["database"] = str(database)
    key = request_key or str(uuid4())
    # Preserve the retry identity even when the response is lost.
    typer.echo(f"Request key: {key}", err=True)
    result = request("POST", "/v1/services", json=body, headers={"Idempotency-Key": key})
    typer.echo(json.dumps({**result, "request_key": key}, indent=2))


@app.command("list")
def list_services(
    limit: int = 50,
    offset: int = 0,
    archived: bool = typer.Option(False, "--archived", help="Show only what is in the archive"),
):
    query = {"limit": limit, "offset": offset} | ({"archived": True} if archived else {})
    typer.echo(json.dumps(request("GET", "/v1/services", params=query), indent=2))


@app.command()
def archive(
    service_ids: list[UUID],
    back: bool = typer.Option(False, "--back", help="Bring them back into the list"),
):
    """Take deleted services out of the list. Nothing of them is erased."""
    chosen = {"services": [str(service) for service in service_ids], "archived": not back}
    typer.echo(json.dumps(request("PUT", "/v1/archive", json=chosen), indent=2))


@app.command()
def spending():
    """Show the monthly price of every service, since when it costs that, and until when."""
    typer.echo(json.dumps(request("GET", "/v1/spending"), indent=2))


@app.command()
def release(
    service_id: UUID,
    source_commit: str = typer.Option(None, help="A full commit. Without it, the newest checked version"),
    version_of: UUID = typer.Option(None, help="An earlier request of this service. Its version comes back"),
    expected_generation: int = typer.Option(..., min=1, max=9223372036854775806),
    request_key: str = typer.Option(None),
):
    """Request a release. It starts when the operator's program takes it."""
    key = request_key or str(uuid4())
    typer.echo(f"Request key: {key}", err=True)
    result = request(
        "POST",
        f"/v1/services/{service_id}/releases",
        json={"expected_generation": expected_generation}
        | ({"source_commit": source_commit} if source_commit else {})
        | ({"version_of": str(version_of)} if version_of else {}),
        headers={"Idempotency-Key": key},
    )
    typer.echo(json.dumps({**result, "request_key": key}, indent=2))


@app.command()
def use_database(
    service_id: UUID,
    database: UUID = typer.Option(None, help="ID of a database of your team"),
    none: bool = typer.Option(False, "--none", help="Use no database any more. Its data stays there"),
    expected_generation: int = typer.Option(..., min=1, max=9223372036854775806),
    request_key: str = typer.Option(None),
):
    """Connect your own app to a database, or end that. The running version is started once more."""
    if none == bool(database):
        raise typer.BadParameter("Name a database, or use --none")
    key = request_key or str(uuid4())
    typer.echo(f"Request key: {key}", err=True)
    result = request(
        "PUT",
        f"/v1/services/{service_id}/database",
        json={"expected_generation": expected_generation, "database": str(database) if database else None},
        headers={"Idempotency-Key": key},
    )
    typer.echo(json.dumps({**result, "request_key": key}, indent=2))


@app.command()
def every_push(service_id: UUID, enabled: bool = typer.Option(..., "--on/--off")):
    """Release every new commit of your own app by itself, or stop doing so."""
    typer.echo(
        json.dumps(
            request("PUT", f"/v1/services/{service_id}/every-push", json={"enabled": enabled}), indent=2
        )
    )


@app.command()
def delete(
    service_id: UUID,
    expected_generation: int = typer.Option(..., min=1, max=9223372036854775806),
    request_key: str = typer.Option(None),
):
    """Request owned service removal. Acceptance does not mean resources are removed."""
    key = request_key or str(uuid4())
    typer.echo(f"Request key: {key}", err=True)
    result = request(
        "DELETE",
        f"/v1/services/{service_id}",
        params={"expected_generation": expected_generation},
        headers={"Idempotency-Key": key},
    )
    typer.echo(json.dumps({**result, "request_key": key}, indent=2))


@app.command()
def inspect(service_id: UUID):
    typer.echo(json.dumps(request("GET", f"/v1/services/{service_id}"), indent=2))


@app.command()
def operation(operation_id: UUID):
    typer.echo(json.dumps(request("GET", f"/v1/operations/{operation_id}"), indent=2))


@app.command()
def follow(operation_id: UUID, timeout: int = typer.Option(60, min=1, max=3600)):
    """Observe progress for a bounded time; stopping observation does not cancel work."""
    deadline, previous = time.monotonic() + timeout, None
    while True:
        result = request("GET", f"/v1/operations/{operation_id}")
        signature = (
            result["state"],
            result.get("execution_step"),
            result.get("delivery_status"),
            result.get("delivery_error"),
        )
        if signature != previous:
            typer.echo(json.dumps(result, indent=2))
            previous = signature
        if result["state"] in {"succeeded", "failed", "cancelled"}:
            raise typer.Exit(0 if result["state"] == "succeeded" else 1)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            typer.echo("Still pending. Observation ended; the operation was not cancelled.", err=True)
            raise typer.Exit(2)
        time.sleep(min(2, remaining))


if __name__ == "__main__":
    app()
