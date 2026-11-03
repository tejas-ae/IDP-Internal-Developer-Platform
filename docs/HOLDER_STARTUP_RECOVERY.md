# Recovering a holder that started too late

The first new-account live attempt is consumed. Kubernetes starts its container 125 seconds after configuration Secret creation, after the operator's original sixty-second startup deadline. Image pulling takes about two seconds. The holder subsequently exits with code one and zero restarts. The failed Pod, immutable Secret, acknowledged job and original journals remain intact. [Actual observations](../evidence/aws-rebuild/writer-startup/live-window-execution.json).

## Separate release waiting from authentication

`HolderReleaseGate` is an explicit operator-side option. It starts immediately before Secret dispatch and bounds Kubernetes release waiting to 240 seconds by default; accepted settings are 60–300 seconds. Both wall and monotonic clocks constrain the wait. Backward/non-finite clocks, expiry, changed bindings or a second start reject the attempt.

The trusted native observation must identify the exact selected Running Pod and its single unrestarted holder container. No previous, init or ephemeral container state is accepted. The reported process-start timestamp must fall inside the release attempt and be less than sixty seconds old. Up to one second before the operator's release timestamp is accepted for whole-second API timestamp rounding; that earlier time is charged against authentication and never adds time. This contract trusts the authenticated API and node clock; future or stale timestamps fail closed.

`HolderStartupBudget.start(started_at=...)` subtracts the process's already elapsed time from the unchanged sixty-second authentication window. Observing a process after twelve seconds therefore leaves at most forty-eight seconds, including guard/read latency. A successful Running observation is not authenticated readiness. The existing TLS, purpose-token, identity and one-use session checks still have to finish. No clock is renewed after failure. Legacy callers that omit the release gate retain their original pre-Secret behavior.

## Keep predecessor and successor history separate

`HolderReplacementReview` is a local review of an acknowledged Failed predecessor and its acknowledged immutable Secret. It requires exact original identities/definitions, a nonzero terminal exit, no restart, ordered past process timestamps and no progressed writer-operator history. The original journal remains open, locked and byte-pinned throughout use. History is checked again as the child prepares or dispatches work, so progress after the first review also refuses replacement.

An explicitly selected successor `HolderCreationJournal` uses a separate directory while preserving the original action, selection, catalog and image. Each predecessor has exactly one canonical child location, keyed by the stable predecessor scope. A changed review digest cannot create an alternate retry directory or adopt an existing child's bytes. The child has independent one-use Pod/Secret slots; unknown sends remain consumed. Review chains are bounded to eight predecessors.

These components do not delete a Pod or Secret, retire SQL work, authorize replacement, create a live child journal or dispatch another job. Conditional retirement, fresh native absence checks, new delivery and controller integration remain separate work. The existing SQL action must not be reset or replaced.

## Verification and retained image

[Local evidence](../evidence/aws-rebuild/writer-startup/recovery-local-check.json) records 323 regression cases before the final history recheck and forty passing journal cases after that change. These counts overlap. The final regression guard rejects writer progress introduced after review. Local TLS/API fixtures exercise creation and uncertain-reply behavior; external Kubernetes/AWS responses are simulated. Full committed-source hosted verification is tracked separately.

[Image compatibility analysis](../evidence/aws-rebuild/writer-startup/recovery-image-compatibility.json) compares all 49 retained image inputs: 48 are byte-identical; the remaining startup module adds an optional operator timing branch. With that branch and keyword removed, its legacy AST matches the original, apart from the module docstring. The new release gate and journal/client changes are excluded from the holder image input map. The retained image keeps its original source/digest; it is not relabeled as built from the recovery source. This analysis neither rebuilds/uploads the image nor proves a successful remote startup.

## Next live boundary

First verify the committed recovery source and integrate a separately checked operational controller. Then refresh read-only native observations and prepare an exact recovery proposal. Any deletion of the two failed-attempt objects, successor installation, private job/Secret delivery, cache changes or service deny policies requires a new explicit scope: the previous combined approval is consumed. Do not replay the old controller or restart a timer on the failed attempt. No resource deletion or shared teardown is approved here. Final portal screenshots and video remain deferred until the implementation is ready.

## First clean-source run and deterministic test correction

[Run 41556707468](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41556707468) at `1cf4b29` finishes with 4,086 passing Python cases and one failed assertion. The second-precision timestamp test uses exact binary floating-point equality; its two equivalent calculations differ below a picosecond. Preserve the failed run. Replace that assertion with five fixed microsecond cases and a strict absolute `1e-12`-second tolerance, zero relative tolerance and the original remaining-time bound. All 31 release-gate cases pass locally. [Correction receipt](../evidence/aws-rebuild/writer-startup/recovery-rounding-check.json). Production code is unchanged; corrected-source full hosted verification is separate and pending.

## Corrected-source and native review results

[Hosted run 41560672163](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41560672163) verifies corrected source `ec6fd5813e10223cc0e22d1bd0e798e349a0a1fd`: **4,091 Python cases, 49 Terraform mock checks, six application-container checks and 22 holder-container checks**. The 328 targeted regression cases overlap that total. The [receipt](../evidence/aws-rebuild/writer-startup/recovery-source-verification.json) verifies the original artifact digest, all 418 archived Git inputs, eight critical hashes and every report input map. Publishing identity is skipped; no registry upload or AWS resource creation occurs. The [failed source artifact](../evidence/aws-rebuild/writer-startup/failed-source-artifact.json) and its original JUnit are retained separately.

The [actual successor-readiness observation](../evidence/aws-rebuild/writer-startup/successor-readiness.json) imports only the source-verified candidate journal module into an isolated read-only process using the unchanged original runtime. It restores the historical selected Pending definition from the original authenticated installation archive, then separately checks the **current Failed native Pod** and acknowledged immutable Secret. This is not a fresh Pending observation. The original journal stays locked/byte-pinned during review; prospective child construction creates no directory or journal. All twenty-five catalog row sets remain unchanged. No worker, runtime source, object or approval is replaced. The conditional retirement and live controller still need integration and fresh review before requesting another execution scope.

## Creation guards must not revoke identity reads

Integration review catches an over-broad empty-writer-history guard before another live attempt. An operator deliberately creates writer history before remote authentication; refusing every later child-journal read would then break the Kubernetes client's identity checks. Separate stable predecessor custody (`current`) from permission to prepare or dispatch new creation work (`unprogressed`). Recheck the latter when opening a new child, preparing Pod/Secret bytes, adopting an image update, dispatching or claiming the sole HTTP send. Existing acknowledged-history reads under the original retained review remain available; constructing a fresh review after progress still refuses. This grants no resend, new credentials or reconnect.

[Forty-three final journal checks](../evidence/aws-rebuild/writer-startup/creation-boundary-check.json) pass, including refusal at preparation/dispatch/send boundaries, continued retained reads and refusal of a fresh review. Full corrected-source verification is pending. The actual native review above remains an observation of the earlier verified module, not a claim that this later guard change ran against live objects.

The [source-only operator update](../evidence/aws-rebuild/writer-startup/source-advance.json) separately advances the canonical checkout from `7b1f710` to verified `ec6fd58`, preserving eleven runtime evidence files and both writer-history files. A first preflight stops before fetching because it compared the main workspace's intentionally unfinished owner files to clean committed inputs. The corrected separate attempt uses the verified committed archive and candidate hashes, never those owner bytes. All 418 runtime source inputs verify afterward. No dependency change, worker restart, catalog migration, helper replacement or cloud change occurs. The later creation-boundary correction is not deployed by that update.

## Final creation-boundary source and prepared helper window

[Source `5a3b232`](../evidence/aws-rebuild/writer-startup/creation-boundary-source-verification.json) passes 4,094 Python / 49 Terraform / 28 container checks and all 418 source inputs; 331 targeted cases overlap the total. [Canonical source adoption](../evidence/aws-rebuild/writer-startup/creation-boundary-source-advance.json) preserves eleven runtime evidence files and both original histories, with no worker restart or catalog/cloud change.

The [precise helper replacement proposal](HOLDER_REPLACEMENT.md) now has 43 separate isolated controller cases, matching actual independent preflight, twenty-five unchanged catalog row sets and successful server-side dry-runs of both UID/version-pinned deletion requests. Both failed objects remain present and unchanged; no successor history, approval or execution exists. The next boundary needs explicit approval because earlier one-use scopes excluded deletion and a replacement Pod. Authentication and writer-denial work are deliberately excluded from this proposed stop.

## Approved successor now verified unstarted

The exact [helper-only window executes once](HOLDER_REPLACEMENT.md#actual-approved-execution-and-independent-readback). Independent native readback verifies the new same-image UID, full scheduled Pending definition, absent configuration Secret, unchanged surrounding identities and all twenty-five unchanged catalog row sets. Both original histories stay intact; predecessor custody comes only from the retained historical archives. The child Secret slot is unprepared, no process starts and no authentication/denial proof exists. The replacement approval is consumed; prepare a separate live scope against this acknowledged child before any startup or writer action.
