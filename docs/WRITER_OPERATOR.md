# Check original operator prerequisites

The operator readiness command now reads the retained service's actual local catalog. It does not create a deletion request, activate a plan, reserve an action, construct replacement journals or connect a holder. There is deliberately no live, force, import or repair mode.

```text
.venv/bin/python scripts/writer_operator.py --check
```

Unlike the holder CLI's input-only check, this command connects to PostgreSQL. It reads the existing private release and preparation selectors, chooses their original database, and connects as the existing catalog owner on `127.0.0.1`. Ambient database selection cannot replace that database. Missing, changed, foreign or unsafe selectors refuse; no replacement directory is created. Credentials, database name, raw operation/action identifiers and private records are absent from the printed summary.

## What the result means

| Status | Missing prerequisite or observed boundary |
| --- | --- |
| `deletion_request_required` | Original verified create/release remain current; no deletion request exists. |
| `deletion_activation_required` | The current accepted deletion request has no activated execution. |
| `aws_action_required` | The execution uses synthetic evidence; it cannot select a real AWS holder. |
| `deletion_workflow_required` | The execution has no matching running workflow yet. |
| `writer_action_required` | The running execution has not reserved its writer action. |
| `writer_step_already_advanced` | Writer proof was admitted or a later step was reserved; do not bootstrap that old writer action. |
| `deletion_not_running` | The current deletion request is terminal. |
| `current_action_observed` | An existing, current AWS writer action was observed in this snapshot. This does not establish holder, identity, endpoint, journal or cloud readiness. |
| `original_catalog_check_unavailable` | A local check failed. Preserve originals and inspect locally; do not fabricate a binding or retry with a replacement database. |

Every result keeps `runtime_ready: false`. Exit status is `0` only for an observed current action, `2` for a known unmet prerequisite and `1` for a failed local check. No status authorizes deletion, permission changes or credential issuance.

## Current original service

The initial October 24 read observes generation **2**, desired state **present**, successful **create** and **release**, **zero deletion executions** and **zero reserved deletion actions**. This explains why an actual holder profile cannot yet bind to the original `writers_fenced` action. The saved preparation explicitly does not authorize removal. This observation does not refresh AWS health, resources, credits or endpoint availability.

The committed command at source `e5d7c5efa47c86b97eeef3daff7382272c4f4d5b` confirms `deletion_request_required` with expected exit status `2`. All **26 catalog table row-set digests match before/after**. Raw rows are not copied, and no request/action, holder, journal, cloud request or teardown is created. [Original retained-check receipt](../evidence/service-deletions/writer-operator-retained-check.json).

Before actual activation, prepare a fresh service-specific lifecycle proposal using current ownership/backups, holder connectivity and the exact workflow/image/profile/access scope. Distinguish removing this selected service from final shared-environment teardown. Earlier one-time approvals remain consumed; final shared teardown is separately unapproved. Do not create a temporary or synthetic action to get past the check.

## Catalog and guard boundaries

For a genuinely successful initial preparation, use `--preparation initial` on the read-only operator, resource, connection, Kubernetes and installation commands. It selects only the original `aws-delete-preparation.json`. The default remains `recovery`, selecting only the historical recovery pointer; neither choice falls back to the other. The installation reader pins the same selected pointer. No recovery event or replacement action is created.

An existing shared catalog requires the original release journal's complete `existing_catalog` identity: loopback host, port, database and OID. The maintained selection type now exposes `catalog(pool, settings)`, which checks the configured destination and rereads the actual database name, owner, OID and schema in read-only transactions around every discovery/guard boundary. A same-name replacement, changed address, missing/malformed pin or changed input refuses. Dedicated historical catalogs retain their original naming and scope contract. The recreated account's already reserved first action remains the target; this adaptation grants no permission, starts no holder and admits no proof.

Local checks pass 224 writer regression cases plus one additional initial-installation case, including 24 new selection cases. Four real disposable PostgreSQL cases are added for full CI. The first local run cannot bind its temporary HTTPS fixtures under restricted execution; its failed report remains retained, and the complete group passes with loopback access. Full hosted verification and native resource-reader activation remain pending at this preparation checkpoint. [Receipt](../evidence/aws-rebuild/writer-selection/preparation.json).

The fixed parameterized query runs in an explicit `REPEATABLE READ READ ONLY` transaction, verifies the actual database/revision/read-only setting, and selects only the original service's rows. [PostgreSQL documents these transaction modes](https://www.postgresql.org/docs/current/sql-set-transaction.html). Row limits include an extra sentinel entry; reaching it refuses rather than reporting a truncated inventory as complete. The preflight validates original successful create/release anchors, current generation/intent, plan ancestry, existing run/action, dispatch route, unresolved writers and freshness before retaining an in-memory candidate binding.

This read does not call `lock_current_deletion`, which takes row locks and is unsuitable inside the read-only transaction. Trusted future bootstrap can use `WriterOperatorCatalog.guard` with the discovered original binding. That callback checks current writer-step eligibility, calls the existing `DeleteGuardCatalog` through the same original pool and checks eligibility again. A consumed/changed step or failed reinspection invalidates the candidate. It never reserves an action and cannot reconstruct credentials or child journals.

Neither repeatable read nor those short checks provide a lease over later cloud effects. Other writers can advance after return; existing action/ownership guards, durable dispatch and accepted-work reconciliation remain necessary. Operator administration still needs serialization. The CLI does not yet construct the full publisher/runner policy controllers, original remote journals or TLS connection; it closes the canonical catalog-discovery boundary only.

Focused checks cover simulated current/missing/foreign/consumed actions, private file changes, sanitized CLI failures and guard freshness. Five real PostgreSQL cases use synthetic rows in disposable databases: both autocommit settings preserve rows, injected updates are rejected and a foreign database refuses. They do not test an actual AWS deletion activation or permissions.

[Exact-source hosted run 40103472777](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40103472777), at `e5d7c5efa47c86b97eeef3daff7382272c4f4d5b`, passes **3,041 Python cases**, including the 41 operator cases and 523 total PostgreSQL integration cases, plus **49 Terraform mock cases and six container checks**. Original artifact/report digests and every Terraform/image input in the complete 348-file source archive [verify](../evidence/service-deletions/writer-operator-source-run.json). Counts overlap local verification; the actual retained observation above remains separate.

Next: complete reviewed publisher connectivity and concrete holder/operator packaging, then prepare current service-specific activation/installation for review. ECR command handoff, denial/reconciliation, native handoff and actual ordered removal remain open. Screenshots/video stay deferred, with a fresh explicit reminder when ready.

## Trusted component composition

The subsequent [original startup assembly](ORIGINAL_WRITER_STARTUP.md) now connects the existing controllers, concrete readers and six child journals under one retained local process lock. A current action must be discovered before file creation; normal reopening requires every original file. The lifetime guard checks canonical path/inode, lock identity and current action. The CLI above remains read-only: real client selection, live command/transport packaging and installation are still separate work. Local files/processes and authenticated simulated exchanges verify composition, not current cloud permission or live startup.


## Recreated-account native result

Source `a05ee25` passes 4,021 Python cases, 49 Terraform mocks and 28 container checks, including 56 new selection/database/configuration cases, with all 415 Git inputs and original artifacts verified. The maintained initial-selection resource reader matches the original generation-three action and current publisher/runner/state/association through 33 read CLI commands. A separate final installation read authenticates the operator and performs eight object reads/five access questions. Recorded pins/configuration/access match; original service-account pin coverage remains missing, so exit 2 and runtime readiness false are retained. All twenty-five catalog table row sets remain unchanged in both reads. [Evidence](../evidence/aws-rebuild/writer-selection/README.md).

The first two installation reads refuse the kubeconfig shape. Preserve both diagnostics. The complete retained file contains an initial alias and its selected canonical ARN, both bound to the same independently observed server and CA, with one context/user and exactly the selected named profile. Support only these reviewed layouts for explicit initial selection; no arbitrary fields, server, certificate, command, arguments or environment are ignored. The original kubeconfig is not rewritten. Actual holder authentication, effective denial, state-lock handoff and removal remain separate unfinished work.
