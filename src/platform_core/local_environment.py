"""Keep one checkout's AWS profile and local services apart from every other environment.

Each environment has its own checkout and its own private .env file. An unset or conflicting value
stops the command. Nothing falls back to another environment's account, containers or database.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from dotenv import dotenv_values

INHERITED_CREDENTIALS = frozenset(
    {
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_DEFAULT_PROFILE",
        "AWS_ROLE_ARN",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI",
        "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    }
)


def select_profile(root: Path) -> str:
    """Give every child process the one AWS profile named in this checkout's .env file.

    AWS tools prefer keys already present in the shell over a named profile, so leftovers from
    another account would be used without any warning.
    """
    inherited = sorted(
        key for key in os.environ if key in INHERITED_CREDENTIALS or key.startswith("AWS_ENDPOINT_URL")
    )
    if inherited:
        raise RuntimeError("Unset " + ", ".join(inherited) + "; use only the profile named in .env.")
    profile = dotenv_values(root / ".env").get("AWS_PROFILE")
    if not profile or profile == "default":
        raise RuntimeError("Set AWS_PROFILE in .env to this environment's own named profile.")
    if os.environ.get("AWS_PROFILE", profile) != profile:
        raise RuntimeError("The shell and .env name different AWS profiles.")
    os.environ["AWS_PROFILE"] = profile
    return profile


def require_own_project(root: Path) -> str:
    """Refuse a Docker project whose containers were created from another checkout.

    Compose identifies a project by name only. Reusing a name from a second checkout would replace
    the first one's containers and open its database volume.
    """
    settings = {**dotenv_values(root / ".env"), **os.environ}
    project = settings.get("COMPOSE_PROJECT_NAME") or "idp-local"
    listed = subprocess.run(
        [
            "docker",
            "ps",
            "--all",
            "--filter",
            "label=com.docker.compose.project=" + project,
            "--format",
            '{{.Label "com.docker.compose.project.working_dir"}}',
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    ).stdout
    if set(listed.splitlines()) - {str(root)}:
        raise RuntimeError(
            f"Docker project {project} belongs to another checkout. Set COMPOSE_PROJECT_NAME in .env."
        )
    return project


def state_backups() -> Path:
    """Return a private folder outside the checkout that survives a restart.

    macOS empties /private/tmp, so a backup there can be gone when it is needed.
    """
    folder = Path.home() / ".idp-platform/state-backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder
