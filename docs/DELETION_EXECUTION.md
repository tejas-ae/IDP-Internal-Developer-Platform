# Deletion plans, proof and tombstones

A delete request changes intent to absent; it does not prove removal. The dedicated completion protocol now pins a reviewed service ownership plan, records ordered external-action intents, admits separate postcondition evidence and completes one original Temporal run. The actual AWS removal adapter and live deletion observation are still pending. Shared project teardown is a separate, unapproved action.

## Bind publisher policy changes to the active action

`ActionPublicationFence` connects the existing two-policy `PublicationFence` component to the original current `writers_fenced` action. It requires AWS evidence mode, the same running operation/run/generation, absent intent, settled catalog writers and the immutable plan's publisher RoleId plus repository ARN/creation time. The selected IAM/repository definitions and owner tags must match fresh reads. Trusted operator collectors supply these observations; this is not an API accepting arbitrary JSON proof.

The wrapper checks the catalog around ownership reads and again after durable dispatch, immediately before the policy call. If intent, run, generation, resource incarnation or authority changes while a journal is saved, the policy call is refused. Repository fencing still follows observed publisher identity fencing. An uncertain dispatched write is reconciled by reading the original policy and never resent, including when its policy remains absent. A failed persistence acknowledgement poisons that controller until a fresh instance loads the original durable record.

New private journals use a schema-two action envelope around the unchanged schema-one policy component. Old standalone policy journals, activated synthetic plans and historical diagnostic records cannot be imported or converted. Existing policy documents and the original component remain unchanged. This requires no catalog migration, worker rollout, runtime grant or new deletion workflow.

The test suite covers changed intent/incarnation during dispatch persistence, lost write/save acknowledgements, absent readback, immutable restart bindings, owner tags and synthetic-action refusal. Real PostgreSQL refusal cases run against disposable catalogs under both autocommit settings. Unit IAM/ECR responses are simulated; hosted/source checks do not prove live enforcement. No retained AWS action, native lock handoff, SQL fencing-proof admission or service removal is performed by these tests.

The caller must still serialize administrators. AWS [PutRolePolicy](https://docs.aws.amazon.com/IAM/latest/APIReference/API_PutRolePolicy.html) takes a role name, and [SetRepositoryPolicy](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_SetRepositoryPolicy.html) takes a repository name; neither request accepts our pinned incarnation as a conditional precondition. Repeated reads reduce drift exposure but do not close that final administrator race. Effective permission denial, publication/runner closure, accepted-request reconciliation and continuous Terraform exclusion remain separate requirements. Final shared teardown still needs explicit owner approval.

## Connect the original writer components

`WriterBarriers` composes the existing action-bound publisher controller, runner controller, publication-attempt reader, runner Job/Pod reader and deployment-writer checks. Both policy controllers must use the same trusted canonical-catalog guard and original AWS-mode `writers_fenced` binding. Their service/account, distinct role identities and selected target hashes cannot change during the pass. The deployment reader supplies actual current Git/Application objects; it is trusted operator code, not an uploaded readiness boolean.

The pass first reads ownership and all writer preconditions without policy changes. An incomplete inventory, running publisher/Pod, unresolved catalog writer, old usable deployment condition, missing history or stale observation refuses progress. It then uses the original child controllers in order: publisher identity deny, repository publication deny, runner identity deny. Each keeps its existing durable journal; no parent journal imports, clears or takes over a child dispatch. An uncertain/failed child stops later effects. The coordinator instance refuses reuse after a failed advance; reconstruct fresh child controllers from their original durable records before a reviewed continuation.

After the policies are observed, it repeats the publication, Job/Pod and deployment observations, brackets them with fresh policy reads and rechecks the original catalog action. A slow collection cannot extend the existing thirty-second freshness bound. A disappeared policy, new publication attempt, changed action or target prevents the combined result. Read-only `observe()` also collects new observations and never writes policies. Repeated successful advancement delegates to the children's readback paths and does not resend policy writes.

The returned six check names deliberately differ from the three SQL fencing-proof requirements. Matching policy documents and terminal visible work do not prove effective denial, complete reconciliation of accepted remote requests, global role use or continuous Terraform exclusion. Those remain required before live removal. The operator still owns exact-scope authorization, serialized administration, current trusted collectors and separate effectiveness/state-lock evidence. No live entrypoint, catalog migration, worker rollout, native lock handoff, proof-admission or removal command is added here. Final shared teardown remains separately unapproved.

## Request and activation

The existing authenticated API/CLI accepts deletion after a successful current AWS create/release. Expected generation and the caller/team/request key protect retries and competing changes. Acceptance advances intent once and holds delivery. A browser closing or an observer timing out does not cancel accepted work.

Only the catalog owner can call `catalog.activate_deletion(operation_id, plan)`. It locks service, operation and outbox in that order, requires the current accepted held request with zero delivery attempts, checks the previous verified result and original provisioned runner, and refuses unresolved Git/Application writers. Activation preserves the original namespace and selects a service-specific deletion queue. A repeated identical activation returns the same plan; changing it conflicts.

The plan fixes service/generation, previous successful operation, original provisioning operation, repository ARN plus creation time, publisher RoleId, Application/Deployment/Service/binding UIDs, route identities, branch, endpoint and retention. Its exact JSON value and server-computed SHA-256 are immutable. Actual-AWS mode additionally binds the service repository ARN and publisher incarnation hash to prior selection. These catalog checks do not replace fresh physical inventory before external effects.

`synthetic` evidence mode is explicit and remains visible in the result. It cannot be changed to `aws` after activation. Local tests using synthetic ownership/proof must never be described as observed AWS deletion.

## Ordered external-action protocol

The owner reserves each step through `catalog.reserve_delete_step` before any external effect. Reservation requires the activated plan hash, current absent intent and bound running original workflow. The same reservation is recovered after a lost response. A later step cannot reserve until every predecessor has admitted proof. An uncertain external write must be read back against its original resource identity before another write; a SQL reservation is not an exactly-once cloud API guarantee.

| Step | Required postconditions |
| --- | --- |
| Writers fenced | Selected publication runs closed, publisher access fenced and no unresolved catalog writers |
| Git retired | Exact expected reference retired; original Git history preserved |
| Application removed | Pinned Application, workload, Service and binding absent |
| Route removed | Selected ALB and target group absent; owned route state empty |
| Registry removed | Service repository absent; owned service state empty; original images reconciled |
| Identities removed | Publisher/runner/association/Jobs/admission absent; corresponding owned states empty |
| Absence verified | Fresh complete inventory matches, history/backups retained and shared project environment retained |

The separate deletion verifier admits each receipt through `catalog.admit_delete_step`. Receipts bind the reserved action and original run to the immutable plan hash, exact required check names, explicit evidence mode, recent observation time and private snapshot hash. Every required check must be true; missing/extra/false checks, stale/future times, wrong plan/run/mode and conflicting replay fail. Identical committed proof is recoverable even after terminal completion. Proof rows and action intents cannot be rewritten or deleted. While the operation is still running, a newer final whole-scope inventory can append another observation for the original final action without repeating earlier removals. Completion selects the newest fresh observation. Notification acknowledgement is conditional on that exact observation ID, so an older notifier cannot acknowledge a refreshed inventory accidentally.

The verifier is a trusted evidence authority, not an untrusted JSON upload endpoint. SQL verifies bindings, sequencing and freshness; it cannot independently establish AWS absence from boolean claims. The later actual adapter/verifier must perform and preserve the physical reads, ownership comparisons, writer fencing and retained-state checks. No cloud-removal command is currently attached to these steps.

## Workflow and authority

`AwsServiceDeleteWorkflowV1` uses only begin, wait and complete activities. The dispatcher routes absent intent only to this explicit profile. Existing create and release workflow definition files are unchanged. Endpoint-deployment notifications refuse deletion; deletion has a separate bound notification and `deletion_verified` wake-up signal.

The completion worker receives only `catalog-delete-worker-password`; it has no activation, reservation, proof-admission, Terraform, Kubernetes or AWS authority. The verifier has a different SQL credential and cannot complete an operation or edit intent. Neither can activate a plan. Runtime roles have no direct table-write grants for deletion history.

A signal alone proves nothing. Completion requires all seven ordered receipts from the same run and a fresh final absence observation. The database commits one immutable successful result and updates observed health to absent while preserving the service tombstone and earlier operations. It does not delete the catalog, history, Terraform state or backups. Terminal retry returns the original recorded result even if its final proof has since expired; a replacement run cannot rebind it.

## Read-only preparation for the retained AWS service

`make aws-delete-prepare` introduces the first external-adapter boundary. It reads the retained successful generation-two release, without accepting a delete request, activating a plan, changing IAM or removing anything. The source must be committed. The existing exact operator/address/cluster and system-policy checks run before backup work. An existing report or preparation journal refuses a second invocation; reconcile the original observation instead of overwriting it.

The observer checks the catalog's prior result, original provisioned runner and lack of unresolved writers. It exports a consistent catalog archive and checks its listing, saves five exact versioned Terraform state copies, requires their fixed resource address sets and refuses state locks or unresolved operator writers. It reads original Kubernetes UIDs and definitions, the original completed runner Job, scoped access/admission objects, both repositories and every expected image, publisher/runner RoleIds and boundary IDs/policies, Pod Identity association, the original ALB and both target groups, listener, security group and three owned rule IDs. The auxiliary repository receives a current observed incarnation; only the primary repository also has an earlier recorded creation-time comparison.

Publication runs are read through every page and must be closed. Git must still have the exact previous release parent; a complete private bundle preserves its history. The private selection records observed identities, definition hashes, backup hashes and retained shared namespace/controller UIDs. Every catalog table and original input journal is compared afterward. Raw account/resource identifiers, SQL rows, states and backups remain private; the report publishes only bounded counts, hashes and results. Listing the database archive and checking a Git bundle do not establish database or Terraform restoration.

This inventory is an observation, not a writer fence or execution approval. A future removal must first recheck current intent/ownership/locks, establish an effective physical publisher fence and reserve its catalog action. Kubernetes removal options must use the exact pinned UID and a fresh resource version after checking the definition again. A stale selection, replaced UID or changed specification refuses an action. Existing `AwsServiceDeleteWorkflowV1` and create/release histories are unchanged. The actual removal/fencing executor, partial-removal reconciliation and independent AWS absence proof remain pending in the existing sequence.

`make aws-delete-preparation-review` reopens the saved summary only. Request a new manual screenshot only after the live observation and independent review succeed; provide its exact filename and visible fields at that point. Earlier fourteen reviewed captures remain unchanged.

AWS documents [explicit-deny policy evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic_policy-eval-denyallow.html), [role session revocation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_revoke-sessions.html) and [ECR repository policies](https://docs.aws.amazon.com/AmazonECR/latest/userguide/repository-policies.html). Later fencing must account for existing sessions and in-flight work; a closed-run listing alone supplies no durable access barrier.

The first live preparation at `56e9ca9` passes six initial conditions, then stops at the network-policy ownership check. The checker incorrectly expected the service selector in a metadata label. The existing manifest uses `idp.local/owner` for ownership and `spec.podSelector.matchLabels` for the service; Kubernetes also omits an empty `egress` list. This is a checker-contract error, not evidence of changed cloud ownership. The original failed report, trace, consistent catalog archive and five state backups remain unchanged.

The corrected check uses the existing manifest's owner and exact traffic specification, treating omitted empty ingress/egress lists as equivalent while still requiring the original `policyTypes`. Eleven additional cases cover changed traffic/ownership and guarded reobservation. All 68 focused cases pass locally. `make aws-delete-prepare-resume` permits a separate fresh read-only observation only for that exact six-condition, no-effect, known-trace checkpoint; it records different report/journal/backup paths and binds the first report's hash/source/trace. It neither resumes a deletion workflow nor overwrites the failed observation. Hosted verification and the new actual observation remain separate evidence. The review command selects the newer report when present.

## Recovery and remaining AWS boundary

Test loss of notification acknowledgement separately from worker termination after result commit. A same-image replacement must recover the same original run/result; export and replay its history before any owned local fixture cleanup. Failed or uncertain runs keep their original journal, database, server/store and reports for reconciliation. Never reset a request or create another to hide uncertainty.

The local experiment uses a synthetic successful create and synthetic external ownership/removal/absence. Actual Docker/PostgreSQL/Temporal behavior is a separate observation. Actual AWS deletion still needs the complete removal adapter, runtime fencing of in-flight publishers, exact owned inventory and expected-parent/UID checks, partial-removal readback recovery, state/lock retention, separate absence audit and evidence. Reuse the retained real generation-two service for that work only after the complete adapter is reviewed and verified.

Do not attach deletion to CI completion, a budget notification or a deadline. A developer-owned disposable service removal must not remove the shared EKS/network/Argo/state/identity-provider/project catalog environment. Final project teardown still requires explicit owner approval after exact inventory, backup/data-retention choices and expected charge changes are presented.

## Verification and operating commands

Run integration suites sequentially because fixture initialization changes shared PostgreSQL roles. Keep raw SQL diagnostics private. Before moving a retained catalog to `catalog_delete_execution`, export a consistent snapshot, verify the archive listing, compare every original-column row set afterward and verify new deletion tables are empty. Listing an archive is not restoring it. Rebuild compatible workers before using the new required revision; preserve earlier image receipts.

After committing execution inputs, `make delete-worker-image` builds the allowlisted completion worker and records eight offline import/profile/credential checks. `make delete-execution-check` performs the isolated local experiment. Existing reports or an incomplete journal refuse replacement runs. The experiment measures request-method/pool time, acceptance through SQL result and replacement launch through original SDK result; they overlap and do not measure AWS deletion speed or active human effort.

Use [the evidence record](../evidence/service-deletions/README.md) for actual observed counts and current limitations. After successful observation and independent audit, maximize Terminal in the main repository, clear it with Command-K and run `make delete-execution-review`. Capture the complete synthetic classification, source/IDs, original UTC bounds, result/retention/mode, ordered steps, intervals, worker recovery, history counts, success and all limitations. Save the untouched original as `evidence/service-deletions/screenshots/execution-checks.png`; review original pixels against report/source before publication. No new screenshot is requested before the experiment and audit succeed.

## Original local proof refusal and guarded continuation

The first committed-source local attempt at `17ccaa3` stops on `STALE_DELETE_PROOF` while admitting its first synthetic observation. Eleven earlier checks pass; no absence proof or completion is admitted. Preserve its original failed report, one reserved first action, original running workflow, database, server/store and fault worker. This changes no actual AWS resource.

`make delete-execution-resume` is a narrow continuation for that unproven checkpoint only. It requires the original failed report and failure trace, matching IDs, one first action, zero proof/notification rows, unchanged prior create/runner/plan, the same owned running server/fault-worker image, exact original workflow memo/run and three current host/database clock readbacks within two seconds. Any advanced or uncertain checkpoint is refused. Execution inputs must be committed and the existing worker's allowlist/receipt must still match. The unchanged strict admission freshness limits remain in force.

The historical database clock at the failed admission was not independently recorded; current agreement cannot establish its historical cause. Recovery takes fresh synthetic observations, appends its own immutable report, and never replaces the accepted request, run, original report or trace. A second recovery attempt requires original-state reconciliation rather than another invocation. `make delete-execution-review` selects the separate recovered report when present; no successful recovery is claimed before observation.

## Local deletion completion recovered

The [guarded original-run continuation](../evidence/service-deletions/README.md#original-local-deletion-run-recovered) at `1668650` passes 15/15, with independent saved-evidence/absence/retention audit 36/36. Seven ordered action intents retain eight synthetic observations, including two final inventories and stale-ack fencing. A real worker exit 47 after SQL tombstone commit recovers the same original run/image; 43 history events independently replay. The first failed report and eight checkpoint readbacks remain separate. The historical first freshness-refusal cause remains unconfirmed.

Exact-source hosted verification passes 933/49/6; local earlier core full regression passes 924 and corrective guards 39. Both retained catalogs preserve nineteen original-column row sets after verified private backup/listing; restoration remains untested. Only owned local fixture containers/catalog are removed after reconciliation. The actual generation-two AWS service/route and shared project remain retained; no actual AWS removal is established. Its external adapter remains next, with optional scope still deferred. Final shared teardown requires explicit owner approval. [The original manual recovery capture](../evidence/service-deletions/README.md#original-recovery-capture-reviewed) is reviewed and published unchanged with exact report/source-renderer bindings and visible limitations. Fourteen image/report pairs verify; all thirteen earlier pairs and records remain unchanged. Reopening the report adds no fresh experiment, timing sample or live inventory.


## AWS deletion ownership preparation observed

The [separate read-only observation](../evidence/service-deletions/README.md#fresh-aws-preparation-observed) at `8eecb48` passes 20/20 with independent saved-evidence/fresh-presence review 25/25. The first failed six-condition report and separate 10/10 initial reconciliation remain preserved. All 23 catalog tables stay unchanged; a private consistent archive/listing, five owned versioned state copies with 17 managed resources, 17 selected Kubernetes objects, exact prior Git head/bundle and a complete closed publication-run inventory are recorded. Independent review checks 21 selected/shared UIDs and retained repository/publisher/ALB presence, with a Git bundle verified in an empty store. Restoration remains untested.

Exact-source hosted verification passes 1,001 Python / 49 Terraform mock / 6 image conditions. No delete request, activation, physical publisher fence, resource removal or deployment runs. A saved inventory is historical and authorizes no removal; fresh intent/incarnation/specification/writer/lock checks and an effective fence remain necessary before an action. Actual external removal/recovery and independent absence proof remain next in the unchanged sequence. The actual service/route and shared project remain retained and chargeable; final shared teardown requires explicit approval. [The original preparation capture](../evidence/service-deletions/README.md#original-aws-preparation-capture-reviewed) is reviewed and published unchanged with exact image/report/source-renderer bindings and visible limitations. Fifteen image/report pairs verify; the fourteen earlier pairs and records are unchanged. Reopening the summary adds no fresh inventory or removal.


## Publication barriers before removal

The maintained policy component pins the publisher RoleId, trust, tags, inline and managed policy documents, plus repository ARN, creation time, tags and configuration. It refuses an existing unrelated policy rather than replacing it. A private atomic journal records intent and dispatch before each write. A lost reply is reconciled by reading the exact policy on the same selected resources; an uncertain dispatch is never blindly repeated. Missing or changed observed barriers stop execution.

The identity barrier is an unconditional explicit deny on the selected publisher role. It applies to the role's permissions, including existing and fresh sessions. The repository barrier denies only the four upload/publication mutations to every principal. Pull-related layer availability, image reads and operator policy administration remain outside that repository deny. This still needs live effectiveness checks; a matching policy document alone is insufficient. AWS describes [explicit repository denies](https://docs.aws.amazon.com/AmazonECR/latest/userguide/repository-policies.html) and [session revocation's timestamp boundary](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_revoke-sessions.html).

`make publication-fence-check` creates a new isolated empty repository and a role trusting only the selected operator, with repository-scoped publisher grants. It does not change the retained service, its GitHub secrets or OIDC trust. The experiment must show an existing session can initiate an upload before the identity deny and is denied while unexpired afterward; a fresh session is separately checked. A lost acknowledgement is injected after the first accepted identity-policy write, then a new controller reads the same durable action. The operator is allowed before the repository deny and denied afterward, isolating its effect. Repeated denial rounds, empty-repository read access, exact policy readback, scoped empty-fixture removal and unchanged retained catalog/artifacts are separate conditions. No image payload is uploaded.

This is a policy component and bounded experiment, not a complete deletion executor. Full image push/pull, old registry tokens, already-authorized requests and Git/Application writer draining remain untested here. AWS IAM/ECR writes have no incarnation compare-and-swap; before/after reads and a local lock cannot rule out another administrator. Preserve any failed report/journal/resources and reconcile the original checkpoint; do not rerun the one-time experiment to hide failure. Final shared project teardown still requires explicit owner approval. Live results, independent audit and manual capture are pending until observed.


### Initial AWS setup timeout

The first isolated attempt at `78b4703` passes its first precondition, creates the new empty repository and operator-trusted role, then its initial `PutRolePolicy` for `PublishOwnImages` times out. Neither physical fence is attempted. Preserve the failed 1/18 report, original journal, resources and private trace. A separate readback finds the same RoleId/repository creation and no visible baseline grant or fence. That readback does not prove whether the timed-out call reached AWS.

`make publication-fence-resume` is restricted to that exact setup-timeout checkpoint and the same fixture. It rechecks original catalog/artifact bytes, exact role/repository incarnations, tags, trust, permissions and absence of fence actions. Only the identical repository-scoped baseline grant may be dispatched again, with a durable repair marker. A delayed first call writes the same policy slot/value and cannot remove the separate unconditional deny installed later. This is an explicitly idempotent setup repair; it is not an exactly-once claim and does not relax the physical fence's no-blind-retry rule. Any foreign policy, advanced action, replacement or new report refuses continuation. The separate recovery report binds the failed source/report/trace; it never overwrites the failed attempt. Ten additional guard cases pass locally (38 new fence cases; 106 with inventory). Corrective hosted verification and actual continuation remain pending.


## Repository policy format correction

The same-fixture continuation at `10295c0` passes twelve conditions: original setup identity/grant reconciliation, baseline uploads, the accepted identity deny with injected lost reply and read-only recovery, and live upload denials for both existing and fresh unexpired sessions. The operator can still upload before the repository barrier. ECR then rejects `SetRepositoryPolicy` with `InvalidParameterException`; the continuation remains failed 12/20. The exact original report, trace, action journal and selected resources remain preserved. Fresh readback sees the original role/repository, installed identity barrier and no repository policy.

The original policy used the repository ARN as `Resource`. The correction follows AWS's [repository-policy examples](https://docs.aws.amazon.com/AmazonECR/latest/userguide/repository-policy-examples.html): `Resource: "*"` is scoped by attachment to the selected repository, while the adapter separately pins the exact ARN/creation identity and sends only that repository name. It is not a wildcard identity grant. Seven additional local cases cover attachment scope and refusal of an unrelated/advanced rejection (45 fence cases; 113 with inventory).

`make publication-fence-repository-resume` requires the exact definitive rejection and original policy fingerprints, unchanged retained catalog/artifacts, original role/repository and a fresh absent repository-policy read. A separate corrected action journal inherits the verified identity observation and binds the rejected predecessor hash; no identity policy is repeated. Old session proofs remain saved at the prior source because those in-memory credentials are not restored. New live checks must separately prove new-session and operator denial, read access, original empty-fixture cleanup and retained resources. Hosted verification and actual corrected continuation are pending. `make publication-fence-review` selects this final separate report only after it exists. Final shared teardown remains unapproved.


## Read-only IAM transport interruption

The corrected source `bbf1c71` passes authenticated hosted 1,046 Python / 49 Terraform mock / 6 image checks. Its actual attempt passes two preconditions, then `ListRolePolicies` exceeds the 35-second command limit before a new policy action is created. Preserve that failed 2/16 report, journal and snapshots. The existing identity barrier and definitively rejected predecessor remain unchanged; no corrected repository write or cleanup runs.

AWS commands now have a 90-second process limit, with automatic CLI request retry still disabled. Only the read-only ownership snapshot may repeat once after a command timeout or unclassified CLI failure. Permission/ownership failures and incomplete lists remain refusals. Policy writes are never retried by this wrapper. `make publication-fence-read-resume` requires the exact two-condition read-timeout checkpoint, an empty dispatch list, no action journal or cleanup, matching source/IDs and the original read-only command trace. It creates separate report/journal paths for the same original fixture and preserves every earlier failure. Seven new local cases pass (52 fence cases; 120 with inventory). Hosted verification and actual continuation remain pending.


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


## Runner work observation boundary

The original-action snapshot now includes selected-service runner selections. The GET-only reader brackets an unfiltered namespace Pod list with unchanged original Job objects. Both the terminal Job condition and every retained ordinary/init/ephemeral container's termination are checked; incomplete, replaced, orphan or unresolved inventory refuses readiness.

The two returned check names do not satisfy the existing full fencing receipt. SQL refusal is verified with actual local catalogs and simulated HTTP under both autocommit settings. This observer cannot revoke credentials, stop future Jobs, serialize Terraform or authorize removal. [Exact source and overlapping local/hosted verification](../evidence/service-deletions/README.md#original-runner-job-and-pod-observations).


## Operator process uncertainty remains a blocker

Operator applies now persist starting intent before process creation. A crash after launch but before PID persistence therefore leaves a durable blocker. The controller records stopped only after the original child's wait returns; a missing PID or a later child exit cannot automatically clear an unresolved attempt. Corrupt records and changed journals refuse continuation.

This strengthens the local operator-writer gate while preserving native Terraform backend locking. It does not prove cross-host state exclusion, cloud-request completion or physical credential fencing. Earlier reviewed plans are not upgraded to the new dependency set. [Exact source, actual local process faults and capture instructions](../evidence/service-deletions/README.md#operator-launch-intent-before-process-creation).


## Operator writer capture reviewed

The [original operator review capture](../evidence/service-deletions/README.md#original-operator-writer-capture-reviewed) is now reviewed and published unchanged. It preserves the distinction between actual local Python failures, simulated operator apply and hosted source checks. The local journal remains narrower than cross-host state exclusion or complete fencing proof. No new Terraform apply, AWS observation or removal is established; no repeat screenshot is needed.


## Runner IAM action and state binding

`RunnerFence` is an internal operator component. It requires an original reserved `writers_fenced` action in AWS evidence mode before creating a journal. A real local synthetic action is refused before API access or persistence. No migration, runtime grant, live entrypoint or automatic deletion wiring is added.

The trusted selector checks the four exact service-identity state resources and compares the role with current IAM name, account/ARN, RoleId, owner tags, trust, inline access and boundary identity/document. State must record the canonical Pod Identity association; this component does not collect a live EKS association or role-reuse inventory. It pins the canonical service backend, parsed-state digest, lineage, serial and retained S3 version. Both collectors must provide fresh start/end observations. The supplied state reader must reread and verify the latest retained version on every ownership check, including restart; changes block continuation. These are trusted internal collectors, not user-submitted proof. No state collector or backend lock is implemented by this component.

Before the single policy call, a durable save callback must atomically record intent and then dispatched. The policy is an unconditional deny of all actions/resources on the selected service runner only. The current catalog action is rechecked after persistence; the earlier ownership read must still be fresh. A lost reply or absent readback after dispatched never triggers another write. Restart only reconciles the original action/target/policy. Matching preexisting policies without owned dispatch, changed role authority, removed observed policies and tampered journals refuse continuation. The reused IAM reader also refuses duplicate tags, duplicate attached policies and incomplete lists; publisher policy documents and old journals are unchanged.

Permissions changes can affect already-issued role credentials; enforcement is eventually consistent. A successful policy read is therefore insufficient proof that requests are denied. [AWS temporary-credential permissions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_temp_control-access_disable-perms.html), [IAM consistency](https://docs.aws.amazon.com/IAM/latest/UserGuide/troubleshoot.html). Previously accepted cloud requests, future Job submission, publication closure and Terraform exclusion require separate controls. The fenced role would also lose its cleanup permissions; any later removal needs separately selected operator authority.

IAM's [PutRolePolicy API](https://docs.aws.amazon.com/IAM/latest/APIReference/API_PutRolePolicy.html) accepts a role name without a RoleId compare-and-set condition. Repeated ownership reads reduce drift exposure but do not close a concurrent administrator replacement race. The caller must serialize administration and provide durable storage and a transport that never automatically retries writes. Catalog snapshot locks end on return. No receipt here grants a cloud lease or satisfies the full SQL fencing protocol.

[Offline faults, exact-source hosted receipts and manual capture](../evidence/service-deletions/README.md#runner-iam-action-and-state-binding). No AWS action or cleanup runs. The one-request ECR diagnostic approval remains consumed; final shared teardown still requires explicit approval.


## Publication history and original attempt observation

The owner-only catalog snapshot now includes selected-service build requests with their operation kind and terminal state. It performs only transactional reads under the existing service/operation locks. No migration, binding, runtime grant or action/proof admission is added. Unbound selections remain unresolved even if their old expiry has passed; no record is cleared automatically.

The observer uses the existing authenticated GitHub reader and generated GET paths for the publishing workflow. It reads unfiltered pages to the exact consistent total, rejects duplicate or foreign identities, and reads every attempt of every visible run. The complete latest-run inventory and workflow identity/state are then read again and must agree. Counts, run IDs, attempt numbers, source commits, identities and terminal outcomes are checked; active older attempts and latest-attempt disagreement block readiness. Selected catalog builds must include original provisioning and prior successful operations and match the exact original run, attempt and source.

Inspection is deliberately repository-wide because the run list does not provide service input values. Unrelated active publication therefore blocks the observation. Unknown conclusions, missing/deleted selected history, timeouts, inconsistent pagination and read limits refuse rather than becoming empty history. Limits are 10,000 visible runs and 1,000 attempt reads, within the existing 30-second freshness window and five-second future skew. Large histories can conservatively exceed that window and refuse.

GitHub documents separate [workflow-run list and attempt endpoints](https://docs.github.com/en/rest/actions/workflow-runs). Status-filtered searches can hide work and impose a result cap; this reader uses only page/per-page list parameters. It performs no dispatch, cancellation, rerun or deletion.

The returned check names deliberately do not satisfy full SQL fencing proof; both real local autocommit modes verify refusal. A completed run can have failed or been cancelled. Completion metadata does not establish that every accepted cloud request finished, that credentials are ineffective, or that another run cannot start. Deleted or inaccessible unrecorded history cannot be reconstructed. Catalog snapshots release their locks on return; physical publisher/runner barriers, fresh current intent and Terraform exclusion remain necessary before removal. No live executor is connected.

[Exact-source tests, receipts and capture instructions](../evidence/service-deletions/README.md#publication-history-and-original-attempt-observation). Original plans, failed diagnostics, approvals, state and screenshots remain unchanged; final shared teardown still requires explicit owner approval.


## Runner association inventory and fence binding

The deny selector now compares the current EKS association with the four-resource identity state: exact association ID/ARN, cluster, namespace, service account, runner role ARN, tags and enabled session tags. Selected add-on ownership, role chaining, external ID or association session policy refuse this profile. Current IAM trust must match the maintained policy's exact account/region/cluster ARN, namespace and service account, with no extra statements. Matching a broader state policy is insufficient. Existing live Terraform configuration is unchanged.

The trusted reader uses only EKS list/describe calls for `idp-development` in `us-east-1`, with explicit region and no namespace/service-account filters. It manually follows opaque pagination tokens, describes every returned association, then repeats both list and full-detail reads and takes a final summary inventory. Repeated tokens, duplicate IDs, incomplete detail, unknown fields, role changes, replacement, ownership/session-policy changes and inconsistent inventories refuse. Both `roleArn` and `targetRoleArn` are checked for selected-role reuse by another association; another association on the selected service account also refuses. The scan is limited to this configured cluster, not a global role-use inventory.

AWS's [list API](https://docs.aws.amazon.com/eks/latest/APIReference/API_ListPodIdentityAssociations.html) omits role, timestamps and tags from summaries. The [detail API](https://docs.aws.amazon.com/eks/latest/APIReference/API_DescribePodIdentityAssociation.html) provides those fields. AWS also documents [target role chaining and optional association policy/ownership](https://docs.aws.amazon.com/eks/latest/APIReference/API_PodIdentityAssociation.html); inspecting only direct role references would miss a possible target-role relationship.

The selected association definition, including normalized creation/modification times, is pinned in runner journal **schema two**. The controller requires a trusted fresh association reader on every ownership read and rechecks IAM, state and EKS after dispatch persistence before making its single policy call. An uncertain dispatch still never resends. New reuse during persistence or before restart refuses continuation. Earlier runner journal schema one is refused unchanged, including prepared/intent/dispatched/observed states; no upgrade, repair or deletion-plan conversion is performed. This is a separate private journal version, not a change to existing deletion workflow/plan history.

Pagination is bounded to ten pages and 1,000 associations; the unchanged 30-second/+5-second observation limits apply to the entire read window. Large or unavailable inventories can therefore refuse. Readbacks do not reserve EKS/IAM, prove credential propagation, finish accepted requests or exclude Terraform writers. IAM's role-name write still has no RoleId compare-and-set; caller-side administrator serialization remains necessary. The complete live removal executor and SQL proof admission remain unconnected.

[Exact tests, immutable evidence and capture instructions](../evidence/service-deletions/README.md#runner-association-inventory-and-fence-binding). No live AWS read/write or retained-environment cleanup runs; the prior one-request diagnostic approval remains consumed and final shared teardown still requires explicit approval.


## Native service-state reservation

The internal `StateReservation` component accepts only an original reserved AWS-mode `writers_fenced` action and the canonical default-workspace service backend. Selection checks the one owned ECR resource and pins the current state object's retained version, ETag, raw/parsed hashes, lineage and serial. The reader brackets a current state GET with two matching lock GETs; it supplies the exact backend hash and fresh collection times. Unknown, unversioned, changed or incomplete reads refuse.

Before the lock request, save the original random lock ID and full action binding, then durable intent and dispatched status. Recheck current action/state/lock after that save. The AWS adapter can create only the exact native `.tflock` object with `If-None-Match: *`, encryption, checksum and expected bucket owner; its CLI transport uses one SDK attempt and a fixed regional endpoint. It provides current-object reads, never a historical-version selector or delete operation. Raw objects/request bodies are confined to private temporary directories.

[Terraform's pinned S3 client](https://github.com/hashicorp/terraform/blob/v1.15.8/internal/backend/remote-state/s3/client.go) uses conditional creation for its native lock. The [lock information structure](https://github.com/hashicorp/terraform/blob/v1.15.8/internal/states/statemgr/locker.go) includes ID, operation and path. Our record identifies its own operator component, without claiming a Terraform apply occurred. AWS documents [conditional PUT](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html) and [current-object GET/version selection](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html).

After an uncertain write, restart reads the original journal and lock; it never sends another request, even when the object is absent. A lost persistence acknowledgement invalidates the in-memory controller until the original journal is reloaded. Once held, matching JSON alone is insufficient: replacement version, ETag or byte changes refuse. No timeout clears uncertainty, and no old journal/action is converted.

This reserves only the service state, not every Terraform root or arbitrary cloud API. It depends on cooperating lock-enabled clients and serialized administrators. Already accepted remote requests still need reconciliation. There is deliberately no release or automatic cleanup; holding the lock also blocks a later normal Terraform apply. A separately reviewed handoff must solve that boundary before a removal executor uses it. Never disable native locking to work around the reservation.

[Local and hosted evidence](../evidence/service-deletions/README.md#native-service-state-reservation-verification) distinguishes mocked S3, real local catalog refusal and actual local Terraform against a loopback simulation. No live lock, new permission, SQL fencing receipt, AWS removal or shared teardown is established.

Run the focused controller checks locally with `.venv/bin/python -m pytest tests/test_state_reservation.py -q`. With the disposable local PostgreSQL test dependency running, verify catalog refusal with `.venv/bin/python -m pytest tests/test_delete_execution.py -k state_reservation -q`. These commands do not construct the live AWS adapter. Creating a native lock in AWS is a separate operation requiring a reviewed original action and scoped authorization; the old diagnostic scripts are not a shortcut.


Exact-source hosted verification now passes **1,556 Python / 49 Terraform mock / 6 image checks**, with repository/source/run/job/archive digest and JUnit verified. The push identity job is skipped. [Receipts and manual capture instructions](../evidence/service-deletions/README.md#native-service-state-reservation-verification) keep hosted source verification separate from the local loopback binary check and pending live enforcement. Local/hosted groups overlap; no AWS role assumption or lock creation occurs.


## Share the reservation journal before native lock handoff

The new owner-only catalog store keeps immutable reservation checkpoints under the physical `(bucket, state key)` and a monotonically increasing revision. A transaction locks the current service/deletion action and serializes that backend, then appends only when the expected revision matches. The saved original binding, selection and native lock identity cannot change. Concurrent initial creators and stale controllers cannot replace each other's records.

`open_shared_reservation` wires this compare-and-set save callback into the existing native reservation controller. It loads the original selection and journal on restart; it never imports a file journal or invents a replacement ID. Commit acknowledgement loss poisons the in-memory store/controller until a fresh instance reads the committed record. A dispatched record with an absent native lock remains unresolved and never resends. SQL rechecks the original AWS-mode reserved action and current operation/run, rather than trusting an old Python snapshot.

[PostgreSQL transaction locks](https://www.postgresql.org/docs/current/explicit-locking.html) end with the transaction. The durable row, not an open client connection, retains the dispatch claim. The new table rejects UPDATE, DELETE and TRUNCATE; every runtime profile is denied table and function access. Owners and database administrators remain trusted. No full deletion proof is admitted by writing this journal.

This is a prerequisite for handoff, not the handoff itself. Normal operator Terraform paths and direct clients do not yet share this admission path. The original native reservation still blocks a normal apply. Removing it before acquiring another barrier would create a competition window; there is no unlock, release, expiry or takeover here. [Terraform apply](https://developer.hashicorp.com/terraform/cli/commands/apply) retains native locking; never disable it to get past the reservation.

The additive `catalog_state_reservations` migration is tested only in disposable catalogs. New source requires this exact revision. Keep the retained catalog/runtimes on their current compatible versions until a private backup/listing is verified, every original table/column is compared and compatible runtime images are rebuilt for a reviewed rollout. Do not run a retained upgrade or restart just to reproduce these tests. V1 workflow definitions, activated plans, action histories and earlier private journals remain unchanged.

[Evidence and limits](../evidence/service-deletions/README.md#shared-reservation-journal-verification) separate actual SQL/client-exit checks from generated AWS-mode contract fixtures and mocked S3. Actual physical barriers, other state roots, launcher admission, native handoff and ordered removal/recovery/absence remain ahead of optional work. Final shared teardown still requires explicit approval.


Exact-source hosted verification passes **1,605 Python / 49 Terraform mock / 6 image checks**, with run/repository/source/job/artifact digest/JUnit bindings checked. The publishing-identity job is skipped. [Selected receipts and capture steps](../evidence/service-deletions/README.md#shared-reservation-journal-verification) preserve local/hosted overlap and mocked-AWS limits; no retained schema, runtime or cloud operation is performed.


## Rehearse restoration before retained rollout

The [catalog rollout guide](CATALOG_ROLLOUT.md) and [rehearsal evidence](../evidence/service-deletions/README.md#catalog-restore-and-rollout-preparation) add a read-only original-column/row comparator and actual disposable archive restoration. Seventeen local focused checks preserve 23 tables, 166 columns and eight fixture rows through restore and additive upgrade; prior migration rollback checks overlap. This does not restore retained data, verify compatible worker images or perform a retained rollout. New source still requires the new exact revision; keep existing compatible retained runtimes until the reviewed catalog/image rollout is ready. Normal launcher admission, physical barriers and native lock handoff remain open. Final shared teardown requires explicit approval.


Exact-source hosted verification passes **1,620 Python / 49 Terraform mock / 6 image checks**, with authenticated source/run/artifact bindings. The push publishing-identity job is correctly skipped. Local/hosted cases overlap; no retained restoration, compatible-worker deployment, cloud effect or removal is inferred. [Receipts and capture instructions](../evidence/service-deletions/README.md#catalog-restore-and-rollout-preparation).


## Prepare images without replacing retained workers

The [new image preparation path](CATALOG_ROLLOUT.md#worker-images-prepared-separately) builds cloud/release/delete allowlists into unique local images. Each passes source/import/credential checks and real matching/old/empty revision-marker cases. The original pool-call harness failure remains recorded separately. Retained worker selections and nine running container identities/images/start times remain unchanged. These checks do not start a deletion consumer, validate full restored-schema grants or establish live fencing/handoff/removal. Retained backup/runtime validation and coordinated rollout remain ahead of those operations. Final shared teardown still requires explicit approval.


Exact corrected-source hosted verification passes **1,633 Python / 49 Terraform mock / six application-image checks**. Source/run/artifact bindings are authenticated; push publishing identity is skipped. Actual local worker image/marker probes remain separate evidence and do not start a deletion consumer or admit full runtime compatibility, live barriers, native handoff or removal. [Receipts and capture instructions](../evidence/service-deletions/README.md#worker-image-preparation-verification).


## Retained-data restoration checked before cutover

[Fresh retained backups](../evidence/service-deletions/README.md#retained-catalog-restore-and-compatibility-rehearsal) now restore into two generated copies, preserving original rows, columns, function definitions and ACLs through copy-only migration. Prepared images pass 36 read-only permission/revision checks; saved actual create/release and local synthetic-absence deletion histories replay offline. Only exact owned copies are removed afterward. Original catalogs, image pins, container starts and action histories remain unchanged. Same-server/existing-role restoration is distinct from disaster recovery; polling/activity startup, writer coordination and actual retained schema/runtime cutover remain open. No live deletion barrier or native handoff is admitted. Final shared teardown still requires explicit approval.


Exact-source hosted verification passes **1,650 Python / 49 Terraform mock / six application-image checks** with authenticated artifact/source associations; push identity is skipped. Actual local retained-data restoration, copy-only migrations and saved offline replay remain separately scoped. No retained cutover, physical barrier, native handoff or removal is inferred. [Receipts and pending capture](../evidence/service-deletions/README.md#retained-catalog-restore-and-compatibility-rehearsal).


The [two original retained restore verification captures](../evidence/service-deletions/README.md#original-retained-restore-verification-captures-reviewed) are reviewed and published without edits. They document successful hosted run #56 and 1,650 passed with exact report/workflow bindings and per-image visible-field limits. Thirty-one pairs verify; all twenty-nine earlier originals and records remain unchanged. Separate local retained-data restoration, permission probes and replay are not visibly demonstrated by the images. Retained startup/cutover, physical barriers, native handoff and removal remain open; final shared teardown requires explicit approval.


The [coordinated maintenance controller](../evidence/service-deletions/README.md#coordinated-catalog-maintenance-preparation) is prepared and passes 34 new local checks plus exact-source hosted 1,684/49/6. Retained catalogs and their two active workers remain unchanged pending explicit operator approval for the live local window. No retained deletion worker existed to replace. No activated plan, current action or native journal is converted. Launcher admission, physical barriers, native handoff and actual removal stay open; final shared teardown is separately unapproved.


Both retained catalogs and two actual cloud/release workers now complete the approved schema/runtime window after recorded-state reconciliation. Original rows/objects/history/selectors remain intact; old containers are retained stopped and a separate current selection points at compatible replacements. Four fresh pollers and twelve read-only runtime permission checks pass. Both failed steps stay failed, old-image startup refusal and fixture-scope correction are explicit, and final corrected-source hosted verification passes 1,689/49/6. This starts no deletion workflow, activated action, native reservation, handoff or removal. [Evidence and scope](../evidence/service-deletions/README.md#approved-catalog-window-reconciled). Launcher admission and physical barriers remain next; final shared teardown is separately unapproved.


The [three original catalog-window captures](../evidence/service-deletions/README.md#original-catalog-window-captures-reviewed) now document hosted run #59/1,689 passed and visible replacement container rows. Original filenames/bytes are preserved with exact image/report/workflow or saved full-identity bindings. Thirty-four pairs verify; all thirty-one earlier originals and records remain unchanged. Migration preservation, fresh pollers and permission probes remain separate saved observations. No new activation, launcher admission, physical fencing, handoff or removal is established; final shared teardown remains unapproved.


## Cooperating operator launch admission

The [normal operator apply path](OPERATOR_ADMISSION.md) now commits durable shared intent before process creation. A new reservation insert and a launch admission take the same physical bucket/state-key SQL lock. All native journal statuses block a new launch; any unresolved/failed launch blocks reservation append. The original native lock remains intact and still needs a reviewed continuous-barrier handoff. Other clients, shared roots, credentials and accepted remote effects remain outside this cooperating launcher gate.

Final local focused cases pass 143, corrected conflicts 25 and sequential setup rechecks five; groups overlap and earlier fixture errors stay recorded. Exact-source hosted checks pass 1,785/49/6. New source requires `catalog_operator_launches`; retained catalogs/images stay at `catalog_state_reservations`, verified read-only with original data/objects and nine container identities unchanged. The earlier maintenance approval is consumed; compatible rollout and physical barriers remain ahead of native handoff and actual ordered removal/recovery/absence. No live SQL fencing receipt or AWS exclusion/removal is admitted. [Evidence and manual capture steps](../evidence/service-deletions/README.md#operator-launch-admission-verification). Final shared teardown still requires explicit approval.


The [original admission verification captures](../evidence/service-deletions/README.md#original-operator-admission-captures-reviewed) now document successful run #60 and 1,785 collected/passed tests across two unchanged originals. Thirty-six image/report pairs verify; all thirty-four earlier originals and records stay unchanged. Source/run/job/attempt bindings come from saved metadata because address bars and repository headers are outside both images. Retained adoption, physical barriers, native handoff and removal remain open; final shared teardown remains unapproved.


## Compatible adoption preparation for the launcher gate

Three prepared worker images pass 36 offline conditions and twelve minimal SQL marker cases. Actual fresh retained backups restore and upgrade only in new guarded copies, preserving 24 tables/174 original columns/five and 36 rows plus original objects/ACLs. Sixty read-only runtime checks and three saved histories replay successfully. The initial restrictive-umask image failure stays failed; its guarded correction passes 49 local cases and exact-source hosted 1,804/49/6. [Preparation and limits](../evidence/service-deletions/README.md#operator-admission-compatible-images-and-restore-rehearsal).

The retained schema remains `catalog_state_reservations` with the same two cloud/release workers; no retained delete worker is started. A concrete reviewed adoption controller/window and original writer/canonical-catalog reconciliation remain necessary before the new launcher gate is live. Physical cloud barriers, continuous native-lock handoff and actual ordered removal/recovery/absence retain their existing position before optional scope. The consumed updater is not rerun. Final shared teardown requires separate explicit approval.


The [two original compatibility verification captures](../evidence/service-deletions/README.md#original-compatibility-verification-captures-reviewed) are reviewed and published with filenames/case/bytes unchanged. Complementary views show successful run #62, 1,804 collected/passed tests, an 8m 34s job and 5m 17s Python step. The first includes the private repository header; neither contains an address bar or exact source. Saved run/job/attempt/workflow/JUnit bindings supply fields outside the pixels. Visible 313.63 seconds and JUnit 313.598 seconds remain distinct. Thirty-eight pairs verify, preserving all thirty-six earlier originals and records. Local worker/restore/replay evidence remains separate. No repeat capture, retained rollout, cloud operation or new maintenance approval is established. Final shared teardown remains unapproved.


The [new adoption window preparation](CATALOG_ADOPTION.md) binds current catalogs/workers and original operator records before future normal-launcher adoption. It does not rebind original native journals, migrate activated plans, provide physical cloud fencing or authorize a live lock handoff/removal. Tests and an actual read-only review prepare a separately approved local maintenance decision; retained runtime remains unchanged. Physical barriers and continuous native-lock handoff retain their sequence. Final shared teardown remains unapproved.


The [two original adoption preparation captures](../evidence/service-deletions/README.md#original-adoption-preparation-captures-reviewed) are reviewed and published unchanged. Complementary views show successful run #63 and 1,871 collected/passed tests, with 8m 45s job / 5m 26s Python-step durations. The second shows successful collapsed Terraform/application-image steps in 2m 35s / 9s. Exact source/run/job/attempt bindings come from saved metadata; visible 322.29 seconds and JUnit 322.271 seconds remain distinct. Forty pairs verify, preserving all thirty-eight earlier originals and records. Separate local preparation does not establish retained execution or new maintenance approval. No repeat capture is needed; final shared teardown remains unapproved.
