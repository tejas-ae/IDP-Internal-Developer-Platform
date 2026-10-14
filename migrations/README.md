# Catalog Migrations

Alembic applies versioned SQL changes with `idp_catalog_owner`. `catalog_initial` creates team ownership, services, accepted operations, and pending workflow handoffs. `catalog_api_permissions` narrows API inserts to acceptance fields. The API checks the required revision before accepting traffic.

`catalog_workflows` adds delivery leases, pinned routing, workflow-run bindings, preparation receipts, and operator-owned deployment targets. It grants dispatcher and worker access only through constrained functions with a fixed search path. Transition guards preserve immutable terminal results and reject stale generations and run identities. All runtime processes require this revision. Apply it before restarting the API, dispatcher, and worker.

Run `make catalog-init` for local initialization. A transaction-level advisory lock serializes execution; lock waits and statements have timeouts. PostgreSQL applies these migrations transactionally. Repeat after resolving a failure; committed revisions are retained. Write a new revision for subsequent changes rather than editing an applied migration. Automatic destructive downgrades are disabled.

The independent storage probe remains in `foundation_checks`. Migrations do not delete that schema or the catalog volume.
