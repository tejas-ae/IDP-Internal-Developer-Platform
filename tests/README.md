# Verification

`make test` checks token verification and CLI behavior without database connections. `uv run --locked pytest -m integration` uses a temporary PostgreSQL database for acceptance, concurrent retries, name conflicts, team isolation, permission revocation, rollback, schema compatibility, and runtime privileges. The fixture removes only the test database it created.

`make catalog-check` runs all tests, then verifies real CLI device login against the pinned local Keycloak realm and actual HTTP API. It also checks process and catalog restart recovery. Private logs stay under `.local`; the report contains checks, source checksums, counts, and local timings. Read [the operating guide](../docs/CATALOG_API.md) before the restart experiment.
