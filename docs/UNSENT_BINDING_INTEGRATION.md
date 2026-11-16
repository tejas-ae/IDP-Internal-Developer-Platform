# Connect the unsent reservation and failed delivery

The consumed attempt left two different records: a configuration send that was reserved but never sent, and a publisher delivery whose acknowledged job failed. Recovery keeps both records intact. It does not reopen either sender or reuse the consumed approval.

## Controller path

1. Open the read-only review with the concrete original preparation and Pod custody. Retained files keep their identity and digest checks. Protocol locks already held by those components are pinned without trying to acquire the same exclusive lock twice.
2. Select `RecoveredBindingPublisherDelivery` through `prepare_binding_delivery`. It retains every older delivery ancestor and adds the latest failed branch under its original lock. A fresh read must confirm that job failed on its first attempt with the expected repository, workflow and source.
3. Create the separate canonical delivery journal. Its grant, nonce and job must be new. An old job reply is retained as unresolved and cannot be automatically resent. Keep this concrete delivery open throughout preparation and sending.
4. After the new secret and dispatch are checked, construct sources for that exact holding job. The controller rechecks its live holding metadata and unexpired grant; historical publisher context cannot authorize the new send.
5. Reserve `UnsentBindingSecretReservation` at the path derived from the original reservation digest. Bind it to the original concrete release handoff before first initialization of the retained empty operator directory. Only that preparation, claim, directory identity and bounded journal inventory are accepted.
6. Use the existing configuration validation and one-use send. The frozen configuration body must still match, real runner observations must still be fresh, and ordinary writer effects remain unavailable until release. An uncertain reply consumes only the new send record and stops.

The default `UnsentBindingRecoveryReview.current()` continues to require the historical empty directory and absent claim. The execution adapter's internal check accepts only the original preparation's first claimed initialization while retaining all old file pins. Closing its review or delivery lease invalidates the new capability.

## Compatibility and verification scope

The pinned-image compatibility check accepts only the reviewed CI timeout change from 20 minutes to 45 or 60 minutes. An arbitrary timeout or any additional workflow change is rejected. This affects CI scheduling only; startup, freshness, release and session limits are unchanged.

Tests use simulated GitHub, Kubernetes and storage transports with real local journals and the original controller/release objects. They exercise successful release after an aged source snapshot, lost acknowledgment, wrong reservation path, stale publisher context, foreign recovery objects, changed failed-job metadata, reused job IDs and replay refusal. Every retained parent is checked byte-for-byte afterward. The holding and publication readers share the same authenticated reader identity, as required by bootstrap.

Integration source [`70c7d49`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/70c7d494b43f8f1faf12cfa2da27cd2c69a3f228) passes **219 related clean-snapshot regressions**, including four new controller/delivery cases and four exact workflow-allowance cases. Lint/formatting pass for 378 files, and the auxiliary driver source check passes. The seven committed input hashes match the tested snapshot. A new file-only review verifies all 116 original and eighteen partial-attempt pins under 136 file handles and three directory locks; all successor paths remain absent. [Local evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-integration-local.json).

The prior planner source has [passed full CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43673224987). This integration's own [normal CI passes](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43743861961): 4,947 Python tests, 49 Terraform mock checks and 28 container checks, matching 474 inputs. Its [exact-source receipt](../evidence/aws-rebuild/writer-startup/unsent-binding-integration-source-verification.json) retains the artifact digest and source archive. Initial test assertion and reader-fixture failures remain in the retained reports; the final suite passes without weakening production guards. Passing a simulated test does not establish live credential exclusion.

## Remaining work

The [bounded window driver and fresh read-only intake](UNSENT_BINDING_WINDOW.md) are prepared separately. Full driver-source verification and its source-matched native review now pass; a concrete scope is published unapproved. Preserve the old consumed launcher, approval, reservation and failed job. A new explicit owner approval must precede any live retry. SQL proof admission, application removal and shared teardown remain outside this work. Portal captures remain deferred until final verification.
