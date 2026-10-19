# Verify the credentials used by a writer probe

A policy readback shows the document installed. An access-denial test must also use the intended credentials, a valid request and the original resource. An expired token, unrelated role, missing upload or malformed manifest cannot establish that the intended operation is blocked.

## Implemented session boundary

`WriterSession` holds one copy of temporary credentials in memory. It checks the selected service/account, publisher or runner role name/ARN and original RoleId. Its only built-in AWS call is regional STS `GetCallerIdentity`, with fixed endpoint and no retry. The returned account, assumed-role ARN, RoleId and session name must agree. A same-named replacement role refuses.

The private environment removes inherited AWS profiles, alternate credential files, web-identity/container providers and endpoint overrides. It uses the frozen credentials, so an automatic provider refresh cannot turn the old-session check into a new-session check. Replacing caller input dictionaries or an environment copy does not change the held session. Object representation and returned metadata exclude raw credentials and principal identifiers. The private environment contains credentials and must never be logged.

Keep at least thirty seconds of credential lifetime at every check, validate before and after each eventual probe and retain the issuer's actual expiry. This is a conservative lifetime reserve, separate from the existing thirty-second observation-freshness limit. A slow identity read, reversed clock or expiry during collection refuses. The helper does not guess a runner's session duration from its role configuration. Two metadata observations must have the same session fingerprint; old and fresh credential snapshots must have different fingerprints.

The issuer and original role selection remain trusted operator inputs. This helper does not authenticate an uploaded credential bundle or prove how credentials were issued. It does not call ECR, modify policies, start a workflow, admit SQL proof or establish denial/accepted-request closure. Its observation deliberately keeps `permission_denial_verified` false. A successful identity call is not proof of write access: AWS allows [GetCallerIdentity even when explicitly denied](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html).

## Issuer collectors implemented for the reviewed driver

`scripts/writer_probe_credentials.py` connects both issuer paths to `WriterSession`. There is no command-line entrypoint, holding workflow, admitted probe Pod or retained rollout in this addition. A trusted driver must supply the original role/Pod selection and a durable one-shot `begin` callback. That callback records the exact acquisition scope under the original catalog action, refuses replay and acknowledges the assigned acquisition ID before the issuer request. An uncertain acquisition stays unresolved; it must not be retried automatically. This seam is not an uploaded authorization boolean or a complete durable driver.

The publisher collector reuses the existing signed GitHub verification and regional web-identity exchange. It checks the reviewed source/run/attempt and fixed future `.github/workflows/writer-probes.yml` identity, requests a unique planned session name and validates that exact returned session against the original RoleId. The holding profile is deliberately not installed yet; existing verification/publication workflows and role trust remain unchanged.

The runner collector reads only the fixed kubelet-injected token path, including ordinary projected-volume symlinks, and contacts only `http://169.254.170.23/v1/credentials`. It refuses another endpoint/path, an unexpected Kubernetes API token, redirects, unavailable/oversized/malformed responses and wrong role/account data. It checks projected-token issuer, audience, subject, time and exact namespace/service-account/Pod UIDs against the supplied original selection. These local token checks are consistency checks, not local signature authentication: the selected EKS agent/EKS Auth path authenticates the token. The trusted driver must separately observe the original association and admitted Pod; the helper cannot prove their current state from local claims alone. See [the container provider contract](https://docs.aws.amazon.com/sdkref/latest/guide/feature-container-credentials.html).

For a later sample, pass the actual held `WriterSession` object as `previous`; a saved fingerprint or uploaded receipt is refused. The old session is rechecked before and after collection, both roles must agree, and a cached identical credential identity refuses. Session binding version two hashes the role, user/session identity and access-key ID; expiry formatting or changed expiry metadata cannot make the same key fresh. Actual expiry is still checked independently. No historical receipt is converted. Distinct credentials alone do not prove issuance after the barrier; that field remains false until the driver observes the required issuance timing.

Both collectors keep credentials/tokens in memory and return bounded metadata. They never write an image, change a policy, admit a catalog proof, deploy a workload or classify permission denial. The operator coordinator below implements the durable callback and original-action sequencing; live holding contexts and their authenticated connection remain open.

## Durable original-action collection coordinator

`platform_core.writer_acquisition.WriterAcquisitions` connects the existing collectors, `ActionPublicationFence` and `RunnerFence` in trusted operator code. Both controllers must select the same original AWS-mode `writers_fenced` action and canonical-catalog guard. Current controller reads recheck role/repository ownership, original state and the selected Pod Identity association. A trusted `context_reader(kind)` must separately return a fresh observation of the exact selected holding run or admitted Pod. Its implementation is still required; saved JSON or a caller's approval flag cannot substitute for it.

Select one retained private directory for that action. Creation is explicit and exclusive; restart opens the existing journal. The directory must be owned by the operator with mode 0700, and its regular single-link files use mode 0600. A nonblocking file lock serializes cooperating processes using this same directory. Atomic replacement, file/directory sync and readback finish before the callback acknowledges a credential request. This is local serialization, not a distributed lease or protection against an administrator replacing the directory or deleting its history. The live connection must keep the journal on retained operator storage, not an ephemeral hosted-runner disk.

The journal has four one-shot slots. Each saves exact original-action/role/context intent before issuer I/O, then only bounded session identity/expiry metadata after verified collection. Raw tokens, credential keys and private environments stay in memory. Any saved dispatch with no observed result blocks all later acquisitions. A timeout or lost persistence acknowledgement poisons the instance; reopening the original journal never resends that slot. There is no reset, takeover, legacy import or automatic uncertainty-clearing operation.

| Sample | Required original policy observations |
| --- | --- |
| Old publisher and old runner | No installed barrier and no dispatched publisher step; runner still prepared |
| Later publisher | Original identity barrier durably observed; repository and runner barriers still absent |
| Later runner | Both original publisher barriers and the original runner barrier durably observed |

`collect(kind, sample, acquire)` supplies the maintained collector with its durable `begin` callback and the actual held old session object. The callback must run exactly once. The coordinator checks the returned acquisition/intent/session binding, rechecks the original scope, and enforces the thirty-second total observation window and lifetime reserve through the final save/read. Restart loses the old objects; a journal fingerprint cannot reconstruct them. A cached runner response refuses. Later publisher collection stays before the repository barrier so the two policy tests can remain distinct. Policy readback and a different credential key still establish neither effective denial nor post-barrier issuance timing.

This is an in-process integration seam, verified with real local files, component controllers, generated RSA signatures and simulated remote transports. A GitHub job, an EKS Pod and the operator are separate processes. Their authenticated bridge, concrete current-run/admitted-Pod readers and holding contexts remain unconnected; no holding workflow or Pod is installed. Credentials must remain in their issuing context across the barrier. No new CLI, workflow dispatch, retained rollout, IAM change, ECR probe, catalog mutation or SQL proof is enabled by this addition.

## Preserve the actual trust paths

| Credential set | Trusted source and binding | What must stay in memory |
| --- | --- | --- |
| Existing publisher | Verified signed GitHub OIDC for the selected repository IDs, main branch, exact source/workflow/run/attempt; existing regional web-identity exchange into the original publisher role | Same credentials, expiry and registry token acquired before fencing |
| Fresh publisher | A new verified exchange after the identity barrier; same original RoleId, distinct credential snapshot | New credentials and independently checked expiry |
| Existing runner | Original namespace/service account and selected EKS Pod Identity association; admitted probe context, original role and agent response | A frozen agent response obtained before fencing, not a provider that silently refreshes |
| Fresh runner | A separately observed agent issuance after fencing, same original role/association | New credential snapshot; a cached identical response is not a fresh-session result |
| Operator control | Original explicitly selected operator principal and current authority | Separate credentials; never substitute them for either service role |

The runner uses the [EKS container credential provider](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-how-it-works.html). Do not add operator `AssumeRole` trust, replace it with IRSA or broaden either role to simplify testing. No dedicated holding GitHub job or admitted runner probe Pod is connected yet. Do not dispatch the normal publishing workflow as a substitute: it publishes application images.

## Prepare valid requests before live execution

| Operation | Required valid request and observation | Unexpected success |
| --- | --- | --- |
| ECR InitiateLayerUpload | Exact original registry/repository incarnation, baseline authorization and fresh old/new identity/lifetime checks | Save returned upload ID privately and stop; do not retry |
| ECR UploadLayerPart | Original server-issued upload ID for that repository, genuine retained payload and accepted byte/part range | Preserve response and uploaded bytes; no automatic cleanup |
| ECR CompleteLayerUpload | Separate still-open original upload with all expected bytes already staged and the matching digest | Preserve the new layer identity and reconcile it |
| ECR PutImage | Valid manifest referencing existing approved blobs, exact media type and a preselected unused immutable probe tag | Preserve returned image/tag/digest and stop; never overwrite a working tag |
| Existing registry token | Token acquired before the fence, exact original registry, valid registry protocol request and checked token lifetime | Preserve accepted request and reconcile; a SigV4 denial is a separate result |
| Runner S3 read | Exact selected current state key, prior allowed read, original role and fresh old/new session checks | Preserve the result privately; no raw state in public evidence |

Use AWS's actual [layer part](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_UploadLayerPart.html), [completion](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_CompleteLayerUpload.html) and [manifest](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_PutImage.html) contracts. Random upload IDs, nonexistent digests, malformed manifests, expired credentials, tag conflicts and timeouts are refusals or uncertainty, not successful denial observations. Preparing valid upload fixtures itself writes to ECR and requires a concrete reviewed scope. A successful complete operation consumes its upload; retain a separate prepared upload for the later completion test.

Keep publisher identity denial separate from repository denial. After the identity barrier, check the same unexpired publisher credentials while the operator control still succeeds. After the repository barrier, check the independently authorized operator control. One failed InitiateLayerUpload request does not establish all four actions or cached registry-token behavior.

Never write, delete or unlock the live Terraform state or `.tflock` merely as a permission probe. Runner read denial is narrower than proof of every write capability. Conditional failures and a terminal Pod do not establish complete accepted-request reconciliation. Any state-write test needs a separately reviewed safe method and original native-lock exclusion; no such test is implemented here.

## Connect the original action, then reconcile accepted work

The later executor must use the original AWS-mode reserved `writers_fenced` action, explicit canonical `DeleteGuardCatalog` and existing `ActionPublicationFence`/`RunnerFence`/`WriterBarriers`. Preserve original child journals. Before a potentially accepted probe write, durably record its exact scope; after a lost reply, read back the original outcome rather than resending it. Current session metadata is not a catalog admission receipt and cannot convert a synthetic action into AWS evidence.

Reconcile original publication attempts, runner Jobs/Pods, conditional Git/Application requests and any known accepted upload/state actions against their original identities. Terminal jobs and matching inventory alone do not settle unknown accepted cloud requests or establish continuous Terraform exclusion. Live trusted issuer observation, executable valid-request orchestration and this accepted-work reconciliation remain open before native handoff and ordered service removal/recovery/absence. No current service or shared resource is removed by this addition. Final shared teardown still requires explicit owner approval.

## Capture verification after it passes

Open **GitHub → Actions → the successful verification for “Keep writer credential requests tied to their action” → Tests and container**. Capture the run title/number and collected-test line, then the final passed summary if it is outside the first view. Include the workflow/job result; use unchanged original filenames and save under `evidence/service-deletions/screenshots/`. Avoid account details, raw credentials and private terminal output. Wait for review before publication. No new AWS screenshot, credential issuance or CloudWatch query is needed for these local/source checks.
