# Deletion plans, proof and tombstones

A delete request changes intent to absent; it does not prove removal. The dedicated completion protocol now pins a reviewed service ownership plan, records ordered external-action intents, admits separate postcondition evidence and completes one original Temporal run. The actual AWS removal adapter and live deletion observation are still pending. Shared project teardown is a separate, unapproved action.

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
