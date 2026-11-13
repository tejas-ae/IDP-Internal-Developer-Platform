# Direct-observation recovery controller

The startup-delay library correction passes [full hosted verification](../evidence/aws-rebuild/writer-startup/startup-delay-source-verification.json): 4,689 Python tests, 49 Terraform checks and 28 container checks, with all 456 source inputs matched. The separate controller now also passes [its own hosted verification](../evidence/aws-rebuild/writer-startup/observed-recovery-controller-source-verification.json): 4,724 Python tests, 49 Terraform checks and 28 container checks, with all 460 source inputs matched.

## What changed

The controller preserves all consumed attempts and prepares a separate successor. It opens the latest completed, unused nine-file coordinator as history under eleven existing preparation locks. Its separate canonical child is keyed by the retained prepared claim; no old claim or journal is reset. Existing scope, file identity, schema, empty-progress and nonblocking-lock checks remain. The source pins an eighty-four-file manifest, including the previous sixty-four files and the latest attempt's coordinator, claim, creation, delivery, cache and window records.

Holder reconstruction preserves the unresolved original send and its separate acknowledgment, then the latest normally acknowledged creation. A future helper review must match the latest Failed Pod/Secret and exact retained preparation lineage. Delivery validation recognizes only six exact preparation scopes and preserves eight failed delivery parents. No native state has been freshly reviewed by this implementation.

Before configuration release, the controller assembles the separate operator, static attachment and TLS context and binds original resources. A binding failure cannot release the configuration. After the one-use release, it enters the prepared attachment directly. That attachment observes the pinned Running Pod, charges the native start timestamp and retains both full identity/process checks around its child. There is no extra controller wait/complete collection before attachment. The existing prepared connection factory performs TLS/purpose authentication once, with bounded diagnostics and cleanup.

The original 15-second request, 60-second startup, 30-second handshake, 240-second release wait and 900-second session bounds remain unchanged. The same-image helper and service-only policy boundaries remain; no new permission grant is introduced. Conditional cache restoration remains in the combined controller's finalization path.

## Verification boundary

[Local evidence](../evidence/aws-rebuild/writer-startup/observed-recovery-controller-local.json) records 386 passing targeted cases, a full collection of 4,724 cases and required lint/format checks passing for 367 files. The new source is tested only offline using isolated files, simulated catalog/cloud answers and a real local owned child/TLS path. Existing consumed controllers remain byte-identical. Runtime code, historical records and future actual recovery locations remain unchanged. No approval, execution claim, helper, configuration, GitHub job, policy change, native preflight, SQL proof admission or teardown is created.

A fresh source verification, read-only native scope reconstruction and a concrete bounded proposal must precede any new live retry. The owner's explicit no-live-retry/no-teardown instruction remains in force. Historical connection and guard rejection causes remain unproven; local tests do not establish real cloud latency or live authentication success.


## Read-only lineage stop and offline correction

The first exact-source native preflight stopped at an earlier historical replacement comparison, before a scope, dry-runs or execution were created. Two formatter-wrapped references still started at the new successor, unlike the other historical references. Both now start at the retained prepared view; the fresh-child review alone keeps the new preparation. An added regression explicitly checks all four historical mappings and the distinct fresh mapping.

[Correction evidence](../evidence/aws-rebuild/writer-startup/observed-lineage-local-verification.json): all 39 focused controller/TLS cases and required source checks pass. The earlier 4,724-case hosted proof stays preserved; the correction needs fresh verification in a separate proof directory. The failed review also stays preserved. Native timing review has not completed. Cache baseline was default Active/Ready generation seventeen with no updates. No live retry, helper/configuration/job creation, policy/cache mutation, SQL proof or teardown occurred.


## Hosted fixture freshness failure

Correction run 43111437133 is failed, not verified: 4,725 tests ran with one failure in the retained-history claim test. The case had passed in the preceding source run in 21.283 seconds; this run failed at 30.012 seconds. Its fixture advances catalog time but returns static SQL timestamps. A controlled stale-row reproduction produces a stale observation followed by the same missing-binding guard during cleanup, supporting the fixture-age diagnosis; cleanup obscured the first CI exception.

The fixture now returns current simulated database/guard observation timestamps, matching the real `clock_timestamp()` queries. It does not modify business rows or relax production freshness. All 16 final scoped history/sender cases pass, including stale refusal and changed-intent refusal. [Local evidence](../evidence/aws-rebuild/writer-startup/history-clock-local-verification.json). Production code and time limits stay unchanged. Fresh full hosted verification remains required before the corrected native preflight/timing review. Neither review has started, and no live retry or teardown occurred.


## Corrected source verification

Source `bdd30c7` now passes [its own complete hosted verification](../evidence/aws-rebuild/writer-startup/observed-lineage-source-verification.json): 4,726 Python tests, 49 Terraform checks and 28 container checks, with 460 source inputs matched. The failed run and local correction evidence stay preserved. A fresh read-only native scope/timing review is still required; source success grants no live retry or teardown.


## Inventory stop and timing result

The corrected native review passed its lineage checks, then stopped on a duplicated seven-parent assertion after reconstructing eight selected failed deliveries. The offline correction now checks the exact selected parent/recovery digest sequence and refuses creation authorization; all 46 focused tests pass. [Local inventory evidence](../evidence/aws-rebuild/writer-startup/observed-inventory-local-verification.json).

A read-only timing diagnostic returned the actual eight-parent report unchanged and preserved the original source stop. Its first attempt stopped on an SDK transport read failure before measurement; one fresh read-only attempt completed. Existing-parent GETs take about 8.3–8.5 seconds, and the two authentication context collections model about 100.7 seconds against a thirty-second handshake limit. This is not an exact future-child benchmark, but it blocks proposing a live retry. [Full timing review](STARTUP_VALIDATION_COST.md). No assertion bypass, scope creation, helper/job start, mutation, proof admission or teardown occurred. Full source verification of the inventory correction and further offline performance work remain.

## Explicit verified-source selection

The unconsumed controller now requires an explicit forty-character lowercase commit in `IDP_VERIFIED_SOURCE`. It reads that source's receipts from `IDP_WRITER_LEDGER/verified-sources/<commit>/`. The selected folder and parent must be canonical private owner directories. Receipt source, successful test counts, input inventory and archive digest must match. There is no automatic latest discovery, branch-name selection or fallback to an older proof directory. Existing historical receipts are never replaced.

The verifier binds both receipt-file and input-manifest byte digests into its returned source proof, so changing whitespace in a receipt also changes the reviewed scope. It hashes one literal Git archive for the selected implementation and another for current HEAD when different. Every selected input must match, and non-file, duplicate, missing or foreign archive members refuse. Documentation-only changes outside the selected implementation inputs can pass; changed implementation inputs cannot. Existing extracted-code, imported-module, retained-runtime, auxiliary-controller and holder-image checks remain.

Operating sequence:

1. Collect the successful source run into a new private `verified-sources/<commit>` directory, including reports, archive and checksums. Refuse an existing destination rather than overwrite it.
2. Extract and check that exact source into a fresh verified-code directory; keep runtime/catalog/journals at their original retained root.
3. Set `IDP_VERIFIED_SOURCE` to the receipt's full source commit, alongside the existing ledger, runtime and code coordinates. Missing selection or a missing matching directory stops.
4. Run only the controller's `review` operation for native read-only preflight and non-persisting admission checks. Review grants no live execution authority.
5. Independently reconcile the proposed scope and whole-startup timing before publishing an exact proposal. A future `run` still requires new explicit owner approval and its original one-use claim. No approval is supplied by this integration.

[Offline evidence](../evidence/aws-rebuild/writer-startup/verified-source-selection-local.json) records 69 passing controller/Git/local-TLS cases, including 23 receipt-selection cases. Disposable Git histories test selected-source stability, documentation updates and implementation refusal. [A local Git-only benchmark](../evidence/aws-rebuild/writer-startup/verified-source-batch-cost.json) validates 460 existing verified inputs in about 0.036 seconds with one process, versus 6.083 seconds with 460 per-file processes (three samples each). This is static setup overhead; it does not change or remeasure the 13.116-second authentication model.

Full verification and native preflight of this integration remain pending. All 84 retained file hashes and 418 runtime inputs match. No new scope, helper/job, cache/policy update, proof admission or teardown is created by the offline work. The unrelated edit to the consumed prepared controller remains untouched and excluded from clean testing/publication.

### Fail closed before configuration

The final controller rejects optimized Python through an explicit runtime branch before third-party imports and private configuration. Using an assertion to reject `-O` was insufficient because that same mode removes the assertion and the later approval checks. Tests launch the controller with both `-O` and `-OO` without private environment coordinates and require the fixed rejection before configuration or state creation. Only the unconsumed controller changes; historical controllers remain untouched.

[Final local evidence](../evidence/aws-rebuild/writer-startup/verified-source-runtime-guard-local.json): all 71 controller/Git/local-TLS cases pass, including 25 selection/runtime cases. Full verification of the final bytes follows; an earlier in-progress source-only run is superseded rather than treated as coverage of the added guard. No native review or live operation runs during this correction.

## Final source verified and native review prepared

Source `36cd1df` passes [full hosted verification](../evidence/aws-rebuild/writer-startup/verified-source-final-source-verification.json): 4,782 Python tests, 49 Terraform checks and 28 container checks, matching 460 inputs and 25 source-selection/runtime cases. The superseded source-only run is cancelled, not passed.

The actual controller review selects its canonical receipt directly with `IDP_VERIFIED_SOURCE`; no diagnostic dependency redirects are used. Both DeleteOptions `dryRun: [All]` admission checks return 200. Fresh reads preserve the original Pod/Secret identity, version and definition and show no deletion timestamp. The saved scope is unapproved.

[A separate fresh-process reconstruction](../evidence/aws-rebuild/writer-startup/verified-source-final-native-preflight.json) uses the same verified controller, with additional explicit custody, lock, identity and absence assertions. It is not a separate implementation. All scope fields match; eleven preparation locks and six creation locks refuse competing descriptors; eight failed deliveries remain retained. Cache stays default Active/Ready generation seventeen; all 84 historical file hashes and 25 catalog snapshots match, and 418 runtime inputs remain unchanged. Future helper/coordinator/delivery/claim and approval/execution files remain absent.

[Repeated read-only timing](../evidence/aws-rebuild/writer-startup/verified-source-final-readonly-timing.json) measures the existing-parent twelve-GET model at 12.338 seconds against thirty. It excludes TLS/TokenReview, other setup, future-child overhead and variance. Request/startup/handshake/release/session limits stay 15/60/30/240/900 seconds. Actual full startup and effective writer denial still need live verification.

The [bounded proposal](OBSERVED_LIVE_VERIFICATION.md) names all allowed effects and failure boundaries. It grants no permission by itself; a new explicit owner approval is required before live execution. No helper start/replacement, holding job, configuration, cache/policy update, proof admission, application removal or shared teardown has run.
