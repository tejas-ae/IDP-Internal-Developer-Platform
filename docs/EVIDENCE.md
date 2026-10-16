# Screenshots and Demonstration Evidence

Capture proof when the behavior is visible, before stopping services or deleting resources. Store reviewed images under `evidence/<capability>/screenshots/` and describe them in that capability's README. Automated reports carry measurements and source checksums; screenshots show the corresponding user-visible state.

## Capture checkpoints

| When | What to show | Repository destination |
| --- | --- | --- |
| Local storage is running | Container health, persistent volume, and a probe recovered after restart | `evidence/local-foundation/screenshots/catalog-recovery.png` |
| After CLI login and create | Accepted IDs, same-key replay, and a team access denial in terminal output | `evidence/catalog-api/screenshots/request-acceptance.png` and `team-denial.png` |
| While a request waits for deployment | `idp operation` or `idp follow` showing running, waiting step, and unknown health | `evidence/workflows/screenshots/waiting-for-deployment.png` |
| After a recovery experiment | Temporal workflow details and history for the original run; saved report showing retry attempts and unchanged identity | `evidence/workflows/screenshots/recovered-workflow.png` and `recovery-report.png` |
| After endpoint verification | Successful historical operation alongside a later health observation, if that experiment was performed | `evidence/workflows/screenshots/result-and-current-health.png` |
| When local Kubernetes delivery works | Namespace workloads, Argo CD revision and health, verified endpoint, then invalid-image failure and recovery | `evidence/local-delivery/screenshots/` |
| Before cloud creation | Private credit coverage check, daily gross-cost budget, and mock storage results | Private credit image under `.local/cloud/captures/`; reviewed budget under `evidence/aws-foundations/screenshots/`; mock results under `evidence/terraform-storage/screenshots/` |
| After shared AWS creation and addon recovery | Recorded apply result, private Ready worker, allocatable resources and enabled-addon readiness checks | Reviewed `evidence/aws-foundations/screenshots/foundation-apply.png`, `foundation-ready.png` and `system-addons-ready.png` |
| After disposable network/storage tests | Recorded source/time, permitted and blocked paths, persistence, actual fixture cleanup and limitations | Reviewed `evidence/aws-foundations/screenshots/runtime-checks.png`; exact captions/hashes in that capability's README |
| Before Terraform apply | Reviewed plan summary, source revision, approval identity, checksum, and lock behavior | `evidence/provisioning/screenshots/` |
| During IAM boundary tests | Specific allowed and denied actions, relevant restricted policy, and recorded test outcome | `evidence/cloud-permissions/screenshots/` |
| After the service identity experiment | Exact role result, useful operations, actual denials, separately labeled simulations and owned cleanup | Reviewed `evidence/aws-foundations/screenshots/runner-identity.png` and `runner-identity-initial-failure.png`, with separate report bindings |
| After selected-plan Job execution | Reopened source/fixture/times, 30/30 admission/execution/reconnection/cleanup results, measurements and limits | Reviewed `evidence/aws-foundations/screenshots/terraform-jobs.png`; source/report/hash bindings in `terraform-job-captures.json` |
| After operator identity/recovery checks | Reopened source/service/times, 20/20, identity removal, retained-state recovery, timings and limits | Reviewed `evidence/aws-foundations/screenshots/operator-recovery.png`; original hash/report binding in `operator-recovery-captures.json` |
| After catalog-to-AWS worker recovery | Reopened original source/IDs/times, 18/18, 6/6 worker isolation, timings and explicit repository-only limits | Reviewed `evidence/aws-foundations/screenshots/cloud-workflow-review.png`; original hash/report binding in `cloud-workflow-captures.json` |
| After hosted CI verification | Main branch, source/run identity, unit/PostgreSQL and Terraform results, restricted-image check and manual OIDC identity job | Reviewed `evidence/continuous-delivery/screenshots/actions-checks.png`; run #2/job details, exact report binding and visible-field limits in `captures.json` |
| After scoped registry publication | Reopened original source/service/operation, times, two run IDs, image digest, 10/10 and limitations | Reviewed `evidence/continuous-delivery/screenshots/publisher-checks.png`; exact original hash/report binding and visible-field limits in `captures.json` |
| After persistent build admission | Reopened source/IDs/times, real run IDs, digest, 17/17, duplicate/stale/cleanup groups and limitations | Reviewed `evidence/continuous-delivery/screenshots/build-result-checks.png`; original hash, dimensions, report binding and visible-field limits in `captures.json` |
| After desired Git recovery | Reopened source/IDs/times, two real run IDs, digest, original Git commit, 18/18 overall, 8/8 Git conditions, replay-only interval and limitations | Reviewed original `evidence/continuous-delivery/screenshots/git-publication-checks.png`; original hash, dimensions, exact report binding, visible limitations and replay-only timing scope in `captures.json` |
| After AWS GitOps/fault checks | Reopened original source/IDs/UTC bounds, 19/19 overall, 8/8 Git, 12/12 AWS, image/run/Git identity, exact tunnel response, three measured intervals and all limitations | Reviewed original `evidence/continuous-delivery/screenshots/aws-delivery-checks.png`, published unchanged; original hash/dimensions/file time, exact report binding and visible limitations in `captures.json` |
| After public routing/fault checks | Reopened original source/IDs/UTC bounds, 20/20 overall, 8/8 Git, 12/12 AWS/public, exact responses, HTTP, intervals, removed-route result and limitations | Reviewed original `evidence/continuous-delivery/screenshots/public-routing-checks.png`, published unchanged; exact image/report/renderer binding and visible-field limits in `captures.json` |
| After conditional Application recovery | Reopened original source/IDs/UTC bounds, 21/21, synthetic revision, recovery boundary and limitations | Reviewed original `evidence/continuous-delivery/screenshots/application-writer-checks.png`, published unchanged; exact image/report/renderer binding and visible limitations in `captures.json` |
| After endpoint proof/completion recovery | Reopened classification/source/IDs/times, local result, 18/18, recovery boundaries and limitations | Reviewed original `evidence/continuous-delivery/screenshots/endpoint-completion-checks.png`, published unchanged; exact image/report/renderer binding and visible limitations in `captures.json` |
| After named AWS observer checks | Reopened source/IDs/UID, original UTC bounds, token expiry dates, eight denials, both post-removal probe intervals, 17/17 and limitations | Reviewed original `evidence/continuous-delivery/screenshots/application-observer-checks.png`, published unchanged; exact image/report/renderer binding and visible limitations in `captures.json` |
| After each real AWS lifecycle action | Verified endpoint and release identity; failure recovery; service deletion and owned-resource inventory | `evidence/aws-lifecycle/screenshots/` |
| After the working lifecycle is verified | Record the complete narrated demonstration and retained-resource inventory; keep the environment available | `evidence/demonstration/` with video link, timestamps, and transcript |
| After explicitly approved teardown | Final inventories for each resource class and dated billing/credit observations | `evidence/teardown/screenshots/` |

Later destinations are planned capture locations, not claims that those components exist. A screenshot missed during an experiment stays pending until the behavior is reproduced or persisted history is reopened and accurately captioned.

Local Kubernetes delivery now has [manual commands for every capture](LOCAL_DELIVERY.md), including a persistent demonstration, a failed-image checkpoint that waits for recovery, and owned-workload deletion. Give the checkpoint instructions before advancing through a manual demonstration. Image destinations in the table remain pending until reviewed captures exist.

[AWS setup](AWS_SETUP.md) identifies the preparation pages, commands, and filenames. Credit details stay private. Mock-provider captures describe configuration only; cloud enforcement needs actual restricted-session requests and real lock contention.

## Current manual workflow captures

Use the terminals running the CLI and `http://127.0.0.1:8233` for Temporal. In the UI select `idp-local`, then the workflow ID returned by `idp operation`. Capture the waiting state before target registration; capture its result after verification. For the interrupted-worker experiment, select the same workflow/run and inspect its activity history. The reviewed report records the observed retry attempts; Temporal may combine retry details rather than display every attempt as a separate event.

The automated check uses a separate namespace and stops its server afterward. Its ignored SQLite file and raw histories can be reopened for inspection. Caption those images as reopened persisted verification history, and cite the report's original time and source commit. Do not substitute a normal manual run for the report's interrupted execution.

On macOS, use Shift–Command–4 to select only the relevant terminal or browser content. Keep the operation/run IDs visible for correlation. Save the image under the destination above after review. Do not capture password files, device-login codes, access tokens, environment files, Terraform state, or raw credentials. Keep original sensitive captures in private storage; publish only reviewed copies and disclose any redaction.

For every image record filename, UTC capture time, environment, source commit, command or page, expected behavior, observed behavior, and any redaction in its README. A reopened history should also identify the original execution time. Never reconstruct proof with generated images or claim an unperformed experiment.

## Final video

Record approximately ten to fifteen minutes covering architecture, login, creation, progress, endpoint use, release, controlled failure and recovery, and deletion of a disposable demonstration service. Use the actual working system and explain the request-to-resource path. Publish the reviewed recording link, timestamps, transcript, cost observations and retained resources with owner and review date. Keep the project environment available for further features.

Final project teardown requires explicit owner approval after presenting the exact resource inventory, backups/data-retention choices and expected charge changes. Recording the video or completing verification does not authorize removal. Add final teardown proof only after that separately approved action. Do not attach automatic project destruction to CI completion, schedules or budget alerts. Retained AWS infrastructure continues charging.

## Public routing capture reviewed

The owner-supplied [original summary](../evidence/continuous-delivery/screenshots/public-routing-checks.png) is visually reviewed and published unchanged. Source `546259f`, fixture/service/operation IDs, original UTC bounds, 20/20 overall, 8/8 Git, 12/12 AWS/public, image/run/Git identities, exact responses, HTTP protocol, intervals, removed-route result and all four limitations match the completed report. [Capture metadata](../evidence/continuous-delivery/captures.json) binds the original hash, dimensions, file time, renderer and exact report hash. File time does not independently establish capture time. This is reopened history, with no fresh deployment, timing sample or live inventory. All six image/report pairs are verified; the previous five remain unchanged. No repeat is needed.

## Conditional Application writer capture reviewed

The owner-supplied [original summary](../evidence/continuous-delivery/screenshots/application-writer-checks.png) is visually reviewed and published unchanged. Source `bb58f24`, exact fixture/service/operation/write IDs, original UTC bounds, synthetic selected revision, recovery interval/boundary, 21/21, success and all four limitations match the completed report. Wrapped limitation text is fully visible. [Capture metadata](../evidence/continuous-delivery/captures.json) binds its original hash, dimensions, file time, exact report and source renderer. File time does not independently establish capture time. This reopens a paused local metadata experiment with synthetic build/Git rows; it establishes no fresh run, timing sample, workload deployment, live inventory, AWS endpoint or workflow completion. All seven original image/report pairs verify; the earlier six are unchanged. No repeat is needed.

## Endpoint completion capture reviewed

The [owner-supplied original capture](../evidence/continuous-delivery/screenshots/endpoint-completion-checks.png) is visually reviewed and published with unchanged pixels; the later filename correction has matching before/after hashes. It matches source `a66737a`, exact report/fixture/service/operation/run/observation IDs, original UTC bounds, local result and synthetic release identities, both recovery intervals and named boundary, 18/18, success and all four limitations. Wrapped text is complete. [Capture metadata](../evidence/continuous-delivery/captures.json) binds original hash, dimensions, file time, exact report and renderer. File time is not independently verified capture time. Reopened local history adds no new experiment, timing sample, Kubernetes deployment or actual AWS completion. All eight image/report pairs verify; the earlier seven remain unchanged. No repeat is needed.

## Application observer capture reviewed

The [owner-supplied original capture](../evidence/continuous-delivery/screenshots/application-observer-checks.png) is visually reviewed and published unchanged. It matches source `b654b8a`, exact fixture/service/peer/Application UID, original UTC bounds, returned token expiry timestamps, eight 403 results, both post-removal probe intervals, 17/17, success and all four limitations. Wrapped text is complete. [Capture metadata](../evidence/continuous-delivery/captures.json) binds original hash, dimensions, file time, exact report and renderer. File time is not independently verified capture time. Reopened paused metadata history adds no fresh run, timing sample, workload, endpoint or AWS workflow completion. All nine image/report pairs verify; the earlier eight remain unchanged. No repeat is needed.

## AWS create capture pending

The [recorded original AWS create](../evidence/continuous-delivery/aws-completion-check.json) passes 9/9 grouped, with nested 12/12 AWS and 12/12 public checks; independent catalog/history/cleanup are 7/7, 9/9 and 46/46. Failures, recovery and privacy-selection provenance are preserved. Follow [the Terminal capture instructions](ENDPOINT_COMPLETION.md#capture-the-recorded-aws-result), saving the untouched image to `evidence/continuous-delivery/screenshots/aws-completion-checks.png`. It is pending review and publication; do not substitute a fresh run or repeat prior captures.

Bind experiment source `362bf89170d95e6e070132ed845043df5e317753`, exact report hash and original times separately from renderer source `c95f2983ba18b245e88077822578cb8f3ac4c569` and `scripts/aws_completion_review.py` hash. Keep result identities, measurement boundary, all counts, success and four limitations visible. Original pixels, dimensions, hash and file time will be recorded after inspection; file time alone does not establish capture time. All nine prior captures remain unchanged.
