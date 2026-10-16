# Service-change request evidence

Source `b5600d0d860cbfa6bdec2359b136b8e2d31aa7d3`, fixture `5e65b88521dc`, passes 18/18 actual local provider/CLI/HTTP/SQL conditions and 14/14 independent catalog/absence/retention readbacks. The release and delete both record generation 2 with held dispatch and unverified current health. One real competing delete receives 202 while its release competitor receives 409. API restart recovers the same release operation; an injected handoff failure rolls back intent and a repaired retry succeeds. Four synthetic prior successful operations remain unchanged, and four current operations each have one zero-attempt held handoff. Neither executor nor an actual AWS release/deletion runs.

| Record | Observation |
| --- | --- |
| [Request experiment](request-check.json) | 18/18; real local identity, CLI, HTTP and SQL, four synthetic prior-success rows, four held requests |
| [Independent readback](request-readback.json) | 14/14; exact private snapshot joins, original result preservation, held zero-attempt delivery, API/listener/catalog/session absence, retained shared services |
| [Hosted source verification](source-run.json), [image checks](source-image-check.json), [Terraform mocks](source-terraform-check.json) | Authenticated exact-source 731 Python / 49 Terraform / 6 image conditions |
| [Catalog migration](catalog-migration.json) | All eighteen retained tables' original-column row sets unchanged, exact private exported-snapshot backup/listing, new required revision |

Release service `6e360c97-0adb-4480-8fec-141b61935168`, operation `b6fac7ff-0c9a-4aa8-90be-60e3a4d1f435`. Delete service `20756115-4870-4cf2-a3d2-3edd176296eb`, operation `b7f27fff-0ba2-4fb7-a96e-61d844b19098`. Original UTC bounds and full input checksums remain in the report. The requested source is synthetic; a valid-looking full commit does not establish trusted build admission.

Release CLI response 0.184258s, delete CLI response 0.191905s and API stop/restart through replayed acceptance 0.684310s are single local request samples. [Exact boundaries](../../docs/MEASUREMENTS.md#later-service-request-samples) exclude any deployment/removal speed or availability claim. Human effort, a comparable manual baseline and actual bills are unknown.

The migration's 134,912-byte exported-snapshot archive and verified listing remain private. Migration/readback is 0.068560s, excluding archive creation/listing. Original columns are compared separately from new `dispatch_state`. The retained outbox has zero existing rows; the new SQL `ready` default is independently checked directly. Archive listing is not restoration.

The full local suite passes 731; a later strengthened request/CLI subset passes 48/48 in 8.18s when run alone. An overlapping invocation encountered three shared-role setup errors and is not relabeled successful; raw SQL logs stay private. Run integration suites sequentially against this local server. Source-bound hosted checks are recorded separately.

No lifecycle workflow, build, release or AWS removal occurs. Dedicated executors, actual subsequent AWS lifecycle actions, continuous isolation/rotation, field admission, TLS, restore, billing, video and independent learner reproduction remain open. Local session-file removal does not establish provider-session revocation. Shared local/AWS services remain; final shared teardown requires explicit approval. All ten earlier reviewed image/report pairs remain unchanged.

Run `make service-change-review` for the historical summary. [Manual capture instructions](../../docs/SERVICE_CHANGES.md#verify-and-record) save an untouched original under `screenshots/request-checks.png`; original-pixel review and exact source/report/renderer binding are pending. Do not regenerate earlier images or claim a new deployment from reopened output.

Exact-source [GitHub run 38901014846](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38901014846) passes 731 Python cases, 49 Terraform mocks and six image checks at `b5600d0`. Run/job/source associations and the retained artifact archive digest are authenticated. The manual identity job is correctly skipped on push; verification performs no publisher role assumption, image upload or application deployment. Later documentation commits have different heads and are not covered by this source-specific run.
