# Roadmap

[Project status](PROJECT_STATUS.md) records the current state. Dated statements below describe the project when they were written.

The first complete AWS service lifecycle remains a milestone. On October 19 the owner prioritized starting the local developer portal alongside the remaining lifecycle work. This supersedes the earlier portal deferral in historical checkpoints below; the table and outstanding backend obligations retain their existing order. Build permission and recovery controls alongside the features they protect.

The [first local portal](../portal/README.md) is now implemented and verified in demo/disconnected-live mode. The dedicated browser identity and separate compatible local API now pass actual team-scoped checks; one local request remains pending with unknown health. Next enrich real timeline/evidence support and review the retained AWS catalog connection separately. Backend live writer barriers, accepted-work reconciliation, continuous native handoff and actual ordered service removal/recovery/absence remain unfinished. No final shared teardown is approved.

| Capability | Outcome | Completion check |
| --- | --- | --- |
| Local development | Reproducible environment | Package installation and database persistence survive restart and replacement |
| API and catalog | Authenticated requests and developer commands | Durable requests, duplicate handling, and team isolation |
| Durable coordination | Restart-safe workflows | Dispatcher and worker interruptions recover without duplicate external actions |
| Git-based delivery | Local application deployment | Version changes, invalid deployment recovery, and local deletion |
| AWS foundations | Shared cloud infrastructure | Cost estimate, state locking, connectivity, permissions, and persistent dependencies |
| Controlled provisioning | Restricted Terraform execution | Exact plan approval, existing-Job recovery, bounded authority, and partial-apply recovery |
| Build and publication | GitHub Actions with scoped AWS OIDC | Test, build, publish an immutable image and verify a trusted current-generation result before GitOps promotion |
| AWS service lifecycle | Database-free service deployment | Create, call the endpoint, release again, reconcile status, and verify deletion on disposable service fixtures |
| Application database | Optional PostgreSQL | Application identity, rotation, migrations, failure handling, and retention |
| Operational visibility | Useful diagnostics and current status | Explain slow and failed requests using metrics, logs, traces, and reconciliation |
| Recovery and cleanup | Broader reliability verification | Fault experiments, restoration, cancellation, stale release rejection, and resource inventories |
| Developer portal | Interactive, animated portal using the existing API | [Portal plan](DEVELOPER_PORTAL.md): truthful lifecycle Journey, inspector/timeline, recorded replay, live/demo separation, authorized actions and accessible responsive interaction |
| Any kind of service | Machine, database, bucket and queue from reviewed Terraform templates | [Service templates](SERVICE_TEMPLATES.md): request, approval, comparison and removal pass with a simulated account. Next is one approved run of each kind on AWS |
| Demonstration and retention | Recorded result; environment available for further features | Narrated video, transcript, reviewed evidence, actual costs and retained-resource inventory; final teardown waits for explicit owner approval |

## Rules throughout the build

Measure provisioning, manual effort, deployment speed, and recovery outcomes from the first applicable operation. Record actual results and a comparable manual baseline when available.

Introduce failure experiments with every component, then broaden the accumulated experiments as the lifecycle comes together.

Implement the security, logging, reconciliation, and recovery needed for the database-free AWS lifecycle before expanding scope. Additional database options, runtimes and environments wait for that milestone. The owner has separately brought the local portal forward; no broader cloud expansion follows from that change. On December 25, 2026 the owner asked for a portal that can create any service. The [templates](SERVICE_TEMPLATES.md) were built and tested without AWS. The removal of the first service in the new account still comes before they join `main`, because they change the catalog that this service uses.

Update the build log after meaningful changes with the reason, verification, problems, evidence, and remaining work. Distinguish planned, implemented, and verified behavior.

Use [GitHub Actions for build and publication](CONTINUOUS_DELIVERY.md). Hosted verification and scoped AWS image publication now pass, including actual trust/permission denials, tested-image digest matching, locked current-generation candidate validation and stale rejection. Persistent selected-build admission and its atomic pending handoff now pass actual hosted artifact/replay/stale checks. The Git consumer now adds a durable current-intent gate and fixed-candidate lease/reconciliation. AWS Argo/private-registry binding and the exact release response through an authenticated operator tunnel are now observed. Public ALB routing, wrong-tag target denial, replacement and withdrawal are now observed on a disposable fixture. The recovered original-workflow create result is recorded in the latest checkpoint; unattended hosting, subsequent release and developer deletion remain next. [The publication evidence](../evidence/continuous-delivery/README.md) separates those boundaries.

Keep the working project environment available after the demonstration for additional features. Before final project teardown, present the exact resources, data/backups, expected charge changes and retention choices, then ask for explicit owner approval. Completion, a budget alert, a deadline or silence is not approval. Disposable test-fixture cleanup remains part of its verification scope; it must not remove the retained working environment. Retained AWS resources continue charging.

The next Application-update boundary now has a durable catalog gate, pinned Git revision and named conditional Kubernetes PATCH. A paused local experiment verifies process-exit adoption, delayed-write rejection and scoped permission denials without deploying a workload. [Application delivery](APPLICATION_WRITER.md) separates this implemented update protocol from remaining unattended hosting, endpoint/workflow completion, release and developer deletion.

## Completion protocol verified locally

[Selected release evidence and durable notification](ENDPOINT_COMPLETION.md) now connect an opted-in endpoint observation to the original V1 workflow and its guarded result commit. The local experiment verifies proof, signal and result process-exit recovery without changing V1 workflow definitions. Its build/Git/Application-health inputs are synthetic. Next, exercise this protocol against an actual admitted AWS release with a rebuilt compatible worker and scoped read-only observer, then finish subsequent release/developer deletion before optional scope.

## Current observer checkpoint

The named read-only observer is provisioned and checked on actual EKS: 17/17 API/token/revocation conditions and 9/9 independent absence/unexpired-token observations pass. The compatible cloud-worker image is rebuilt and passes eight isolated checks; local tests pass 661. These are prerequisites for actual AWS workflow completion. The next run still needs the real admitted build, pinned Application/public endpoint and original workflow result, then developer release/deletion before optional scope. The unchanged original observer capture is reviewed with exact source/report/renderer binding and visible limitations; the earlier eight captures are unchanged. Continuous hosting/rotation, field admission, restoration, billing, video and learner reproduction remain open. Retain the working environment until explicit final teardown approval.

## Latest create checkpoint

Actual AWS create completes the same original workflow after operator configuration recovery: 9/9 grouped, 12/12 AWS, 12/12 public; separate catalog 7/7, history 9/9 and cleanup/retention 46/46. The fresh runner registry is removed separately. [The recorded result](ENDPOINT_COMPLETION.md#recorded-aws-create-result) supersedes earlier pending-create checkpoints without changing their historical evidence. Corrective source passes hosted 693/49/6; the actual experiment used the earlier 690-test source. The original manual summary is reviewed and published unchanged with separate experiment/renderer source bindings and visible limitations; all ten image/report pairs verify and the previous nine are unchanged.

Next implement and verify a subsequent developer release and developer deletion, including generation fencing, interrupted external writes, current status and ownership-based removal. Complete these before optional database or portal expansion. This recovered operator integration does not close continuous hosting/rotation, field admission, TLS, restore, actual billing, video or independent exercises. Keep shared resources until explicit final teardown approval.

## Developer request boundary

Release/delete requests now use writer authorization, expected generation and retry keys through API/CLI. A constrained transaction advances intent once, preserves completed results and holds delivery for dedicated executors. New current health is unknown. Existing create workflows and writer gates remain in force. [The operating guide](SERVICE_CHANGES.md) distinguishes this implemented request boundary from the still-pending actual release/delete executors and AWS lifecycle observation. Verify/migrate this boundary before connecting execution; optional scope remains deferred.

## Request observation checkpoint

Actual local identity/CLI/HTTP/SQL request checks pass 18/18, with independent readback 14/14. Eighteen retained tables preserve all original columns through the backed-up forward migration. Release/delete intents are durably held; no actual subsequent AWS release/deletion is claimed. [Evidence](../evidence/service-changes/README.md) separates request timings, synthetic prior deployment/source, original results and owned cleanup. The original request summary is reviewed and published unchanged with exact source/report/renderer binding and all limitations visible; eleven pairs verify and the previous ten are unchanged. Connect dedicated executors and observe the real lifecycle before optional scope. Shared teardown still requires explicit approval.

Exact-source [GitHub run 38901014846](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38901014846) passes 731 Python cases, 49 Terraform mocks and six image checks at `b5600d0`. Run/job/source associations and the retained artifact archive digest are authenticated. The manual identity job is correctly skipped on push; verification performs no publisher role assumption, image upload or application deployment. Later documentation commits have different heads and are not covered by this source-specific run.

## Release execution boundary

[The dedicated release path](RELEASE_EXECUTION.md) pins previous ownership, requested source and service queue before releasing the held request. Build, branch, Application UID and endpoint guards extend to activated releases. A separate worker consumes fresh proof and preserves terminal recovery; existing create V1 definitions remain unchanged. Verify the local container/replay experiment and backed-up migration, then observe the actual AWS release before deletion and optional scope. Delete requests remain held; shared teardown remains unapproved.

## Local release recovery observed

Corrected source `15a9d9a`, fixture `1c98750f3869`, passes 18/18 local Docker/PostgreSQL/Temporal checks and independent audit 34/34. Earlier create and all external build/Git/Application/endpoint evidence are synthetic; no actual AWS release occurs. A bare signal returns to waiting, valid admitted proof commits generation-two success, and the actual worker exits 47 before its activity reply. A same-image replacement recovers original run `01a1457e-1463-71fe-b692-3b46a40493fc`; the 49-event history independently replays, and closed-run acknowledgement adds no signal. Prior create/runner records are unchanged.

Request-method/pool latency is 0.010610s; acceptance-through-result 8.035302s includes deliberate waits/setup; replacement-launch-through-original-result is 15.759894s. These are local recovery samples, not deployment speed. All eighteen retained row sets, private backups and 275 earlier evidence files remain unchanged, including eleven captures. The owned three containers/catalog are removed after reconciliation; shared local/AWS services remain. [Evidence](../evidence/service-releases/README.md) preserves the pre-execution failure, corrected source, image checks, limits and reviewed unchanged original capture. Actual subsequent AWS release/deletion and independent learner exercises remain pending.

Exact-source [GitHub run 38930335894](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38930335894) passes 788 Python cases, 49 Terraform mocks and six application-image checks at `15a9d9a`. Original source/run/job associations and the artifact archive digest are authenticated. The push identity job is correctly skipped; this verifies source without a publisher role assumption, upload or actual AWS application release. Local full regression was at `37933ef`; the corrected fixture/protocol subset passes 20. Image inputs remain unchanged between the image-build and corrected experiment sources. Later documentation heads are not covered by this exact-source run.

The [owner-supplied original capture](../evidence/service-releases/screenshots/execution-checks.png) is reviewed and published unchanged. Its synthetic-deployment classification, exact source/fixture/service/prior-operation/release-operation/original-run IDs, original UTC bounds, generation-two result with synthetic Git/image identities, all three intervals, 49 history events, same-image flag, success, 18/18 and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](../evidence/service-releases/captures.json) binds original hash, dimensions, file time, exact report and renderer to source `15a9d9a`. File time does not independently establish capture time. Reopened history adds no fresh experiment, timing sample, deployment, resource removal or live inventory. Twelve image/report pairs now verify across the three evidence directories; the earlier eleven are unchanged. No repeat is needed.

## Actual release integration connection checkpoint

Source `4c80895` passes authenticated hosted 802/49/6 verification. The rebuilt create worker passes seven offline checks and a fresh owned runner image is pushed. The attempted fresh create stops before runner preparation because the current operator-address observations differ from the selected exact address; operator identity matches. Eight independent readbacks confirm one accepted unbound request, zero outbox attempts and no runner, build, Application or route. The original local catalog/Temporal store and separate runner-image registry remain tracked and retained; no service lifecycle success is claimed. [Reports](../evidence/service-releases/README.md#actual-aws-integration-preparation-and-connection-refusal) preserve the failed attempt and exact-source checks.

Connection validation now precedes runtime/image setup. Narrow recovery guards permit only the same original accepted/unbound checkpoint and preserve the failed report; 34 focused checks pass. After the owner disconnected the VPN, the existing exact connection and all four system-policy checks passed; no access policy or guard changed. Recovery-source verification and continuation of the original request are next. Actual subsequent AWS release/deletion remain pending. All twelve captures and shared infrastructure remain retained; final shared teardown requires explicit approval.

## Actual create retained for subsequent release

The same accepted request now completes at source `3c06fe6`: [actual create](../evidence/service-releases/aws-create-identity-recovery-check.json) passes 5/5 and [independent live readback/history audit](../evidence/service-releases/aws-create-identity-recovery-independent-audit.json) passes 17/17. Service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61`, operation `099ffe7e-af5e-4a75-aabb-17ebaba89b18`, original run `01a145ec-da2e-7cf5-96d3-98ec32fc0bbc`, hosted publication `38946043511`. Its 44-event history replays independently. Real public health/version, registry digest, Argo revision and the SQL/SDK/Temporal result agree. Ownership/result/runner snapshots are retained privately for comparison with generation two.

The original request was accepted at `4c80895`; its operator-address refusal remains failed and unchanged. After the owner disconnected the VPN, the exact existing connection passed without an access-policy change. The next attempt timed out in a read-only IAM policy collision check before Terraform apply. [Five independent absence checks](../evidence/service-releases/aws-create-identity-readback.json) confirmed no identity/state/association effects before continuation. The unchanged maintained source statements then continued the same request/server through normal fresh plan/ownership guards. Both original failed reports remain separate; no request or workflow was reset/replaced. Failure traces now use report-specific filenames for future attempts.

Acceptance through result is 2168.181861s, including the VPN pause, source verification, failed read and operator recovery. Publication-sequence start through result is 285.674321s, including hosted build, Git, Application, new ALB provisioning and endpoint proof. These are overlapping single samples, not an availability objective, speedup or later-release timing. Manual effort, a comparable baseline and actual bills remain unknown.

The real service, public route, two service repositories (one denial fixture), scoped publisher/runner identities, images, local runtime/catalog and private state/history remain retained for release and developer-deletion checks. Shared final teardown is unapproved and retained resources continue charging. The actual subsequent release is still pending; all twelve previous captures remain unchanged. No new capture is requested before the release is audited.

## Actual subsequent AWS release verified

Source `5cf7f14` passes actual AWS release 12/12 and independent live/history audit 22/22; exact-source hosted verification passes 810/49/6. Same-service generation two serves the admitted source/digest through the unchanged route, preserves original create/runner records and recovers the same release run after actual worker exit 47. Its 33-event history independently replays without provisioning activities. [Original identities, intervals and limits](../evidence/service-releases/README.md#actual-subsequent-aws-release-verified) distinguish this operator integration from unattended hosting.

Developer deletion is next and its requests remain held; optional database/portal work stays deferred. The actual service/route, identities, images, scoped publication configuration and local runtime/history remain retained. Shared final teardown is unapproved. The [original release capture](../evidence/service-releases/screenshots/aws-release-checks.png) is reviewed and published unchanged, with exact source/report/renderer binding and all limitations visible. Thirteen pairs verify; the previous twelve are unchanged. TLS, field admission, rotation/hosting, restoration, bills, video and independent exercises remain open.

## Developer portal scope expanded; sequence retained

The [interactive portal plan](DEVELOPER_PORTAL.md) expands the existing Developer portal item with an animated Request Journey, contextual inspector, live timeline, recorded Time Machine replay, architecture/resource/trust views, dashboard, service control center, supported request forms and isolated demo mode. It defines backend/authentication gaps, state/evidence boundaries, visual/accessibility expectations, tests and manual/video evidence.

Every existing roadmap capability keeps its position and dependencies. Developer deletion remains next; earlier optional work keeps its existing status/order. This is a requirements addition only: no frontend implementation, backend/infrastructure mutation, new cloud deployment or additional spending. Current verified AWS release behavior supersedes the older held-only release description in the supplied requirements; future UI capability mapping must follow the implementation and observations available when portal work starts.

## Deletion completion boundary implemented

A dedicated [deletion protocol](DELETION_EXECUTION.md) fixes reviewed original ownership, enforces ordered action/proof records, separates verifier and completion-worker authority, and retains a tombstone plus prior history. Its local synthetic-absence experiment and hosted source verification are recorded separately after observation. Actual AWS removal execution/verification remains the next external boundary; no project resources are removed by introducing this protocol. The existing overall roadmap and portal position remain unchanged.

## Local deletion completion recovered

The [guarded original-run continuation](../evidence/service-deletions/README.md#original-local-deletion-run-recovered) at `1668650` passes 15/15, with independent saved-evidence/absence/retention audit 36/36. Seven ordered action intents retain eight synthetic observations, including two final inventories and stale-ack fencing. A real worker exit 47 after SQL tombstone commit recovers the same original run/image; 43 history events independently replay. The first failed report and eight checkpoint readbacks remain separate. The historical first freshness-refusal cause remains unconfirmed.

Exact-source hosted verification passes 933/49/6; local earlier core full regression passes 924 and corrective guards 39. Both retained catalogs preserve nineteen original-column row sets after verified private backup/listing; restoration remains untested. Only owned local fixture containers/catalog are removed after reconciliation. The actual generation-two AWS service/route and shared project remain retained; no actual AWS removal is established. Its external adapter remains next, with optional scope still deferred. Final shared teardown requires explicit owner approval. [The original manual recovery capture](../evidence/service-deletions/README.md#original-recovery-capture-reviewed) is reviewed and published unchanged with exact report/source-renderer bindings and visible limitations. Fourteen image/report pairs verify; all thirteen earlier pairs and records remain unchanged. Reopening the report adds no fresh experiment, timing sample or live inventory.


## AWS deletion ownership boundary

[Read-only preparation](DELETION_EXECUTION.md#read-only-preparation-for-the-retained-aws-service) now fixes the original release/catalog and physical resource scope before effects. Local guards pass 57; hosted/live results remain separate observations. No delete request, activation, publisher fence or resource removal is performed by this observer. Actual external fencing/removal/recovery and independent absence checks remain next within the existing service lifecycle milestone. Optional database/portal work keeps its existing position. The actual service/route and shared project remain retained; final shared teardown requires explicit approval.


The first read-only AWS preparation is preserved as failed after six prefix conditions because its network-policy metadata expectation differed from the existing manifest. Initial source CI passes 990/49/6. The corrected selector/owner/empty-rule contract passes 68 focused cases and permits a separately recorded fresh observation only for that known no-effect checkpoint. Corrective CI/live results remain pending. The AWS fencing/removal executor remains the next external boundary; project resources are retained.


## AWS deletion ownership preparation observed

The [separate read-only observation](../evidence/service-deletions/README.md#fresh-aws-preparation-observed) at `8eecb48` passes 20/20 with independent saved-evidence/fresh-presence review 25/25. The first failed six-condition report and separate 10/10 initial reconciliation remain preserved. All 23 catalog tables stay unchanged; a private consistent archive/listing, five owned versioned state copies with 17 managed resources, 17 selected Kubernetes objects, exact prior Git head/bundle and a complete closed publication-run inventory are recorded. Independent review checks 21 selected/shared UIDs and retained repository/publisher/ALB presence, with a Git bundle verified in an empty store. Restoration remains untested.

Exact-source hosted verification passes 1,001 Python / 49 Terraform mock / 6 image conditions. No delete request, activation, physical publisher fence, resource removal or deployment runs. A saved inventory is historical and authorizes no removal; fresh intent/incarnation/specification/writer/lock checks and an effective fence remain necessary before an action. Actual external removal/recovery and independent absence proof remain next in the unchanged sequence. The actual service/route and shared project remain retained and chargeable; final shared teardown requires explicit approval. [The original preparation capture](../evidence/service-deletions/README.md#original-aws-preparation-capture-reviewed) is reviewed and published unchanged with exact image/report/source-renderer bindings and visible limitations. Fifteen image/report pairs verify; the fourteen earlier pairs and records are unchanged. Reopening the summary adds no fresh inventory or removal.


The next removal prerequisite now has a maintained two-barrier policy component and an isolated operator-trusted test. Local fault/ownership checks pass; hosted and actual AWS results are pending. The retained generation-two service and shared environment remain unchanged. Full writer draining and actual service-removal/recovery/absence remain ahead of optional scope in the existing sequence.


## Publication fence: verified identity boundary, unresolved repository policy

Source `e85b860234aeb20d838e2a3e521402ef8ab33f55` passes hosted 1,053 Python / 49 Terraform mock / 6 image checks; focused local verification passes 120 and Ruff passes 176 files. The actual latest continuation remains failed 7/16, following earlier failed 1/18 setup, 12/20 identity/repository and 2/16 read-only attempts. The installed identity barrier, existing/fresh session denials and lost-reply recovery are observed at the earlier named source; the repository barrier is still rejected. Changing ARN to Resource wildcard did not establish a fix. Offline serialization passes 4/4 with no AWS request/credentials, and generic Access Analyzer reports no findings. ECR-specific cause remains unresolved.

The separate partial independent audit passes 22/22: 119 source blobs, preserved failures, fresh isolated identity deny/absent repository policy and retained original service/shared-resource/catalog evidence. This does not make a failed experiment successful or prove repository fencing, cleanup or absence. The same empty isolated fixture remains retained. An exact single-request diagnostic omitting Resource is prepared for explicit operator approval; it is unexecuted and authorizes no shared change or teardown. See [the checkpoint and proposal](../evidence/service-deletions/README.md#publication-fence-checkpoint-and-unresolved-ecr-policy). Actual writer drain/removal/absence remains ahead of optional work in the existing sequence. No new screenshot is requested until an observed checkpoint is ready.


## Approved single-request diagnostic

The owner-approved request at `477cba3` is accepted exactly once with `Resource` omitted. Exact policy readback and three operator/new-session upload-initiation denial rounds succeed. The new session is bound to the original RoleId and unexpired at each denial. The original run then remains **failed 16/17** because its final read assertion wrongly expected the absent layer in `failures`; ECR actually returns `layers: [{layerAvailability: UNAVAILABLE, layerDigest: requestedDigest}]` with an empty failures list. Preserve that report and journal unchanged.

Exact-source hosted verification passes 1,063 Python / 49 Terraform mock / 6 image checks. Local focused verification passes 137, including ten approval-scope/refusal cases and seven corrected-read regressions. The separate **read-only** audit at corrected read source `966ca12` passes 25/25 and verifies the actual empty-image/UNAVAILABLE-layer response plus retained catalog/artifacts that the stopped run did not reach. No request is resent. It checks: committed source and single-dispatch reconciliation, current isolated policy/ownership, all 23 retained catalog tables, original real role/repository/active route and 21 selected/shared Kubernetes UIDs. It independently repeats operator denial; the three new-session rounds remain saved observations. All fifteen earlier capture/report pairs and original failure artifacts stay unchanged. This is not a complete independently reimplemented cloud inventory.

The four earlier failed reports remain failed 1/18, 12/20, 2/16 and 7/16; the new approved run remains failed 16/17 despite its accepted policy and observed denials. Their existing-session/lost-reply evidence stays bound to its earlier source/time; old credentials are not replayed. The immutable preparation proposal still records its original unexecuted state; the separate approved execution receipt records this later action. The corrected assertion is committed separately and is not a rerun of the AWS diagnostic. No identity-policy write, image payload, real-service change, cleanup or shared teardown occurs. The isolated fixture and actual generation-two service/shared environment remain retained and chargeable. Final shared teardown requires separate explicit owner approval after inventory, backup/retention and cost review.

At that recorded diagnostic checkpoint the maintained policy component still generated the rejected Resource form; the subsequent source correction is recorded below. Full writer draining and actual service-removal/recovery/absence remain ahead of optional scope in the existing sequence. Full image push/pull, old registry tokens, all four denied actions, in-flight requests and restoration remain untested here.

Corrected read-assertion source `966ca12` separately passes authenticated hosted **1,070 Python / 49 Terraform mock / 6 image checks**. The accepted AWS request was executed at `477cba3`, whose separate hosted result is 1,063/49/6. The corrected source is not a new live diagnostic: the original failed 16/17 report and the one-request approval remain unchanged.

[Approved diagnostic and retention review](../evidence/service-deletions/README.md#approved-single-request-diagnostic).


## Original diagnostic capture reviewed

The [original diagnostic capture](../evidence/service-deletions/README.md#original-approved-diagnostic-capture-reviewed) is reviewed and published unchanged, with exact image/report/source-renderer bindings and all five limitations visible. It preserves the failed 16/17 result alongside the accepted single policy write and three denial rounds. Sixteen image/report pairs now verify; the fifteen earlier originals and their records stay unchanged. Reopening the summary adds no fresh AWS action or cleanup; the separate 25/25 audit and hosted verification are not newly displayed screenshot checks.


## Accepted repository policy generation

The maintained repository-policy generator at `c08db31` now emits the exact no-`Resource` document accepted by the saved one-request ECR diagnostic. The API request still selects the exact repository; its deny keeps the same four upload/publication actions and every principal. The publisher identity deny, including its `Resource: "*"`, is unchanged. An independent syntax-tree comparison confirms that removing the repository Resource member is the policy module's only code change.

Nine new regression cases bring local focused verification to **146**: six old ARN/wildcard journal cases across intent/dispatched/observed states, new-format repository lost-reply recovery without a second write, uncertain absent readback without resending, and equality with the saved accepted request. Existing checks continue to refuse preexisting policies without owned intent, changed resources, policy disappearance and incomplete reads. The adapter still sends the exact repository name and no force flag. Exact-source hosted verification passes **1,079 Python / 49 Terraform mock / 6 image checks**.

The separate offline comparison passes **9/9**; independent local source/preservation review passes **7/7**, binding eleven committed inputs and preserving all 38 original private fixture artifacts, all 357 earlier non-Markdown evidence files and all sixteen original image/report pairs. A further **3/3 offline reconciliation** feeds both original saved rejected-action journals to the updated controller: both refuse before any API call or journal save. The saved installed-policy snapshot also refuses adoption without durable original intent. This compares source to saved evidence; it makes **zero AWS calls** and establishes no fresh policy acceptance, denial, deployment, inventory or removal.

An old action hash identifies its old exact document. The generator change does not convert that action into a new request: old journals remain refused and unchanged. Even a matching installed policy is not adopted into a controller journal without its original durable intent. The consumed one-request approval is not renewed. No policy is written, no new session is issued, and no cleanup runs. The original approved report remains failed 16/17; its separate saved 25/25 read-only review and all earlier failures remain unchanged.

The next engineering work is the remaining current-intent/writer/state-lock gate and ordered external removal/recovery/absence adapter. Optional features keep their existing position. The real service and shared project remain retained and chargeable; final shared teardown still requires explicit owner approval after inventory, backup/retention and cost review. This source correction grants no new live mutation authority.

[Source and saved-evidence comparison](../evidence/service-deletions/README.md#accepted-repository-policy-generation).


## Current-action and delayed-writer guard

The new operator-side guard at `5bf38d3` reads the original reserved deletion action through the existing owner-only catalog locks. It checks current absent intent, running original workflow, exact generation/plan/action/run/namespace, prior successful/provisioning identities, retention and complete predecessor proofs. It neither reserves actions nor admits proof, changes schema or adds runtime-role grants.

A second check compares the selected service's settled writer rows with fresh Git and Application observations. It refuses an old exact-parent Git push whose parent is the current head, or an old UID/version patch whose expected version is still current, even if the row claims to be settled. Changed branch/head, Application UID/specification/ownership, unresolved/duplicate/foreign rows and old/future observations refuse readiness. Both catalog and physical observations must be within 30 seconds, with no more than five seconds of future clock skew.

Local verification passes **211 unit cases and 14 PostgreSQL cases**. Of these, 65 unit and 14 PostgreSQL cases are new; exact-source hosted verification passes **1,158 Python / 49 Terraform mock / 6 image checks**. The PostgreSQL cases prove runtime-role refusal, action binding, transaction consistency under both autocommit settings, service/operation locks held during collection and released afterward, and preservation of existing action/proof counts. A combined real test-catalog/local-Git/simulated-Application case passes the precondition check but is rejected as complete `writers_fenced` proof by SQL. Its check names intentionally do not satisfy that larger receipt.

This is a current-action and delayed-deployment-request guard, not a complete writer drain or removal executor. It does not prove physical credential fencing, stopped publication/runner work, Terraform state exclusion or AWS absence. Collection locks end on return; a fresh observation is not a durable lease over a later cloud call. The eventual executor must recheck immediately before effects, use conditional requests, serialize its action and reconcile an uncertain reply against the original resource.

The delivery branch can contain multiple services. Later Git retirement must preserve the shared branch and unrelated files, using a fresh expected-parent lease to remove only `services/<service-id>/...`. Another service may advance the branch and require reconciliation. No branch deletion is implemented or authorized here.

All 38 original private fixture records, 363 earlier non-Markdown evidence files and sixteen original capture/report pairs remain unchanged. No AWS API call, policy write, removal or retained-catalog migration runs. The earlier failed 16/17 diagnostic and separate saved 25/25 read-only review are not replayed or relabeled; the one-request approval remains consumed. Full physical fencing, state-lock exclusion and conditional external removal/recovery/absence remain next in the existing sequence. Optional features remain deferred in their existing position; final shared teardown still requires explicit owner approval after inventory, backup/retention and cost review.

[Verification and capture instructions](../evidence/service-deletions/README.md#current-action-and-delayed-writer-guard).


## Original guard capture reviewed

The [original guard verification capture](../evidence/service-deletions/README.md#original-guard-verification-capture-reviewed) is reviewed and published unchanged, with exact image/report/source-renderer and Makefile bindings and all six limitations visible. Seventeen image/report pairs now verify; all sixteen earlier originals and their records stay unchanged. This reopens saved local/hosted tests and adds no fresh experiment, timing sample or AWS inventory. Full writer drain remains unproven and the external removal adapter is not connected. No repeat capture is needed. Remaining physical fencing, state exclusion and conditional removal/recovery/absence keep their existing order; final shared teardown still requires explicit owner approval.


## Runner observation implemented

Original runner Job/Pod observation is implemented and verified against local catalogs and simulated Kubernetes HTTP; hosted source checks pass 1254/49/6. Physical publisher/runner barriers, publication closure, state exclusion and ordered external removal/recovery/absence remain next. Optional work keeps its position, and final shared teardown waits for explicit approval. [Evidence and boundaries](../evidence/service-deletions/README.md#original-runner-job-and-pod-observations).


## Operator launch gap closed

The local operator writer now has durable intent before process creation and refusal of uncertain relaunches. Three real local process interruptions and 47 new cases pass; hosted checks pass 1301/49/6. Complete physical fencing, publication closure, cross-host state exclusion and external removal/recovery/absence remain next. No Terraform apply or AWS change ran, optional work keeps its position, and final shared teardown remains unapproved. [Evidence and next capture](../evidence/service-deletions/README.md#operator-launch-intent-before-process-creation).


## Operator review evidence published

The [original operator screenshot](../evidence/service-deletions/README.md#original-operator-writer-capture-reviewed) is reviewed with all six limitations visible. Eighteen image/report pairs verify; earlier images and records stay unchanged. The remaining physical fences, publication closure, state exclusion and conditional removal/recovery/absence keep their existing order. This evidence review adds no live effect; final shared teardown still requires explicit approval.


## Runner IAM controller implemented

The action/state-bound runner deny component is verified offline: 70 new mocked cases plus one actual local catalog refusal; full hosted checks pass 1372/49/6. Physical enforcement, publication closure, Terraform exclusion and conditional removal/recovery/absence remain next in the existing order. The component has no live deletion entrypoint; optional work stays deferred. All eighteen earlier original captures remain unchanged, and final shared teardown requires explicit approval. [Scope and proof](../evidence/service-deletions/README.md#runner-iam-action-and-state-binding).


## Publication attempt observer implemented

Fresh original-catalog build binding and complete visible publication-attempt observation are implemented with simulated GitHub responses and real local catalog refusal checks. Hosted source verification passes 1444/49/6. Physical credential enforcement, Terraform exclusion and conditional removal/recovery/absence remain next in their existing order. Optional work remains deferred, all nineteen original captures are unchanged, and final shared teardown still requires explicit approval. [Evidence and limits](../evidence/service-deletions/README.md#publication-history-and-original-attempt-observation).


## Runner association checks connected to the deny controller

Fresh configured-cluster association inventory and canonical trust checks now guard runner denial, including the read after dispatch persistence. Forty-four new mocked cases pass; hosted source checks pass 1488/49/6. Old runner journal versions refuse unchanged. No live AWS collection or policy write ran. Physical enforcement, Terraform exclusion and conditional removal/recovery/absence remain next in order, ahead of optional work. Final shared teardown still requires explicit approval. [Scope and evidence](../evidence/service-deletions/README.md#runner-association-inventory-and-fence-binding).


## Native service-state reservation implemented locally

The service-state reservation now has original-action binding, conditional native lock creation, stable current-version reads and no-resend recovery. Local checks and actual Terraform against a loopback simulation pass. This is not yet live AWS exclusion: other roots, physical enforcement, a reviewed reservation handoff and actual removal/recovery/absence remain open. No release or cleanup operation is added. Optional work keeps its order; final shared teardown remains unapproved. [Evidence and limits](../evidence/service-deletions/README.md#native-service-state-reservation-verification).


## Shared reservation journal implemented locally

Native reservation controllers now use an owner-only shared append-only catalog journal with revision checks, retaining dispatch uncertainty after client loss. New local SQL/concurrency/upgrade tests pass; the normal Terraform launcher and native lock handoff remain unconnected. The retained catalog and runtime images are unchanged; new source needs a verified migration and compatible runtime rollout before use. Physical enforcement, other roots and ordered removal/recovery/absence remain open before optional scope. [Evidence](../evidence/service-deletions/README.md#shared-reservation-journal-verification).


## Restore rehearsal before retained schema/runtime rollout

Actual disposable archive restoration and original-column/row comparison now pass. A [reviewed rollout path](CATALOG_ROLLOUT.md) keeps fresh retained backup/restore validation, compatible images and writer coordination ahead of retained migration. This is not retained restoration or rollout. Remaining launcher/physical barrier/handoff/removal work keeps its existing order; optional scope remains later.


## Worker images prepared without promotion

Three new allowlisted local images pass offline and real revision-marker checks while retained selections/workers remain unchanged. A full restored-catalog permission/runtime validation and coordinated retained rollout remain open. [Evidence](../evidence/service-deletions/README.md#worker-image-preparation-verification) preserves the initial failed probe. Launcher admission, physical barriers, native handoff and ordered removal/recovery/absence keep their existing order before optional scope.


## Retained-data restore rehearsal completed

Fresh actual retained catalog backups now restore and upgrade only in new guarded copies, with original rows/columns/objects/grants preserved, prepared-image read-only checks and saved history replay verified. Same-server roles are reused; this does not prove disaster recovery or live polling/activity startup. Writer coordination and retained schema/runtime cutover remain next before launcher admission, physical barriers, native handoff and actual removal/recovery/absence. [Evidence](../evidence/service-deletions/README.md#retained-catalog-restore-and-compatibility-rehearsal).


## Retained maintenance window prepared for review

A coordinated catalog/worker updater now has tested database admission, migration failure and exact replacement-poller gates. Both retained catalogs, open admission and nine running containers remain unchanged; the live window awaits explicit operator approval. After that update, launcher admission, physical barriers, reviewed native handoff and ordered removal/recovery/absence retain their existing order before optional scope. [Evidence and limits](../evidence/service-deletions/README.md#coordinated-catalog-maintenance-preparation).


## Approved retained schema and runtime window reconciled

Both retained catalogs are additively upgraded and compatible cloud/release replacements poll original queues. Original rows/objects/private histories are preserved; two failures and old-image restart refusal remain recorded. Fresh poller and permission postchecks pass. Launcher admission, durable physical cloud barriers, reviewed native handoff and actual ordered removal/recovery/absence remain next before optional scope. No retained deletion worker was promoted. [Outcome and limits](../evidence/service-deletions/README.md#approved-catalog-window-reconciled).


## Operator admission source verified before retained adoption

The cooperating launcher now shares durable catalog admission with deletion reservations. Exact-source hosted verification passes 1,785/49/6; local failure/concurrency/recovery contracts and retained read-only preservation are recorded separately. Retained schemas and workers are unchanged. Next prepare compatible runtime/restore evidence and review a new retained adoption window, then complete physical cloud barriers, reviewed native handoff and actual ordered removal/recovery/absence in the existing order. Optional database/portal scope keeps its position. [Guide](OPERATOR_ADMISSION.md) and [evidence](../evidence/service-deletions/README.md#operator-launch-admission-verification). Final shared teardown remains unapproved.


## Admission-compatible images and retained-copy evidence ready

Compatible images, fresh private retained archives, actual copy-only upgrades, runtime denial checks and saved offline replay now pass with original data/objects and retained runtime selections preserved. The initial non-root permission failure and cancelled predecessor stay separate; exact-source hosted verification passes 1,804/49/6. Next prepare the concrete new retained adoption controller/window and review its source/archive/image/writer/canonical-catalog bindings. The earlier maintenance approval is consumed. Physical barriers, reviewed native handoff and actual ordered removal/recovery/absence stay ahead of optional database/portal work. [Evidence](../evidence/service-deletions/README.md#operator-admission-compatible-images-and-restore-rehearsal). Final shared teardown remains unapproved.

## Retained operator admission adopted

The newly approved October 18 local window completed once: two catalogs upgraded with original data/objects preserved, two compatible cloud/release replacements with fresh queue pollers, sixty read-only runtime checks and seven unrelated original containers unchanged. Exact-source hosted run #64 passes 1,882/49/6; all forty earlier capture/report pairs remain intact. The one local maintenance approval is consumed; final shared teardown is separately unapproved.

Continue physical writer barriers and accepted-request reconciliation, reviewed continuous native lock handoff, then actual ordered service removal/recovery/absence. Existing activated journals retain original bindings. Freeze unrelated safety-framework expansion and optional features while connecting this remaining lifecycle path. Application database, visibility/recovery work, portal and video keep their existing positions above. [Outcome and limits](../evidence/service-deletions/README.md#approved-operator-admission-upgrade).

## Publisher policy boundary connected to the original action

The existing publisher component now binds its durable policy changes to the current original AWS-mode deletion action and plan ownership, rechecking after dispatch persistence. Local 300-case verification and exact-source hosted 1,918/49/6 pass; two real disposable SQL cases refuse original synthetic actions without changes. No retained runtime or AWS policy changes occur. Continue live effectiveness/closure and accepted-request reconciliation, then reviewed continuous native handoff and ordered actual removal/recovery/absence; optional features retain their original position. [Evidence](../evidence/service-deletions/README.md#publisher-barriers-bound-to-the-current-deletion-action).

## Original writer components connected

One coordinator now connects existing policy controllers and original publication/runner/deployment observations while preserving child journals, current-action binding and failure uncertainty. Focused local checks pass 424 (30 new); exact-source hosted run #66 passes 1,950/49/6, including two disposable SQL refusals. No retained or AWS effect runs. Continue concrete live effectiveness/closure and accepted-request reconciliation, then reviewed continuous native handoff and actual ordered removal/recovery/absence. Optional features retain their existing order. [Evidence](../evidence/service-deletions/README.md#combined-original-writer-checks).

## Current writer readers connected

Concrete identity-state and deployment readers now supply the existing writer checks from current fixed-scope paths and the original canonical-catalog action. Focused local checks pass 522 (49 new, including two actual disposable Git tests); exact-source hosted run #67 passes 1,999/49/6. S3/Kubernetes/IAM remain simulated. Complete actual denial and accepted-request reconciliation, then reviewed continuous native handoff and actual ordered removal/recovery/absence. Optional features keep their existing order; final shared teardown stays separately unapproved. [Evidence](../evidence/service-deletions/README.md#current-writer-state-and-deployment-readers).

## Retained writer scope observed after a real API mismatch

A fresh read-only catalog/IAM/ECR/publication review passes 15/15 after preserving an initial refusal and correcting endpoint-specific GitHub timestamps. It performs 37 AWS reads and zero writes; no policy, request, worker or resource changes. Focused checks pass 359 (11 new regressions), exact-source run #69 passes 2,010/49/6. This planning review is not effective-denial or complete accepted-request proof. Continue valid exact-scope denial/accepted-work checks, then reviewed continuous native handoff and actual ordered removal/recovery/absence. Optional work stays later and final shared teardown requires explicit approval. [Evidence](../evidence/service-deletions/README.md#fresh-retained-writer-review-and-endpoint-correction).

The [original writer-session boundary](WRITER_PROBES.md) now checks frozen credentials, original RoleId/account/ARN/session name and actual expiry without provider refresh. Forty-two new local cases are included in 249 focused and exact-source hosted 2,052/49/6 checks. This is not a live issuer/denial/closure result. Complete trusted credential collection, executable valid-request orchestration and accepted-work reconciliation before native handoff and actual ordered removal/recovery/absence. Existing optional scope order and explicit final teardown approval remain unchanged. [Evidence and capture](../evidence/service-deletions/README.md#original-role-and-frozen-session-checks).

[Issuer collector functions](WRITER_PROBES.md#issuer-collectors-implemented-for-the-reviewed-driver) now use the original GitHub OIDC and Pod Identity paths with held-session rechecks, cache refusal and expiry-independent credential identity. Final local 134 includes 60 new cases; exact-source run #72 passes 2,112/49/6 with simulated external responses. The reviewed durable original-action driver, holding workflow/Pod, live issuer observation and valid-request/accepted-work execution remain next, followed by native handoff and actual ordered removal/recovery/absence. Existing optional scope order and final teardown approval stay unchanged. [Evidence](../evidence/service-deletions/README.md#writer-credential-issuer-collectors).

The [original-action acquisition coordinator](WRITER_PROBES.md#durable-original-action-collection-coordinator) now connects the maintained collectors in process with retained private intent and replay refusal. Final local 225 includes 59 new cases; exact-source run #73 passes 2,171/49/6 using simulated remote responses. Next connect the authenticated GitHub/Pod holding contexts and concrete current-run/admitted-Pod readers, then valid-request/accepted-work checks before native handoff and actual ordered removal/recovery/absence. Optional scope order and explicit final teardown approval stay unchanged. [Evidence](../evidence/service-deletions/README.md#original-action-credential-acquisition-journal).

[Concrete holding-context readers](WRITER_PROBES.md#read-the-selected-holding-contexts) now connect in process to the existing acquisition coordinator and collectors. One local execution passes 344 cases including 64 new cases; exact-source run #74 passes 2,235/49/6 with simulated remote responses. Next connect the authenticated message channel, reviewed token/current-bound-object validation and actual holding profiles, then valid-request/accepted-work checks before native handoff and actual ordered removal/recovery/absence. Optional scope order and explicit final teardown approval stay unchanged. [Evidence](../evidence/service-deletions/README.md#concrete-writer-holding-context-readers).

[Original holder token verification](WRITER_PROBES.md#verify-the-original-holder-token) now checks the purpose audience, generated GitHub signatures/exact current check-run identity and simulated Pod TokenReview/current-bound-object path. Final local 348 includes 123 new cases; exact-source run #75 passes 2,358/49/6. Next finish TLS message transport, challenge/message binding, durable replay/uncertain-command handling, remote-holder acquisition integration and actual holding profiles before live issuer/valid-request/accepted-work checks. Optional scope order and final teardown approval stay unchanged. [Evidence](../evidence/service-deletions/README.md#original-holder-token-verification).

[One-shot holder observations](WRITER_PROBES.md#record-one-shot-holder-observations) now durably bind already-acquired-session requests and refuse replay/uncertain dispatch across restart on the original retained path. Final local 412 includes 64 new cases; exact-source run #76 passes 2,422/49/6 with simulated remote responses. Next connect the reviewed TLS sender, actual holder executor and remote acquisition adapter, then live issuer/valid-request/accepted-work checks before native handoff and ordered removal/recovery/absence. Optional scope order and final teardown approval stay unchanged. [Evidence](../evidence/service-deletions/README.md#one-shot-holder-session-observations).
