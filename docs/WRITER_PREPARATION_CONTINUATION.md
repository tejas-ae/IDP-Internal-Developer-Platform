# Continue after an incomplete writer preparation

The local continuation implementation passes [222 focused tests](../evidence/aws-rebuild/writer-startup/preparation-continuation-local-check.json), including thirty new continuation cases and fifty-one pooled-resource cases. External replies are simulated; the startup cases use actual local TLS. [Hosted source verification](../evidence/aws-rebuild/writer-startup/preparation-continuation-source-verification.json) passes 4,175 Python cases, 49 Terraform mocks and 28 container checks, with all 423 source inputs and original artifact/archive digests verified. The local and hosted counts overlap; a fresh native execution proposal remains separate. No recovery has run against the retained environment.

## Keep the failed preparation intact

The original directory has two locks and two prepared fence journals. Its publisher has no steps, its runner has no dispatched policy, and acquisition initialization never completed. Keep every byte, filename and failed history. A new coordinator must not fill missing old records or claim to restore a previous authenticated session.

The continuation holds both original locks for its entire lifetime. It rechecks the exact inventory, hashes, private permissions, original action/catalog binding and directory/file identities. Initial creation also uses maintained fence readers to check fresh native role, repository, state-version and association facts, with unowned writer fences absent. The earlier read-only report remains an observation; it cannot replace this concrete capability.

## One child and one persistent claim

Both locations derive only from the original action binding:

```text
.local/cloud/writer-action-continuations/<original-binding-checksum>/
.local/cloud/writer-action-continuations/<original-binding-checksum>.claim.json
```

Opening the capability is read-only. Orchestration must separately authorize and prepare the empty private child directory. Initialization exclusively creates and synchronizes the sibling claim before any child lock or journal. The claim binds the original four hashes, capability scope and child directory identity. Its separate location means losing the child cannot make the action look unused.

The child receives a private preparation receipt and genuinely new coordinator journals. Another review hash, source commit, nonce or clock cannot derive another retry location. A claim or receipt write with an uncertain result remains consumed; no create fallback repairs or clears it. Normal calls without the concrete capability keep refusing the original incomplete inventory.

## Separate creation from continued observation

`OriginalWriterOperator` accepts the capability only for its exact derived child and matching original components/targets. The receipt joins the strict child inventory and stays pinned while open. Parent locks and file identities remain checked after legitimate child progress.

Holder replacement and recovered publisher delivery accept the same capability through explicit optional arguments. Their creation checks require the child to remain unclaimed and empty. Continued reads and ownership checks remain valid after initialization; grant installation, another dispatch or another holder creation refuse at that point.

An existing-only holder review preserves historical custody without opening new creation gates. A continuation opened with `create=False` validates an existing claim and complete child history; it cannot recreate missing files, create another coordinator or restore held credential objects. Existing child-owned fences are checked through the normal coordinator history rather than being mistaken for permission to start another attempt.

## What the checks establish

Tests cover busy/replaced locks, changed parent bytes or authority, foreign/missing/extra receipt fields, changed scope, corrupt/lost claims, partial durable writes, changed directory identity, repeated creation and strict existing-only behavior. Canonical comparisons distinguish boolean values from integers and ignore only documented observation clocks, preserving policy fields with similar names. The original parent bytes stay identical through success and failure.

Complete startup tests charge pooled resource selection, all constructor snapshot pairs and local TLS authentication against the same already-running sixty-second budget. Slow reads expire; no timer is reset. These cases establish local behavior, not actual EKS authentication or future latency guarantees.

## Native execution still requires a fresh reviewed window

The [actual concrete-capability review](../evidence/aws-rebuild/writer-startup/preparation-continuation-native-check.json) now passes against the retained action: thirty-three fresh reads, both original locks held, unchanged four files and twenty-five catalog table sets, and no child or claim. All 423 clean candidate inputs match the committed source; all 418 active runtime inputs and thirteen unrelated/private-state inputs remain unchanged.

A separate [failed-helper review](../evidence/aws-rebuild/writer-startup/preparation-continuation-helper-check.json) verifies historical creation custody, the same retained image, the Failed unrestarted helper and immutable configuration, existing policy generation two, three allowed access questions, default Active/Ready cache generation seven and valid TLS lifetime. Both exact conditional DeleteOptions pass mandatory `dryRun=All`; independent reads confirm the original UID, resource version and definition remain unchanged. No replacement is created. The retained name already exists, so this review does not claim a successful replacement Pod admission request.

These are read-only readiness observations. A [separate cache proposal](../evidence/aws-rebuild/writer-startup/preparation-continuation-cache-check.json) now prepares two fresh request tokens; its frozen check-only driver verifies the same default Ready agent and both SDK request shapes without updates. Only the proposal-folder constant differs from the retained driver. The [combined execution controller and independently reviewed exact scope](CONTINUATION_RECOVERY_WINDOW.md#prepared-for-review) are now prepared for one explicit approval. Its scope must separately include removal of only the failed helper Secret/Pod, one same-image successor, one child initialization, one holding job/configuration Secret, bounded private delivery, four credential samples, service-only baselines/denials and exactly three deny policies. It excludes SQL proof admission, application removal and shared teardown.

The retained Failed Pod and immutable Secret still need fresh captures and exact conditional helper replacement. A future proposal must bind a separately observed same-image successor, all failed grants/jobs, verified source adoption, two new cache request tokens and fresh publisher delivery to this same original SQL action. New source verification does not itself deploy the code or authorize any of those effects.

No actual child/claim, helper replacement, additional holding job, cache rollout, deny policy, SQL proof admission, application removal or shared teardown has run under this implementation. Full hosted checks and independent native comparison now pass for the separate combined controller. Its exact frozen scope is linked above; no native execution approval has been received.
