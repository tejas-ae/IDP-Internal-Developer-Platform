# Admit Terraform work through the shared catalog

An empty native lock is a momentary observation. Another launcher could start between that observation and a deletion reservation. A local process file cannot coordinate another host. Operator apply now commits a shared launch intent before starting Terraform; the native reservation append and launcher compete under the same PostgreSQL transaction lock.

## Execution flow

1. Select the canonical catalog explicitly with `--catalog-db` or `OPERATOR_CATALOG_DB`. Every cooperating operator and reservation controller must use this same catalog for the physical backend. The code does not discover a catalog from an old fixture or copy a journal between catalogs.
2. Planning checks the owner identity and exact required schema revision. The private review binds database name/OID/endpoint alongside the existing actor, source, variables, backend and plan hashes. Apply refuses a changed catalog or an older review.
3. After the existing review and ownership gates, apply commits a `starting` journal containing the exact backend, original binding, unique attempt and command hash. Admission happens before state-backup reads or process creation. A database outage or any refusal prevents launch.
4. Start the existing durable local launcher with native locking enabled. Save `running` only after obtaining the original child's PID. A crash between these steps leaves `starting`, which remains a blocker without needing the PID.
5. Observe the original child through `wait()`, save the existing result and state observations, then append `completed` for exit zero or `failed` otherwise. No cleanup occurs in a `finally` block. A missing result, failed apply or uncertain database acknowledgement stays blocked for reviewed reconciliation; there is no expiry, automatic retry or clearing command.

[Service templates](SERVICE_TEMPLATES.md) use the same admission with one difference. A failed or interrupted launch may be followed by another one, if the old process has ended and a new plan was approved for the same open request.

A new successful attempt can follow `completed`, but cannot reuse any earlier attempt identity. A lost commit acknowledgement poisons the controller: it cannot advance from memory or resend. A fresh attempt sees the committed state. Rollback keeps the original SQL rows unchanged.

## What shares a lock

The lock identity is the full physical `(bucket, state key)`, encoded consistently with the reservation controller. A hash collision can add waiting; complete keys remain in primary keys and comparisons. Service, identity, publisher, routing and isolated recovery profiles for one ServiceId all serialize under that service's canonical state key, even though their actual Terraform roots differ. The actual backend and account stay in the immutable journal; changing account metadata does not escape an existing physical-key blocker.

Shared OIDC and routing-controller profiles use their own physical keys and accept create only. They are not a barrier covering every service. Different service IDs/buckets remain independent. Direct Terraform clients, delegated Kubernetes runners, foundation/bootstrap scripts, cloud APIs and old launchers are outside this new launcher path. They still need physical credential/resource barriers and reconciliation of accepted requests.

Every reservation status, including `prepared`, blocks an operator launch. A new SQL trigger rejects reservation appends when the latest operator attempt is starting/running/failed. Both sides require READ COMMITTED, acquire the same advisory lock and check the competing durable table before inserting. Stronger isolation is refused here because a transaction's old snapshot could miss a competing record. Connection loss releases a database lock but leaves committed intent intact.

## Safe adoption

The additive `catalog_operator_launches` migration adds an owner-only immutable table and functions/trigger. Runtime roles receive no access. Existing migrations, deletion plans, actions and native journals stay unchanged. Both retained catalogs now use this revision after the one approved October 18 rollout, with compatible cloud/release workers verified. [Recorded outcome](../evidence/service-deletions/README.md#approved-operator-admission-upgrade).

Do not rerun the consumed catalog maintenance controller. Before a new rollout, reconcile existing operator journals across participating hosts, verify backups/restoration and original data/ACLs, prepare compatible images and review a new maintenance window. A test-catalog pass grants no live update or removal authority.

A reserved lock is passed on only through the [lock handoff](STATE_LOCK_HANDOFF.md): one removal run claims it after both writers are proven blocked, and only that run may launch Terraform for the service afterwards. Never force-unlock or disable native locking. A successful local process exit is not proof that all provider descendants or accepted cloud requests have ended; complete physical writer fencing remains separate.

## Reproduce and capture

Use a separate disposable PostgreSQL server for local tests. Database roles are global to a server, so run fixture suites sequentially. The shared fixture initializer changes roles on that disposable server; it must not be run concurrently against a retained server. Run `tests/test_operator_admission.py`, `tests/test_operator_process.py`, `tests/test_operator_terraform.py`, `tests/test_delete_execution.py` and `tests/test_shared_reservation_migration.py` with the selected disposable endpoint. Full hosted CI also exercises the fixed-default-port archive restoration case.

For screenshots, open the exact successful hosted source run linked in the [evidence notes](../evidence/service-deletions/README.md#operator-launch-admission-verification), then **Tests and container → Run unit and PostgreSQL integration tests**. Capture the run header/address bar and final passed line; use two original captures if necessary. Keep original filenames/bytes and save under `evidence/service-deletions/screenshots/`. Avoid terminals containing environment values, credentials, database connection strings or failed raw fixture tracebacks. Screenshots supplement the authenticated run/artifact and SQL test receipts; they do not prove retained deployment or AWS enforcement.


The [new retained adoption procedure](CATALOG_ADOPTION.md) now prepares a separately reviewed window from current worker IDs and compatible images/backups. Its read-only local inventory binds 49 stopped original operator records without rewriting them. The proposed canonical AWS release catalog applies to new cooperating participants; activated original plans/actions/native journals retain their bindings. The executor does not edit environment selection or transfer native locks. The approved adoption is now complete and its one-time authority consumed. New cooperating invocations must still explicitly choose the canonical catalog; the upgrade did not edit shell selection, transfer old journals, exercise a new Terraform launch or hand off a native lock.
