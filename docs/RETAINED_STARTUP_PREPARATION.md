# Offline startup preparation and retained recovery

The approved `913bfb9` attempt remains stopped and consumed. Its helper and unacknowledged configuration claim stay retained. This change runs no account operation, reuses no old execution lease, renews no deadline and creates no recovery claim. [Observed predecessor and limits](FROZEN_ENTRY_OBSERVED_RESULT.md).

## Remove repeated ancestry work without retaining stale validation

The original validation follows a shared graph: preparation, replacement review and acknowledgment may all reach the same retained parent. Following every route repeatedly expands the work with history depth. `writer_custody_walk.py` coalesces only synchronous read-only custody checks within one graph walk. Each outer check performs **two fresh walks**; a shared owner is validated once per walk. The second walk repeats the original checks and must visit the same graph and produce the same results before return.

The context is private to that call/thread and is cleared on every exit, including failure. Nothing is reused on the next call or across a native observation/send/write. Original file/hash/lock, selection, scope and catalog checks remain in their original methods. A changed file, owner, graph, result, cycle, thread or reversed clock refuses. Each outer review has one fifteen-second monotonic work bound across both walks, plus finite node/depth bounds; the second walk does not reset that clock.

Operator ownership and inventory checks share the same walk when they reach the same predecessor. The configuration handoff uses one guarded journal read to obtain both the creation record and its selected plan. A separate successor reservation still gets its own read. A copied validation context expires when its original walk ends, even on the same thread.

Regressions exercise a seven-level shared graph and seven real temporary creation journals. The latter reduces parent guard evaluations from **255 to 16** and still rejects a changed ancestor, with all original journal bytes preserved. A separate three-route model reduces **3,280 checks to 16**; its virtual timing is a model, not a measured live startup. The original acknowledged-parent test now expects one parent traversal in each of the two fresh walks rather than one total traversal.

## Charge setup to the existing publisher clock

The holding fetcher still uses **120 seconds**. A new preparation deadline uses the start timestamp from the original fully bracketed GitHub holding-step metadata, conservatively preceding fetcher startup. It charges already elapsed step age and both wall/monotonic time. Re-observation returns the same deadline; substituting or resetting it refuses. An ordinary context observation does not gain a new expiry rule unless the preparation path requests that budget.

The acknowledged controller carries that exact deadline into Secret preparation/reservation and empty operator assembly. Expiry before reservation changes no send claim. Expiry during assembly retains the consumed claim/partial history and refuses release. The prepared attachment checks the same deadline while waiting for the selected Pod; the operator path checks it around connection preparation and before bootstrap publication. It does not extend the sixty-second startup, thirty-second handshake, 240-second Kubernetes wait, 900-second session or the publisher's own fetch limit. Native writers remain subject to their original leases and individual one-use send records.

## Prepare recovery from the exact retained prefix

`StoppedPreparationReview` opens **nineteen existing input files and five directory inventories** under readonly custody. It checks the consumed approval/outer/core claims, stopped stage, verified owned cache restoration, acknowledged Pending helper, original claimed/unacknowledged configuration, partial coordinator receipt/lock and failed checked publisher delivery. It validates the actual retained two-file coordinator prefix; it does not fabricate the missing acquisition/probe journals.

The offline intake references original protocol files. Its historical outcome copy is bound to the published predecessor evidence by SHA-256. The actual local review passes without a catalog/account connection or credential read. Dated helper/cache observations remain historical; fresh native proof is still required for any later execution.

The returned plan derives one prospective coordinator, separate configuration reservation and delivery location from the consumed entry, creation record, coordinator claim and delivery digests. A new document, review date or process does not mint another location. Existing prospective progress refuses. All paths remain absent; the plan exposes no sender/reservation method, grants no helper replacement, and reports `execution_ready=false` and `live_retry_authorized=false`.

Native recovery execution wiring, complete new-source verification, current account observations and an exact new owner approval remain gates. The runtime is still on the old verified source; the old frozen entry cannot run this new source or replay its consumed window. No adoption, helper/configuration update, cache/policy change, live retry, proof admission, application removal or teardown occurs in this offline work.

## Verification

The controller and custody suite passed **402 local tests**. A separate focused run on the committed source passed **114 tests**. These groups overlap. Both use temporary journals and simulated providers. They cover changes to retained files and graph structure, clock expiry, reservation and assembly failures, TLS and one-use sends, and the concrete recovery controller and its original custody. The offline audit independently matches 162 retained pins, 418 runtime inputs, nineteen original frozen inputs and 487 original verified source inputs.

The first broad run found two outdated test expectations, one for the controller's new deadline field and one for the number of fresh custody walks. The corrected tests passed. GitHub canceled the earlier hosted run before it produced a complete report. The new source has local verification and still needs complete hosted verification before adoption. [Test and preservation evidence](../evidence/aws-rebuild/writer-startup/retained-startup-offline-verification.json).
