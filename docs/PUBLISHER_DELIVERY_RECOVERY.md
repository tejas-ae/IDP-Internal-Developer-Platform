# Preserve a failed bootstrap while preparing another attempt

The original publisher job failed before profile publication, credentials or runner startup. Its delivery record and approvals stay consumed. The metadata correction is verified separately; it does not make the original dispatch reusable.

`RecoveredPublisherDelivery` is an explicit internal alternative for this narrow case. It pins and holds the original delivery lock, requires its acknowledged secret/dispatch and a freshly observed terminal failed run at attempt one, and refuses any payload-publication history. The original grant must be structurally valid and expired. Current source and repository checks still apply.

Creation also requires the open original holder-creation journal: the same acknowledged/selected Pod UID, an untouched configuration Secret slot and no operator/acquisition history. A new recovery directory must already exist privately and be empty. The class never clears or relocates the old directory and never falls back automatically from `PublisherDelivery`.

The separate recovery record retains its parent's exact hash and a new nonce. Existing secret, dispatch and conditional profile-publication methods retain their one-shot intent/result rules. A returned run ID equal to the failed parent's ID is saved before rejection, stays unresolved and cannot be resent. Reopening reads history; it reconstructs no held credential object. The parent stays locked and byte-for-byte unchanged throughout.

## Current evidence

The [actual read-only refresh](../evidence/service-deletions/publisher-recovery-readiness.json) verifies the original Pod still scheduled and never started, its required Secret absent, original creation bytes unchanged and all service fences absent. This creates no recovery directory, grant, secret, job or permission.

[Local verification](../evidence/service-deletions/publisher-delivery-recovery-check.json) passes 87 focused cases, including 13 recovery cases. Real private files/locks use simulated GitHub/S3/provider responses. They cover distinct nonce/job publication through the original operator, parent preservation/locking, replay refusal, reused run replies, uncertain/published parents, unexpired grants and original configuration/acquisition progress. An initial integration fixture omits the selected holder's API paths; the corrected isolated transport and final report pass. Earlier overlapping counts are not added.

## Remaining execution work

Wire the explicit recovery into the live controller with the current source, original catalog/action, verified retained-image provenance and fresh native observations. The existing client must still prove actual Pending identity/Secret absence and enforce its original 60-second startup budget. This library does not observe native absence itself or bypass those gates.

Prepare and verify the exact new window before seeking approval. Actual new secret/grant delivery, workflow dispatch, temporary cache rollouts, original holder startup and service denies require that concrete window; the earlier live/cache/diagnostic approvals remain consumed. No real recovery is executed here. No resource removal or shared teardown is included; final shared teardown requires explicit owner approval. Portal screenshots/video remain deferred until implementation is ready.
