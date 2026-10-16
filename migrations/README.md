# Catalog Migrations

Alembic applies versioned SQL changes with `idp_catalog_owner`. `catalog_initial` creates team ownership, services, accepted operations, and pending workflow handoffs. `catalog_api_permissions` narrows API inserts to acceptance fields. The API checks the required revision before accepting traffic.

`catalog_workflows` adds delivery leases, pinned routing, workflow-run bindings, preparation receipts, and operator-owned deployment targets. It grants dispatcher and worker access only through constrained functions with a fixed search path. Transition guards preserve immutable terminal results and reject stale generations and run identities. All runtime processes require this revision. Apply it before restarting the API, dispatcher, and worker.

Run `make catalog-init` for local initialization. A transaction-level advisory lock serializes execution; lock waits and statements have timeouts. PostgreSQL applies these migrations transactionally. Repeat after resolving a failure; committed revisions are retained. Write a new revision for subsequent changes rather than editing an applied migration. Automatic destructive downgrades are disabled.

`catalog_app_delivery` follows `catalog_git_delivery` without changing existing workflow definitions. It adds immutable operator selection through constrained functions, conditional Application write records, unresolved-writer guards and a separate application-publisher role. Before upgrading retained data, take and verify a private backup and compare every retained table's rows afterward. Restart runtime processes only against the required revision; rebuild older worker images before use. [Application delivery](../docs/APPLICATION_WRITER.md) explains the writer and its limits.

The independent storage probe remains in `foundation_checks`. Migrations do not delete that schema or the catalog volume.

`catalog_endpoint_proof` adds immutable endpoint selections, append-only observations and a durable notification handoff. Opted-in completion consumes a fresh current-release proof; existing V1 workflow definitions are unchanged. Take and verify a private backup, preserve every existing table row set, and rebuild older worker images before using the required revision. [Endpoint completion](../docs/ENDPOINT_COMPLETION.md) explains selection, freshness and recovery.

`catalog_lifecycle_requests` adds explicit held delivery and constrained release/delete acceptance. Existing outbox rows default to `ready`; original columns must remain unchanged during retained migration. Later requests advance service intent once and preserve prior outcomes; dedicated execution stays held. Verify an exported-snapshot backup/listing, compare original-column row sets, check new defaults and rebuild older worker images before using the new required revision. [Developer changes](../docs/SERVICE_CHANGES.md) explains the current request-only scope.
