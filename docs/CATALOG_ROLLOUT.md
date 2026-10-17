# Catalog rollout preparation

New source requires `catalog_state_reservations`. Existing retained workers use their pinned compatible source and schema. A catalog upgrade alone would make an old exact-revision check refuse startup. Keep the retained environment running until its catalog and runtime rollout are prepared together.

## Establish a recoverable checkpoint

1. Inventory the exact retained databases, catalog revisions, original service/action rows, running worker images and their source/allowlist hashes. Identify every writer and how it will be paused without abandoning an unresolved operation. Keep credentials, raw rows, state and archives private.
2. Use one owner connection in a read-only repeatable-read transaction. Capture original column definitions and logical row hashes; export that same snapshot for `pg_dump -Fc --snapshot`. Keep the exporting transaction open until the dump finishes. Save archive hash/size and verify its listing. [PostgreSQL dump behavior](https://www.postgresql.org/docs/16/app-pgdump.html).
3. Restore the verified archive into a freshly created isolated destination with `pg_restore --single-transaction --exit-on-error`. Compare every original column and row, verify the expected old revision, and inspect permissions/functions and runtime access separately. A listing alone does not establish a usable restore. [PostgreSQL restore behavior](https://www.postgresql.org/docs/16/app-pgrestore.html).

The new `consistent_catalog` / `snapshot_catalog` utility requires an idle connection, normalizes session formats and refuses a filtered row-security inventory. It streams sorted logical JSONB rows into length-delimited hashes, preserving duplicate rows. Comparison projects the original columns and refuses changed/missing definitions or rows; additional tables require an explicit allowlist. It returns the observed revision, which the caller must compare to the expected revision. [Transaction isolation](https://www.postgresql.org/docs/16/sql-set-transaction.html).

This comparator does not verify every function, grant, constraint, index, trigger, sequence or global role. New columns are not claimed equivalent merely because original-column rows match. A snapshot also does not stop later writers. Use it as one reviewed gate, with explicit new-schema checks and separately verified runtime permissions.

## Prepare compatible runtimes before changing retained schema

Build the maintained allowlisted worker images from committed source with the target catalog revision. Verify each image's source/build manifest, restricted runtime and intended imports; preserve the pinned existing image IDs for the rollout record. Do not add operator, publisher, Terraform or Kubernetes privileges to a delete worker to make imports pass. Keep the original V1 workflow definitions and activated action histories intact.

Rehearse the new migration on the restored copy. Compare original columns/rows, require exactly the expected new empty journal, verify runtime access and exact-revision checks, and repeat the migration. Then prepare a reviewed maintenance window that pauses writers, takes a fresh retained checkpoint, applies only the additive migration and starts the verified compatible images. Record each original/new revision and image, plus worker readiness and current operation identity. The retained rollout has not been performed by the disposable tests.

If migration fails transactionally, verify the original revision and rows before resuming the original runtimes. If migration commits, old exact-revision runtimes cannot simply be restarted against the new schema. Reconcile the checkpoint and compatible-runtime path; do not downgrade or delete a journal to erase uncertain dispatches. Restoring retained data requires its own exact destination, operation-history and data-retention review.

## Evidence and next boundary

[The rehearsal report](../evidence/service-deletions/catalog-rollout-check.json) records actual disposable restoration, a damaged archive refusal and original-column/row comparisons. Existing migration fault tests are included as overlapping regressions. This is local restoration on one server with existing roles, not retained-data restoration or disaster recovery. Worker-image compatibility and retained rollout remain open, followed by normal launcher admission, physical fencing, reviewed native lock handoff and ordered removal/recovery/absence in the existing sequence.

No screenshot is requested for raw database/archive contents. Capture instructions accompany the exact hosted verification checkpoint after it completes; supplied original pixels must be reviewed before publication. All earlier originals remain unchanged. The isolated ECR diagnostic approval remains consumed, retained resources remain chargeable, and final shared teardown requires explicit owner approval.


## Worker images prepared separately

`python scripts/worker_image_prepare.py` builds uniquely tagged local cloud/release/delete images from the existing allowlists. It checks their source bytes/imports, restricted offline process and exact SQL revision gate, without replacing `.local/cloud/*-worker-image.json`. It creates only a network-none PostgreSQL marker fixture, exercises matching/old/empty revisions from each image, and removes that exact owned probe after ID/image/label/network verification. [Docker run controls](https://docs.docker.com/reference/cli/docker/container/run/).

[The image preparation evidence](../evidence/service-deletions/README.md#worker-image-preparation-verification) records three images, 36 offline checks, nine actual marker cases and thirteen guard tests. It preserves the initial failed probe and all retained image/container identities. Matching a minimal revision marker does not prove full migrated-schema permissions, Temporal startup/replay or end-to-end activity compatibility. Do not promote these image pins or migrate retained catalogs just because these checks passed. Fresh retained-backup restoration and full schema/runtime validation remain next in the existing rollout path.


## Fresh retained backups restored and checked

`python scripts/retained_catalog_restore.py` now binds the retained default catalog and original verified generation-two AWS release catalog, exports read-only consistent snapshots, saves private custom archives and restores each into a generated `idp_restore_*` copy. Restores compare original columns/rows plus schema/relation/column ACLs, function definitions/ownership/ACLs, constraints, indexes, triggers and recorded policy/default-ACL/sequence inventories. Only the copies are migrated; original objects and rows are compared again afterward. [Results](../evidence/service-deletions/README.md#retained-catalog-restore-and-compatibility-rehearsal).

Prepared images accept the upgraded copy revision and retain their intended original function grants while actually refusing owner-only journal access. The saved AWS create/release and local synthetic-absence deletion histories replay offline. This still does not start polling consumers, execute lifecycle activities or prove global-role/password recovery: copies share the existing local PostgreSQL server and roles. No source role/password initialization is run.

Copies are removed only after source comparisons and exact database OID/owner/purpose-marker checks, without FORCE. On incomplete work, preserve the private report and any remaining copies for reconciliation; do not rerun old recovery/diagnostic scripts or overwrite original histories. Retained cutover still needs fresh source/writer inventory, a coordinated pause, exact compatible image/config selection, and observed startup after the additive schema change. Existing retained revisions/image selections remain unchanged until that cutover.


## Reviewed retained maintenance window

`python scripts/catalog_cutover.py` is prepared but has not changed retained catalogs or workers. Review [the tested gates and exact-source evidence](../evidence/service-deletions/README.md#coordinated-catalog-maintenance-preparation) and obtain explicit operator approval for this live local maintenance window before executing it. This approval is separate from final shared teardown, which remains unapproved.

The planned scope is exactly the retained default catalog, the verified generation-two AWS release catalog stored on the same local PostgreSQL server, and their two existing cloud/release workers. Refresh the selected inventory and quiet-operation checks immediately before execution. Take fresh private exported-snapshot archives, preserve the original columns/rows/objects, stop only the exact selected worker IDs and refuse unexpected client sessions. `ALLOW_CONNECTIONS false` blocks new sessions, including administrator connections, but does not evict existing sessions. Verify both that flag and the exact existing PID set. Keep only preselected schema-owner migration connections and the operator control connection; compare original rows/objects again after admission closes.

The migration verifies the selected database and owner role before schema changes. Apply only the additive revision through the preopened owner connection, repeat it and compare original rows/columns/objects; new journals must be empty. Reopen admission only after both destinations pass. Start exact prepared cloud/release image IDs with only their original read-only mounts, namespace and queues, then observe each exact new identity as both workflow and activity pollers. This verifies startup/queue attachment, not a new lifecycle or unexpired external credentials. There is no retained deletion worker to replace.

The two migrations are individually transactional, not atomic across databases. Errors must stop progress and preserve private reports, backups, actual revisions and any closed admission. If the controller connection is lost, use the separate local `postgres` maintenance database as administrator to inspect exact OIDs/admission/session state before a reviewed forward repair. Never blindly reopen admission, rerun the updater, restart old exact-revision images against a committed new schema, downgrade, erase journals or force-unlock state. Restoring over retained data requires its own destination/history review. Original stopped containers/images would remain available; original historical image-selection files and the release journal stay untouched, with a separate private current selection saved only after success.

Exact descriptions of the two original succeeded Temporal runs currently return NOT_FOUND. The namespace has 24-hour configured completed-history retention; expiry is consistent but was not independently audited. Their private saved histories remain intact and passed offline replay earlier. Preserve archives independently of runtime retention. The prepared window does not change AWS, IAM, registry, Terraform state, native locks or shared infrastructure. Final shared teardown still requires explicit approval.
