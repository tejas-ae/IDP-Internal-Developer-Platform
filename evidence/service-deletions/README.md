# Service deletion evidence

The dedicated deletion completion protocol is implemented; actual AWS removal remains pending. Exact-source hosted verification at `17ccaa3` passes 924 Python cases, 49 Terraform mocks and six image checks; archive/source/run/job associations are authenticated. A dedicated local worker passes eight offline checks.

| Record | Observed boundary |
| --- | --- |
| [Initial local attempt](execution-check.json) | Actual isolated Docker/SQL/Temporal starts the original delete run, then first synthetic proof admission returns `STALE_DELETE_PROOF`; eleven checks pass, zero proofs admitted, no successful completion |
| [Worker image](worker-images/66636c81a807.json) | Eight offline allowlist/profile/credential/import checks at `17ccaa3`; local cache retained, no registry upload |
| [Platform catalog migration](catalog-migration.json) | Nineteen original-column row sets unchanged; four new tables empty; private 166,579-byte consistent snapshot/archive listing verified |
| [Retained service catalog migration](aws-catalog-migration.json) | Nineteen original-column row sets unchanged; four new tables empty; private 173,658-byte consistent snapshot/archive listing verified; no AWS mutation |
| [Hosted run](source-run.json), [image](source-image-check.json), [Terraform](source-terraform-check.json) | Authenticated exact-source 924/49/6; push identity job correctly skipped; no publication/deployment performed |

Fixture `abdae8b0bc89`, service `1b62a10e-3b41-4468-bbcf-6645b912963c`, delete operation `44fc71c7-8b97-4968-bb1d-54a7a67b7b76`, original run `01a14652-75ce-793b-9ace-0789e2754b59`. All prior create, ownership and external-removal observations are synthetic. At that stopped checkpoint, the original local catalog, Temporal server/store and fault worker were retained for reconciliation; no replacement request/run was created. Their later owned cleanup follows the successful original-run recovery below. The historical database clock at the failed admission is unrecorded; later agreement cannot establish its cause.

The [guarded continuation](../../docs/DELETION_EXECUTION.md#original-local-proof-refusal-and-guarded-continuation) requires the exact original running/unproven checkpoint, owned runtime, unchanged plan/prior records and current bounded clock readbacks. It preserves the failed report/trace, keeps strict freshness limits and writes separate recovery evidence. The successful continuation and its independent audit are recorded below.

The first full local suite passes 923 in 215.412s; the final core/refresh source passes 924 in 200.776s. Earlier setup/constraint and faulty notification-stub diagnostics stay failed privately. Backup archive inspection is not restoration. No actual AWS service, route, image, branch or workload is removed by the local experiment. Shared final teardown remains unapproved; the real generation-two service and shared project remain retained. All thirteen previous screenshot/report pairs remain unchanged. No new capture is requested before successful recovery and independent audit.

## Original local deletion run recovered

Source `16686506c93a0767fd7eaaad3082c0bc480131b2`, fixture `abdae8b0bc89`, passes [15/15 guarded continuation checks](execution-recovery-check.json) and [36/36 independent saved-evidence/absence/retention checks](execution-recovery-independent-audit.json). Groups overlap. The same original service `1b62a10e-3b41-4468-bbcf-6645b912963c`, delete operation `44fc71c7-8b97-4968-bb1d-54a7a67b7b76` and run `01a14652-75ce-793b-9ace-0789e2754b59` continue; no request, workflow or Temporal store is reset/replaced. All prior ownership and external-removal evidence remains explicitly synthetic, including the final result's `evidence_mode`.

The [first failed report](execution-check.json) remains failed at source `17ccaa3`, with eleven checks passed and its first proof refused. [Eight independent readbacks](execution-initial-reconciliation.json) establish the original running checkpoint: one reserved first action, no proofs/notices, same owned server/store/fault-worker image, unchanged prior records/plan and original SDK run/memo. Three current host/database clock samples agree within two seconds. The historical database clock at the failed admission was unrecorded; the cause remains unconfirmed. Recovery takes fresh synthetic observations without relaxing freshness or replacing the first report/trace.

Seven original-run action intents receive eight observations: seven ordered checkpoints plus a newer final inventory using the same last action. Older proof is retained. An old observation's notification acknowledgement cannot hide the refreshed inventory. A notification callback is then interrupted after signal acceptance; this is not a notifier process kill. The actual worker exits 47 after SQL tombstone success and before replying. Its same-image replacement recovers the same original result. The 43-event history independently replays using only deletion begin/wait/complete activities; closed-run acknowledgement adds no signal. The independent audit joins saved SQL/result/plan/action/proof/history records and original private snapshot hashes, checks stored worker exit/mount/hardening, and freshly verifies owned local container/database absence plus retained real catalog intent.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Original acceptance through SQL tombstone | 3746.315155 | Persisted database accepted/finished timestamps; includes original setup/refusal, long operator/source-verification pause and continuation; not a normal removal sample |
| Fresh synthetic proof sequence through recovered original result | 16.214473 | Before fresh proof collection/admission through original SDK result; includes notification fault, worker exit, replacement and scheduling; excludes earlier reconciliation and later replay/cleanup |
| Replacement launch through original result | 15.821801 | Before replacement Docker launch through original SDK result; includes timeout/retry and workflow scheduling |

Continuation UTC bounds are `2026-10-16T21:08:37.140116+00:00` through `2026-10-16T21:08:54.171330+00:00`. Intervals overlap and use different endpoints/clocks. They establish no AWS deletion speed, continuous availability, performance objective, active manual effort, manual baseline or speedup. Final-inventory refresh is exercised without waiting for natural proof expiry. The report's current clock samples cannot reconstruct clocks during the earlier failed admission.

Exact corrective-source [hosted run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38966512746), [retained summary](recovery-source-run.json), [image checks](recovery-source-image-check.json) and [Terraform checks](recovery-source-terraform-check.json) pass 933 Python / 49 Terraform mock / 6 image conditions with authenticated source/run/job/archive bindings. The push identity job is correctly skipped; this verification does not publish or deploy. The worker image is built at `17ccaa3` with unchanged allowlisted inputs at `1668650`. Local full regression is 924 at the earlier core/refresh source; the corrective recovery/profile/fixture subset passes 39. Later documentation heads are not covered by these exact-source CI results.

Both retained catalogs preserve nineteen original-column row sets after separately backed-up forward migration. Their four new deletion tables start empty; the actual real-service catalog still has no delete request/activation and keeps verified generation-two intent present. Private archive listing is not restoration. The root experiment removes only its three owned local containers and isolated fixture catalog after original history reconciliation. Real AWS service/route, shared local/AWS resources, registry images, scoped identities/publication configuration and private history/state/backups remain retained. This is not an observed actual AWS deletion or a fresh AWS inventory. The external removal/fencing adapter remains the next implementation boundary. Final shared project teardown remains unapproved and retained AWS resources continue charging.

The original manual recovery summary is reviewed and published unchanged. Fourteen image/report pairs now verify across the four capture directories; the thirteen earlier pairs and their records are unchanged. TLS, field admission, continuous hosting/rotation, backup restoration, actual billing, final video and independent learner exercises remain open.

## Original recovery capture reviewed

The owner-supplied [original summary](screenshots/execution-checks.png) is visually reviewed and published without edits or renaming. It matches the saved recovery report at source `16686506c93a0767fd7eaaad3082c0bc480131b2`: synthetic external-removal classification, exact fixture/service/prior-operation/delete-operation/original-run IDs, original continuation UTC bounds, preserved failure hashes/current-clock boundary, generation-two synthetic tombstone result and retention, plan/seven ordered steps, two final inventories, three named intervals, 43-event replay, same-image recovery, success, 15/15 and all four limitations. Exit 47 is described in the second limitation. All limitation text is visible.

[Capture metadata](captures.json) binds the untouched 3600 by 2206 original to its SHA-256, byte size, file modification time, exact report and source renderer, entrypoint and Makefile. File modification time does not independently establish capture time. The local username and computer hostname are visible; no credential or cloud-account value is visible. The independent 36/36 audit and 933/49/6 hosted checks are separate saved reports, not newly displayed screenshot checks.

This reopens the recorded local recovery; it adds no fresh experiment, timing sample, live inventory or actual AWS removal. Current clocks cannot establish the historic refusal cause. Named intervals overlap and do not measure normal removal speed, manual effort or speedup. Only the owned local experiment was cleaned up after reconciliation. The actual service/route and shared project remain retained; final shared teardown requires explicit owner approval. Fourteen original image/report pairs verify; all thirteen earlier pairs and metadata remain unchanged. No repeat capture is needed.


## Read-only AWS preparation implementation

The [ownership preparation observer](../../docs/DELETION_EXECUTION.md#read-only-preparation-for-the-retained-aws-service) is implemented with 57 locally passing guard cases. Its command is `make aws-delete-prepare`; the saved-summary command is `make aws-delete-preparation-review`. Exact-source hosted verification and actual live inventory/backup outcomes are recorded separately after execution. No fresh AWS ownership success is claimed here yet. This observer neither creates a delete request nor fences publication/removes resources. Existing local synthetic recovery and all fourteen reviewed capture pairs remain unchanged. No new screenshot is requested before a successful observed result and review.


## First AWS preparation stopped at a checker contract

The [original read-only observation](aws-preparation-check.json) at `56e9ca92b2165325ac756a4ef462c2fd0e74d2d3` remains failed after six initial conditions. It verifies current connection/policies, retained catalog/result/runner, catalog archive/listing, five state backups/no locks, previous release health and the four original Kubernetes UIDs, then refuses the network-policy check. No deletion request, activation, publisher fence or AWS mutation runs. The historical network policy stores the service selector in its pod selector and ownership in the delivery-owner label; the checker expected the wrong metadata label. Kubernetes omits its empty egress list. The corrected contract matches the saved real response while retaining exact traffic/ownership checks.

Exact-source [hosted verification](aws-preparation-source-run.json), [image checks](aws-preparation-source-image-check.json) and [Terraform checks](aws-preparation-source-terraform-check.json) pass 990 Python / 49 Terraform mock / 6 image conditions, with authenticated source/run/job/archive bindings. Those results verify source `56e9ca9`, not the later correction or a successful AWS inventory. The correction passes 68 focused cases locally and allows only a separately recorded fresh read-only observation; its hosted and live results remain pending. The first report/trace and eighteen original private artifacts are preserved. No new screenshot is requested at this failed boundary; all fourteen earlier captures are unchanged.


## Fresh AWS preparation observed

Source `8eecb48e08a8fcae0a556a317becdda63fc1e885`, fixture `1a66b92c1fc9`, passes [20/20 separate fresh read-only conditions](aws-preparation-recovery-check.json). The [first failed six-condition report](aws-preparation-check.json) stays failed at `56e9ca9`. [Ten independent initial readbacks](aws-preparation-initial-reconciliation.json) confirm its original source/input/backup boundary, saved network-policy response and unchanged catalog. The correction fixes the checker to match the existing owner/selector/omitted-empty-rule contract; it does not change the policy or relax allowed traffic.

The same retained service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61` remains generation two, present and healthy, with previous release `92cadb78-20c0-483f-8351-234b90bdf5e3` and original create `099ffe7e-af5e-4a75-aabb-17ebaba89b18`. No delete request, activation, publisher fence, cloud write, service removal or shared teardown runs. The separate observation preserves the failed report, trace, eighteen original private artifacts and two unchanged-response/provenance copies. Its report binds the original report/source/trace hashes and uses different journal/backup paths.

| Observed record | Result and boundary |
| --- | --- |
| Catalog | All 23 table row sets unchanged; real service still generation two/present/healthy; four deletion tables empty |
| Consistent catalog archive | Private 212,632-byte archive and listing checked; restoration untested |
| Versioned state copies | Service 1, auxiliary repository 1, publisher 3, runner identity 4, routing 8 managed resources; 17 total across five owned copies; state history retained |
| Resource scope | Seventeen selected Kubernetes objects; original UIDs/definitions, repositories/images, IAM RoleIds/boundary IDs/policies, association, ALB/target groups/listener/security group and three owned rule IDs observed |
| Publication and Git | Complete 20-run publication inventory closed; exact prior branch head and private Git bundle retained; closure is not a physical publisher fence |
| Independent review | [25/25 conditions](aws-preparation-independent-audit.json): saved source/backups plus fresh full catalog rows, 21 selected/shared Kubernetes UID comparisons, primary repository/publisher/ALB presence, and Git bundle verification in an empty bare store |
| Hosted verification | [Authenticated corrected-source run](aws-preparation-recovery-source-run.json), [image](aws-preparation-recovery-source-image-check.json), [Terraform](aws-preparation-recovery-source-terraform-check.json): 1,001 Python / 49 Terraform mock / 6 image conditions at `8eecb48`; push identity job correctly skipped, no publication/deployment |

Groups overlap. The independent review does not reimplement the entire AWS inventory or prove resource absence. Its 113 committed source-input comparisons, all 315 earlier tracked non-Markdown artifacts, fourteen earlier image/report pairs, original private inputs and first failed artifacts verify unchanged. Later evidence/documentation heads are not the source tested by the 1,001-case run.

The first failed observation's UTC bounds are `2026-10-16T21:45:17.849544+00:00` through `2026-10-16T21:45:27.771365+00:00`. The separate successful observation spans `2026-10-16T23:56:33.273904+00:00` through `2026-10-16T23:57:39.811380+00:00`; independent presence/backup review is dated `2026-10-17T00:20:23.980250+00:00`. These are distinct observations separated by correction/verification/review waits. They establish no normal deletion speed, active manual effort, manual baseline or speedup.

The saved selection explicitly authorizes no removal and is already historical. Before a later external action, reread intent, ownership/specifications, writers and locks, reserve the exact catalog action and establish an effective physical fence. Archive listing and state copies establish no restoration. Actual AWS fencing/removal, uncertain-write reconciliation and independent final absence remain pending. Optional work keeps its existing order. The actual service/route and shared project, private histories/state/backups and scoped publication configuration remain retained and chargeable. Final shared teardown remains unapproved and requires explicit owner approval.

## Original AWS preparation capture reviewed

The owner-supplied [original summary](screenshots/aws-preparation-checks.png) is visually reviewed and published unchanged. Its read-only classification, exact source/fixture/service/prior-release/original-create IDs, generation two, original UTC bounds, all three no-effect flags, null manual effort/baseline, restoration false, original failure hashes/source and separate-observation boundary, selection hash, 212,632-byte archive/hash/listing fields, 23-table hash, 17 pinned Kubernetes objects, 20 observed publication runs, Git-bundle hash, no-removal-authorization flag, success, 20/20 and all four limitations match the saved report. Wrapped limitation text is complete.

[Capture metadata](captures.json) binds the untouched 3068 by 1652 original to its SHA-256, byte size, file modification time, exact report and source renderer/Makefile at `8eecb48e08a8fcae0a556a317becdda63fc1e885`. File time does not independently establish capture time. The local username and computer hostname are visible; no credential or cloud-account value is visible. The full report's five state copies/17 managed resources and separate independent 25/25, initial 10/10 and hosted 1,001/49/6 groups are not newly displayed screenshot checks.

This reopens saved history and adds no fresh experiment, timing sample, inventory, backup, publisher fence, deletion request or resource removal. The selection still authorizes no removal; later effects need fresh checks and fencing. Fifteen original image/report pairs now verify across four capture directories. The fourteen earlier pairs and their metadata records are unchanged; no repeat capture is needed. Actual AWS removal/recovery and independent absence proof remain next. The actual service/route and shared project remain retained and chargeable; final shared teardown requires explicit owner approval.


## Publication fence checkpoint and unresolved ECR policy

The identity barrier is observed on isolated fixture `6a531c8a32df`. At `10295c0`, the existing session first initiates an upload successfully, then the same unexpired session is denied after an unconditional role deny; a fresh correctly bound session is also denied. An injected callback failure after accepted IAM policy installation recovers through the same durable action without repeating that identity write. The operator is still allowed to upload before the repository barrier. These are saved observations at that source, not credentials replayed later.

The repository barrier remains **unproven**. The ARN-to-wildcard resource change is not a confirmed fix: ECR rejects both attempted forms. The current generator therefore remains a candidate requiring diagnosis. Generic Access Analyzer resource-policy validation has zero findings; this is not ECR-specific acceptance. Offline unsigned CLI inspection proves both input forms serialize the same request to a local receiver, with no AWS request or credentials. The service-specific cause remains unresolved.

| Record | Actual boundary |
| --- | --- |
| [First setup attempt](publication-fence-check.json) | Failed 1/18 at an uncertain initial grant-call timeout; original owned role/repository retained |
| [Initial reconciliation](publication-fence-initial-reconciliation.json) | 10/10 saved first-readback/source plus fresh catalog checks; not fencing |
| [Original identity recovery and repository rejection](publication-fence-recovery-check.json) | Failed 12/20 at `10295c0`; live identity/session/lost-reply prefix verified, repository call definitively rejected |
| [Read-only startup interruption](publication-fence-repository-recovery-check.json) | Failed 2/16 at `bbf1c71`; IAM list timeout before any corrected repository dispatch |
| [Latest bounded-read continuation](publication-fence-read-recovery-check.json) | Failed 7/16 at `e85b860234aeb20d838e2a3e521402ef8ab33f55`; same fixture and new-session identity denial checked, wildcard repository policy still rejected |
| [Hosted run](publication-fence-read-source-run.json), [image](publication-fence-read-source-image-check.json), [Terraform](publication-fence-read-source-terraform-check.json) | Exact-source authenticated 1,053 Python / 49 Terraform mock / 6 image checks; push identity job skipped correctly |
| [Offline wire check](publication-fence-offline-wire-check.json) | 4/4 local unsigned serialization checks; zero AWS requests and no credential use |
| [Policy diagnostics](publication-fence-policy-diagnostics.json) | Generic validator zero findings; live ECR cause unresolved; proposed additional request not dispatched |
| [Partial independent audit](publication-fence-partial-independent-audit.json) | 22/22 reconciled checkpoint/retention checks; repository fence and fixture absence explicitly unproven |
| [Prepared diagnostic](repository-policy-diagnostic-proposal.json) | Unexecuted single-request proposal omitting Resource, keeping the four deny actions and exact repository attachment; explicit operator approval required |

The partial audit checks all 119 committed input blobs, preserved attempt artifacts, fresh isolated RoleId/repository ownership plus installed identity deny and absent repository policy, all 23 retained catalog table snapshots, the original real publisher/repository/active route, 21 selected/shared Kubernetes UIDs and fifteen original capture/report pairs. It is a mixture of saved proof and fresh positive retention reads, not an independently repeated session experiment, complete cloud inventory, removal or absence audit. The original real publisher has no added fence and its repository has no added policy. All earlier evidence remains unchanged.

Local focused checks pass 120 (52 fence cases plus 68 inventory cases); Ruff checks all 176 source files. Earlier exact-source hosted counts 1,029/49/6, 1,039/49/6 and 1,046/49/6 remain in their separate reports. Intermediate `db9a8c6` verification was superseded before execution by the timing-label source. No failed AWS attempt is relabeled successful, no original fixture is replaced, and no identity policy is written again during later continuations.

The isolated role and empty repository remain retained for reconciliation. No image payload, real service fence, delete request, cleanup or shared teardown has run. Complete writer draining, actual service-removal/recovery/absence, full push/pull, old registry tokens, restoration, actual bills and the final video remain open. Final shared project teardown still needs explicit owner approval after inventory, backup/retention and cost review.

### Manual capture remains deferred

No new screenshot is requested while the repository-policy boundary is unresolved. The eventual checkpoint command is `make publication-fence-review`; use a separately named original refusal capture if documenting this failed state, so a later successful observation never overwrites it. The planned successful capture is `screenshots/publication-fence-checks.png`, but no file or capture metadata exists yet. All fifteen earlier reviewed originals remain unchanged. Exact capture instructions will follow the next actually observed result.


## Approved single-request diagnostic

The owner-approved request at `477cba3` is accepted exactly once with `Resource` omitted. Exact policy readback and three operator/new-session upload-initiation denial rounds succeed. The new session is bound to the original RoleId and unexpired at each denial. The original run then remains **failed 16/17** because its final read assertion wrongly expected the absent layer in `failures`; ECR actually returns `layers: [{layerAvailability: UNAVAILABLE, layerDigest: requestedDigest}]` with an empty failures list. Preserve that report and journal unchanged.

Exact-source hosted verification passes 1,063 Python / 49 Terraform mock / 6 image checks. Local focused verification passes 137, including ten approval-scope/refusal cases and seven corrected-read regressions. The separate **read-only** audit at corrected read source `966ca12` passes 25/25 and verifies the actual empty-image/UNAVAILABLE-layer response plus retained catalog/artifacts that the stopped run did not reach. No request is resent. It checks: committed source and single-dispatch reconciliation, current isolated policy/ownership, all 23 retained catalog tables, original real role/repository/active route and 21 selected/shared Kubernetes UIDs. It independently repeats operator denial; the three new-session rounds remain saved observations. All fifteen earlier capture/report pairs and original failure artifacts stay unchanged. This is not a complete independently reimplemented cloud inventory.

The four earlier failed reports remain failed 1/18, 12/20, 2/16 and 7/16; the new approved run remains failed 16/17 despite its accepted policy and observed denials. Their existing-session/lost-reply evidence stays bound to its earlier source/time; old credentials are not replayed. The immutable preparation proposal still records its original unexecuted state; the separate approved execution receipt records this later action. The corrected assertion is committed separately and is not a rerun of the AWS diagnostic. No identity-policy write, image payload, real-service change, cleanup or shared teardown occurs. The isolated fixture and actual generation-two service/shared environment remain retained and chargeable. Final shared teardown requires separate explicit owner approval after inventory, backup/retention and cost review.

At that recorded diagnostic checkpoint the maintained policy component still generated the rejected Resource form; the subsequent source correction is recorded below. Full writer draining and actual service-removal/recovery/absence remain ahead of optional scope in the existing sequence. Full image push/pull, old registry tokens, all four denied actions, in-flight requests and restoration remain untested here.

Corrected read-assertion source `966ca12` separately passes authenticated hosted **1,070 Python / 49 Terraform mock / 6 image checks**. The accepted AWS request was executed at `477cba3`, whose separate hosted result is 1,063/49/6. The corrected source is not a new live diagnostic: the original failed 16/17 report and the one-request approval remain unchanged.

| Record | Evidence |
| --- | --- |
| Original immutable proposal | [Prepared request](repository-policy-diagnostic-proposal.json) |
| Separate approval/dispatch receipt | [Single-request receipt](publication-fence-approved-receipt.json) |
| Original stopped execution | [Actual diagnostic](publication-fence-approved-diagnostic.json) |
| Independent reconciliation and current presence | [Audit](publication-fence-approved-independent-audit.json) |
| Original diagnostic-source verification | [Run/artifact binding](publication-fence-approved-source-run.json), [Terraform](publication-fence-approved-source-terraform-check.json), [image](publication-fence-approved-source-image-check.json) |
| Corrected read-source verification | [Run/artifact binding](publication-fence-approved-read-source-run.json), [Terraform](publication-fence-approved-read-source-terraform-check.json), [image](publication-fence-approved-read-source-image-check.json) |

### Original approved-diagnostic capture reviewed

The owner-supplied [original screenshot](screenshots/publication-fence-approved-checks.png) is visually reviewed and published without edits or renaming. It matches the saved report at `477cba3`: approved single-request classification, exact source/fixture/service IDs and proposal/request/previous-failure hashes, original UTC bounds, one accepted/observed policy write, unchanged real-service/identity/cleanup flags, all three operator/new-session denial rounds and original credential-expiry times, failure type `Rejected`, success false, **16/17** and all five limitations. All text is visible.

[Capture metadata](captures.json) binds the untouched 3278 by 1854 original to its SHA-256, byte size, file modification time, exact report and renderer at `966ca12`. The corrected renderer source reads the original report; it does not rerun the diagnostic. File modification time is not independently verified capture time. Only the local username and computer hostname are visible, with no credential or cloud-account values.

This image reopens saved observations. It adds no fresh AWS request, denial probe, timing sample, inventory or cleanup. The separate read-only audit's 25/25 and hosted 1063/49/6 and corrected-source 1070/49/6 results are not displayed screenshot checks. The original diagnostic remains failed 16/17 on its incorrect missing-layer assertion. Sixteen original image/report pairs verify; all fifteen earlier images and their records are unchanged. No repeat capture is needed. The isolated fixture, working service and shared project remain retained; final shared teardown requires explicit owner approval.


## Accepted repository policy generation

The maintained repository-policy generator at `c08db31` now emits the exact no-`Resource` document accepted by the saved one-request ECR diagnostic. The API request still selects the exact repository; its deny keeps the same four upload/publication actions and every principal. The publisher identity deny, including its `Resource: "*"`, is unchanged. An independent syntax-tree comparison confirms that removing the repository Resource member is the policy module's only code change.

Nine new regression cases bring local focused verification to **146**: six old ARN/wildcard journal cases across intent/dispatched/observed states, new-format repository lost-reply recovery without a second write, uncertain absent readback without resending, and equality with the saved accepted request. Existing checks continue to refuse preexisting policies without owned intent, changed resources, policy disappearance and incomplete reads. The adapter still sends the exact repository name and no force flag. Exact-source hosted verification passes **1,079 Python / 49 Terraform mock / 6 image checks**.

The separate offline comparison passes **9/9**; independent local source/preservation review passes **7/7**, binding eleven committed inputs and preserving all 38 original private fixture artifacts, all 357 earlier non-Markdown evidence files and all sixteen original image/report pairs. A further **3/3 offline reconciliation** feeds both original saved rejected-action journals to the updated controller: both refuse before any API call or journal save. The saved installed-policy snapshot also refuses adoption without durable original intent. This compares source to saved evidence; it makes **zero AWS calls** and establishes no fresh policy acceptance, denial, deployment, inventory or removal.

An old action hash identifies its old exact document. The generator change does not convert that action into a new request: old journals remain refused and unchanged. Even a matching installed policy is not adopted into a controller journal without its original durable intent. The consumed one-request approval is not renewed. No policy is written, no new session is issued, and no cleanup runs. The original approved report remains failed 16/17; its separate saved 25/25 read-only review and all earlier failures remain unchanged.

The next engineering work is the remaining current-intent/writer/state-lock gate and ordered external removal/recovery/absence adapter. Optional features keep their existing position. The real service and shared project remain retained and chargeable; final shared teardown still requires explicit owner approval after inventory, backup/retention and cost review. This source correction grants no new live mutation authority.

| Record | Evidence |
| --- | --- |
| Offline current generator and saved request | [9/9 comparison](publication-fence-format-check.json) |
| Independent local preservation/source review | [7/7 review](publication-fence-format-independent-audit.json) |
| Original saved journals and policy ownership | [3/3 offline refusal checks](publication-fence-format-legacy-reconciliation.json) |
| Hosted source verification | [Run/artifact binding](publication-fence-format-source-run.json), [Terraform](publication-fence-format-source-terraform-check.json), [image](publication-fence-format-source-image-check.json) |

`make publication-fence-format-review` reopens this saved offline comparison. The one-time `publication-fence-format-check` refuses an existing report. Do not rerun the earlier cloud experiment or resume commands: their original reports/actions remain historical, the approved single write is consumed and this correction authorizes no cleanup. The sixteen reviewed originals already cover the observed cloud checkpoints; no repeat screenshot is needed for this source-only comparison. Exact capture instructions will accompany the next observed runtime checkpoint.


## Current-action and delayed-writer guard

The new operator-side guard at `5bf38d3` reads the original reserved deletion action through the existing owner-only catalog locks. It checks current absent intent, running original workflow, exact generation/plan/action/run/namespace, prior successful/provisioning identities, retention and complete predecessor proofs. It neither reserves actions nor admits proof, changes schema or adds runtime-role grants.

A second check compares the selected service's settled writer rows with fresh Git and Application observations. It refuses an old exact-parent Git push whose parent is the current head, or an old UID/version patch whose expected version is still current, even if the row claims to be settled. Changed branch/head, Application UID/specification/ownership, unresolved/duplicate/foreign rows and old/future observations refuse readiness. Both catalog and physical observations must be within 30 seconds, with no more than five seconds of future clock skew.

Local verification passes **211 unit cases and 14 PostgreSQL cases**. Of these, 65 unit and 14 PostgreSQL cases are new; exact-source hosted verification passes **1,158 Python / 49 Terraform mock / 6 image checks**. The PostgreSQL cases prove runtime-role refusal, action binding, transaction consistency under both autocommit settings, service/operation locks held during collection and released afterward, and preservation of existing action/proof counts. A combined real test-catalog/local-Git/simulated-Application case passes the precondition check but is rejected as complete `writers_fenced` proof by SQL. Its check names intentionally do not satisfy that larger receipt.

This is a current-action and delayed-deployment-request guard, not a complete writer drain or removal executor. It does not prove physical credential fencing, stopped publication/runner work, Terraform state exclusion or AWS absence. Collection locks end on return; a fresh observation is not a durable lease over a later cloud call. The eventual executor must recheck immediately before effects, use conditional requests, serialize its action and reconcile an uncertain reply against the original resource.

The delivery branch can contain multiple services. Later Git retirement must preserve the shared branch and unrelated files, using a fresh expected-parent lease to remove only `services/<service-id>/...`. Another service may advance the branch and require reconciliation. No branch deletion is implemented or authorized here.

All 38 original private fixture records, 363 earlier non-Markdown evidence files and sixteen original capture/report pairs remain unchanged. No AWS API call, policy write, removal or retained-catalog migration runs. The earlier failed 16/17 diagnostic and separate saved 25/25 read-only review are not replayed or relabeled; the one-request approval remains consumed. Full physical fencing, state-lock exclusion and conditional external removal/recovery/absence remain next in the existing sequence. Optional features remain deferred in their existing position; final shared teardown still requires explicit owner approval after inventory, backup/retention and cost review.

| Record | Evidence |
| --- | --- |
| Local PostgreSQL and controlled writer verification | [Bound verification summary](deletion-guard-check.json) |
| Hosted exact-source verification | [Run/artifact binding](deletion-guard-source-run.json), [Terraform](deletion-guard-source-terraform-check.json), [image](deletion-guard-source-image-check.json) |

The local tests run before the source commit; reviewed input bytes are subsequently matched to that commit. Hosted tests verify the exact committed source. The 211-unit/14-PostgreSQL groups are included in the hosted suite, not extra independent cloud experiments. Local PostgreSQL JUnit hashes/times are in the summary; their durations include fixture work and are not guard-call or service-removal latency. Manual effort, comparable baseline, billing and actual removal time remain unmeasured.

### Original guard verification capture reviewed

The owner-supplied [original screenshot](screenshots/deletion-guard-checks.png) is visually reviewed and published without edits or renaming. It matches the saved summary: local PostgreSQL and synthetic external observations, exact source/time and reserved-action scope, local 211-unit/14-PostgreSQL and hosted 1158/49/6 counts, 65/14 new cases, both JUnit hashes and test durations, source-binding statements, no-effect flags, **full_writer_drain_proven: false**, **external_removal_adapter_connected: false**, 38/363/16 preserved-evidence counts, all three null measurements, success and all six limitations. Wrapped text and the closing JSON are visible.

[Capture metadata](captures.json) binds the untouched original to its SHA-256, dimensions, byte size, file modification time, exact report and renderer/Makefile at `5bf38d3`. The command `make deletion-guard-review` reads saved evidence only. File modification time is not independently verified capture time. The local username and computer hostname are visible; no credentials or cloud-account values appear.

This image adds no fresh experiment, timing sample, current AWS inventory, physical fence or removal. Local and hosted case counts overlap; JUnit durations are test execution, not removal latency or manual effort. Full physical fencing, closed publication/runner work, state exclusion and conditional external removal/recovery/absence remain open. Seventeen original image/report pairs verify; all sixteen earlier originals and their records are unchanged. The earlier failed 16/17 diagnostic and separate saved 25/25 review retain their meanings; the single-write approval remains consumed. No repeat capture is needed. Retained resources remain chargeable, and final shared teardown requires explicit owner approval.


## Original runner Job and Pod observations

Source 161be98 adds a read-only runner check. The owner catalog snapshot now includes every runner selection for the selected service within the existing service/operation collection locks. No migration, runtime-role grant, retained-catalog write, action reservation or proof admission is added.

The authenticated Kubernetes reader requests the entire selected namespace: Jobs, Pods, then Jobs again. It sends only GETs, disables redirects and refuses a response to a filtered query, failed read or incomplete page. Original Job objects must be unchanged across the Pod read. Each Job must match the selected UID, immutable specification, operation, generation, approval and service, with terminal Complete, no active/terminating count and no unaccounted terminated Pods. Missing, replaced, additional or unresolved Jobs refuse readiness.

Every namespace Pod must belong to an original Job and have a unique UID/name. Retained Pods must be nonterminating and terminal; every ordinary, init/sidecar and ephemeral container must have a matching terminated status and valid finish time. Unknown/orphan Pods and missing status refuse readiness. A failed but terminated container establishes stopped work only; it does not reconcile Terraform's outcome. Retained Pods are required by this conservative check.

Kubernetes describes early criteria and terminal conditions in its [Job termination guidance](https://kubernetes.io/docs/concepts/workloads/controllers/job/#terminal-job-conditions). This implementation also inspects the actual Pod/container inventory. Such inspection cannot prevent new submissions, administrator changes, another Terraform process or a previously accepted cloud request. It does not establish credential revocation, complete writer drain or a state-lock lease. Catalog locks end on return, and the trusted caller must bind its authenticated client to the correct cluster.

Local verification passes **173 unit cases** (94 new) and **16 PostgreSQL cases** (two new combined cases and fourteen existing guard cases). A final two-case PostgreSQL run repeats the combined cases after the reader's transport checks were tightened. The combined tests use actual temporary catalogs and simulated HTTP under both autocommit settings. They verify original selection preservation, three unfiltered GETs and SQL refusal when these limited checks are submitted as complete fencing proof. Exact-source hosted verification passes **1,254 Python / 49 Terraform mock / 6 image checks**, including all 96 new cases. Counts overlap.

The first local database attempt was blocked by the connection sandbox. The next draft run passed fourteen guard cases and failed two new tests because their proof envelope was incomplete. Correcting that test envelope reaches the intended DELETE_POSTCONDITION_NOT_PROVEN rejection. Earlier local receipts and final passing receipts remain separately preserved; no original cloud evidence is replaced.

| Record | Evidence |
| --- | --- |
| Local catalog/simulated HTTP verification and preserved local attempts | [Source-bound summary](runner-drain-check.json) |
| Hosted exact-source verification | [Run/artifact binding](runner-drain-source-run.json), [Terraform](runner-drain-source-terraform-check.json), [image](runner-drain-source-image-check.json) |

All 38 original private action artifacts, 368 earlier non-Markdown evidence files and seventeen original image/report pairs are unchanged. The earlier approved diagnostic remains failed 16/17 with a separate saved 25/25 review; its single-write approval is consumed. No AWS API call, new session, runner cancellation, policy write or removal occurs.

Physical publisher/runner fencing, closed publication runs, Terraform state exclusion and conditional external removal/recovery/absence remain ahead of optional work in the same order. Synthetic plans are not converted into AWS plans. Preserve the shared delivery branch; a later leased commit removes only selected service files. Final shared teardown requires explicit owner approval, and retained resources remain chargeable.

The command make runner-drain-review reopens only the saved summary, including earlier local test attempts and all six limitations. No repeat screenshot is needed for this source-only verification. Keep all seventeen originals. Exact capture instructions will accompany the next fresh runtime checkpoint; no new capture metadata is created here.


## Operator launch intent before process creation

The operator apply helper previously started Terraform before writing process.json. Observer loss between those two actions could leave a child running with no current writer record. Source e30e756 records starting intent first, using atomic replacement plus file and parent-directory sync. Only after that durable save can the child launch. The next record adds its original PID and running status. A stopped record is saved only after waiting for that same child returns an exit status.

Starting without a PID is an unresolved launch, not proof that no process exists. Running without a live observer is also unresolved. Neither elapsed time nor a PID probe clears either record. Spawn errors, lost save acknowledgements and changed/corrupt/missing journals refuse automatic continuation. If the final stopped record was durably saved after the original child's observed exit, losing its acknowledgement does not make that finished child active again. There is no automatic kill, relaunch, unlock or general interrupted-process reconciliation.

The existing operator lock remains held around plan/apply on this host. Terraform apply keeps its native lock timeout and does not disable backend locking. The local journal is not a cross-host lease; other operators, disabled-lock clients and already accepted cloud requests remain separate concerns. HashiCorp documents [state locking](https://developer.hashicorp.com/terraform/language/state/locking) and [S3 lockfile configuration](https://developer.hashicorp.com/terraform/language/backend/s3#state-locking). This change adds no S3 lock API or new cloud authority.

Saved plan reviews now also bind the launcher and durable-save dependencies. Earlier reviews are not rewritten or upgraded; an old input set cannot pass the current source comparison. Legacy stopped records with an integer exit code remain readable without rewriting them. Unknown or malformed records block new work.

Local focused verification passes **199 cases**, including **47 new cases**. These cover both sides of persistence failures, saved-record changes, command/binding checks, caller serialization, native-locking flags and the actual apply path with simulated process/cloud dependencies. Three cases additionally use real owned Python observers and children:

| Interruption | Observer exit | Durable record | Child observation |
| --- | --- | --- | --- |
| Before launch | 47 | starting, no PID | No child started; replacement refused |
| After launch, before PID save | 47 | starting, no PID | Original child active; replacement refused |
| Inside original-child wait | -9, killed by the test | running, original PID | Original child active; replacement refused |

Only the owned test child is released afterward. Its eventual exit does not clear the original unresolved record, and another launch remains refused. No Terraform executable, AWS API, retained operator journal, cluster or service is used by these fault experiments. Process startup and filesystem sync are real; the separate apply-path tests simulate Terraform and cloud reads.

Exact-source hosted verification passes **1,301 Python / 49 Terraform mock / 6 image checks**, including all 47 new cases and the three process faults. Local cases are contained in the hosted group, so counts overlap. JUnit duration measures test execution only. Manual effort, comparable baseline and service-removal time remain unmeasured.

| Record | Evidence |
| --- | --- |
| Source-bound verification summary | [Summary](operator-writer-check.json) |
| Three observed local process faults and original private receipt hashes | [Fault receipts](operator-writer-faults.json) |
| Hosted exact-source verification | [Run/artifact binding](operator-writer-source-run.json), [Terraform](operator-writer-source-terraform-check.json), [image](operator-writer-source-image-check.json) |

All 38 original private action artifacts, 372 earlier non-Markdown evidence files and seventeen original image/report pairs remain unchanged. The earlier failed 16/17 diagnostic and separate saved 25/25 review keep their meanings; the one-write approval is consumed. Full physical publisher/runner fencing, publication closure, Terraform state exclusion and conditional external removal/recovery/absence remain in the existing order. Optional work stays deferred. Retained resources remain chargeable; final shared teardown requires explicit owner approval.

### Original operator writer capture reviewed

The owner-supplied [original screenshot](screenshots/operator-writer-checks.png) is visually reviewed and published without edits or renaming. It matches the complete saved summary: actual local Python faults and simulated operator apply, exact source/time/scope, 199 local/47 new/three fault cases, exits 47/47/-9 and starting/starting/running journals, refusal flags, receipt hashes, 0.631-second test interval, local precommit/source binding, hosted 1301/49/6, all no-effect/unproven flags, 38/372/17 preservation counts, three null measurements, success and all six limitations. Wrapped text and the closing JSON are visible.

[Capture metadata](captures.json) binds the untouched original to its SHA-256, dimensions, bytes, file modification time, exact report and renderer/Makefile at e30e756. File time is not independently verified capture time. Only local username/computer hostname, project run URL and hashes are visible; no credentials, cloud-account values or private process details appear.

This image reopens saved observations. It adds no process fault, timing sample, Terraform apply, AWS inventory, fence, state lease or removal. Local/hosted counts overlap; test execution time is not apply/removal latency or manual effort. Eighteen original image/report pairs verify; all seventeen earlier images and records are unchanged. The earlier failed 16/17 and separate saved 25/25 diagnostic results remain unchanged, and the single-write approval is consumed. No repeat capture is needed. Full physical fences, publication closure, state exclusion and external removal/recovery/absence remain open in their existing order. Retained resources remain chargeable; final shared teardown still requires explicit owner approval.


## Runner IAM action and state binding

Source `8b04a69401f96c55665bf79ed271dfd31c11c83b` adds a guarded runner deny component and reuses the IAM authority reader. The [offline report](runner-access-faults.json) binds eleven source inputs and **132 passing local cases**: 70 new mocked IAM/state/controller cases, one new real local PostgreSQL refusal, and 61 existing publication cases. The positive cases simulate IAM; the actual catalog refuses a synthetic action before any policy operation or journal save. Neither a synthetic plan nor an earlier diagnostic approval is converted to live authority.

The tests cover lost replies without repeat writes, absent readback, preexisting or altered policies, pinned RoleId/authority, stale or changed backend/state/version, durable persistence faults, changed catalog action after save, exact wire-policy scope, read-only retries and incomplete/duplicate authority. No SQL fencing proof is admitted. The internal component requires trusted fresh state collection and serialized administration; it is not a connected deletion executor.

Authenticated [hosted run](runner-access-source-run.json), [image checks](runner-access-source-image-check.json) and [Terraform checks](runner-access-source-terraform-check.json) pass **1,372 Python / 49 Terraform mock / 6 image checks** at that exact source. [Original GitHub run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39024173800). The artifact archive digest, run/source/job identity and raw JUnit are checked; raw reports are retained privately. The push identity job is correctly skipped. Local/hosted counts overlap. Later documentation commits are outside this exact-source test claim.

All 38 original private artifacts, 378 prior non-Markdown evidence files and eighteen reviewed image/report pairs remain unchanged. This work performs zero AWS calls, policy writes, Terraform applies or cleanup. Policy readback remains narrower than actual permission denial and full writer drain. Physical enforcement, publication closure, state exclusion and conditional removal/recovery/absence stay in their existing order, ahead of optional work. The previous failed diagnostic remains failed with its separate read-only correction; its one-request approval stays consumed. Retained resources remain chargeable; final shared teardown requires explicit approval.

The original manual capture is reviewed below. No repeat is needed; the screenshot's visible count is labeled as collected, while the authenticated JUnit supplies the final pass count.


### Original runner verification capture reviewed

The owner-supplied [original screenshot](screenshots/runner-access-checks.png) is reviewed and published unchanged. It shows the successful run title and **#47**, **Tests and container** succeeded in **6m 26s**, the publishing-identity job skipped, and the expanded Python step succeeded in **3m 20s**. The log shows **1,372 collected items** and the beginning of the test list. The final passed line is below the captured area; it is not described as visible.

The separate [authenticated hosted report](runner-access-source-run.json) and retained digest-verified JUnit establish **1,372 passed**, with no failures/errors/skips, at `8b04a69401f96c55665bf79ed271dfd31c11c83b`. The original title/run number and job/step durations match the saved GitHub metadata. Source SHA, full URL, Terraform/image results and offline fault limits are not displayed in this image. [Metadata](captures.json) records those boundaries, exact image/report/workflow hashes, dimensions, size and file time. File time and the relative “1 hour ago” label are not independently verified capture time. No credentials or cloud-account values are visible.

Nineteen original image/report pairs now verify; all eighteen earlier originals and records remain intact. This capture reopens source verification with mocked IAM and adds no experiment, AWS observation, policy write, cleanup or performance sample. No repeat capture is needed. Physical enforcement, publication closure, Terraform exclusion and conditional removal/recovery/absence remain in order. Final shared teardown still requires explicit owner approval.


## Publication history and original attempt observation

Source `ba96d762fae03640855aaf105ad2f60fa8648e74` implements a read-only publication observer and adds build requests to the existing owner catalog snapshot. [The report](publication-closure-check.json) binds ten source inputs and **137 final focused local cases**: 70 new unit cases, two new real PostgreSQL cases and 65 existing guard cases. GitHub history and CLI transport are simulated. The production adapter is exercised with a substituted transport to verify GET-only requests and removal of AWS/Terraform environment variables. Raw local reports are retained privately; an earlier 237-case regression run predates the final transport case and is not an additional exact-source count.

Tests cover original selection/run/attempt/source binding, unbound or unsettled builds, all older attempts and unrecorded runs, negative test branches, duplicate/foreign/missing history, two complete unfiltered pagination passes, reruns and same-count replacements during collection, read limits/failures and stale observations. Both real local autocommit modes preserve original catalog selections/actions and reject the limited observation as full SQL fencing proof. An offline parser comparison also matches **20 saved historical run records**; no fresh run/attempt inventory is collected by that comparison.

Authenticated [hosted verification](publication-closure-source-run.json), [image checks](publication-closure-source-image-check.json) and [Terraform checks](publication-closure-source-terraform-check.json) pass **1,444 Python / 49 Terraform mock / 6 image checks** at that exact source. [Original run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39032315717). Run/source/repository/job/archive digest associations and JUnit are checked; raw reports are copied privately. The push identity job is correctly skipped. Local/hosted groups overlap, and later documentation commits are outside the exact-source verification claim.

The observer reads all visible publication history because service inputs are not in the list response; unrelated active work also blocks it. Missing/deleted selected history, unknown status, inconsistent totals, attempt/read caps and API failure refuse. A stable completed inventory is a fresh observation, not prevention of another dispatch/rerun, completion of previously accepted cloud requests, IAM enforcement or Terraform state exclusion. It returns narrower check names and is not connected to full fencing admission or a removal executor.

All 38 original private action artifacts, 383 earlier non-Markdown evidence files and nineteen original image/report pairs remain unchanged. No live publication-history collection, AWS call, policy write, dispatch/rerun/cancellation, Terraform apply or retained-environment cleanup runs. Physical enforcement, Terraform exclusion and conditional ordered removal/recovery/absence remain in the existing sequence, ahead of optional work. The one-request ECR approval remains consumed. Retained resources remain chargeable; final shared teardown requires explicit owner approval.

The original manual capture is reviewed below. No repeat is needed; collected-test visibility and the separately verified final pass count are recorded explicitly.


### Original publication observer capture reviewed

The owner-supplied [original screenshot](screenshots/publication-closure-checks.png) is reviewed and published unchanged. It shows the private repository header, successful run title and **#48**, **Tests and container** succeeded in **6m 52s**, the publishing-identity job skipped, and the expanded Python step succeeded in **3m 44s**. The log shows **1,444 collected items** and the beginning of the test list. The final passed line is below the captured area; it is not described as visible.

The separate [authenticated hosted report](publication-closure-source-run.json) and retained digest-verified JUnit establish **1,444 passed**, with no failures/errors/skips, at `ba96d762fae03640855aaf105ad2f60fa8648e74`. Repository/title/run number and job/step durations match the saved GitHub metadata. Source SHA, full URL, Terraform/image details and offline fault limits are not visible. [Metadata](captures.json) records exact image/report/workflow hashes, dimensions, size, file time and visible-field limits. File time and the relative “6 minutes ago” label are not independently verified capture time. Repository/account imagery is visible; no credentials or cloud-account values appear.

Twenty original image/report pairs now verify; all nineteen earlier originals and records remain intact. This reopens hosted source verification with simulated publication history and adds no experiment, live closure observation, AWS action, retained-environment cleanup or performance sample. No repeat capture is needed. Physical enforcement, Terraform exclusion and conditional ordered removal/recovery/absence remain in the existing sequence. Final shared teardown still requires explicit owner approval.


## Runner association inventory and fence binding

Source `8cd3f6ea8fa8c80067c38ee29e7184f982703c2b` connects a fresh association-inventory callback to runner selection, every ownership read, post-dispatch recheck and uncertain-write reconciliation. [The report](runner-association-check.json) binds eleven source inputs and **176 final local cases**: 44 new mocked association cases, 70 existing runner cases, 61 publication cases and one real local PostgreSQL refusal. EKS/IAM/state responses are simulated. The actual catalog test still refuses synthetic action scope before AWS access or persistence. Raw local reports are retained privately.

Tests cover unfiltered complete pagination, two full detail passes plus a final list, ID/ARN/tag/owner replacement, direct and target-role reuse, selected service-account reuse, changed timestamps and policy fields, exact trust despite matching broader state, read failures, rechecking reuse introduced during dispatch persistence, and uncertain-write restart without another policy call. Four old journal states refuse schema-one continuation without mutation or API use. A separate offline check also refuses four generated old target/journal shapes without association fields, with no callbacks or byte changes; it is not a replay of an actual action. New runner journals use schema two and pin the association; no original deletion plan/history or publisher record is converted. The tighter trust contract also matches the previously saved identity state in an offline comparison, establishing no fresh cloud result.

Authenticated [hosted run](runner-association-source-run.json), [image checks](runner-association-source-image-check.json) and [Terraform checks](runner-association-source-terraform-check.json) pass **1,488 Python / 49 Terraform mock / 6 image checks** at that exact source. [Original GitHub run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39034103017). Repository/source/run/job/archive digest bindings and JUnit are checked, and raw reports are copied privately. The push identity job is correctly skipped. Local/hosted groups overlap; later documentation heads are outside the exact-source test claim.

The scan observes visible associations only in the selected account, `us-east-1`, `idp-development`; it is not global role-use proof. Canonical trust validation checks the existing maintained policy and changes no live trust. Readbacks do not reserve IAM/EKS, prove effective denial, settle earlier cloud requests or exclude Terraform. The controller is internal and remains disconnected from a live operator entrypoint and complete deletion executor. Existing admin serialization and trusted state collection requirements remain.

All 38 original private action artifacts, 388 earlier non-Markdown evidence files and twenty original capture/report pairs remain unchanged. No live AWS collection, policy write, Terraform apply or retained-environment cleanup ran. Physical enforcement, cross-host Terraform exclusion and conditional ordered removal/recovery/absence stay in their existing sequence before optional work. Earlier failures and the consumed one-request ECR approval remain unchanged. Retained resources remain chargeable; final shared teardown requires explicit owner approval.

The original manual capture is reviewed below. No repeat is needed; collected-test visibility and the separately verified final pass count are recorded explicitly.


### Original association verification capture reviewed

The owner-supplied [original screenshot](screenshots/runner-association-checks.png) is reviewed and published unchanged. It shows the private repository header, successful run title and **#49**, **Tests and container** succeeded in **6m 28s**, the publishing-identity job skipped, and the expanded Python step succeeded in **3m 25s**. The log shows **1,488 collected items** and the beginning of the test list. The final passed line is below the captured area; it is not described as visible.

The separate [authenticated hosted report](runner-association-source-run.json) and retained digest-verified JUnit establish **1,488 passed**, with no failures/errors/skips, at `8cd3f6ea8fa8c80067c38ee29e7184f982703c2b`. Repository/title/run number and job/step durations match the saved GitHub metadata. Source SHA, full URL, Terraform/image details and offline fault limits are not visible. [Metadata](captures.json) records exact image/report/workflow hashes, dimensions, size, file time and visible-field limits. File time and the relative “9 minutes ago” label are not independently verified capture time. Repository/account imagery is visible; no credentials or cloud-account values appear.

Twenty-one original image/report pairs now verify; all twenty earlier originals and records remain intact. This reopens hosted source verification with mocked AWS and adds no experiment, live association observation, policy write, retained-environment cleanup or performance sample. No repeat capture is needed. Physical enforcement, Terraform exclusion and conditional ordered removal/recovery/absence remain in the existing sequence. Final shared teardown still requires explicit owner approval.


### Original passed-summary capture reviewed

The additional owner-supplied [original screenshot](screenshots/runner-association-checks-Pass.png) is reviewed and published unchanged, including its filename. The address bar visibly identifies run **39034103017**, job **117400348476** and this repository. The successful **Tests and container** job shows **6m 28s**; the expanded Python step shows **3m 25s** and the final **1,488 passed in 201.81s (0:03:21)** line. The publishing-identity job is skipped. Collapsed Terraform and image steps show success in **2m 8s** and **14s**; their detailed counts are not visible.

This complements the earlier original capture of run #49 and its collected-test line; that image and its limits remain unchanged. The [authenticated report](runner-association-source-run.json) independently establishes 1,488 passed with zero failures/errors/skips at `8cd3f6ea8fa8c80067c38ee29e7184f982703c2b`. Its JUnit interval is 201.801 seconds, separately reported from the screenshot's pytest interval. [Metadata](captures.json) binds original bytes, dimensions, file time, report and workflow, and distinguishes visible fields from saved source/attempt bindings. The run title/number header and exact source are outside this view. File time and the relative thirteen-minute label do not independently establish capture time. Browser/profile/extension icons are visible; no credentials or cloud-account values appear.

Twenty-two original image/report pairs now verify; all twenty-one earlier originals and records remain intact. Both association screenshots show the same hosted run, so there is no additional experiment or timing sample. This remains source verification with mocked AWS, without live enforcement or retained-environment cleanup. Final shared teardown still requires explicit owner approval.


## Native service-state reservation verification

Source `900056b09ba16fe91199bcd8352a6f6924a3c939` adds the internal reservation controller and exact current-object S3 adapter. [The local report](state-reservation-check.json) binds eleven source inputs and **246 passing focused cases**: 66 new simulated-S3/transport cases, 178 existing process/runner/publication regressions and two new real PostgreSQL refusals. Raw XML is retained privately. Local/hosted groups overlap.

Cases cover exact backend/owned state, version and byte changes, lock replacement/loss, conflicting actions, persistence failures before/after acknowledgement, conditional collision, lost write replies with no resend, changed action/state after dispatch save, inconsistent/future/stale reads, ambiguous JSON, explicit absence versus permission errors, private temporary files and pinned endpoint/attempt settings. Both real local catalog transaction modes preserve the original synthetic action and refuse before S3 access or journal persistence.

The actual installed **Terraform 1.15.8** binary initializes against an isolated loopback S3 simulation and refuses a plan at the existing native lock. Seven emulated requests include a conditional PUT receiving **412**, followed by lock readback displaying the original lock ID. No write is accepted and no DELETE or AWS request occurs. The mock uses empty synthetic state, not the retained service state; the production AWS transport is tested separately with substituted subprocess responses. Final harness receipt/log hashes and three input bindings are recorded. The first loopback handler's query-path mistake and initial unit harness assertions are disclosed without treating them as cloud experiments or silently relabeling failed runs.

No live AWS lock, IAM policy, Terraform apply, state edit or retained cleanup ran. The component has no live entrypoint or complete SQL fencing receipt. It covers one service backend and has no release/handoff operation; a later Terraform apply would also be blocked. Physical publisher/runner enforcement, other state roots, reviewed handoff and conditional ordered removal/recovery/absence remain open in the existing sequence. All 394 earlier non-Markdown evidence files, 38 original private action artifacts and 22 original image/report pairs remain unchanged. The consumed ECR diagnostic approval remains consumed. Shared resources stay retained and chargeable; final shared teardown requires explicit approval.

Authenticated [hosted verification](state-reservation-source-run.json), [image checks](state-reservation-source-image-check.json) and [Terraform checks](state-reservation-source-terraform-check.json) pass **1,556 Python / 49 Terraform mock / 6 image checks** at this exact source. [Original run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39042113928). Repository/source/run/job/archive digest associations and raw JUnit are checked; raw reports are retained privately. The push publishing-identity job is correctly skipped. This verifies source without AWS role assumption, registry upload, live lock creation or deployment. Local/hosted groups overlap; later documentation heads are outside this exact-source claim.

The original manual capture is reviewed below. No repeat is needed.


### Original state reservation capture reviewed

The owner-supplied [original screenshot](screenshots/state-reservation-checks.png) is reviewed and published unchanged. It visibly shows **1,556 passed in 188.46s (0:03:08)**, the successful **Tests and container** job in **6m 4s**, the Python step in **3m 12s**, the publishing-identity job skipped, and successful collapsed Terraform/image steps in **1m 53s / 15s**. The test list includes `test_state_reservation.py`.

These fields match the selected [authenticated run #50 report](state-reservation-source-run.json), whose JUnit separately records 1,556 passed, zero failures/errors/skips and 188.44 seconds at `900056b09ba16fe91199bcd8352a6f6924a3c939`. The address bar, repository owner/header, run title/number and exact source are outside this view; those identities are supplied by saved metadata, not independently read from the image. The visible workspace path contains the repository basename. [Capture metadata](captures.json) binds original bytes, dimensions, size, file time, exact report and workflow and records these limits. File time and relative UI time are not independently verified capture time. No credentials or cloud-account values are visible.

Twenty-three original image/report pairs now verify; all twenty-two earlier originals and records remain intact. This reopens hosted source verification with mocked AWS. It adds no new test run, timing sample, separate loopback experiment, live lock, state exclusion, handoff or resource removal. No repeat capture is needed. Final shared teardown still requires explicit owner approval.


## Shared reservation journal verification

Source `6b90a8fe602179a09fb1fe0db7459dfc64310823` adds an owner-only append-only shared journal and connects its revision-based persistence to the native reservation controller. [The report](shared-reservation-check.json) binds sixteen source inputs and **293 final focused cases**: 49 new real local PostgreSQL/migration cases plus 244 existing unit regressions. An earlier 154-case catalog regression pass overlaps and predates four extra permission assertions; it is not added to that total. Raw successful and failed XML reports remain private.

Two concurrent creators retain one original journal, and two controllers loading the same revision consume one dispatch. Tests cover before/after-commit faults, lost native replies without resends, missing/changed selections, current intent and immutable-run checks, typed/foreign bindings, backend account changes, transactional append failure and all eleven runtime profiles' denied table/function operations. Owner UPDATE, DELETE and TRUNCATE are refused. A real local client commits prepared → intent → dispatched, then exits **47**; another controller reads that original record, returns unresolved and makes zero mock native requests.

Positive SQL cases construct a fresh AWS-mode contract plan with a generated mock role fingerprint and repository syntax selected before activation; earlier delivery/resource data and S3 responses remain synthetic. The initial physical-binding refusal was preserved and corrected in fresh fixture construction without weakening the guard, rewriting an activated plan or converting original action history. Migration fixtures compare all **23 prior table row sets** across additive upgrade, injected after-DDL failure/rollback, retry and repeat upgrade. The new journal table starts empty. These are disposable catalog checks, not migration or restoration of retained data.

No retained catalog migration, worker-image rebuild/restart, live AWS call, policy change, native lock creation, Terraform apply or retained cleanup occurs. New source requires the new exact catalog revision; use verified backup/comparison and compatible images before any retained rollout. This coordinates reservation controllers using one shared catalog, not all operator Terraform writers. Launcher admission, native lock handoff, physical enforcement, other roots and actual ordered removal/recovery/absence remain open in their existing order. All 399 earlier non-Markdown evidence files, 38 original private action artifacts and 23 original capture/report pairs remain unchanged. The one-request ECR approval remains consumed; shared resources stay retained and chargeable, with final teardown requiring explicit approval.

Authenticated [hosted verification](shared-reservation-source-run.json), [image checks](shared-reservation-source-image-check.json) and [Terraform checks](shared-reservation-source-terraform-check.json) pass **1,605 Python / 49 Terraform mock / 6 image checks** at that exact source. [Original run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39045184334). Repository/source/run/job/archive digest associations and JUnit are verified; raw reports are copied privately. The push publishing-identity job is correctly skipped. Local/hosted groups overlap. This performs no AWS role assumption, image upload, live lock or retained migration; later documentation heads are outside the exact-source claim.

Both original manual captures are reviewed below. No repeat is needed.


### Original shared journal captures reviewed

The owner-supplied [header and collected-test view](screenshots/shared-reservation-checks.png) and [final passed-summary view](screenshots/shared-reservation-checks2.png) are reviewed and published unchanged, including their original filenames. The first identifies the private repository, successful **Share reservation dispatch journals through the catalog #51**, and **1,605 collected items**. The second visibly ends with **1,605 passed in 248.07s (0:04:08)**, including the shared-reservation migration and native reservation test files. Its run header is outside the view. Neither image contains the address bar or exact source commit.

Both show **Tests and container** succeeded in **7m 12s**, the successful Python step in **4m 12s**, and the publishing-identity job skipped. The second also shows successful collapsed Terraform/image steps in **2m 20s / 8s**; detailed counts are not visible. These fields match the selected [authenticated run report](shared-reservation-source-run.json), which binds source `6b90a8fe602179a09fb1fe0db7459dfc64310823`, run 39045184334 and the original attempt. Its JUnit separately records 1,605 passed in 248.053 seconds with zero failures/errors/skips. [Capture metadata](captures.json) binds each original's bytes, dimensions, size, file time, report and workflow, distinguishing visible fields from saved identity bindings. File time and relative UI labels do not independently establish capture time. Repository/account imagery appears in the first view; neither contains credentials or cloud-account values.

Twenty-five original image/report pairs now verify; all twenty-three earlier originals and records remain intact. These are two views of one hosted run using disposable SQL and mocked AWS, not new experiments or provisioning/deployment/recovery timing samples. They establish no retained migration, runtime rollout, two deployed hosts, live exclusion, native handoff or resource removal. No repeat capture is needed. Final shared teardown still requires explicit owner approval.


## Catalog restore and rollout preparation

Source `648c8e87a21be9c748363d156afacda8723e4b33` adds a read-only original-column/row comparator and **15 new PostgreSQL cases**. The [report](catalog-rollout-check.json) binds thirteen inputs and **17 passing focused checks**, including two existing migration regressions. Final checks include an actual exported-snapshot custom archive, listing, restore into a new disposable destination, and upgrade/repeat upgrade. All **23 original tables / 166 original columns / eight fixture rows** match; the new journal is empty and the original source fixture/archive remain unchanged.

A truncated archive is refused before catalog creation. Other cases detect value/duplicate loss and changed type/nullability/default/name, missing/unexpected tables, active/wrong-isolation connections and partial row-security visibility. A concurrent commit is invisible inside the original snapshot but detected by a fresh comparison; normalized session formatting produces the same row hashes. The prior migration regression separately injects transactional DDL failure. Repeated local runs overlap; they are not additional impact samples.

The archive and raw receipts remain private. These are generated old-revision fixtures on one local PostgreSQL server with existing roles, not retained service histories, retained archive restoration or global-role/disaster recovery. The comparator does not establish full grants/functions/constraints/sequence equivalence or stop later writers. [The rollout guide](../../docs/CATALOG_ROLLOUT.md) keeps expected revision/new-journal checks and runtime compatibility separate.

No retained catalog migration, image rebuild/restart, AWS request, policy write, native handoff, Terraform apply or retained cleanup ran. All 405 earlier non-Markdown evidence files, 38 original private action artifacts and 25 original image/report pairs remain unchanged. Compatible-image preparation and reviewed retained rollout remain next, followed by launcher admission, physical barriers, native handoff and ordered removal/recovery/absence. Final shared teardown requires explicit approval; retained resources remain chargeable.

Authenticated [hosted verification](catalog-rollout-source-run.json), [image checks](catalog-rollout-source-image-check.json) and [Terraform checks](catalog-rollout-source-terraform-check.json) pass **1,620 Python / 49 Terraform mock / 6 image checks** at this exact source. [Original run #53](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39047284827). Repository/source/run/job/archive digest/JUnit associations are verified, with raw reports copied privately. The push publishing-identity job is correctly skipped. Hosted/local groups overlap. This verifies source without any retained schema/runtime rollout, AWS role assumption, image upload or deployment; later documentation heads are outside the exact-source test claim.

Both original manual captures are reviewed below. No repeat is needed.


### Original catalog restore captures reviewed

The owner-supplied [header and collected-test view](screenshots/catalog-restore-checks.png) and [final passed-summary view](screenshots/catalog-restore-checks2.png) are reviewed and published unchanged, including their original filenames. The first identifies the private repository, successful **Check catalog contents before a schema rollout #53**, and **1,620 collected items**. The second visibly ends with **1,620 passed in 265.06s (0:04:25)**; its run header is outside the view. Neither image includes the address bar or exact source commit.

Both show **Tests and container** succeeded in **7m 53s**, the successful Python step in **4m 28s**, and the publishing-identity job skipped. The second also shows successful collapsed Terraform/image steps in **2m 42s / 9s**; their detailed counts are not visible. These fields match the selected [authenticated run report](catalog-rollout-source-run.json), binding source `648c8e87a21be9c748363d156afacda8723e4b33`, run 39047284827, job 117438451826 and the original attempt. Its JUnit separately records 1,620 passed in 265.045 seconds with zero failures/errors/skips. [Capture metadata](captures.json) records each original's hash, dimensions, size, file time, report and workflow, distinguishing visible fields from saved identity bindings. File time and the relative thirty-five-minute UI labels do not independently establish capture time. Repository/account imagery appears in the first view; neither contains credentials or cloud-account values.

Twenty-seven original image/report pairs now verify; all twenty-five earlier originals and records remain intact. Both images show the same hosted source-verification run, not two experiments or impact timing samples. The actual disposable archive restore and column/row comparisons are documented by the separate [rehearsal report](catalog-rollout-check.json), not visibly demonstrated by these log views. Neither establishes retained restoration, compatible worker deployment, live handoff or removal. No repeat capture is needed. Final shared teardown still requires explicit owner approval.
