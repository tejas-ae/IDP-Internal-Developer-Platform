# Local Development Setup

The local foundation uses a pinned Python interpreter, a locked package environment, Docker Desktop, and PostgreSQL with persistent storage. An AWS account is not needed for local development.

## Prerequisites

Install Git, uv 0.12.19 or newer, and Docker Desktop for your operating system. On macOS with Homebrew:

    brew install uv
    brew install --cask docker-desktop

If uv is already installed but older than the required version, upgrade it with brew upgrade uv. Older releases can lack the pinned Python version in their download catalog.

Open Docker Desktop and finish its first-run setup. Confirm the engine is running:

    docker info
    docker compose version

Python is pinned in .python-version. Install it if necessary:

    uv python install 3.14.6

The existing macOS system Python is not the project interpreter. Use uv for project commands.

## Create the local environment

Clone the project and enter its directory:

    git clone https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git
    cd IDP-Internal-Developer-Platform

Then run:

    make setup
    make imports

Configuration creates .env from .env.example and private random password files under .local/secrets. Existing values are preserved. The bootstrap database password is loaded as a Compose secret file. Additional files support the schema owner, API identity, and demonstration login users.

The catalog listens on 127.0.0.1:55432 by default. Change CATALOG_PORT in .env if that port is occupied. Keep the local bootstrap database on loopback. Catalog initialization creates separate schema-owner and restricted API identities. Continue with [the authenticated catalog setup](CATALOG_API.md) after checking the foundation.

## Verify persistence and recovery

    make db-check

The check starts PostgreSQL and waits for readiness, inserts a probe into foundation_checks.persistence, restarts the service, and confirms the record remains. It then replaces the container and checks the record again. The container identity must change while the record survives. Only the probe created by the current check is removed afterward.

The named volume survives because it is mounted at /var/lib/postgresql/data for PostgreSQL 16. The image is pinned by digest so repeating the setup selects the same image.

Results are written to evidence/local-foundation/local-catalog-check.json. Review results before committing them; failed checks are recorded as failed. This experiment checks local persistence and recovery, not platform availability or AWS behavior.

## Stop local work

    make db-down

Stop the API with Ctrl+C and run make identity-down first if the login server is running. The database shutdown preserves its named volume. Avoid adding the volume-removal flag during routine shutdown. Changing the bootstrap password file after initialization does not rotate that password. The operator catalog initialization command sets owner and API passwords from their files; restart the API after intentionally rotating either.

## Later tools

Temporal CLI supports durable workflow development. kubectl, kind, and Helm support local application delivery. Terraform and the AWS CLI are needed for cloud provisioning. Record actual versions in docs/TOOL_VERSIONS.md when selected.

## References

- [uv project environments and lockfiles](https://docs.astral.sh/uv/guides/projects/)
- [Docker Desktop installation](https://docs.docker.com/desktop/setup/install/mac-install/)
- [Official PostgreSQL image storage and secrets](https://hub.docker.com/_/postgres)
