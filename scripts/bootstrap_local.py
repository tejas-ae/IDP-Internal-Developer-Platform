"""Create private local configuration without overwriting existing credentials."""

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    env = ROOT / ".env"
    if not env.exists():
        try:
            with env.open("xb") as output:
                output.write((ROOT / ".env.example").read_bytes())
            env.chmod(0o600)
        except FileExistsError:
            pass

    secret_dir = ROOT / ".local" / "secrets"
    secret_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in [
        "catalog-password",
        "catalog-owner-password",
        "catalog-api-password",
        "catalog-dispatcher-password",
        "catalog-worker-password",
        "catalog-cloud-worker-password",
        "catalog-release-worker-password",
        "catalog-delete-worker-password",
        "catalog-delete-verifier-password",
        "catalog-build-verifier-password",
        "catalog-git-publisher-password",
        "catalog-app-publisher-password",
        "catalog-endpoint-verifier-password",
        "developer-password",
        "outsider-password",
        "reader-password",
    ]:
        try:
            descriptor = os.open(secret_dir / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(descriptor, "w") as output:
            output.write(secrets.token_urlsafe(32))
    print("Local credentials are ready; existing values were preserved.")


if __name__ == "__main__":
    main()
