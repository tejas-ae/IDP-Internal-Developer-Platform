# One bounded acknowledged-recovery window

`AcknowledgedExecutionAdapter` connects the separate recovery preparation to a one-use review/approval/entry/execution boundary. Native operations are supplied by trusted, verified Python code through `AcknowledgedWindowHooks`. The subsequent [working-account factory is wired and tested offline](WORKING_ACCOUNT_HOOKS.md); actual account frame assembly, fresh review and a live entry point remain separate. No actual window is prepared or started, and no existing approval is reused.

## Fixed parents and separate records

The adapter requires the original concrete preparation. Claim, reservation and delivery digests must match its locked recovery context's actual pins; matching a caller-provided hash or recomputed path alone is insufficient. The coordinator, delivery and execution paths are derived from those original parents. A changed observation or a new review cannot select a different execution location for the same parents.

The private review lives under `writer-acknowledged-binding-reviews/<parents>/<scope>`. It records the exact code, preparation, native review details and fixed bounds. Writing it grants no permission, performs no native preflight and creates no execution claim. Approval must be a separate private file with the exact scope/controller digest, published commit and literal owner-approval flag. Missing, foreign, integer-shaped or already consumed authority stops before hooks.

The exclusive `launch-entry.json` consumes one launcher entry before source/publication checks and native preflight. Failure leaves that entry stopped for review and creates no execution directory. A later different review needs its own explicit approval, while retaining the same canonical execution path. A new process cannot silently reuse the failed entry. Once execution directory creation succeeds, even a partial claim prevents another execution through another review.

## Source and native boundaries

The source hook must return a previously verified complete receipt for the selected source. Python reports must have no failures/errors/skips; Terraform and both container reports must be complete. The adapter compares its six current module hashes with that receipt. The publication hook independently verifies the published controller/scope. Both hooks are code-owned and must be wired from the verified archive; uploaded JSON cannot supply executable callbacks.

The native preflight runs only after approval and source/publication checks, before the execution claim. It must compare current account, original failed helper/configuration identities, image, ownership, catalog, cache and service policies with the reviewed scope. A saved intake does not replace these fresh checks. Current source and original preparation custody are checked again around execution stages.

## Ordered native hooks

Call each hook once: replace the reviewed failed helper, prepare its separate delivery, apply the reviewed cache setting, and verify writers through the original protocols. The existing journals/clients must enforce conditional object identity, one Pod/configuration/job, service-only writes and the unchanged startup/session/handshake limits. Shared teardown, application removal and proof admission remain zero in the declared scope. Hook code must be included in complete source verification before real use.

These are trusted operations, not a permission sandbox for arbitrary Python. The adapter enforces entry, approval, source, path, stage and replay boundaries. It does not infer actual AWS effect counts from a callback returning successfully. Actual writer fencing still needs the authenticated acquisition, denial and reconciliation journals; a completed orchestration record explicitly claims no native writer proof.

## Failure and restoration

Record each stage before calling it. Stop on its first exception, retain partial records and invoke no later stage. Once cache application is entered, call only the independently owned restoration hook, once, while source and custody remain valid. That hook must reconcile its original apply record and refuse uncertain or foreign ownership; it cannot invent an acknowledgment or resend an unknown update. Failure may leave caching paused pending separate review.

A restoration failure preserves the original failed stage alongside `cache_restoration_requires_review`. No exception text, grant or credential is persisted in the window record. Nothing deletes failed histories, resets an entry, restores a sender or retries a window automatically.

The offline tests use simulated native hooks. A concrete integration connects the adapter to the real local coordinator, creation/delivery journals and configuration-release controller using temporary records. This does not establish real helper replacement, credential acquisition, cache changes or physical writer barriers. The adapter source is fully verified below; newer native-hook source verification, actual account frame assembly and fresh timing/intake remain before an exact owner decision. [Composition source](ACKNOWLEDGED_BINDING_SUCCESSOR.md), [full acceptance pending](COMPLETION.md).

## Completed local checks

The final isolated source passes **53 cases**, with zero failures, errors or skips: 52 adapter cases and one concrete release integration. The integration retains the ninety-second stale-bundle reproduction, enters the actual original operator, binds its resource adapters and acknowledges one simulated configuration send. The completed window explicitly claims no native writer proof.

The cases cover every declared bound, missing/foreign/consumed approval, source/report drift, rehashed foreign parent digests, preclaim failure and separately approved review, each stage failure, replay through a new instance, owner/plan/path drift and cache-restoration uncertainty. Lint/formatting pass, all three changed input hashes match, and collection contains **5,046 unique cases / 485 source inputs**. Separate offline reads match **162 retained pins / 418 runtime inputs**. The working account, live journals and catalog are untouched. [Local proof](../evidence/aws-rebuild/writer-startup/acknowledged-execution-adapter-local.json).

The earlier 50-case integration pass and later 52-case isolated adapter pass are retained separately; the final 53-case run verifies the corrected parent-pin checks and concrete bridge together. Full hosted verification of composition source `944eda6` remains valid for that source.

## Complete adapter-source verification

Adapter source `16b6d96c8615f0e02e029858b8d8cbca82cf9d4b` passes **5,046 Python / 49 Terraform / 28 container checks**. Verify all four original reports and artifact digest, the 4,518 unit / 528 database split and **485 archived inputs**. Retain the immutable source receipt. Publishing identity is skipped; no AWS creation or upload occurs. The later hook wiring changes have their own local and hosted gates. [Hosted run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44695833059), [complete receipt](../evidence/aws-rebuild/writer-startup/acknowledged-execution-adapter-source-verification.json).
