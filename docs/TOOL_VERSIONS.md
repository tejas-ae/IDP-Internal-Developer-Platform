# Tool Versions

Recorded October 13, 2026 on macOS with Apple silicon. Tools listed as available still need compatibility checks before integration.

| Tool | Version | Verification |
| --- | --- | --- |
| Project Python | 3.14.6 | Pinned; isolated installation and package imports verified |
| Python build backend | Hatchling 1.32.4 | Pinned in pyproject.toml; package build verified |
| uv | 0.12.19 | Pinned interpreter download and fresh locked installation verified |
| Git | 2.54.0 | Repository and commit identity verified |
| Docker Desktop | 4.95.0 build 242831 | Installed; engine connection verified |
| Docker client | 29.8.2 | Desktop-provided client verified |
| Docker engine | 29.8.2 | Running locally |
| Docker Compose | 5.6.0 | Local configuration validated |
| PostgreSQL | 16.15, image pinned by digest | Record persistence verified across restart and replacement |
| Temporal CLI | 1.9.1 | Bundled Server 1.32.0 and UI 2.54.1; persisted workflow restart and genuine UI captures verified |
| kubectl | 1.36.2 | Dedicated local cluster and permission/admission checks verified |
| kind | 0.32.0 | Kubernetes 1.36.1 node pinned by digest; real delivery and owned-resource cleanup verified |
| Helm | 4.2.3 | Available; chart compatibility checks pending |
| Terraform | 1.15.8 | Pinned storage configuration; mock checks passed; cloud execution pending |
| AWS CLI | 2.34.45 | Read-only identity and official pricing queries passed; creation pending |

Changing a pinned runtime, dependency, or image requires updating its record and repeating the affected verification. Available tools are not evidence of a verified cloud environment.

## Catalog Integration

Verified October 14, 2026, UTC, against the exact versions in uv.lock.

| Component | Version | Verification |
| --- | --- | --- |
| Keycloak | 26.6.4, digest-pinned container | Real CLI device login and provider signing-key verification |
| FastAPI and Uvicorn | 0.143.0 and 0.54.0 | HTTP requests and API process restart |
| psycopg | 3.3.6 | PostgreSQL transactions, concurrent requests, permissions, and recovery |
| Alembic and SQLAlchemy | 1.20.0 and 2.1.4 | Owner-role migrations and repeated migration runs |
| PyJWT and cryptography | 2.15.1 and 50.0.2 | Valid signatures, rejected invalid claims and signatures, real provider keys |
| HTTPX and Typer | 0.28.1 and 0.27.3 | CLI login, request retry identity, reads, and bounded observation |
| pytest and Ruff | 9.1.1 and 0.17.0 | Automated correctness checks and source checks |
| HTTPX2 | 2.13.1 | Test client dependency for the installed Starlette release |

## Workflow Integration

Verified October 14, 2026, UTC. Temporal Python SDK 1.34.0 from the locked environment passed real workflow execution, interrupted activity recovery, and completed-history replay with Python 3.14.6. The development server uses SQLite persistence. Cloud hosting compatibility remains pending.

## Local Application Delivery

Argo CD 3.5.5 passed real synchronization, restricted project resources, failed-image recovery, and self-healing with Kubernetes 1.36.1. Runtime images and upstream manifest checksums are pinned in [delivery-lock.json](../deploy/local/delivery-lock.json). The namespace installation profile uses Dex 2.45.1 and Redis 8.2.3. The Python 3.14.6 slim base is pinned in the service Dockerfile; distinct baked application versions and their loaded node content were verified. The single local control-plane node and development Git transport do not establish a cloud deployment profile.

## Terraform Storage Preparation

AWS provider 6.68.0 is pinned with signed checksums for darwin_arm64 and linux_amd64. Terraform 1.15.8 passed four mock storage cases and six state-policy cases. The real operator identity and official regional prices were read successfully; no AWS resource creation or live restricted-role enforcement is established by these checks.
