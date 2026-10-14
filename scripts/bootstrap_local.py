"""Create private local configuration without overwriting existing credentials."""

from pathlib import Path
import os
import secrets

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
    password = secret_dir / "catalog-password"
    try:
        descriptor = os.open(password, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("Existing local configuration preserved.")
        return

    with os.fdopen(descriptor, "w") as output:
        output.write(secrets.token_urlsafe(32))
    print("Local configuration created; the database password was not printed.")


if __name__ == "__main__":
    main()
