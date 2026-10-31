# Review the retained holder's image update

The existing holder has a durable creation acknowledgement and a scheduled Pod selection. Its image predates the runner state-read command. Recreating the Pod or rewriting its creation record would discard the original identity or obscure a consumed request. `HolderImageRevision` instead prepares an image-only update to that same Pod, entirely in memory.

## What the proposal checks

- The original creation journal is open, its Pod acknowledgement matches the selected UID, and its Secret slot is still unprepared.
- A trusted operator observation confirms the required Secret is absent. Passing `None` represents that observation; this helper does not perform or authenticate a Kubernetes read.
- Full Namespace, ServiceAccount and Pod observations match the original selection. The Pod is scheduled, Pending and never started, including container history checks.
- Both image references use different immutable digests in the same original-action ECR repository in `us-east-1` and the same account. This validates scope, not image provenance: independently verified source, container and publication receipts are still required.

The proposal renders exactly four JSON Patch operations: test the original UID, test the observed resource version, test the old image, and replace only the image. A fresh pre-send observation must still match the original selection and resource version. The version test lets Kubernetes reject an intervening object change, including a change that was later reversed. Resource versions are opaque strings, not numbers to compare or increment locally.

## What a later observation can establish

`inspect_updated` accepts the expected new complete definition only with the same Pod UID, Namespace, ServiceAccount, issuer and assigned node. It requires a different resource version, a still-scheduled never-started Pod and a freshly observed absent Secret. Waiting-status details may change; authority and specification may not. The old creation record and old selected plan remain unchanged.

The returned selection describes the checked observation. It deliberately reports `update_delivery_verified:false` and `startup_authorized:false`. An observation alone cannot establish that a particular request caused the change, resolve a lost response, or permit the next write.

## Recorded delivery

`HolderImageUpdateJournal` adds a separate private `update.json` under the canonical original-action directory. It reuses the open creation journal's process lock and mutex; another action/process cannot substitute a replacement creation history. Directory/file ownership, mode, link, inode, inventory and content checks reject changed local records. The original Pod/Secret creation bytes remain untouched.

The journal retains the exact proposal, dispatched intent, claimed send, bounded returned result and independent observation as distinct facts. Dispatched intent is saved before transport; the sole send is claimed before fresh authentication or network I/O. A lost response remains uncertain even if a later Pod has the expected image. A consumed intent cannot be dispatched again, and a claimed send cannot be claimed again.

`OriginalKubernetesClient.update_holder_image()` provides the fixed transport path. It reads the original Namespace, ServiceAccount, Pod and required-Secret absence before dispatch; the old resource version must still match. Only the exact journaled JSON Patch on the exact original Pod is allowed. Arbitrary PATCH, sibling names, foreign origins, selectors, caller authentication overrides and automatic retries remain refused. The existing frozen original identity, pinned CLI/kubeconfig, regional token checks and TLS validation remain in force. This path is separate from the timed startup client and cannot be configured with its startup budget.

The transport filters and durably saves a returned body hash, HTTP status, bounded Pod pin/version and never-started result before later catalog/deadline checks. It saves incomplete bounded response custody when body reading fails or exceeds its time/size limit; that record cannot acknowledge delivery. Raw replies, credentials and diagnostic strings are not written to the update journal. A complete reply must describe the expected same Pod, changed version and never-started state. A Running Pod in the reply is insufficient even if a subsequent read is Pending.

Fresh independent reads then recheck the expected complete definition, original identities/node, scheduled never-started status and absent Secret. Matching acknowledged delivery can set `update_delivery_verified:true`; `startup_authorized` remains false. Readback need not retain the response's resource version because status updates can change it; both versions must differ from the original, and complete definition pins must match. These observations do not establish uninterrupted exclusion of other administrators.

The [delivery receipt](../evidence/service-deletions/holder-image-update-check.json) records **3,272 passing units**, including 40 new cases: 25 journal cases and 15 additions to the 72-case HTTPS group. The overlapping Pod/journal group passes 141. All 402 final inputs are retained. An initial symlink test correctly refuses the file through `O_NOFOLLOW` but gets `OSError` instead of the expected rejection; explicit private-file validation now refuses before opening. Intermediate reports and their scope remain distinct from the final source. Real loopback HTTPS, private files and fixture authentication processes use simulated external services. This is not an actual EKS image update, image publication, permission/admission approval or startup.

[Hosted run #115](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41153059499) passes **3,795 Python / 49 Terraform mock / six application / 22 holder-image checks** at source `e0c31db682a1d2d94ac102c031b7c20e9725ead6`. Its [source receipt](../evidence/service-deletions/holder-image-update-source-run.json) verifies the original artifact digest, all 402 archived Git inputs, nine critical implementation/test hashes and every original report input map. The operator-only changes leave the offline holder import closure at 38 modules/39 files/49 inputs; no registry upload or actual update is performed by hosted checks.

## Remaining live boundary

An explicitly reviewed transition for the new selection and subsequent configuration/startup remains unfinished. The original creation plan is deliberately unchanged; do not overwrite its image or use its old selected definition to configure a revised holder. Serialize administrative changes during any eventual live window: an absent Secret is a startup dependency, not protection against another authorized writer.

Recheck actual PATCH permission and current admission match rules separately. The retained Pod policy proposal matches `CREATE`; its original creator/image exception is not evidence about UPDATE enforcement or authority. Do not infer that an update is protected, permitted or blocked from a successful creation check, and do not widen shared policy automatically.

The existing image-publication and Pod-creation approvals are consumed. A new publication/update window requires a concrete reviewed request; these local tests do not invoke one. Fresh later runner credentials within the 900-second holder lifetime also remain unresolved; see [the installed agent cache boundary](RUNNER_CREDENTIAL_CACHE.md). Cached ECR registry-token denial and original profile/session orchestration are still unfinished. Complete the remaining holder capabilities before packaging a replacement image, so another missing command does not require another publication and Pod-image revision.

## Verification and captures

The [local receipt](../evidence/service-deletions/holder-image-revision-check.json) records **3,232 passing units**, including 49 new cases, against real private creation files and simulated cluster observations. All 400 final source inputs match the retained archive. A first broad run stops one existing original policy-source test on catalog freshness; that case passes alone and the unchanged full source then passes. Its precise initial cause remains unclassified. Earlier setup/collection failures remain recorded separately. This is preparation, not an actual Kubernetes update or permission proof; 523 PostgreSQL integrations are excluded locally and hosted verification is separate.

A separate [actual readback](../evidence/service-deletions/holder-image-revision-retained-check.json), observed at `2026-10-31T00:23:36.370780+00:00` (October 30 locally), confirms the original scheduled holder is still Pending and never started, with its required Secret absent. The retained isolated help Pod still records its earlier successful exit on the same Ready node; this read does not rerun it. Eight logical Kubernetes reads and a separate association inventory change no resource. All six implementation hashes match the local final source map. An initial metadata save fails on a misspelled implementation filename; the original script/diagnostic and the corrected successful observation are retained.

[Hosted run #114](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41149536537) passes **3,755 Python / 49 Terraform mock / six application / 22 holder-image checks** at source `c81ca29535fd0e6eada53fd8335559024ea5f119`. The [source receipt](../evidence/service-deletions/holder-image-revision-source-run.json) verifies the original artifact digest, all 400 Git/source inputs, every report input map, six local critical hashes and the actual reader's six implementation hashes. The helper remains operator-only; the offline holder closure remains 38 modules/39 runtime files/49 inputs. Hosted checks publish no image and update no Pod.

No new screenshot is appropriate here: this change has no visible dashboard behavior and the live Pod is unchanged. Final portal screenshots and the actual walkthrough video remain deferred until implementation is ready; the operator should give an explicit capture reminder then. VoiceOver remains pending, and final shared teardown requires explicit owner approval.
