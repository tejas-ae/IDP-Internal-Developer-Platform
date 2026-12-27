"""Load non-secret settings separately from local credential files."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo

CATALOG_REVISION = "catalog_proposals"


def secure_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("URLs must not contain credentials, queries, or fragments")
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    ):
        raise ValueError("Use HTTPS, or HTTP on a local loopback address")
    if not parsed.hostname:
        raise ValueError("A URL host is required")
    return value.rstrip("/")


@dataclass(frozen=True)
class Settings:
    root: Path
    host: str
    port: int
    database: str
    admin_user: str
    issuer: str
    audience: str
    client_id: str
    # Decisions about what an agent has proposed are taken in the portal and nowhere else.
    portal_client_id: str = "platform-portal"
    portal_url: str = "http://127.0.0.1:5173"
    # The sign-in of coding agents. Without it, there is no entrance for them.
    agent_client_id: str | None = None
    # The address at which agents connect. Their tokens are made for exactly this address.
    agent_url: str = "http://127.0.0.1:58001/mcp"

    @classmethod
    def load(cls, root: Path | None = None) -> "Settings":
        root = (root or Path.cwd()).resolve()
        values = {**dotenv_values(root / ".env"), **os.environ}
        return cls(
            root=root,
            host=values.get("CATALOG_HOST", "127.0.0.1"),
            port=int(values.get("CATALOG_PORT", "55432")),
            database=values.get("CATALOG_DB", "platform_catalog"),
            admin_user=values.get("CATALOG_USER", "idp_local_admin"),
            issuer=secure_url(values.get("OIDC_ISSUER", "http://127.0.0.1:58080/realms/idp")),
            audience=values.get("OIDC_AUDIENCE", "platform-api"),
            client_id=values.get("OIDC_CLIENT_ID", "platform-cli"),
            portal_client_id=values.get("OIDC_PORTAL_CLIENT_ID", "platform-portal"),
            portal_url=secure_url(values.get("PORTAL_URL", "http://127.0.0.1:5173")),
            agent_client_id=values.get("OIDC_AGENT_CLIENT_ID") or None,
            agent_url=secure_url(values.get("AGENT_URL", "http://127.0.0.1:58001/mcp")),
        )

    def database_options(self, role: str = "api") -> dict:
        users = {
            "admin": self.admin_user,
            "owner": "idp_catalog_owner",
            "api": "idp_catalog_api",
            "dispatcher": "idp_catalog_dispatcher",
            "worker": "idp_catalog_worker",
            "cloud_worker": "idp_catalog_cloud_worker",
            "release_worker": "idp_catalog_release_worker",
            "delete_worker": "idp_catalog_delete_worker",
            "delete_verifier": "idp_catalog_delete_verifier",
            "build_verifier": "idp_catalog_build_verifier",
            "git_publisher": "idp_catalog_git_publisher",
            "app_publisher": "idp_catalog_app_publisher",
            "endpoint_verifier": "idp_catalog_endpoint_verifier",
        }
        files = {
            "admin": "catalog-password",
            "owner": "catalog-owner-password",
            "api": "catalog-api-password",
            "dispatcher": "catalog-dispatcher-password",
            "worker": "catalog-worker-password",
            "cloud_worker": "catalog-cloud-worker-password",
            "release_worker": "catalog-release-worker-password",
            "delete_worker": "catalog-delete-worker-password",
            "delete_verifier": "catalog-delete-verifier-password",
            "build_verifier": "catalog-build-verifier-password",
            "git_publisher": "catalog-git-publisher-password",
            "app_publisher": "catalog-app-publisher-password",
            "endpoint_verifier": "catalog-endpoint-verifier-password",
        }
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.database,
            "user": users[role],
            "password": (self.root / ".local/secrets" / files[role]).read_text().strip(),
            "connect_timeout": 3,
            "options": "-c statement_timeout=5000 -c lock_timeout=3000",
        }

    def conninfo(self, role: str = "api") -> str:
        return make_conninfo(**self.database_options(role))
