# Adopt the operator admission catalog revision

The one newly approved local window `fb567a64079b` completed on October 18, 2026. Both retained catalogs now use `catalog_operator_launches`, and the two prepared cloud/release workers poll their original queues. Original data, objects, historical selections and old containers are preserved. [Outcome, exact receipt and capture instructions](../evidence/service-deletions/README.md#approved-operator-admission-upgrade).

The procedure below records the reviewed transition from `catalog_state_reservations`. It is consumed: do not rerun its execution or the earlier updater. A new review against these already-upgraded catalogs will refuse the old-revision precondition. Any future maintenance needs its own matching procedure and approval; final shared teardown remains separately unapproved.

## Review exactly what will change

The scope is two existing databases on the local PostgreSQL server and the two current cloud/release containers selected by `.local/catalog-cutover/current.json`. Both workers use the verified AWS release catalog. The default catalog has no worker to replace, and there is no retained deletion worker. Historical image selectors identify obsolete workers and are preserved unchanged.

Use the repository module entry point from its root:

```text
.venv/bin/python -m scripts.catalog_adoption review \
  --images evidence/service-deletions/worker-preparations/f81d3e59610b.json \
  --rehearsal evidence/service-deletions/restore-rehearsals/3b8ce8646a8e.json
```

This acquires the existing local operator lock and a separate PostgreSQL maintenance lock, reads inventory, and writes a private `.local/catalog-adoption/<window>/review.json`. It changes no catalog admission/schema or worker selection. The review binds committed source hashes; exact prepared image IDs; prior successful restoration and private archive hashes; original catalog OIDs/owners/rows/objects; current container IDs/images/start times/configuration; original mount bytes; original operator records; and the executor's user/group/workspace. Keep the review and command logs private.

The preparation observed 49 original local operator process records with stopped exit-zero results and matching successful observations. Their original files are hashed, not rewritten or imported into SQL journals. An unresolved process, failed result, missing record, unknown client, running Temporal workflow or changed input stops progress. This local inventory does not prove that remote Terraform clients, provider descendants or already accepted AWS requests are finished.

## Keep one catalog for new cooperating launchers

The review proposes the existing AWS release catalog as the canonical destination because both current AWS workers use it. After a separately approved adoption, normal new operator invocations must explicitly select that exact database with `--catalog-db` or `OPERATOR_CATALOG_DB`; future reservation controllers for those physical backends must use the same destination. The executor records this choice but does not edit shell settings or silently switch existing controllers.

An activated deletion plan, action or native reservation retains its original catalog/bindings/history. This upgrade neither copies nor rebinds those records. A catalog choice does not transfer a native lock or establish a barrier across two databases. Reconcile original holders and physical writers before any live handoff or new removal attempt. [Admission design](OPERATOR_ADMISSION.md).

## Execute only the approved review

Execution is a separate command requiring `--review` and `--approve-review` with the exact displayed digest. These arguments identify the reviewed request; they do not replace explicit owner approval in the project conversation. The recorded window received explicit owner approval and was executed once; its approval and execution ledger are consumed. Reviews expire after 30 minutes; future execution needs a fresh review and confirmation that its concrete scope/bindings remain covered by the owner approval.

The executor holds both locks throughout, refuses an existing execution ledger, rechecks committed source and the complete inventory, and opens two owner connections before closing admission. It then:

1. Saves fresh exported-snapshot backups from those exact unchanged catalogs, syncs each archive, and verifies its listing. The earlier original-data restore rehearsal remains separate; fresh archives are not restored during this window.
2. Stops only the two selected current worker IDs with the Python-supported `SIGINT` path. Require the original ID/image, stopped status, no OOM, and observed exit zero or the expected KeyboardInterrupt exit 130. Forced-kill exit 137, unhandled termination 143 and application errors remain refusals. Record the actual signal/exit; exit 130 is a shutdown observation, not an activity success. Original containers/images remain available for inspection.
3. Refuses unexpected existing client sessions; closes new connections to both selected databases using the separate `postgres` control database. A real new administrator connection must receive the specific denial, bound to the original OID/owner and closed flag. Preopened owner connections remain available.
4. Compares data/objects to the backup checkpoint, then applies and repeats the additive migration on each database separately. Original columns/rows/objects/ACLs must survive, and the new operator journal must be empty. Effective runtime grants/denials are checked before reopening.
5. Reopens both catalogs only after both upgrades pass. Starts exactly the prepared cloud/release image IDs with the original credential mounts, endpoint, namespace and queues, using unique new worker identities.
6. Observes both workflow and activity pollers, checks the exact original/replacement container set, and compares catalogs again. Only after success does it save the completed receipt, preserve the previous selection, and atomically replace the separate current selector.

Every step records a durable dispatch intent before its effect and a returned marker afterward. A failed save, command, acknowledgement or readback ends the attempt. A replay is refused once the ledger exists, including an incomplete attempt. There is no automatic admission reopen, process restart, schema downgrade, journal clearing or retry.

## Understand the failure boundary

Two database migrations cannot be one atomic transaction. If the first commits and the second fails, both remain closed and their actual revisions differ. Preserve the review, ledger, backups, logs and any newly created IDs. Use a separately reviewed reconciliation from the `postgres` control database, checking exact database identities/admission/PIDs and actual schema revisions. Never rerun the consumed updater or blindly rerun this executor. Old exact-revision workers cannot restart against a committed newer schema.

Similarly, one replacement may be running if the next startup fails. A lost container-create response remains uncertain; do not create another replacement from a guess. Poller visibility proves queue attachment, not a new lifecycle, live credential validity or the absence of external effects. Native Terraform locking stays enabled; no force-unlock or lock bypass is part of this procedure.

## Evidence and captures

[Preparation evidence](../evidence/service-deletions/README.md#new-retained-adoption-window-preparation) distinguishes pure orchestration tests, actual disposable SQL tests, read-only retained inventory and hosted verification. The initial local test run had six fixed-default-port selection failures on the random test port; the corrected local selection excludes those six, which hosted CI covers. A direct file invocation failed before inventory; the supported module invocation succeeds. Both diagnostics remain private and separately hashed.

Capture only the exact successful hosted run linked in the evidence: **Tests and container → Run unit and PostgreSQL integration tests**. Include the successful run header/address bar and final passed line; use two original screenshots if needed. Save unchanged originals under `evidence/service-deletions/screenshots/`. No raw review/archive/database/process-log screenshots are requested. For the completed new window, follow the linked outcome instructions for run #64 and the two exact replacement worker rows. Earlier screenshots need no repeat.

No AWS/IAM write, registry upload, lifecycle request, native lock handoff, retained-resource removal or shared teardown is included. Physical cloud barriers and reviewed native handoff retain their existing order before actual removal/recovery/absence. TLS, admission fields, hosting/rotation, billing evidence, video and independent reproduction remain open. Optional database/portal work follows the core lifecycle. Final shared teardown still needs explicit owner approval.


## Preserved review before the new approval

[The preserved dated review](../evidence/service-deletions/adoption-reviews/2cf90c5d2bd1.json) matched all 69 inputs from the then-tested controller and bound actual current identities rather than the old consumed window. Its second read-only preflight found only the expected cloud/release connections after normalizing PostgreSQL's network-suffixed addresses; neither connection was terminated. The exact public record gives the requested/excluded scope and failure policy, with raw configuration/catalog data held privately. At that checkpoint no execution ledger existed. The subsequent explicit owner approval covered the same two catalogs/workers. A fresh final review bound corrected, hosted-verified shutdown code and the identical resource inventory, then the new window completed once. The earlier review remains preserved and cannot be used to repeat the update.
