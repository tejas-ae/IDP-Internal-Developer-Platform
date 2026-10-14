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

Configuration creates .env from .env.example and a random password in .local/secrets/catalog-password. Existing files are preserved. The password is loaded as a Compose secret file and is never written into the committed configuration.

The catalog listens on 127.0.0.1:55432 by default. Change CATALOG_PORT in .env if that port is occupied. Do not expose this local bootstrap database to the network. The local bootstrap identity is administrative; platform application permissions will be separated during API implementation.

## Verify persistence and recovery

    make db-check

The check starts PostgreSQL and waits for readiness, inserts a probe into foundation_checks.persistence, restarts the service, and confirms the record remains. It then replaces the container and checks the record again. The container identity must change while the record survives. Only the probe created by the current check is removed afterward.

The named volume survives because it is mounted at /var/lib/postgresql/data for PostgreSQL 16. The image is pinned by digest so repeating the setup selects the same image.

Results are written to evidence/local-foundation/local-catalog-check.json. Review results before committing them; failed checks are recorded as failed. This experiment checks local persistence and recovery, not platform availability or AWS behavior.

## Stop local work

    make db-down

This removes local containers and their network while preserving database data. Avoid adding the volume-removal flag during routine shutdown. Changing the password file after the database has been initialized does not rotate the database password; rotation needs an explicit database operation.

## Later tools

Temporal CLI supports durable workflow development. kubectl, kind, and Helm support local application delivery. Terraform and the AWS CLI are needed for cloud provisioning. Record actual versions in docs/TOOL_VERSIONS.md when selected.

## References

- [uv project environments and lockfiles](https://docs.astral.sh/uv/guides/projects/)
- [Docker Desktop installation](https://docs.docker.com/desktop/setup/install/mac-install/)
- [Official PostgreSQL image storage and secrets](https://hub.docker.com/_/postgres)
