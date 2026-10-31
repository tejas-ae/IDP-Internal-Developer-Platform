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

## Delivery and startup still to complete

This component has no network sender, durable update-attempt record, automatic retry, Secret installation or creation-journal migration. The existing original Kubernetes client continues to refuse arbitrary PATCH requests. Before live use, delivery needs its own original-action one-shot record, exact scoped transport, result preservation before later checks, independent readback and an explicitly reviewed transition for subsequent configuration/startup. A failed or uncertain send must remain consumed.

Recheck actual PATCH permission and current admission match rules separately. The retained Pod policy proposal matches `CREATE`; its original creator/image exception is not evidence about UPDATE enforcement or authority. Do not infer that an update is protected, permitted or blocked from a successful creation check, and do not widen shared policy automatically.

The existing image-publication and Pod-creation approvals are consumed. A new publication/update window requires a concrete reviewed request; this preparation does not invoke one. Fresh later runner credentials within the 900-second holder lifetime also remain unresolved; see [the installed agent cache boundary](RUNNER_CREDENTIAL_CACHE.md). Cached ECR registry-token denial and original profile/session orchestration are still unfinished. Complete the remaining holder capabilities before packaging a replacement image, so another missing command does not require another publication and Pod-image revision.

## Verification and captures

The [local receipt](../evidence/service-deletions/holder-image-revision-check.json) records **3,232 passing units**, including 49 new cases, against real private creation files and simulated cluster observations. All 400 final source inputs match the retained archive. A first broad run stops one existing original policy-source test on catalog freshness; that case passes alone and the unchanged full source then passes. Its precise initial cause remains unclassified. Earlier setup/collection failures remain recorded separately. This is preparation, not an actual Kubernetes update or permission proof; 523 PostgreSQL integrations are excluded locally and hosted verification is separate.

A separate [actual readback](../evidence/service-deletions/holder-image-revision-retained-check.json), observed at `2026-10-31T00:23:36.370780+00:00` (October 30 locally), confirms the original scheduled holder is still Pending and never started, with its required Secret absent. The retained isolated help Pod still records its earlier successful exit on the same Ready node; this read does not rerun it. Eight logical Kubernetes reads and a separate association inventory change no resource. All six implementation hashes match the local final source map. An initial metadata save fails on a misspelled implementation filename; the original script/diagnostic and the corrected successful observation are retained.

[Hosted run #114](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41149536537) passes **3,755 Python / 49 Terraform mock / six application / 22 holder-image checks** at source `c81ca29535fd0e6eada53fd8335559024ea5f119`. The [source receipt](../evidence/service-deletions/holder-image-revision-source-run.json) verifies the original artifact digest, all 400 Git/source inputs, every report input map, six local critical hashes and the actual reader's six implementation hashes. The helper remains operator-only; the offline holder closure remains 38 modules/39 runtime files/49 inputs. Hosted checks publish no image and update no Pod.

No new screenshot is appropriate here: this change has no visible dashboard behavior and the live Pod is unchanged. Final portal screenshots and the actual walkthrough video remain deferred until implementation is ready; the operator should give an explicit capture reminder then. VoiceOver remains pending, and final shared teardown requires explicit owner approval.
