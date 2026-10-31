# Preserve a failed bootstrap while preparing another attempt

The original publisher job failed before profile publication, credentials or runner startup. Its delivery record and approvals stay consumed. The metadata correction is verified separately; it does not make the original dispatch reusable.

`RecoveredPublisherDelivery` is an explicit internal alternative for this narrow case. It pins and holds the original delivery lock, requires its acknowledged secret/dispatch and a freshly observed terminal failed run at attempt one, and refuses any payload-publication history. The original grant must be structurally valid and expired. Current source and repository checks still apply.

Creation also requires the open original holder-creation journal: the same acknowledged/selected Pod UID, an untouched configuration Secret slot and no operator/acquisition history. A new recovery directory must already exist privately and be empty. The class never clears or relocates the old directory and never falls back automatically from `PublisherDelivery`.

The separate recovery record retains its parent's exact hash and a new nonce. Existing secret, dispatch and conditional profile-publication methods retain their one-shot intent/result rules. A returned run ID equal to the failed parent's ID is saved before rejection, stays unresolved and cannot be resent. Reopening reads history; it reconstructs no held credential object. The parent stays locked and byte-for-byte unchanged throughout.

## Current evidence

The [actual read-only refresh](../evidence/service-deletions/publisher-recovery-readiness.json) verifies the original Pod still scheduled and never started, its required Secret absent, original creation bytes unchanged and all service fences absent. This creates no recovery directory, grant, secret, job or permission.

[Local verification](../evidence/service-deletions/publisher-delivery-recovery-check.json) passes 87 focused cases, including 13 recovery cases. Real private files/locks use simulated GitHub/S3/provider responses. They cover distinct nonce/job publication through the original operator, parent preservation/locking, replay refusal, reused run replies, uncertain/published parents, unexpired grants and original configuration/acquisition progress. An initial integration fixture omits the selected holder's API paths; the corrected isolated transport and final report pass. Earlier overlapping counts are not added.

[Hosted run 41220151302](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41220151302) passes **3,860 Python / 49 Terraform mock / six application / 22 holder-image checks** at `00b7b2346bcddac3355a35bcad41a1a5cfd7789f`. The [exact-source receipt](../evidence/service-deletions/publisher-delivery-recovery-source-run.json) verifies all 406 archived Git inputs, three changed-file hashes, original reports and artifact digest. The 13 recovery cases overlap the full count. This is offline verification; it creates no live recovery grant, job, holder, policy or deletion.

## Coordinated recovery window prepared for review

The [operational controller](../evidence/service-deletions/publisher-recovery/live-window.py) is now wired. Its [actual read-only preflight](../evidence/service-deletions/publisher-recovery/review.json) passes against the original generation-three action and same scheduled, never-started Pod. Its required Secret remains absent, creation/update histories match, all service fences are absent, and the original operator directory is still private and empty. No recovery directory or new grant exists yet. The parent delivery remains exactly `b4404a088391443ec3cc6c7b3610441c870d0bcfcae4411cdc8faa0557d39a78` with failed run `41169491480`.

The retained image manifest remains `sha256:df0aaf5c22d5f2275fd47247239f6d03141fe13438d151c4ec7d495e317ce3c1`. All 49 image inputs are reviewed: 48 match current bytes, and only `github_holding_job` changes in the remaining module, confirmed by AST comparison. The verified current operator/publisher source is separate from that original runner image. No image rebuild/publication or replacement Pod is proposed; actual paired startup remains unverified.

Fourteen [isolated controller checks](../evidence/service-deletions/publisher-recovery/controller-check.json) pass, including unknown provider replies, consumed-window refusal, private/empty history gates, exact GET targets, parent preservation and conditional cache restoration. The published [test copy](../evidence/service-deletions/publisher-recovery/test_controller.py) also passes with identical case counts. These overlap, and do not prove the complete live matrix or timing. The first preflight rejects treating a public build report as a private journal; the second stops at the delivery client's restricted read interface. Both failed reads remain retained. The corrected preflight pins the report hash and uses two fixed GET targets; no external write occurs.

### Exact proposed changes

| Target | One-window allowance |
| --- | --- |
| Existing credential agent | Two managed updates on the same version: disable caching temporarily, then restore defaults after verification. The fresh baseline is Ready at generation three. These rollouts may briefly interrupt new credential requests. [Exact controller](../evidence/service-deletions/publisher-recovery/cache-window.py). |
| GitHub Actions | One new action-specific fetch secret and one new holding job. Preserve the old secret, failed job and parent journal. Use a separate recovery child with a fresh nonce; never retry an uncertain write. |
| Existing state bucket | One bootstrap profile and four bounded transport objects under action-specific prefixes, separate from Terraform state/lock keys. Keep the existing private TLS/stdio route; add no VPN or public endpoint. |
| Original holder Pod | Create its required immutable configuration Secret once and authenticate its original process within the unchanged 60-second startup budget. No new/replacement Pod or restart. |
| Original service writers | Retain old/later publisher and runner credential samples; run the existing allowed baselines and denial matrices; install the same two service-role denies and one service-repository upload deny described in the [original scope](LIVE_WRITER_WINDOW.md#exact-changes). These intentionally stop new publishing/runner work for this service. |

The controller rechecks current published main, equal local HEAD, all 406 source inputs against hosted source, native identities, parent history and TLS expiry. Documentation-only descendants are allowed. It exclusively claims this new window before writes, reuses the existing empty operator directory without clearing it, and creates only the new recovery child. Failure retains partial state. A verified cache application can be restored only against its matching current native state; an unknown application/restoration is retained for review rather than resent. The full window becomes verified only after restoration succeeds. Original parent bytes are checked even when the window stops.

Scope SHA-256: `784617b8946a4b2ff7c89e87eee0e6a84b6bc355ab18ed7d90cdaf3af18905fe`. Controller SHA-256: `3d96f18765e07d4185dbf3a3f928d22a8eb729bc38fa34d312c49c7108125253`. Fresh cache scope: `243b3cb39bddb8bd4f80476138e4d4edac1822f2bfd3cdcff148d63f858d4273`. These bind the private exact requests and the published review/controller; no approval or execution record exists for this new window. Earlier one-use live/cache/diagnostic approvals remain consumed. One new explicit owner approval must cover the complete proposed window above, including the two cache rollouts and three service-only deny policies.

Proof admission, physical resource removal and shared teardown are excluded. Held credential verification, continuous native lock handoff and ordered service removal/recovery remain unfinished. Final shared teardown still requires explicit owner approval. Portal screenshots/video stay deferred until implementation is ready.
