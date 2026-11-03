# Replace only the failed validation helper

Prepared for fresh explicit approval. The previous combined live window is consumed and excluded resource deletion and a replacement Pod. This proposal does not reuse it. The original service removal action remains unchanged.

## Exact proposed window

1. Recheck the verified canonical operator source, original action/journal, current failed Pod and its immutable configuration Secret, existing Node, namespace, ServiceAccount, admission policy/binding and three existing access permissions. All identities, definitions and both deletion resource versions must match the frozen proposal. Retain private native originals before any mutation.
2. Delete only the old configuration Secret first, with its exact UID and resource version. Verify its authenticated native name is absent. The original Pod must still be the exact failed, unrestarted process.
3. Delete only that failed Pod, also with exact UID/resource-version preconditions. Verify absence. Both requests use Orphan propagation; no unsafe store-read override or finalizer bypass is used. Removing the owned Secret first avoids garbage collection changing it between the two checks.
4. Keep the predecessor journal locked and unchanged. Open its one canonical successor journal, then create exactly one same-action, same-name, same-image Pod through the maintained guarded creation client. The new Pod must have a different UID.
5. Verify complete admitted/scheduled definition on the existing Ready main Node, Pending with no process start, and its required configuration Secret absent. Retain the new selection separately, with its Secret journal slot still unprepared. Stop there and independently read back the result.

At most two failed-helper object deletions and one Pod creation are included. No new Secret, holder authentication, writer credential sample, GitHub job/secret, cache rollout, image upload, admission/IAM/RBAC/service-deny policy change, SQL proof, application-resource removal or shared teardown is included. Existing workers are not restarted. Failure may leave the old helper objects partly removed or the successor absent/unready; preserve partial state and stop without replay or automatic cleanup.

## Verification already completed

Runtime source `5a3b232970836e5e68fef636afd8ecc026b98cd5` passes **4,094 Python / 49 Terraform mock / 28 container checks**, including 331 overlapping targeted cases. [Exact-source receipt](../evidence/aws-rebuild/writer-startup/creation-boundary-source-verification.json) verifies the original artifact digest and all 418 archived inputs. [Source-only adoption](../evidence/aws-rebuild/writer-startup/creation-boundary-source-advance.json) preserves eleven runtime evidence files and both original writer histories with no process restart, migration or cloud mutation.

The separate [43-case operational check](../evidence/aws-rebuild/writer-startup/replacement-controller-reviewed-check.json) covers ordered one-shot requests, changed identity/version, unknown replies, partial failures, scoped request filtering and exact permission-review echoes. These are isolated cases, not another hosted-runtime count. The initial 37-case draft receipt belongs to the retained earlier private draft; its hashes intentionally differ from the corrected public controller.

[Actual independent preflight](../evidence/aws-rebuild/writer-startup/replacement-native-preflight.json) matches the frozen scope: the original Pod remains Failed with zero restarts, its immutable Secret remains present, admission policy generation two is unchanged, the existing main Node is Ready and all three exact access reviews pass. All twenty-five catalog row sets and the parent journal hash are unchanged. No approval, execution directory or successor history exists.

Both exact deletion bodies also pass [actual server-side dry-run](../evidence/aws-rebuild/writer-startup/replacement-delete-dry-run.json), returning HTTP 200 with mandatory `dryRun: [All]`. Separate native reads verify both original UIDs, resource versions and definitions unchanged and no deletion timestamp. No persisted deletion or replacement has occurred. Kubernetes documents [DeleteOptions](https://kubernetes.io/docs/reference/kubernetes-api/definitions/delete-options-v1-meta/) and [UID/resource-version preconditions](https://kubernetes.io/docs/reference/kubernetes-api/definitions/preconditions-v1-meta/); these native observations establish acceptance of the exact requests.

The first preparation stops at exact permission-review echo comparison because the server omits only the requested empty core API-group field. [Read-only diagnosis](../evidence/aws-rebuild/writer-startup/replacement-review-serialization.json) verifies HTTP 201/allowed and no other changed attributes. The corrected request omits that empty field while retaining exact namespace/resource/verb/name and response checks. Original stopped preparation, private controller and reports remain separate. One intermediate local test still expected the old explicit empty field; keep its failed report and the final corrected 43-case report.

## Frozen review

- Scope SHA-256: `8f1b47c229df50cc634ea6d1f1efaf509499fb63b993566e4355ec4c5e99158f`
- Operational controller SHA-256: `ecd1f3a1f92e79389bea93332ba6359b2046b08de602783a0fc5ed53e78caa3c`
- [Exact controller](../evidence/aws-rebuild/writer-startup/replace-pending.py) and [isolated cases](../evidence/aws-rebuild/writer-startup/test_replace_pending.py).
- Exact resource identifiers, full source/input records and original configuration snapshots remain private. The canonical child is keyed by the stable predecessor scope; changed review hashes cannot mint another attempt directory.

The new execution approval must bind this scope, these controller bytes and the published review commit. Fresh mismatch refuses before execution claim; a consumed send or partial execution refuses replay. This document is a proposal, not approval or a live result. Final portal captures/video remain deferred, and final shared teardown still requires separate explicit owner approval.
