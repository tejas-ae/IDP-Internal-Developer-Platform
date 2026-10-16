# Release execution

A later release changes the application on an existing service. It must retain the service identity, repository, Application UID, branch and endpoint while moving to the exact requested source and a new generation. Provisioning belongs to the original create operation.

## Request and activation

1. The authenticated release request checks writer membership, expected generation and retry identity. It commits new intent and a held outbox row atomically.
2. An operator reviews the previous verified result and calls `catalog.activate_release(operation_id)` as the catalog owner. No runtime role can activate it. The function locks service, operation and outbox in that order.
3. Activation requires a successful previous generation with recorded build, Git, applied Application and endpoint evidence, plus the original provisioned runner selection. It pins those ownership identities, the new source and a service-specific release queue in an immutable record, then releases delivery in the same transaction.
4. The dispatcher starts `AwsServiceReleaseWorkflowV1` with an explicit release protocol. Existing create workflow definitions remain unchanged. Unknown protocols are refused.
5. Operator-selected build, Git and Application handoffs must satisfy the pinned source, publisher identity, branch and UID. `catalog.select_release_endpoint(operation_id, application_write_id)` fixes the existing AWS endpoint after an applied write. Runtime callers cannot substitute a route or turn this into a local HTTP profile.
6. The separate release worker waits for admitted current-generation proof. A signal wakes it; the database still checks fresh evidence, current intent and the bound run before success. The worker has only its constrained catalog identity, with no Terraform Job, AWS or Kubernetes credentials.

Activation validates recorded ownership. It does not independently inspect physical AWS resources or make the entire publication pipeline unattended. Existing build, Git, Application and endpoint verifiers still perform those external boundaries. The actual AWS integration recorded below verifies these boundaries together for one operator-launched release.

## Recovery

The workflow returns to waiting after retryable verification failure. A new observation can wake the same run. If SQL success commits but the activity reply is lost, retry returns the immutable recorded result without requiring a fresh HTTP request. Concurrent completion retries serialize behind the service/operation locks. Terminal history is preserved even when service intent later advances.

Notification acknowledgement is separate from signal acceptance. On recovery, a closed completed run can acknowledge its original pending notification without another signal. Preserve the original database, Temporal server/store, run and failed evidence until reconciliation; never reset or rebind a request to hide an uncertain result.

## Local verification and evidence

Use the project virtual environment. Run the complete test suite sequentially: test initialization changes shared PostgreSQL roles. Do not run independent integration suites or catalog migrations concurrently.

After committing all execution inputs, `make release-worker-image` builds an allowlisted image and records eight offline import, credential and profile checks. It retains earlier image reports and does not upload to a registry. Back up and verify the retained catalog before moving to `catalog_release_execution`; compare every original-column row set afterward. Archive listing is not a restore test. Rebuild older API/worker images before restarting against this revision.

`make release-execution-check` creates an isolated catalog, Temporal server and actual release-worker container. Prior create and all external deployment evidence are deliberately synthetic. The check sends a bare signal, admits generation-two proof, interrupts notification acknowledgement, and exits the worker with code 47 after SQL success. A replacement using the same image must recover the same original run; its exported history must replay. Owned local fixture cleanup occurs only after reconciliation. An incomplete journal/report blocks replacement experiments.

The report records request-method latency, acceptance through catalog result, and replacement launch through original result. Setup, intentional faults and waiting affect these samples. They do not measure actual AWS deployment speed. Manual effort, baseline and actual charges remain unknown.

For a manual capture after a successful audited run, maximize Terminal, clear it with Command-K, run `make release-execution-review`, and capture the complete summary including its synthetic classification, IDs, counts, intervals and limitations. Save the original as `evidence/service-releases/screenshots/execution-checks.png`. Do not edit or crop it; review original pixels and report/source bindings before publication.

## Remaining work

The actual subsequent AWS release is verified below. Developer deletion remains pending and its requests stay held. Continuously isolated hosting/rotation, writer field admission, TLS, restore, billing evidence, video and independent learner reproduction remain open. Shared local/AWS resources are retained; final shared teardown requires explicit approval.

## Local release recovery observed

Corrected source `15a9d9a`, fixture `1c98750f3869`, passes 18/18 local Docker/PostgreSQL/Temporal checks and independent audit 34/34. Earlier create and all external build/Git/Application/endpoint evidence are synthetic; no actual AWS release occurs. A bare signal returns to waiting, valid admitted proof commits generation-two success, and the actual worker exits 47 before its activity reply. A same-image replacement recovers original run `01a1457e-1463-71fe-b692-3b46a40493fc`; the 49-event history independently replays, and closed-run acknowledgement adds no signal. Prior create/runner records are unchanged.

Request-method/pool latency is 0.010610s; acceptance-through-result 8.035302s includes deliberate waits/setup; replacement-launch-through-original-result is 15.759894s. These are local recovery samples, not deployment speed. All eighteen retained row sets, private backups and 275 earlier evidence files remain unchanged, including eleven captures. The owned three containers/catalog are removed after reconciliation; shared local/AWS services remain. [Evidence](../evidence/service-releases/README.md) preserves the pre-execution failure, corrected source, image checks, limits and reviewed unchanged original capture. Actual subsequent AWS release/deletion and independent learner exercises remain pending.

Exact-source [GitHub run 38930335894](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38930335894) passes 788 Python cases, 49 Terraform mocks and six application-image checks at `15a9d9a`. Original source/run/job associations and the artifact archive digest are authenticated. The push identity job is correctly skipped; this verifies source without a publisher role assumption, upload or actual AWS application release. Local full regression was at `37933ef`; the corrected fixture/protocol subset passes 20. Image inputs remain unchanged between the image-build and corrected experiment sources. Later documentation heads are not covered by this exact-source run.

The [owner-supplied original capture](../evidence/service-releases/screenshots/execution-checks.png) is reviewed and published unchanged. Its synthetic-deployment classification, exact source/fixture/service/prior-operation/release-operation/original-run IDs, original UTC bounds, generation-two result with synthetic Git/image identities, all three intervals, 49 history events, same-image flag, success, 18/18 and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](../evidence/service-releases/captures.json) binds original hash, dimensions, file time, exact report and renderer to source `15a9d9a`. File time does not independently establish capture time. Reopened history adds no fresh experiment, timing sample, deployment, resource removal or live inventory. Twelve image/report pairs now verify across the three evidence directories; the earlier eleven are unchanged. No repeat is needed.

## Actual AWS create and later release

The dedicated integration keeps one real service across two separately verified project revisions. `make aws-release-images` rebuilds a compatible create worker under new evidence paths and selects a fresh trusted Terraform runner without replacing earlier reports. `make aws-release-create` requires committed published main and successful exact-source CI, then runs the actual selected Job, trusted hosted image build, desired Git write, conditional Application write, public route and original create result. It retains the service and runtime instead of withdrawing the route.

Commit the observed baseline evidence, verify that new main revision, then use `make aws-release-check`. The new source must differ from the create source. Real API-role acceptance initially holds generation two; owner activation pins the previous ownership. A dedicated release worker receives only its SQL credential. The hosted build, Git revision, conditional Application and public endpoint must match the requested source. Physical repository, publisher incarnation, Application UID, Service UID, binding UID and route must remain unchanged; only the original runner selection may exist. A deliberate actual worker exit after SQL success must recover the same release run with the same image and replay its history. Earlier create/runner rows remain unchanged.

The helper keeps immutable reports and blocks replacement of incomplete journals. A failed or unknown dispatch, external write or run must be reconciled against its original identity before another attempt. Private raw results, histories, route and ownership snapshots stay outside version control; selected public results omit endpoint connection details and retain exact private snapshot hashes. Separate create and release source/CI reports prevent a later documentation head from being described as the tested source.

The actual service and route remain available for the next developer-deletion implementation; this is intentional retention and incurs charges. Publisher configuration remains scoped to this service until publication is finished and independently reconciled. No shared teardown or optional expansion is part of this check. Read-only observer credentials are refreshed immediately before proof; this does not establish continuous automated rotation.

After successful observation and independent audit, use `make aws-release-review` in a maximized, cleared Terminal for the manual summary. Keep source/IDs/generation/result/timings/original create/recovery/counts/limits visible. Save the untouched original at `evidence/service-releases/screenshots/aws-release-checks.png`; original-pixel review must precede publication. This actual AWS capture is separate from the already reviewed synthetic local recovery capture.

## Connection refusal and original-request continuation

The first actual integration attempt stops before runner preparation at the exact operator-address guard. The operator identity matches but public-address observations disagree with the selected single-address restriction. [Eight independent readbacks](../evidence/service-releases/aws-create-connection-readback.json) verify no workflow binding or dispatch, no runner/build/endpoint selection and no application/route effects. Preserve its accepted operation, isolated catalog and original Temporal container/store. The separately built runner-image registry is still retained and tracked.

After the connection is reconciled and exact-source verification succeeds, `make aws-release-resume-create` may continue only this unbound, zero-attempt checkpoint. It requires the same owned persistent server, no runner-preparation directory, no publications or changed generation, and no prior recovery report. The original failed report stays unchanged; recovery uses a separate report. A later interrupted Job, publication or bound workflow requires its own original-state reconciliation and cannot use this entry point. No guard is bypassed and no broader access range is added.

## Actual create retained for subsequent release

The same accepted request now completes at source `3c06fe6`: [actual create](../evidence/service-releases/aws-create-identity-recovery-check.json) passes 5/5 and [independent live readback/history audit](../evidence/service-releases/aws-create-identity-recovery-independent-audit.json) passes 17/17. Service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61`, operation `099ffe7e-af5e-4a75-aabb-17ebaba89b18`, original run `01a145ec-da2e-7cf5-96d3-98ec32fc0bbc`, hosted publication `38946043511`. Its 44-event history replays independently. Real public health/version, registry digest, Argo revision and the SQL/SDK/Temporal result agree. Ownership/result/runner snapshots are retained privately for comparison with generation two.

The original request was accepted at `4c80895`; its operator-address refusal remains failed and unchanged. After the owner disconnected the VPN, the exact existing connection passed without an access-policy change. The next attempt timed out in a read-only IAM policy collision check before Terraform apply. [Five independent absence checks](../evidence/service-releases/aws-create-identity-readback.json) confirmed no identity/state/association effects before continuation. The unchanged maintained source statements then continued the same request/server through normal fresh plan/ownership guards. Both original failed reports remain separate; no request or workflow was reset/replaced. Failure traces now use report-specific filenames for future attempts.

Acceptance through result is 2168.181861s, including the VPN pause, source verification, failed read and operator recovery. Publication-sequence start through result is 285.674321s, including hosted build, Git, Application, new ALB provisioning and endpoint proof. These are overlapping single samples, not an availability objective, speedup or later-release timing. Manual effort, a comparable baseline and actual bills remain unknown.

The real service, public route, two service repositories (one denial fixture), scoped publisher/runner identities, images, local runtime/catalog and private state/history remain retained for release and developer-deletion checks. Shared final teardown is unapproved and retained resources continue charging. The actual subsequent release is still pending; all twelve previous captures remain unchanged. No new capture is requested before the release is audited.

## Actual subsequent AWS release verified

Source `5cf7f14` now passes actual release 12/12 and independent live/history audit 22/22. Generation two reuses the physical create ownership, original provisioning operation and route; only source/image/Git/Pod and generation-specific proof/result advance. A real worker exit 47 after SQL success recovers the original release run through the same-image replacement; all 33 history events replay independently, with no provisioning activities.

[The detailed evidence record](../evidence/service-releases/README.md#actual-subsequent-aws-release-verified) includes the two source revisions, authenticated hosted verification/publication, exact identities and three overlapping timing boundaries. No unattended-hosting, speedup or proficiency claim follows. The next implementation is owner-fenced developer deletion; do not clear a delete handoff or reuse the create/release workflow as a shortcut. Keep the original catalog, histories, service/route, scoped identities/images and publication configuration available. Final shared teardown still needs explicit approval.

For the new manual capture, follow [the exact capture instructions](../evidence/service-releases/README.md#actual-release-manual-capture-pending). Do not rerun the immutable actual experiment or replace earlier reports.
