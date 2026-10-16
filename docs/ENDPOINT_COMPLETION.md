# Release evidence and durable workflow completion

An Application write is one deployment boundary. Completion also needs the selected application revision and fresh endpoint responses. The verifier records that evidence and a notification in one database transaction. The notifier wakes the original workflow; only its bound worker can record the final result.

## Opt-in protocol

The operator selects an already applied Application write and one endpoint. The selection is immutable. It registers the same service/generation target consumed by the existing workflow. A separate `endpoint_verifier` database role can observe selected inputs, admit constrained evidence and deliver notifications; it cannot change desired intent, select destinations or complete operations.

The verifier reads the named Application before and after probing the endpoint. Both observations must match its UID, selected spec, write marker and release annotations. Argo must report Synced at the selected full Git commit and Healthy, with no conditions or paused reconciliation. `/health/ready` must name the selected service/generation; `/version` must return its baked source version. A healthy response from another release fails. The database validates consistency with selected inputs; the authorized verifier remains trusted to perform the actual reads. This is not independent network attestation.

The current AWS profile permits non-confidential HTTP on the selected us-east-1 ALB hostname and port 80. It resolves IPv4 answers, rejects any nonglobal address and connects to one validated literal while preserving the original Host header. It does not resolve that hostname again at connection time. The Application API uses its own TLS-authenticated client; its token never belongs on endpoint requests. Environment proxies and redirects are disabled. Responses have byte/time bounds and reject duplicate JSON keys. Public HTTPS, authenticated application requests, IPv6 and other endpoint profiles need separately reviewed implementations.

An explicitly selected `local_fixture` profile permits a literal loopback address and an explicit port. It is allowed only for the local V1 workflow. Synthetic deployment inputs used by the local experiment are not authenticated builds or actual Argo health evidence.

## Commit and recovery boundaries

1. Read Application identity/health, probe both endpoint paths, and reread Application identity/health.
2. PostgreSQL locks the service and operation, rechecks current generation, present intent, running/bound execution and resolved Git/Application writers, then validates the exact proof against immutable selected inputs.
3. Commit the observation and one pending notification together. A failed notification insert rolls back the observation. Each admitted sample has its own ID; repeated fresh verification may add another sample and notification.
4. The notifier describes the exact stored workflow ID/run/namespace and validates its type and memo. It sends `deployment_ready` to that run, then acknowledges the notification. A signal reply means accepted by Temporal, not workflow success. A lost acknowledgement leaves retryable work; duplicate wake-ups carry no endpoint or success assertion.
5. The existing worker asks the catalog for its target. Opted-in targets return a fresh proof ID. The worker consumes that proof, and the completion transaction checks current intent and proof freshness again before enriching the immutable result with source, digest, Git revision, write and observation IDs.

The observation timestamp starts before network verification. The verifier rejects an interval over twelve seconds; admission rejects timestamps over fifteen seconds old or more than two seconds ahead. A proof expires thirty seconds after its start timestamp. The notification query omits already expired samples for running requests. Freshness can expire in transit; the worker checks it again before completion. Refresh the observation instead. Already recorded terminal results remain recoverable after expiry because they represent history, not current health.

A worker that loses its activity reply after result commit returns the same recorded result on retry. It performs no fresh endpoint request for that terminal recovery. A notifier that loses its acknowledgement can recognize the exact closed original run and acknowledge its pending notification without signalling a closed execution. Unknown RPC outcomes remain pending.

The V1 workflow definitions and activity command sequences remain unchanged. Activity implementations and the catalog add this behavior only for opted-in selections. Existing non-opted-in behavior is retained for compatibility; this step does not automatically migrate all accepted requests into the new protocol. Do not change workflow IDs, reset histories or use a new run to bypass uncertainty.

## Prepare and operate

Create the additional private credential with `make configure`. Back up the retained catalog, verify the archive, apply the forward migration and compare retained table row sets before restarting compatible processes. The cloud-worker image must be rebuilt before use with the required catalog revision.

Prepare a private endpoint-selection JSON containing `application_write_id`, `profile` and `endpoint`. The owner selects it:

```sh
.venv/bin/python scripts/endpoint_verifier.py select --operation OPERATION_ID --selection PRIVATE_SELECTION
```

Use `platform_core.application_observer.observer_objects(service_id, account_name)` to prepare a separate ServiceAccount and a namespaced Role with only `get` on the exact Application resource name. The account name must start with `idp-observe-`; automatic token mounting is disabled. Bind only that account. Grant no create, patch, delete, list, Secret, RBAC or AWS permissions. Put its short-lived token and CA in the private connection profile described in [Application delivery](APPLICATION_WRITER.md). The local launcher still shares an operator host; isolated continuous hosting and credential rotation remain open.

Verify the current release, then deliver its durable notification:

```sh
.venv/bin/python scripts/endpoint_verifier.py verify --operation OPERATION_ID --profile PRIVATE_READ_ONLY_PROFILE
.venv/bin/python scripts/endpoint_verifier.py notify
```

`make application-observer-check` checks this boundary on retained EKS using two paused disposable Applications and a separate account/Role/binding. It requests two ten-minute tokens, checks actual permitted/denied requests, observes their overlap, removes the binding and deletes the account, then verifies absence with UID-guarded cleanup. The original report and incomplete journal block a fresh experiment. `make application-observer-review` only reopens that report. This metadata-only check establishes no new workload or AWS completion. Token values, API connection and CA/profile files stay private. Issuing a second token does not invalidate the first; natural expiry and continuous rotation remain separate checks.

The notifier uses the configured local Temporal address/namespace and checks the stored run binding. A failed read or stale request must not create a proof. A pending notification must not be marked delivered after an unknown RPC outcome. Refresh expired observations; never rewrite recorded evidence or desired intent to make completion pass. The operator still supplies verified build/Git/Application/routing preparation; this is not yet a continuously hosted end-to-end control plane.

## Local recovery experiment and capture

`make endpoint-completion-check` uses an isolated catalog, a local HTTP fixture and a private Temporal development server. Build/Git/Application-health inputs are explicitly synthetic. It stops a verifier after proof commit, a notifier after signal acceptance and a worker after result commit, then recovers the same original execution. It retains private histories, checks replay and removes only its owned fixture. Failed reports and incomplete fixture journals block a fresh experiment until reconciled.

`make endpoint-completion-review` reopens the saved report without a new run. After the completed experiment, clear the project Terminal with Command–K, maximize the window, run the review command and use Shift–Command–4. Save the untouched original to `evidence/continuous-delivery/screenshots/endpoint-completion-checks.png` for pixel/privacy review. Include classification, source and original IDs/times, result/recovery boundaries, counts and all limitations. Earlier captures need no repeat.

Actual AWS completion, a subsequent developer release/deletion, continuously hosted publishers, stronger field admission, restoration, actual billing, the narrated video and independent learner exercises remain open. Retain the working environment. Final shared teardown requires explicit owner approval after an inventory and retention/cost review.

References: [Temporal messages](https://github.com/temporalio/documentation/blob/main/docs/develop/python/workflows/message-passing.mdx), [exact workflow handles](https://python.temporal.io/temporalio.client.Client.html), [Kubernetes consistent reads](https://kubernetes.io/docs/reference/using-api/api-concepts/). Checked October 16, 2026.

## Observed local result

Source `a66737aa270f67ab85a65ac828f3401f1c00e8dd`, fixture `dd8597c434fc`, service `9ee9a853-17bd-4d30-8662-9890d593276b`, operation `662b7e7d-1bcb-46c5-9f47-aba510552372`: all 18/18 actual local conditions and 9/9 independent cleanup/history-retention checks pass. The original V1 run `01a14326-ba7d-7678-9a0c-8e96215c3033` recovers observation `de4ce827-8cb0-4eda-b352-978c4c9fdce3` after the three process exits. Its terminal result is unchanged, no HTTP request is made for terminal recovery, replay passes and closed-run notification recovery adds no signal.

Worker restart to workflow result is 12.967269s. Proof-commit checkpoint to final acknowledgement is 13.880261s, including signalling and worker replacement; the whole fixture is 17.412464s. The selected actual history reports verification attempt 2 with a previous heartbeat timeout and a sticky workflow-task schedule-to-start timeout. These are local recovery observations, not AWS deployment speed or a latency objective. Build/Git/Application-health inputs are synthetic throughout.

Local and exact-source hosted suites pass 646 Python tests; hosted Terraform/image checks pass 49/6. The retained forward migration preserves all 15 prior table row sets and adds three empty tables. An exact 111,011-byte private exported-snapshot archive and listing verify; restoration remains untested. [Reports and source bindings](../evidence/continuous-delivery/README.md) retain the original results. No AWS/Kubernetes mutation was part of this fixture. The [owner-supplied original capture](../evidence/continuous-delivery/screenshots/endpoint-completion-checks.png) is visually reviewed and published with unchanged pixels; the later filename correction has matching before/after hashes. It matches source `a66737a`, exact report/fixture/service/operation/run/observation IDs, original UTC bounds, local result and synthetic release identities, both recovery intervals and named boundary, 18/18, success and all four limitations. Wrapped text is complete. [Capture metadata](../evidence/continuous-delivery/captures.json) binds original hash, dimensions, file time, exact report and renderer. File time is not independently verified capture time. Reopened local history adds no new experiment, timing sample, Kubernetes deployment or actual AWS completion. All eight image/report pairs verify; the earlier seven remain unchanged. No repeat is needed.

Exact-source [GitHub run 38855150787](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38855150787) passes 646 Python tests, 49 Terraform mocks and six image conditions. Original run/job/source and artifact archive digests match; the manual identity job is correctly skipped on push. This is CI verification, not a new AWS publication or deployment.

## Observed AWS observer boundary

Source `b654b8a`, fixture `83562cf9162c`: the actual EKS experiment passes 17/17 checks. Both ten-minute tokens read Application UID `d23b0c2a-3bc5-4245-8e61-ad0868a6c63f`. All eight forbidden requests return 403: another Application, Application enumeration, PATCH, dry-run DELETE, Secrets, Roles, dry-run token minting and cluster Nodes. A second token overlaps the first; issuing it does not revoke the first. Deleting the binding denies both, then deleting the account makes both return 401. Independent readback verifies all five owned objects absent and both credentials rejected before their returned expiry; all nine conditions pass.

The measured probe intervals are 0.147552s after confirmed binding removal and 7.026770s after confirmed account deletion. Each starts after the deletion call, absence readback and journal save, then ends after both authenticated GETs return the required status. They exclude deletion/readback time and establish no revocation latency guarantee. Natural expiry and continuous rotation are untested. Two paused Applications never request automated sync and have no finalizer; no workload or endpoint is created. Original source-bound [reports](../evidence/continuous-delivery/README.md) preserve the result and limitations.

The compatible local cloud-worker image is rebuilt at the same source and passes eight isolated checks, including actual cloud activity import, `catalog_endpoint_proof`, non-root identity, committed source manifest, empty credentials/secrets and absent operator module. The previous image evidence remains byte-for-byte unchanged. This container runs without network or credentials; no live workflow is established by that smoke check.

For the next real completion run, bind the original AWS workflow to its selected runner, admit the actual hosted build and pinned Git result, apply the selected Application through its durable writer, then provision this observer for that exact Application. Select its real public endpoint, verify fresh Application/readiness/version evidence, deliver the durable notification and read back the original workflow's proof-bound terminal result. Preserve histories and measurements. Subsequent developer release and deletion still precede optional features. Shared teardown remains subject to explicit owner approval.

References checked October 16, 2026: [named RBAC permissions](https://kubernetes.io/docs/reference/access-authn-authz/rbac/), [ServiceAccount token lifecycle](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/).

Exact-source [GitHub run 38858177106](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38858177106) passes 661 Python cases, 49 Terraform mocks and six application-image conditions. Original run/job/source associations and the artifact archive digest are authenticated. The manual identity job is correctly skipped on push; this run makes no new publisher role-assumption or upload claim.

The [owner-supplied original capture](../evidence/continuous-delivery/screenshots/application-observer-checks.png) is visually reviewed and published unchanged. It matches source `b654b8a`, exact fixture/service/peer/Application UID, original UTC bounds, returned token expiry timestamps, eight 403 results, both post-removal probe intervals, 17/17, success and all four limitations. Wrapped text is complete. [Capture metadata](../evidence/continuous-delivery/captures.json) binds original hash, dimensions, file time, exact report and renderer. File time is not independently verified capture time. Reopened paused metadata history adds no fresh run, timing sample, workload, endpoint or AWS workflow completion. All nine image/report pairs verify; the earlier eight remain unchanged. No repeat is needed.

## Real AWS completion experiment

`make aws-completion-check` composes a fresh isolated catalog and Temporal execution with the scoped EKS repository Job, an actual hosted image publication, persistent build admission, one pinned Git publication, a durable named Application PATCH, public endpoint proof and notification to the original workflow. It checks that the immutable result survives subsequent route withdrawal, then removes only the disposable fixture. Original reports and incomplete writer journals block a new run. Do not reset or rebind an uncertain execution.

Before running it, publish and verify the exact source on main, then build a fresh scoped runner with `.venv/bin/python scripts/terraform_runner_image.py build`. Each new image uses its own selected receipt under `evidence/continuous-delivery/runner-images/`; the original image evidence stays unchanged. Current cloud-worker source inputs must match its private selected image. Runtime profiles and tokens remain private. The runner registry is a disposable prerequisite; remove it with the maintained image cleanup command only after the owned workflow fixture is resolved.

`make aws-completion-review` reopens the result without creating resources or another timing sample. The recorded result and independent cleanup readback are complete below; reopening them does not rerun the experiment. This operator-launched experiment does not establish continuously hosted isolation, a developer release/delete interface, TLS, restored backups, actual billing or independent proficiency. Shared teardown still requires explicit owner approval.

## Recorded AWS create result

Source `362bf89170d95e6e070132ed845043df5e317753`, fixture `6b6ec80d8eee`, service `548aab2a-57f6-4231-b4d5-314f7b4a4fe0`, operation `5af284ce-a13f-4713-a4e4-3aad594acc54` and original run `01a14438-4368-79a4-9670-daed63594e20` establish actual create completion. One hosted publication, run `38887456438`, is admitted; the selected digest/Git/Application write and observation match the original workflow's result. The selected report passes 9/9 grouped checks, with 12/12 AWS and 12/12 public-routing checks. They overlap and must not be summed. [Catalog readback](../evidence/continuous-delivery/aws-completion-catalog-readback.json) passes 7/7; [actual history](../evidence/continuous-delivery/aws-completion-history-readback.json) passes 9/9 with 44 events, one deployment-ready signal and one terminal result. Two scheduled repository activities do not mean two Jobs. V1 definitions remain unchanged and history replay passes.

This is an operator-launched, recovered integration. A worker-name mismatch is corrected on the same server/store/run without resetting or redispatching. A continuation's missing local variable stops after build admission; resuming that checkpoint creates no second upload. Endpoint proof and result complete before target withdrawal; the immutable successful result survives the later actual HTTP 503. The cleanup guard correctly refuses identity removal while its repository exists. Reconciliation removes repositories first, then the original identities/catalog. All failed checkpoints remain distinct. The helper's original unpopulated `application_complete: false` is retained and does not override the authoritative callback/catalog/history evidence.

[Independent cleanup/retention](../evidence/continuous-delivery/aws-completion-cleanup-check.json) passes 46/46. It verifies owned Git/secrets, repositories, scoped identities, Applications/dependents, route/targets/security groups, containers/catalog and backed-up empty state, while checking shared EKS/Argo/registrar/OIDC/key retention. The separate runner registry is also removed, with its own 6/6 receipt. Private histories, SQLite, raw reports and state backups remain. Shared infrastructure continues charging.

The exact raw final report is retained privately with a hash. The published selection removes only three duplicate endpoint fields with explicit pointers/value hashes; status, identities, timings, checks and failure provenance are unchanged. The raw history and private catalog result still contain the complete actual result.

Experiment source `362bf89` has authenticated hosted 690/49/6 evidence. Corrective source `c95f2983ba18b245e88077822578cb8f3ac4c569` fixes the worker name, repository-before-identity callback and future helper projection. [Run 38897022255](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38897022255) verifies that source with 693 Python tests, 49 Terraform mocks and six image checks. The final local targeted suite passes 51 cases; no full-local 693 run or fresh AWS rerun of the correction is claimed. Verification artifacts are authenticated against run, source and archive digest. Docs-only commits have their own heads; before another live experiment verify its exact published head, using a manual Verify run when path filters do not trigger CI.

Acceptance here uses the API database role; browser/login and the HTTP API boundary have separate tests. Developer release/deletion, continuous isolated hosting/rotation, writer field admission, public TLS, restoration, actual bills, video and independent learner reproduction remain open.

## Capture the recorded AWS result

In the project Terminal, maximize the window, clear the previous output with Command–K and run `make aws-completion-review`. Keep the original IDs/UTC bounds, result identities, all named measurement boundaries, 9/9, both 12/12 groups, success and all four limitations visible. Reduce the font slightly if needed. Use Shift–Command–4 and save the untouched selection as `evidence/continuous-delivery/screenshots/aws-completion-checks.png`.

This reopens recorded history; it creates no resources or fresh sample. The renderer belongs to `c95f298`, while the experiment source is `362bf89`; capture metadata must bind each separately. The [owner-supplied original capture](../evidence/continuous-delivery/screenshots/aws-completion-checks.png) is reviewed and published unchanged. Exact fixture/service/operation/original-run IDs, original UTC bounds, all nine result fields, four intervals and the explicit history-audit boundary, retained-run/replay/recovery flags, 9/9, both 12/12 groups, success and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](../evidence/continuous-delivery/captures.json) binds original hash, dimensions, file time and exact report to experiment source `362bf89`, separately from renderer source `c95f298`. File time does not independently establish capture time. This reopens the completed operator-recovered experiment; it adds no new deployment, timing sample or live inventory. All ten image/report pairs verify; the previous nine are unchanged. No repeat is needed.
