# Developer release and deletion requests

Creation now has a recorded real AWS result. Later release and deletion begin with a separate request boundary: authenticate the caller, compare the service generation, record the new intent and preserve the earlier result. Acceptance is initially held. Release now has owner activation and a verified actual AWS result; deletion completion has a dedicated proof protocol while its actual AWS removal adapter remains pending. A 202 response does not mean an image was deployed or a resource was removed.

Since December 26, 2026 the [program that watches the portal](SERVICE_REQUESTS.md#release-a-new-version) carries out both. A release may leave out the commit, which means the newest checked version. One that failed before it changed anything is closed, and the next change starts from the version that runs.

## Request a change

Inspect the service first with `idp inspect SERVICE_UUID`. Use its exact current generation. These commands require a current team writer membership and write scope:

```text
idp release SERVICE_UUID --expected-generation 1 --source-commit FULL_COMMIT --request-key UNIQUE_REQUEST_KEY
idp delete SERVICE_UUID --expected-generation 1 --request-key ANOTHER_REQUEST_KEY
```

These are alternative actions on the same generation. After one is accepted, inspect again before requesting another action. The service must have a successful current AWS create/release operation; failed, cancelled, active and local-only operations require separate recovery work. An already absent desired state cannot be released through this interface.

The CLI prints the request key before sending. If the response is lost, retry the same command, key, expected generation and source. Reusing a key with different inputs returns 409. Generating a new key after an uncertain response is not recovery. After a definite generation conflict, inspect the service and decide whether a new request is appropriate.

The HTTP equivalents are `POST /v1/services/{service_id}/releases` with `expected_generation` and `source_commit`, and `DELETE /v1/services/{service_id}?expected_generation=1`. Both require `Idempotency-Key`. Release requires one lowercase full 40-character commit ID; branches, partial IDs, repository URLs, images and arbitrary execution settings are not accepted. Syntax acceptance does not authenticate a commit or build: the later executor must bind trusted source/run/build evidence before publication.

## What acceptance guarantees

One database transaction checks current membership, serializes the caller/team/key and locks the service. It returns an authorized matching retry before checking whether newer intent exists. A new request must match the current generation and follow a successful AWS operation. Existing unresolved Git and Application writer guards remain in force.

The transaction advances the generation once, records immutable operation inputs and inserts one held outbox row. Release retains desired state `present`; deletion records desired state `absent`. Both reset current health to `unknown` with no observation time, because the new desired generation has not been observed. Earlier terminal operations, endpoint observations and build/write history remain unchanged. Deletion intent is not an absence observation.

Create, release and delete share the same team/caller/key namespace and key-lock convention. Changed input conflicts even when the action or service differs. The existing one-active-operation index is retained. If operation or handoff insertion fails, the service generation/desired state and both inserts roll back together.

The API has no direct update permission on services, operations or delivery holds. It can call only the constrained acceptance function for these transitions. Worker, dispatcher and publisher roles cannot accept developer changes. The dispatcher excludes held rows, and existing local/cloud workers refuse the reserved lifecycle workflow types. Dedicated owner-only activation functions validate the release/deletion profiles before ready delivery; editing the hold directly is not an operating procedure.

`idp operation OPERATION_UUID` shows `dispatch_state: held`, `delivery_status: held`, zero delivery attempts, the requested release source and no workflow run. `idp follow` can time out while a request remains held; stopping observation does not cancel it. This boundary intentionally does not promise autonomous lifecycle execution.

## Verify and record

`make service-change-check` runs a source-bound disposable local experiment using the actual local identity provider, CLI subprocesses, HTTP API and PostgreSQL roles. Prior successful AWS operations and the requested commit are explicitly synthetic setup; the experiment performs no actual build, release, Temporal execution or AWS removal. It covers API restart/replay, competing changes, scope/team denial, atomic handoff failure, immutable prior results and held dispatch. Original reports block overwriting a run. Private diagnostics and a final catalog snapshot are retained.

Run independent integration suites sequentially against the shared local PostgreSQL server: fixture initialization updates shared roles even when the fixture databases differ. Keep raw SQL exception logs private.

`make service-change-review` reopens the recorded summary without new resources. Save a manual untouched screenshot under `evidence/service-changes/screenshots/request-checks.png`. Keep classification/source, fixture and operation IDs, original UTC bounds, held states, conflict results, named intervals, check count, success and all four limitations visible. Maximize Terminal, clear old output with Command–K, run the review command and use Shift–Command–4. The original capture is now reviewed and published unchanged, with exact source/report/renderer binding in `evidence/service-changes/captures.json`.

Current source requires `catalog_delete_execution`; the original request-only migration recorded below used `catalog_lifecycle_requests`. Before migrating the retained catalog, preserve an exported-snapshot backup and verify its archive listing. Compare all original columns afterward; the new outbox `dispatch_state` defaults to `ready` for existing rows and is checked separately. Archive listing does not establish restore. Rebuild older worker images before using the new required revision. Existing V1 workflow definitions remain unchanged.

## Remaining execution work

The release executor must bind the requested source to trusted build admission, reuse owned service infrastructure, publish the selected generation, observe the exact endpoint and commit a proof-backed result. It must recover delayed/lost publication responses without duplicating changes or allowing an older generation to win.

The deletion executor must account for in-flight writers and all owned Git, Application, routing, workload, registry and identity resources. It must verify withdrawal and absence, preserve history/backups and remove repositories before their identities. Partial deletion and uncertain remote responses need durable reconciliation. Neither a cleanup script nor an accepted delete request implements this behavior.

Complete and observe those paths before optional database/portal expansion. Shared project teardown remains a separate action requiring explicit approval of inventory, backups, retention and charge changes. Local/AWS foundations remain available and retained AWS resources continue charging.

## Recorded request experiment

Source `b5600d0d860cbfa6bdec2359b136b8e2d31aa7d3`, fixture `5e65b88521dc`, passes 18/18 actual local provider/CLI/HTTP/SQL conditions and 14/14 independent catalog/absence/retention readbacks. The release and delete both record generation 2 with held dispatch and unverified current health. One real competing delete receives 202 while its release competitor receives 409. API restart recovers the same release operation; an injected handoff failure rolls back intent and a repaired retry succeeds. Four synthetic prior successful operations remain unchanged, and four current operations each have one zero-attempt held handoff. Neither executor nor an actual AWS release/deletion runs.

[The request report](../evidence/service-changes/request-check.json), [independent readback](../evidence/service-changes/request-readback.json) and [retained migration](../evidence/service-changes/catalog-migration.json) preserve IDs, UTC bounds, source/input hashes and limits. The original eighteen retained tables' original columns are unchanged. A 134,912-byte exact exported-snapshot backup and verified archive listing remain private. There are zero existing retained outbox rows; the `ready` SQL default is checked directly, not presented as nonzero migration evidence. Migration plus readback is 0.068560s, excluding backup/export/listing. Restoration remains untested.

One CLI release response takes 0.184258s, one CLI delete response 0.191905s and API stop/restart through replayed CLI acceptance 0.684310s. These are local request samples, not deployment/removal speed or performance objectives. The fixture API processes, listener, isolated catalog and three local session files are removed and independently read back absent; the shared catalog/provider and previous ten reviewed image/report pairs remain. Provider-session revocation is not established. The [owner-supplied original capture](../evidence/service-changes/screenshots/request-checks.png) is reviewed and published unchanged. Its synthetic-prior-deployment classification, source/fixture, original UTC bounds, exact release/delete service and operation IDs, both generation-two held states, competing release 409/delete 202, three request/restart intervals, success, 18/18 and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](../evidence/service-changes/captures.json) binds original hash, dimensions, file time, exact report and renderer to source `b5600d0`. File time does not independently establish capture time. Reopened history adds no fresh experiment, timing sample, deployment, resource removal or live inventory. Eleven image/report pairs now verify across continuous delivery and service changes; the earlier ten are unchanged. No repeat is needed.

Exact-source [GitHub run 38901014846](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38901014846) passes 731 Python cases, 49 Terraform mocks and six image checks at `b5600d0`. Run/job/source associations and the retained artifact archive digest are authenticated. The manual identity job is correctly skipped on push; verification performs no publisher role assumption, image upload or application deployment. Later documentation commits have different heads and are not covered by this source-specific run.


## Dedicated execution boundaries

[Release execution](RELEASE_EXECUTION.md) now has an observed real AWS result. [Deletion completion](DELETION_EXECUTION.md) introduces a separately activated, pinned plan and ordered action/absence evidence with a constrained worker and retained tombstone. Its actual AWS removal adapter and live deletion observation remain pending. Earlier request-only reports stay historical; acceptance still does not establish deployed or deleted state. Shared final project teardown remains unapproved.
