# Inspect publisher bootstrap without starting a holder

## Actual diagnostic and correction

The owner approves one diagnostic job. [Run 41215579681](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41215579681) completes successfully as data collection, while reporting `job_metadata_validated: false` and `writer_context_later_step_started`. The stored expired-grant structure and real native environment pass. Its holding step 5 is running; future cleanup steps 9/10 have status `pending`, null conclusions and no start/completion timestamps. The original validator accepts only `queued` for those future steps. [Actual diagnostic receipt](../evidence/service-deletions/publisher-bootstrap-diagnostic-execution.json). No storage URL, writer credential or holder is used, no AWS call occurs and the original delivery bytes remain unchanged. This diagnostic approval is now consumed.

The narrow correction accepts `queued` or `pending` only for future steps that have no outcome, start time or completion time. It continues to require successful earlier steps, a currently running holding step and the original source/job identity. This reproduces and fixes an observed compatibility defect at the same boundary; the first failed job's missing internal trace prevents proving retrospectively that it was its only failure. [Local correction verification](../evidence/service-deletions/publisher-pending-steps-check.json) passes 143 focused cases, including ten new cases, the observed number-gap shape and rejection of waiting labels that hide progress. Diagnostic `pending` snapshots and normal private-profile fetch both use the corrected shared validator. No second diagnostic or live job is run for these checks.

The retained runner image keeps its original manifest and source provenance. Of its 49 inputs, only the shared context module differs; AST comparison finds only `github_holding_job` changed, with all other module content unchanged. No image is republished. Future recovery must explicitly reconcile the corrected operator/publisher source with the separately retained runner image; actual paired live compatibility is not established by these tests. A recovery procedure preserving the consumed delivery attempt is still required before another live window.

[Hosted correction verification](../evidence/service-deletions/publisher-pending-steps-source-run.json) now passes **3,847 Python / 49 Terraform mock / six application / 22 holder-image checks** at `a483d22fc8f7cf398611f2cfab75836b6e4301af`, including all ten new cases. The artifact digest, all 405 source inputs and every original report input map agree. The local read-only watcher reaches its time limit while CI continues; collection resumes for the same passing run without rerunning it. No additional diagnostic or live job is dispatched.

## Original diagnostic proposal

The [first live holding job](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41169491480) fails before the operator can bind it. Its old entrypoint hides the reason. Agent defaults are restored, the original Pod is still never started with its required Secret absent, and all three service fences remain absent. [Actual execution](../evidence/service-deletions/live-writer-window-execution.json). Do not rerun that job, renew its grant or clear its delivery history.

## One diagnostic job

The existing manual `writer-probes.yml` workflow now accepts optional `diagnostic_only`, default `false`. With the input explicitly `true`, its same holding step runs `writer_publisher.py --diagnose`. This preserves the native workflow/job names used by the production checks; normal dispatches continue through their original path. Permissions are unchanged, but diagnostic mode never requests a purpose token, cloud writer credentials, storage objects or a holder connection.

The diagnostic reuses the existing action-specific secret from the failed job. It creates or updates no secret and signs no new capability. The expired grant is parsed only for historical serialization/shape checks at its original timestamp. Actual expiry is reported separately. That historical-clock object never enters a fetcher or runtime, and normal live mode still rejects expired grants.

After checking the actual native environment, the command makes one read of its **own new job's** metadata. It applies the unchanged strict holding-job validator and reports a fixed rejection code if metadata disagrees. Bounded output includes only known status/conclusion strings, step numbers and presence flags; it omits private grant bytes, URLs, names, account identifiers and arbitrary exception text. A completed diagnostic can report `job_metadata_validated: false`; that is an observed mismatch, not passing holder authentication or writer readiness.

## Reviewed dispatch boundary

The [one-shot dispatcher](../evidence/service-deletions/publisher-bootstrap-diagnostic-controller.py) requires a separate owner approval for exactly one additional diagnostic run. The previous approval allowed one live window and is consumed. Its read-only preflight must observe:

- The same original failed run, terminal at attempt one.
- The unchanged original private delivery record, with its secret/dispatch acknowledged and no payload publication.
- The existing named repository secret's metadata, and the original grant already expired.
- The fixed repository/main/workflow and a passing source-bound normal verification run.
- Current runtime bytes identical to that verified source. Documentation-only descendants are allowed; the exact dispatched commit is retained before the one CLI request.

Only then can an approved invocation record its consumed intent and issue one `workflow_dispatch` with `diagnostic_only: "true"`. An unavailable reply stays uncertain; it is not resent or replaced by an adopted run. The returned run identity is retained and independently read back. The original delivery record stays unchanged.

The finalized dispatcher creates its private intent exclusively and fsyncs both file and directory before the one send. It rechecks main and the original delivery hash immediately beforehand. The API resolves `main` when dispatching, so serialize main updates during that short window; actual run-source readback remains mandatory. [Actual read-only review](../evidence/service-deletions/publisher-bootstrap-diagnostic-review.json) verifies passing source-bound CI, the same existing workflow, unchanged failed delivery and secret metadata with identical creation/update timestamps. No dispatch occurs during review.

This scope permits **one diagnostic workflow dispatch and readback only**. It includes no AWS call, cache rollout, secret write/renewal, original holder startup, service policy, proof admission, resource deletion or shared teardown. Existing workflow permissions do not become evidence of actual issuer use. No bootstrap profile is published. Even an accidental normal-mode invocation would encounter the original expired grant rather than receive a renewed capability; the reviewed dispatcher always sends the explicit diagnostic input.

## Verification

[Local verification](../evidence/service-deletions/publisher-bootstrap-diagnostic-check.json) passes 69 focused cases, including seven new diagnostic cases. They check historical parsing without weakening real expiry, native mismatch before metadata access, rejection of unexpected provider state without leaking private strings, exclusive CLI modes, and inability to enter fetch/transport/credential/runtime paths. These provider responses are simulated. No additional job has been dispatched and the original failure cause remains unclassified. Hosted verification and actual diagnostic observations are separate evidence.

[Hosted run 41207458499](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41207458499) now passes **3,837 Python / 49 Terraform mock / six application / 22 holder-image checks** at `5066ee9acc2e7212b3bd7b4cb6c3c78356a01220`. The [source receipt](../evidence/service-deletions/publisher-bootstrap-diagnostic-source-run.json) verifies all 405 archived Git inputs, three changed-file hashes, original artifact digest and every report input map. It performs no diagnostic dispatch or actual writer operation. Separate owner approval for the single new diagnostic job is pending.

Once real diagnostic output identifies the boundary, prepare a recovery procedure that preserves the consumed delivery attempt before requesting another live window. Portal screenshots/video remain deferred while implementation continues. Final shared teardown still requires explicit owner approval.
