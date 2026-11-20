# Connect the retained coordinator and acknowledged helper

The stopped attempt left a complete coordinator and an acknowledged configuration send. `review_binding_recovery` now connects their file custody to the original concrete preparation and creation journal. It does not reopen an operator, reconstruct a sender or create a replacement gate.

## Concrete path

The caller supplies the original open `BindingPreparationSuccessor` and `HolderCreationJournal`. The completed claim, full inventory, binding, selection, catalog, helper lineage and pinned creation record must match. The review borrows only ancestor/creation locks owned by those concrete objects; it acquires the completed child's locks and delivery locks itself. Closing the review releases its own descriptors and leaves the original owners open.

`BindingSecretAcknowledgment` reads the exact successor reservation already selected by the locked recovery scope. It preserves the two original recovery-selection fields, validates the acknowledgment through the original creation journal and retains the complete configuration body digest. It cannot fall back to the older unsent reservation or restore its nonce. Ordinary `SuccessorSecretAcknowledgment` callers retain their original path and validation behavior.

`BindingRecoveryContext.inspect_helper` checks supplied full Pod and Secret snapshots through the existing acknowledgment and failed-holder validators. The immutable Secret identity and body must match; the original helper must have a failed, nonzero, unrestarted process with valid terminal times. A Running helper, restarted process, changed Secret UID or changed configuration is rejected.

The result also passes through `AcknowledgedSuccessorReplacement` in explicit existing-only mode. This new acknowledgment type cannot enable ordinary creation with the retained preparation. The completed preparation's consumed claim still refuses initialization, and the API returns a review report rather than a sender, startup budget or replacement capability.

## Verification boundaries

The concrete regression uses the real preparation, creation, reservation, acknowledgment and helper-review objects with simulated native snapshots. It checks successful matching, changed helper/configuration refusal, old-path refusal, consumed-claim refusal, child-lock ownership, owner preservation after close and invalid use after close. Existing acknowledgment and replacement regressions run alongside it.

Source [`04f426a`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/04f426a762c454f17a0621e3ce8bf800ac4f25b1) passes **168 related clean-source regressions**, including the new concrete integration case and legacy acknowledgment/replacement checks. Lint/formatting pass for 381 files and the auxiliary driver; five committed input hashes match the tested snapshot. Its [normal CI was cancelled](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44205429159) at the configured 60-minute job boundary, around 95% through Python tests. Source checks passed; the Python suite did not finish, Terraform/container steps were skipped and no report artifact was produced. The 168 related local regressions remain valid, but this is not a full hosted-source pass. Run/job metadata and the job log are preserved. [Local evidence](../evidence/aws-rebuild/writer-startup/concrete-binding-recovery-local.json).

The corrected-source CI at `6a0024b` completed successfully, with 4,972 passing Python tests reported in its retained job log and successful Terraform/container steps. Its report artifact is no longer listed; the workflow configured one-day retention. Run/job metadata, the log and upload record are preserved, but no complete four-report artifact receipt is created from the missing archive. [Hosted status and limitation](../evidence/aws-rebuild/writer-startup/startup-reporting-hosted-status.json).

The concrete integration tests remain offline. A separate fresh authenticated GET-only review now observes the actual retained helper and configuration; its results are recorded below. It does not reopen the concrete preparation/creation protocol or authorize execution. Simulated test snapshots and authenticated native observations remain separate evidence.

A file-only recheck against the clean snapshot still holds 169 files and three directory locks, preserves all 116 original, eighteen earlier and twenty-eight latest partial pins, and matches all 418 retained runtime source inputs. The deterministic plan is unchanged and its candidate paths remain absent. The four changed implementation modules are outside the retained holder image's input set; no retained image change/upload or runtime replacement occurs here.

## Fresh read-only observations

Authenticated native reads at **2026-11-18 00:28 UTC** confirm the original helper is now **Failed**, with one holder process, exit code **1**, restart count **0** and valid terminal times. It started at 2026-11-16 01:07:26 UTC and finished at 01:08:27 UTC. Pod, namespace and service-account identities match the retained selection. This updates the earlier historical Running observation; that original record is preserved.

The immutable configuration Secret remains present. Its identity/definition matches the acknowledged reservation, and the full configuration body hashes to the original acknowledged body. Values are checked in memory and are not persisted or published. The separate locked review still holds **169 files and three directories**; its deterministic plan is unchanged and all candidate paths remain absent. All **116 original, eighteen earlier and twenty-eight latest partial pins**, **418 runtime inputs** and **25 catalog table snapshots** match.

The complete nine-file coordinator and original execution claim are retained unchanged. Acquisition, remote-acquisition, holder-observation and publisher-probe journals are empty. That establishes the local history, not remote credential absence. The original holding job remains completed/failed; no new job is dispatched. Credential caching is default, Active/Ready at generation **25**; the application is Healthy/Synced and the three service-only deny policies are absent.

Native observations use the last complete verified read-only source, `fb007b7`. The separate local custody review uses committed `04f426a`, with all **478 source inputs** matched, without claiming a complete hosted receipt. It does not reconstruct the original concrete protocol against the native snapshots. No sender, startup deadline, replacement gate, new journal, cloud write, proof admission or retry authority is restored. [Sanitized observation evidence](../evidence/aws-rebuild/writer-startup/retained-helper-fresh-observations.json).

## Existing-only concrete review completed

The original `BindingPreparationSuccessor` now reopens in existing-only mode with its complete coordinator and consumed claim. Six creation predecessors reopen through their original concrete review/creation objects. Fresh authenticated Pod/Secret GETs then pass through `review_binding_recovery` and `BindingRecoveryContext.inspect_helper`: the original Failed/nonzero/unrestarted helper and full immutable acknowledged configuration match. Closing the context preserves the original owner handles until their enclosing stack closes.

The 116 original, eighteen earlier and twenty-eight latest partial pins, 418 runtime inputs and 25 catalog table snapshots remain unchanged. No Secret values are persisted. The first local review's ancestry-iteration error remains preserved separately; correcting that reader does not change retained state. [Concrete readback evidence](../evidence/aws-rebuild/writer-startup/concrete-retained-recovery-readback.json).

Source `547cf57` now passes complete hosted verification: 4,990 Python / 49 Terraform / 28 container checks, with all four reports and 480 source inputs verified. The full workflow finishes in 40m39s under the existing hour limit. A fresh concrete read-only review from that verified archive passes at 2026-11-20 04:08 UTC, again preserving all historical pins, 418 runtime inputs and 25 catalog snapshots. [Verified-source readback](../evidence/aws-rebuild/writer-startup/verified-source-retained-review.json), [runtime verification](CI_RUNTIME.md).

This closes source verification and concrete existing-state inspection. It restores no sender, startup deadline or remote credential-absence proof.

## Next gate

A separate concrete coordinator, delivery and pre-release composition are now implemented for offline verification. They retain the consumed claim and acknowledged send, require an expired old grant and freshly failed historical jobs, select a new fixed delivery/claim, and bind resources before the new helper's configuration send. This does not perform the actual replacement or supply an approved live execution adapter. [Separate attempt design and verification boundaries](ACKNOWLEDGED_BINDING_SUCCESSOR.md).

Finish the bounded execution adapter and exact reviewed scope before any owner decision. A new explicit owner approval must precede any restart, replacement, publishing job, policy/cache change, proof admission, removal or teardown. The consumed attempt remains unavailable for replay.
