# Live writer verification window

## Actual result

The owner approves this exact window. [Holding run 41169491480](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41169491480) fails in its publisher step before live job binding. The temporary cache apply and default restoration both succeed with provider/native readback. [Execution receipt](../evidence/service-deletions/live-writer-window-execution.json). One fetch secret and one dispatch are acknowledged; no bootstrap payload, runner Secret, held credential, service policy, proof or deletion is dispatched. A fresh native/resource read confirms the original Pod remains never started with its required Secret absent and all three service fences absent. The original controller/approval and partial histories remain retained; neither window is replayable.

The actual publisher cause is unclassified: its original catch-all output hides the rejection. Reading the still-valid bootstrap URL later returns the expected `404 NoSuchKey` from the operator route, which does not establish what happened on the hosted route. The narrow entrypoint correction emits only fixed stage/reason codes, including safe inner rejection codes, rather than arbitrary exception text. [Local verification](../evidence/service-deletions/publisher-diagnostics-check.json) passes 62 cases, including four new privacy checks; it does not rerun or diagnose the failed job retroactively. Updated publisher bytes also invalidate the old controller's source preflight. Any further live continuation needs a concrete recovery procedure preserving the consumed delivery records, rather than clearing them or dispatching again.

The later separately approved [diagnostic job](PUBLISHER_BOOTSTRAP_DIAGNOSTIC.md#actual-diagnostic-and-correction) reproduces a real compatibility defect at that boundary: unstarted future cleanup steps use `pending`, rejected by the old `queued`-only condition. Its native/grant checks pass without storage, issuer or holder use. A correction passes 143 focused local checks and requires null outcome/start/completion timestamps for both accepted waiting states. No live continuation or image publication is performed; the first job's missing internal trace still prevents identifying every cause retrospectively.

## Original reviewed scope

[Hosted verification](../evidence/service-deletions/publisher-diagnostics-source-run.json) now passes 3,830 Python / 49 Terraform mock / six application / 22 holder-image checks at the diagnostic correction's exact source, with all 405 Git inputs and original artifact/report digests verified. It performs no additional live window and does not change the actual failed-job result above.

This window connects the existing holder, workflow, TLS and probe components for the original service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61`, generation three, action `09a59d70-9af2-4b47-bf9c-c2385993ec0a`. It stops before proof admission or resource removal. The original Pod is already scheduled and unstarted; its image-only update is separately [verified](../evidence/service-deletions/live-holder-image-installed-check.json).

The [operational controller](../evidence/service-deletions/live-writer-window-controller.py) defaults to an explicit `review` or `run` operation. Review performs actual reads and retains a private scope. Run requires a separate explicit owner approval matching that scope and the exact controller hash. Existing runtime inputs must match hosted source `dd060821c578f7aba4f45f41ce53675bb8fe5f48`; the actual published main commit is pinned before dispatch. Documentation-only descendants are permitted, while runtime changes stop the controller.

## Exact changes

| Target | Permitted effect |
| --- | --- |
| Existing credential agent | Use the separately approved cache-only window: temporarily set `--max-cache-size=0`, then restore defaults on the same add-on version. These are two managed rollouts. |
| GitHub Actions | Create one action-specific private fetch secret and dispatch `writer-probes.yml` once. Wait for its exact holding job; never redispatch or rerun it. |
| Existing state bucket | Publish one private bootstrap profile and use four bounded transport objects under original-action prefixes. Their signed capabilities expire within 900 seconds; TLS protects the carried session messages. These are separate from Terraform state and lock keys. |
| Existing original holder Pod | Create its one immutable required configuration Secret, owned by the same Pod. This releases the previously unstarted holder. Attach only to its original process; no replacement Pod, restart or new access grant. |
| Original service publisher role | Install `IDPServicePublicationFence`, denying all actions for that one role. |
| Original service repository | Install a repository policy denying `InitiateLayerUpload`, `UploadLayerPart`, `CompleteLayerUpload` and `PutImage` for that one service repository. |
| Original service runner role | Install `IDPServiceRunnerFence`, denying all actions for that one role. |

The two role policies contain `Effect: Deny`, `Action: *`, `Resource: *`; each is attached only to its selected original service role. The repository policy has `Principal: *` and the four upload actions; ECR selects its scope through the single repository API target. No IAM trust, permission grant, association, RBAC, admission rule or shared workload configuration is changed by this window. These denies intentionally stop new publishing and runner work for this service, whose desired state is already absent. They are retained for the subsequent reviewed removal procedure rather than automatically undone.

## Execution order

1. Recheck the original catalog action, Pod UID/definition, absent Secret, original image-update journal, current resource incarnations, source inputs and TLS material. Reject any partial existing execution history.
2. Apply the already approved temporary agent cache setting and verify its rollout. Create the action-specific GitHub fetch secret, dispatch once and observe the exact holding job.
3. Refresh original resource observations, select the current deployment branch/Application and render the private runner profile. Retain its configuration hash without publishing credentials or signed URLs.
4. Create the immutable Secret through the original journal. Its dispatch starts the single 60-second startup budget. Observe Running, open the original operator, attach to the same process, and complete TLS/purpose-token authentication within that budget.
5. Deliver the actual job-bound publisher profile through the existing conditional S3 handoff. Authenticate the publisher over the bounded mailbox transport. Acquire old publisher/runner samples and keep the actual credential objects inside those holders.
6. Check an allowed runner state read and valid publisher baseline writes. Prepare upload/manifest fixtures before denying access. This retains one probe image tag and upload fixtures in the existing service repository; it performs no cleanup.
7. Install the publisher identity deny, acquire its distinct later sample, and check all four upload denials for old/later credentials. Install the repository deny and repeat those four checks for both samples. The prepared sequence has 31 publisher commands, 42 ECR requests and 16 expected denials; these counts describe the bounded plan, not an actual passing result.
8. Install the runner deny, acquire its distinct later sample, and check denied current-object reads for old/later credentials against fresh operator controls. Reobserve both identities and the original writers before finishing the holder connections.
9. Retain bounded results and original journals. Restore the approved agent defaults after verification or a failed verification whose apply stage was independently verified. Unknown or failed agent updates stop for reconciliation; they are never automatically resent.

Ten-second settling intervals precede later acquisition/denial checks; they are not evidence of policy propagation. An unexpected allowed request, stale observation, expired deadline or repeated credential fingerprint stops the sequence. A failed call is retained, never retried as a fresh action. A failed run can leave the holder, fetch secret, transport/probe objects and service denies in partial state for reviewed reconciliation. No automatic policy rollback, credential reconstruction, history replacement or deletion is included.

## Verification boundary

Read-only preflight and the focused existing component checks are recorded in the [review receipt](../evidence/service-deletions/live-writer-window-review.json). The later actual invocation stops at the publisher-job boundary described above; its complete verification sequence has not executed. Existing isolated tests use simulated cloud replies and do not establish actual authentication, fresh issuance, effective denial or timing of this orchestration. The original failed certificate-chain parsing preflight is retained separately from its correction.

Even successful holder-reported denials do not by themselves admit SQL fencing proof or establish continuous native Terraform lock ownership, accepted-request reconciliation, service removal or recovery. Those remain separate requirements. The cached ECR registry-token experiment and optional expanded matrices are deferred. Final portal screenshots/video remain deferred; give the owner an explicit capture reminder when implementation is ready. VoiceOver remains pending. Final shared teardown requires explicit owner approval.
