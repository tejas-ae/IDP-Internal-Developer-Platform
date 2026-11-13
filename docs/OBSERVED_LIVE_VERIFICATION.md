# Bounded live writer verification proposal

Status: owner approved publication `e74e8793`; this one-use window is consumed and stopped during the cache-update stage. The historical preparation and scope remain below. No new live retry is approved. This proposal is for `demo-team/release-75070aaa68ca`. Earlier one-use windows are consumed and do not authorize this window.

## Exact binding

- Reviewed scope SHA-256: `59bb8aee107573205c243ea9cd6dec096379bdfa2d8ede2ad19346e583f3b742`.
- Verified implementation: `36cd1dfa5f2f78be485c8647623889beac8ec25e`.
- Controller SHA-256: `8ee8490233907eb045d5584583be41294a1271fed1351426773458d6a05eddcc`.
- Canonical proof directory: `verified-sources/36cd1dfa5f2f78be485c8647623889beac8ec25e`.
- Full verification: 4,782 Python tests, 49 Terraform checks, 28 container checks; all 460 source inputs match. [Receipt](../evidence/aws-rebuild/writer-startup/verified-source-final-source-verification.json).

The complete private `writer-observed-recovery-window/window-review.json` binds original identities, policies, TLS/tool pins, image, historical claims and resource targets. It contains account-specific details and stays private. The hash above binds that complete scope. The publication approving this proposal must contain the exact controller bytes; fresh scope reconstruction and original one-use execution checks still apply.

## Completed preparation

Actual native review selects the canonical proof directly. Both non-persisting Secret/Pod deletion admission checks return 200, with the original objects unchanged. A fresh process reconstructs the same scope and explicitly verifies eleven held preparation locks, six held creation locks, eight retained failed deliveries and all eighty-four historical file hashes. Twenty-five catalog table snapshots and 418 runtime inputs remain unchanged. Cache is default Active/Ready generation seventeen. Approval/execution, new helper/coordinator/delivery and child claim are absent. [Preflight](../evidence/aws-rebuild/writer-startup/verified-source-final-native-preflight.json).

The repeated existing-parent twelve-GET authentication model is 12.338 seconds against the thirty-second handshake limit. It excludes TLS/TokenReview, other setup, future-child cost and variance. Real full startup and effective writer denial are unproven; this window is intended to verify them. [Timing](../evidence/aws-rebuild/writer-startup/verified-source-final-readonly-timing.json). The unchanged request/startup/handshake/release/session bounds are 15/60/30/240/900 seconds. Static preparation and resource binding precede configuration release; the actual native start timestamp is still charged.

## One permitted window, if approved

| Effect | Maximum scope |
| --- | --- |
| Helper replacement | Delete only the reviewed failed helper configuration Secret and Pod; create one same-image replacement Pod and one configuration Secret |
| Local coordinator | Initialize one separate canonical child and one configuration-send reservation; preserve every earlier claim and uncertain send |
| Publisher holding path | One private GitHub fetch secret and one holding workflow dispatch |
| Private S3 delivery | One bootstrap object and four bounded transport objects |
| Credential observations | Four samples using the original holder/role paths |
| Publishing/state checks | Service-only ECR baseline/denial probes, including sixteen publisher denial results, and two read-only runner-state denial results |
| Service-only deny policies | Two existing-role inline deny policies and one existing repository deny policy |
| Credential cache | Temporarily disable caching and restore defaults through two shared-agent rollouts |

Fresh identity, image, ownership, history, catalog and scope checks must still pass before effects. No permission grant, new holder image/repository, SQL proof admission, application resource removal or shared teardown is included. Service-only test image/object writes belong only to the reviewed probes; they do not expand publishing authority.

## Tradeoffs and stop behavior

The two shared-agent rollouts may briefly interrupt new credential requests. The service-only deny policies intentionally block this service's publishing/infrastructure writers. A failed window may leave the helper unready/failed, private secret/transport/job records, a separately claimed coordinator or service-only policies for reviewed reconciliation. All earlier failed histories and the original uncertain send stay intact. No automatic retry or cleanup is authorized. Cache restoration runs conditionally when owned; a restoration failure stops for review.

A successful window records credential/access checks only. It does not admit SQL removal proof, remove the application or tear down shared resources. Those remain separate decisions and work. This document and the read-only preflight are not owner approval.

## Actual consumed result

The exact approved controller passes fresh checks and claims the window once. It deletes only the reviewed failed helper Secret/Pod and creates the same-image successor, independently verified Pending and unstarted with its configuration Secret absent. The local delivery/preparation directories are prepared, but no coordinator inventory or configuration-send claim is initialized.

The one cache-disable request times out awaiting the AWS response. Its original journal therefore retains `send_claimed` without a returned update ID or verified result. The controller stops at `apply_cache`; its conditional restoration correctly refuses to assume the unknown request failed or succeeded. No workflow dispatch, fetch secret, bootstrap/transport object, credential sample, probe or service-only deny is reached.

Independent readback finds the add-on Active and agent Ready at generation eighteen with caching disabled. A separate read-only lookup identifies one successful update in the original request interval whose configuration matches the request. The first lookup failed locally because the read-pool object does not implement a context manager; it made no update request. Its corrected read-only lookup succeeds, and both diagnostics remain private. The application is Healthy/Synced, all three service denies are absent, all eighty-four historical files and twenty-five catalog table snapshots match. The helper remains Pending with no Secret. No SQL proof, application removal or shared teardown occurs. [Actual result](../evidence/aws-rebuild/writer-startup/observed-window-cache-timeout-result.json).

The old response and stopped-window records remain unchanged. A [restoration-only proposal](CACHE_DEFAULT_RESTORATION.md) prepares the remaining default-cache action separately; it does not restart this verification window or recycle its approval.

### Separate restoration completed

The owner later approves only the separately prepared `b710070` restoration. One update restores default caching; fresh-process native readback verifies Active/Ready generation nineteen, the application Healthy/Synced, the pending unstarted helper without a Secret, and all denies absent. Both original journals stay byte-identical. All eighty-four historical files, twenty-five catalog table snapshots and 418 active runtime inputs match. The stopped writer window is not resumed or relabeled successful. [Restoration receipt](../evidence/aws-rebuild/writer-startup/cache-default-restoration-result.json). Both one-use approvals are consumed; no further live retry or teardown is authorized.
