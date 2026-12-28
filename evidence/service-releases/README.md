# Release execution evidence

Source `15a9d9ac73da0797bc800f451b818fee9116bff3`, fixture `1c98750f3869`, passes 18/18 actual local Docker/PostgreSQL/Temporal recovery checks. All prior create and external deployment records are synthetic. No application image is published, Kubernetes workload changed or actual subsequent AWS release observed.

| Record | Observation |
| --- | --- |
| [Release experiment](execution-check.json) | Generation two, dedicated release workflow, proof-only completion, actual worker exit 47, same-image/original-run recovery, replay and owned cleanup |
| [Independent audit](execution-independent-audit.json) | 34/34; SQL/SDK/history result joins, replay, actual worker exit/mounts/hardening, owned absence, eighteen retained row sets and eleven unchanged captures |
| [Worker image](worker-images/643f4a560263.json) | Eight actual offline checks; allowlisted image built at `37933ef`, unchanged relevant inputs at experiment source |
| [Hosted source verification](source-run.json), [image](source-image-check.json), [Terraform](source-terraform-check.json) | Authenticated exact-source 788 Python / 49 Terraform / 6 image conditions |
| [Retained migration](catalog-migration.json) | All eighteen original-column row sets unchanged; new release activation table empty; verified private 141,157-byte snapshot archive/listing |
| [Initial failure](execution-initial-failure.json), [reconciliation](execution-initial-reconciliation.json) | Administrator mistakenly targets a not-yet-created database; six independent conditions confirm no database/container, request dispatch or workflow |

Service `525405fe-3492-484e-851b-d50e08890a7d`, original create operation `ddc24dd8-9c90-4414-aa5c-f1bdfc13344e`, release operation `ee4512ba-b6c3-46c3-9e1c-53fe452d81cc`, original release run `01a1457e-1463-71fe-b692-3b46a40493fc`. UTC bounds are 2026-10-16 16:14:11.698100 through 16:14:37.446911. The result is verified generation two with the exact requested project source; fake image/Git identities remain visible and explicitly synthetic.

The actual history contains 49 events and exactly two deployment signals: a bare signal with no admitted proof, then the valid notification. The first returns to waiting; the second reaches SQL success. The notification callback is deliberately interrupted after signal acceptance but before acknowledgement; this is not a notifier process kill. The actual worker then exits 47 after durable success before replying. Its replacement recovers the same run/result. Closed-run acknowledgement adds no signal. The exported history independently replays with only begin, prepare, wait and verify-release activities. Earlier create and runner snapshots remain unchanged.

Request-method/pool latency is 0.010610s; acceptance through catalog result is 8.035302s, including setup, bare-signal retry and synthetic evidence preparation; replacement Docker launch through original SDK result is 15.759894s. These are local single samples, not actual deployment speed or an objective. [Measurement boundaries](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/MEASUREMENTS.md#local-release-recovery-sample) disclose what is included. Manual effort, a comparable baseline and actual bills remain unknown.

The public result is an exact projection omitting the synthetic endpoint; the full result stays private with its hash. SQL and SDK results match the completed Temporal payload. Owned fixture containers and isolated catalog are absent only after history reconciliation. Private SQLite/history/catalog exports and backups remain; archive listing is not restoration. The independent audit compares all 275 previously tracked evidence files and all eleven image/report/dimension pairs unchanged.

Full local regression at source `37933ef` passes 788 cases in 131.87s; the corrected fixture/protocol subset passes 20 in 1.45s. An earlier full run had one faulty test stub, then was corrected; it is not relabelled successful. The first source's hosted verification is superseded/cancelled by the corrective push, not claimed as passing. Exact corrective-source hosted verification passes 788 Python cases, 49 Terraform mocks and six image checks; original run/job associations and artifact archive digest are authenticated.

Actual subsequent AWS release and developer deletion, continuous hosting/rotation, field admission, TLS, restore, billing, video and independent learner reproduction remain open. Delete requests stay held. Shared local/AWS resources remain retained; final shared teardown requires explicit approval.

## Manual capture reviewed

The [owner-supplied original capture](screenshots/execution-checks.png) is reviewed and published unchanged. Its synthetic-deployment classification, exact source/fixture/service/prior-operation/release-operation/original-run IDs, original UTC bounds, generation-two result with synthetic Git/image identities, all three intervals, 49 history events, same-image flag, success, 18/18 and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](captures.json) binds original hash, dimensions, file time, exact report and renderer to source `15a9d9a`. File time does not independently establish capture time. Reopened history adds no fresh experiment, timing sample, deployment, resource removal or live inventory. Twelve image/report pairs now verify across the three evidence directories; the earlier eleven are unchanged. No repeat is needed.

Exact-source [GitHub run 38930335894](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38930335894) passes 788 Python cases, 49 Terraform mocks and six application-image checks at `15a9d9a`. Original source/run/job associations and the artifact archive digest are authenticated. The push identity job is correctly skipped; this verifies source without a publisher role assumption, upload or actual AWS application release. Local full regression was at `37933ef`; the corrected fixture/protocol subset passes 20. Image inputs remain unchanged between the image-build and corrected experiment sources. Later documentation heads are not covered by this exact-source run.

## Actual AWS integration preparation and connection refusal

The actual subsequent release is still pending. [Exact-source hosted verification](aws-create-source-run.json) passes 802 Python cases, 49 Terraform mocks and six image checks at `4c80895`; the original run/job associations and artifact archive digest are authenticated. Local full regression passes 802 at the initial integration implementation; the later connection/recovery guards are checked separately. The first implementation push's hosted run is cancelled by the next source push and is not claimed as passed.

The [compatible create worker](aws-create-worker-image.json) passes seven offline checks, with its [committed build](aws-create-worker-build.json) at `92f83a6` and unchanged relevant image inputs at `4c80895`. A fresh [Terraform runner image](../continuous-delivery/runner-images/bca5a3fa3c5b.json) is pushed to its owned temporary registry. These image observations do not establish a service deployment; that runner registry remains retained and incurs storage charges.

The [original create attempt](aws-create-check.json), fixture `1a66b92c1fc9`, stops at the selected operator-address guard before runner preparation. The selected non-root identity matches. Current public-address observations do not match the selected single-address restriction and two external services disagree. No guard, CIDR or cluster access policy is relaxed.

[Eight independent readbacks](aws-create-connection-readback.json) confirm one unchanged generation-one accepted request, no bound workflow, zero delivery attempts, no runner/build/endpoint selection, no request-preparation directory, no publication dispatch/secret write and no Application or route. The original local Temporal server/store and isolated catalog remain retained for recovery. This is no actual AWS service create, release or deletion; the separate image registry is the only new AWS fixture created earlier.

The correction checks the exact connection before local runtime or image setup. A narrow `resume-create` path preserves the original failed report and can continue only the original accepted, unbound, zero-attempt request with its same owned Temporal store and no preparation directory or external publication. It refuses advanced/uncertain checkpoints and writes a separate immutable recovery report. It does not create another request, replace a workflow or relax access. Focused fixture/recovery checks pass 34; full corrective-source hosted verification is recorded separately when complete.

The owner disconnected the VPN; [read-only recheck](aws-create-connection-restored.json) now passes the existing exact connection and all four system-policy checks. No access configuration changed. Recovery-source verification precedes continuation of the original request. Actual AWS release/developer deletion and their manual capture remain pending. The previous twelve reviewed captures and original reports remain unchanged; no repeat capture is needed. Shared final teardown remains unapproved.

## Actual create retained for subsequent release

The same accepted request now completes at source `3c06fe6`: [actual create](aws-create-identity-recovery-check.json) passes 5/5 and [independent live readback/history audit](aws-create-identity-recovery-independent-audit.json) passes 17/17. Service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61`, operation `099ffe7e-af5e-4a75-aabb-17ebaba89b18`, original run `01a145ec-da2e-7cf5-96d3-98ec32fc0bbc`, hosted publication `38946043511`. Its 44-event history replays independently. Real public health/version, registry digest, Argo revision and the SQL/SDK/Temporal result agree. Ownership/result/runner snapshots are retained privately for comparison with generation two.

The original request was accepted at `4c80895`; its operator-address refusal remains failed and unchanged. After the owner disconnected the VPN, the exact existing connection passed without an access-policy change. The next attempt timed out in a read-only IAM policy collision check before Terraform apply. [Five independent absence checks](aws-create-identity-readback.json) confirmed no identity/state/association effects before continuation. The unchanged maintained source statements then continued the same request/server through normal fresh plan/ownership guards. Both original failed reports remain separate; no request or workflow was reset/replaced. Failure traces now use report-specific filenames for future attempts.

Acceptance through result is 2168.181861s, including the VPN pause, source verification, failed read and operator recovery. Publication-sequence start through result is 285.674321s, including hosted build, Git, Application, new ALB provisioning and endpoint proof. These are overlapping single samples, not an availability objective, speedup or later-release timing. Manual effort, a comparable baseline and actual bills remain unknown.

The real service, public route, two service repositories (one denial fixture), scoped publisher/runner identities, images, local runtime/catalog and private state/history remain retained for release and developer-deletion checks. Shared final teardown is unapproved and retained resources continue charging. The actual subsequent release is still pending; all twelve previous captures remain unchanged. No new capture is requested before the release is audited.

## Actual subsequent AWS release verified

Source `5cf7f14c8f7874201cafc9fb6bfb317bbda3d1c8`, fixture `1a66b92c1fc9`, now passes [12/12 actual release checks](aws-release-check.json) and [22/22 independent readback/history checks](aws-release-independent-audit.json). These groups overlap. This supersedes earlier pending-release checkpoints without changing their original reports. The operator-launched integration still uses a local catalog/Temporal with retained AWS foundations.

| Boundary | Observed identity |
| --- | --- |
| Existing service | `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61` |
| Original successful create | `099ffe7e-af5e-4a75-aabb-17ebaba89b18`, source `3c06fe6` |
| Generation-two operation | `92cadb78-20c0-483f-8351-234b90bdf5e3` |
| Original release run | `01a14606-1265-74c7-9076-1d05a7b07c22` |
| Actual hosted publication | [38949432129](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38949432129) |
| Admitted image | `sha256:441c8969669e1cedf86f1fe388d9f60bcb2e983a2e826e510744ce99e01427fc` |
| Desired and observed Git revision | `99cc7021bc1f54c36c315f6ad4d64a005e8735eb` |

The independent live AWS/HTTP/Git/SQL audit confirms the exact generation/source response, Argo Synced/Healthy at that Git revision, both verified image digests retained in ECR, and unchanged physical ownership. Repository ARN plus creation time, publisher RoleId, Application/Deployment/Service/binding UIDs and ALB/target-group/endpoint/branch match the create snapshot. Original create/runner rows are unchanged and only one runner selection exists. No Terraform Job or provisioning activity is added for release.

The actual release worker exits 47 after SQL success and before its activity reply. A same-image replacement recovers the same original run/result. The 33-event exported history independently replays; scheduled activities are begin, prepare, wait and verify-release. The existing create V1 definitions remain unchanged. This verifies retry after a lost reply, not application availability during an outage.

| Single observation | Seconds | Boundary |
| --- | ---: | --- |
| Acceptance through SQL result | 68.684065 | Persisted database timestamps; includes activation, worker setup, hosted publication, Git/Application and endpoint proof; excludes later worker-result recovery |
| Publication sequence through result retrieval | 87.783183 | Before hosted build selection/dispatch through recovered original SDK result; includes the deliberate worker fault and retry |
| Replacement through original result | 15.892704 | Before replacement Docker launch through original SDK result; includes timeout/retry and workflow scheduling |

UTC experiment bounds are `2026-10-16T18:42:41.152318+00:00` through `2026-10-16T18:44:13.983274+00:00`. Intervals overlap and have different endpoints; do not add or subtract them to infer component latency. There is one sample, no normal-operation baseline, no measured active human effort, no speedup/availability objective and no actual billing observation.

[Exact-source hosted verification](aws-release-source-run.json), [image checks](aws-release-source-image-check.json) and [Terraform checks](aws-release-source-terraform-check.json) pass 810 Python / 49 Terraform mock / 6 image conditions. Run/job/source bindings and the retained artifact archive digest are authenticated. This push verification skips its manual identity job and does not itself publish/deploy; the distinct publication above does. Later documentation heads are not covered by that source-specific run.

The actual service/route, scoped identities, registry images, original catalog/runtime/histories and three scoped publication configuration secrets remain retained for the developer-deletion work. No deletion executor has run. Shared final teardown remains unapproved and retained resources continue charging. TLS, field admission, continuous hosting/credential rotation, backup restoration, actual bills, video and independent learner reproduction remain open. The previous twelve reviewed captures and their report/source bindings are unchanged.

## Actual release manual capture reviewed

The [owner-supplied original capture](screenshots/aws-release-checks.png) is reviewed and published unchanged. Actual-AWS classification, exact source/fixture/service/operation/original-run IDs, UTC bounds, generation-two result, previous-create identities, all three named intervals, 33-event replay, worker exit 47, same-image flag, scheduled activities, success, 12/12 and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](captures.json) binds original hash, dimensions, file time, exact report and renderer to source `5cf7f14`. File time does not independently establish capture time. This reopens the recorded result and adds no fresh experiment, timing sample, deployment, live inventory or removal. Thirteen image/report pairs now verify across the three evidence directories; the previous twelve and their records are unchanged. No repeat capture is needed.
