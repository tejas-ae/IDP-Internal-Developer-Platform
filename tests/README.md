# Verification

`make test` checks token verification and CLI behavior without database connections. `uv run --locked pytest -m integration` uses a temporary PostgreSQL database for acceptance, concurrent retries, name conflicts, team isolation, permission revocation, rollback, schema compatibility, and runtime privileges. The fixture removes only the test database it created.

`make catalog-check` runs all tests, then verifies real CLI device login against the pinned local Keycloak realm and actual HTTP API. It also checks process and catalog restart recovery. Private logs stay under `.local`; the report contains checks, source checksums, counts, and local timings. Read [the operating guide](../docs/DEVELOPMENT.md) before the restart experiment.

Workflow policy tests reject unsafe local endpoint and Temporal addresses. Workflow catalog integration tests exercise concurrent and expired leases, stale runs and generations, repeated receipts, immutable results, and seven cross-role permission denials. CLI tests check progress changes within a running operation.

`make workflow-check` uses a separate catalog and persisted development server. Test-only process drivers stop after workflow start, preparation commit, and completion commit; replacement production code must recover. The check also restarts Temporal, validates the operator target helper, rejects an unrelated endpoint and workflow identity, and replays saved history. It closes only its own processes and removes its temporary database and session. The loopback HTTP fixture is not a Kubernetes deployment. Read [workflow operations](../docs/DEVELOPMENT.md) and [evidence capture](../docs/DEVELOPMENT.md).

Template tests exercise actual HTTP responses and reject invalid deployment identities, generations, and uncontrolled image references. They require loopback socket access. `make delivery-check` deploys actual local pods, attaches a real endpoint to an accepted workflow, tests image updates and faults, checks authorization/admission boundaries, and verifies owned-resource deletion. See [local delivery operations](../docs/DEVELOPMENT.md) before running it; it uses the dedicated project kubeconfig.
