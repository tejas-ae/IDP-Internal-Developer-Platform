# Verified build results and deployment handoff

A successful upload supplies a candidate image. The catalog now records an admitted candidate and one pending deployment handoff together. [The Git consumer](GIT_PUBLICATION.md) now reserves a fixed candidate behind a durable writer gate. The AWS application endpoint remains separate integration work.

## Follow the result

1. The operator selects the current cloud create operation, approved full source SHA, repository ID, publisher principal hash and deadline. `catalog.select_build_request` locks current service/operation intent, requires the cloud execution profile and stores an immutable selection. The deadline is at most thirty minutes away. This operator function is unavailable to runtime identities.
2. Dispatch the selected main-branch workflow with exact service/operation/generation. Persist its original run ID and attempt with `catalog.bind_build_run` before waiting. The pair cannot be replaced; an unknown dispatch needs reconciliation of that original execution.
3. Run `.venv/bin/python scripts/admit_publication.py <operation-uuid>` from the project directory. The operator-launched process uses the separate `build_verifier` database identity and existing authenticated GitHub CLI reads. It offers no callback accepting a caller-supplied success document. Dedicated hosting and OS isolation remain pending; this local process is not a deployed control-plane service.
4. The verifier reads the selected attempt through GitHub's API, requires the approved repository/source/main ref/workflow/event/success, and locates its exact artifact. Artifact creation must fall inside the successful attempt's job; selection must predate the job, with one-second timestamp precision allowance. Inventories must be complete, and the downloaded archive must match GitHub's digest.
5. Decode only the bounded single `publication.json` member. Reject traversal, oversized content, duplicate JSON keys and nonfinite constants. Check all fourteen boolean publication outcomes, credential-cleanup claims, service/operation/generation/tag, selected principal and reported signed execution claims. The hosted job verifies the original JWT signature; the importer anchors that job's selected claims to its actual run and artifact. It does not possess or re-verify a stored raw JWT.
6. After network reads finish, `catalog.admit_build_result` locks service, operation and selection in that order. It rechecks current generation, desired presence, active operation, cloud execution profile, deadline and exact proof fields. An intent change during network verification or while the admission waits cannot be skipped.
7. One transaction inserts the immutable result and `deployment_outbox` row. A same-proof retry returns the original digest as a duplicate. A changed proof fails. The unique operation/run bindings and row locks serialize simultaneous deliveries. If the handoff insert fails, the result insert rolls back too.
8. The operation and observed health stay unchanged. The separate Git publisher rechecks current intent and commits a durable unresolved-writer gate before sending its fixed candidate. It recovers unknown publication outcomes separately from AWS deployment/endpoint verification. A pending historical outbox row is not authority to deploy after newer intent.

[GitHub attempt APIs](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run-attempt) and [PostgreSQL row locks](https://www.postgresql.org/docs/16/explicit-locking.html) describe the boundaries used here. A successful application requires additional observations beyond these API and transaction results.

## Authority and storage

| Identity or table | Responsibility |
| --- | --- |
| Schema owner/operator | Migrate, select source/principal/deadline and bind the acknowledged original run |
| `idp_catalog_build_verifier` | Read one selection through `build_snapshot`; submit a verified proof through `admit_build_result`; no direct table writes, workflow completion or selection mutation |
| API, local worker, cloud worker | Cannot call build admission; their existing request/workflow responsibilities remain separate |
| `build_requests` | Immutable selected inputs and one bound run/attempt per operation |
| `build_results` | Append-only admitted digest/proof; a trigger rejects update/delete |
| `deployment_outbox` | One pending digest handoff created in admission; the Git consumer subsequently records writing/published/conflicted |

The verifier's database credential is generated privately by local bootstrap. It is not mounted into the cloud worker or uploaded as an artifact. GitHub reads use existing authorization without changing token scopes. AWS publication remains in the separately bounded hosted role. Actual AWS denial evidence is in the publication guide.

## Verify and recover

`make build-result-check` prepares a new disposable catalog/AWS publisher fixture after exact source checks have passed. It preserves the previous publisher experiment/report. The new mode selects intent before dispatch, binds the original acknowledged run, and uses actual GitHub attempt/job/artifact reads for admission.

The verifier child deliberately exits after committing the result and before returning a response. A new connection must find that result; a second verifier must return the same admitted proof with exactly one pending handoff. The experiment also tests a conflicting digest, runtime-role denials and a database-level stale-generation rejection. Local PostgreSQL tests additionally cover simultaneous delivery, admission waiting behind an intent change, and rollback when the second insert fails. Those local fault tests are distinct from the real hosted upload.

If the run or admission outcome is unknown, inspect the original journal, run and stored selection/result. Never replace the run binding to make a retry pass. An expired or changed selection requires an explicit reviewed recovery path; automatic refresh/rebinding is not implemented. The CLI fails without printing private diagnostics. State, raw logs and exact artifacts stay private.

The retained local catalog is backed up before forward migration, and old table row sets are compared afterward. Archive listing verifies that the backup is readable; it does not establish restoration. Existing local/cloud workflow functions and histories keep their previous contracts. Rebuild the cloud worker image before running it against the new catalog revision.

## Manual capture

After the experiment succeeds, clear Terminal with Command–K and run `make build-result-review`. Use Shift–Command–4 to capture the original source, fixture/service/operation IDs, UTC times, two run IDs, image digest, 17/17 and limitations. Save the unchanged original as `evidence/continuous-delivery/screenshots/build-result-checks.png`. This reopens the completed report. Original pixels and the report hash must be reviewed before publication.

Disposable fixture cleanup removes its image/repositories/identity/temporary GitHub configuration and isolated catalog. Empty versioned state and private backups remain. Shared provider, cluster, network and working local environment remain deployed. Final project/shared-resource teardown still requires explicit owner approval.
