# One combined writer recovery window

The combined controller is implemented locally. [Thirty-six focused cases and 201 overlapping regression cases pass](../evidence/aws-rebuild/writer-startup/continuation-window-local-check.json); [full source verification](../evidence/aws-rebuild/writer-startup/continuation-window-source-verification.json) and [independent native review](../evidence/aws-rebuild/writer-startup/continuation-window-native-review.json) now pass. This proposal is prepared for one explicit approval. This document grants no execution permission. All previous one-use live windows remain consumed.

## Purpose and preserved state

The original action has a retained four-file incomplete preparation, three failed pre-profile publishing jobs, a Failed unrestarted helper and its acknowledged immutable Secret. The original application remains deployed. The continuation keeps the same SQL action and preserves every failed history; it does not reconstruct missing records or reuse an old credential session.

Run the verified operator from a separate clean code copy. Every selected code input, loaded platform module and supporting controller must match the verified Git source. Runtime data paths are explicit. All 418 active runtime code inputs stay unchanged; no worker restart, active source cutover, image rebuild or registry upload is included.

## Exact intended order

1. Verify the original account/action, both parent locks, all four parent hashes, both holder-creation ancestors, the retained image, current failed helper/Secret versions, installed policy, node readiness, existing access, tools, TLS lifetime and healthy default cache. Verify all three failed publishing jobs and expired grants through the maintained existing-only ancestry reader. Keep the original state and role targets exact.
2. Claim this window exclusively. Delete only the failed helper's configuration Secret, then only that Failed Pod, using exact UID/resource-version preconditions. Preserve original objects privately before dispatch. Unknown replies consume the window and stop; later absence never permits resend.
3. Create one canonical same-image holder successor. After both old names are absent, require a successful non-persistent admission request before the real Pod request. Independently verify its new UID, exact admitted definition, scheduled Pending state, zero starts/restarts and absent required Secret.
4. Prepare the single binding-derived operator child and canonical publishing-delivery child. Recheck and lock all three failed delivery ancestors. The operator's separate one-use claim is saved only during actual initialization; it cannot be erased by losing child files.
5. Temporarily disable credential caching using the prepared fresh request token. This rolls out the shared credential agent. Create one new private fetch secret/holding job, bounded private S3 delivery and one configuration Secret for the verified successor.
6. Collect genuinely fresh resource evidence immediately before configuration and again after Running, using reused SDK connections with no response cache. Charge complete operator assembly, attachment and runner authentication against the same original sixty-second process-age budget. Do not reset or widen any clock.
7. Authenticate the new runner and publisher; collect old/later samples, service-only ECR/state baselines and denial results. Install exactly two role deny policies and one repository deny policy for this service. Record sixteen publisher and two runner-state denial results and the resulting barrier observations.
8. Restore default caching using the separately prepared restoration token only when this window's application is known and verified. Verify the restoration. An uncertain application/restoration stops for reconciliation; it cannot be reported as success or blindly repeated.

## Bounds and consequences

| Effect | Maximum |
| --- | ---: |
| Failed-helper Secret / Pod deletions | One each |
| Same-image replacement Pod / new configuration Secret | One each |
| Canonical operator child initialization | One |
| Shared credential-agent updates | Two: disable, restore |
| Private GitHub fetch secret / holding job | One each |
| Private bootstrap / mailbox objects | One / four |
| Credential samples | Four |
| Service-only role / repository deny installs | Two / one |
| Publisher / runner-state denial results | Sixteen / two |
| SQL proof admissions / application removals | Zero |

The two shared-agent rollouts may briefly interrupt new credential requests. The three deny policies intentionally block further publishing/runner writes for this service. Failure may leave an absent/unready helper, a private job/Secret/object, partial local records or service-only deny policies. Retain those facts for reviewed reconciliation; do not create another location, another job or another claim to bypass the stop.

No new IAM/RBAC grant, admission-policy exception, replacement image, old-account change, SQL proof admission, application removal or shared teardown is included. Final shared teardown still requires separate explicit approval.

## Verification boundary

[Controller source](../evidence/aws-rebuild/writer-startup/preparation-continuation-window.py) uses the existing guarded replacement implementation and writer verification sequence, adding one explicit combined claim, concrete continuation ownership and conditional cache restoration. A narrow existing-only delivery API permits ancestry review before a replacement exists; it creates no child or grant and opens no creation gate.

The focused checks cover stage order, changed approval, consumed/uncertain claims, save failures, every interrupted stage, conditional restoration and invalid ancestry. Initial local drafts miss two fixture imports; their diagnostic reports remain private, and neither draft runs against AWS. The linked local, hosted and native receipts identify their exact source. The prior [continuation implementation](WRITER_PREPARATION_CONTINUATION.md) and [read-only readiness evidence](../evidence/aws-rebuild/writer-startup/preparation-continuation-helper-check.json) remain separate historical checks.

## Prepared for review

Target: the existing `demo-team / release-75070aaa68ca` action in the recreated account. [Prepared bounded scope](../evidence/aws-rebuild/writer-startup/continuation-window-prepared-scope.json).

- Verified controller source: `05f6d2d8636b1aad680d9f1358de483e8a1e01f4`; [hosted run 41876502442](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41876502442).
- Exact scope SHA-256: `fccf895f1cd23bb246f6cf34905f3096d685f2050b8250fc4ee7680aed56d804`.
- Exact controller SHA-256: `98b77e6b8691945c06aaea90372088448fac05702bcffd73e4ea633613095af2`.
- Source checks: **4,211 Python / 49 Terraform / 28 container checks**, original artifact/archive digests, all 427 Git inputs and three critical file hashes verified. Counts overlap local receipts.
- Native readiness: both exact helper deletion requests pass mandatory server dry-runs; three existing-access reviews pass; all three failed publishing ancestors verify; the default credential agent is Active/Ready at generation seven.
- Independent comparison: exact same scope, fifteen unchanged historical files, twenty-five unchanged catalog table sets, all prospective child/claim/delivery paths absent and no approval/execution record.

This review has made no stored cloud change. No approval exists yet. Approval covers only the ordered effects and bounds above; it does not authorize proof admission, application removal or final shared teardown. The execution command repeats the native scope checks and refuses changed state before claiming the window.
