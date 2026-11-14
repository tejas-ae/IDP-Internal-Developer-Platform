# Pre-release resource binding stop

## Offline correction

[Source `1265d72`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/1265d7269ab57fa32b1be536f4faa9ce595c2235) separates resource attachment from effect authorization. `OriginalWriterResources.bind()` uses a dedicated operator check. Before release, it requires the same retained handoff/operator, the constructor's thread, completed preparation, prepared startup/release budgets, an intact lock and complete empty journals. It checks ownership and preparation again after the catalog read. Successful binding only attaches the adapters; their writes still use the unchanged ordinary effect guard.

The new concrete regression first reproduced `secret_release_effects_not_started` against the old implementation. With the correction, the real connected resource binder, operator, local journals and pending-helper controller reach one configuration send through a temporary local HTTPS server. Target selections/native responses are simulated; attachment/TLS construction is substituted in the controller test. This is offline integration evidence, not live holder startup proof.

Eleven focused regressions pass. They cover binding without changing coordinator bytes, all three policy-write paths and credential acquisition remaining blocked, one send only, binding/source/API drift, closed operators, changed reservation records, progressed journals, failed startup budgets and another thread. The ordinary effect guards, startup/release implementations and pending-helper controller remain unchanged. The broader clean-snapshot run passes **479 tests across seven related modules**, with zero failures, errors or skips; lint and formatting pass for 371 files. All fifteen retained execution-file hashes match. [Local verification evidence](../evidence/aws-rebuild/writer-startup/pre-release-resource-binding-local.json). [Normal source CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43552712723) now passes **4,852 Python tests, 49 Terraform checks and 28 container checks**, matching all 466 inputs, including the eleven binding regressions. The publishing-identity job is skipped. [Exact-source evidence](../evidence/aws-rebuild/writer-startup/pre-release-resource-binding-source-verification.json).

This source correction does not restore the consumed approval, reserved send or complete claimed coordinator. Those retained files remain unchanged. A separately reviewed recovery path for that partial state is still required before a new live proposal. No live retry, cache change, holder start, proof admission, removal or teardown is authorized by this fix.

## Historical execution

The exact `cb98a58` window and `f3f86fd` preclaim continuation are now consumed. The continuation passes fresh scope checks and claims the original window exactly once. Local delivery preparation succeeds; cache application verifies at generation twenty. One private fetch secret and holding job are acknowledged. Source/deployment collection and the complete nine-file coordinator assembly succeed, with a separately retained claim and a reserved configuration send.

The process stops before configuration delivery with `secret_release_effects_not_started`. Verified source shows the mismatch: `PreparedSecretRelease._finish()` transitions from `assembling` to `ready`, after which the controller calls `ConnectedWriterResources.bind(operator)` before configuration release. That method calls the ordinary `operator.guard()`. The release guard accepts constructor-only work while assembling and effectful work after release, so it refuses the ready-but-not-released binding. The current composition crosses that boundary incorrectly.

The guard must remain restrictive. The offline correction needs a narrowly validated pre-release resource-binding path or constructor-stage integration, with a concrete end-to-end test using the real resource binder and release state machine. The prior orchestration test replaced the binder with a stub and did not exercise this combination. Do not permit general acquisition, policy writes or other effects in the ready phase merely to make binding pass.

## Actual verified outcome

[Independent native readback](../evidence/aws-rebuild/writer-startup/pending-parent-window-execution-result.json) confirms the original Pod remains Pending/unstarted with no configuration Secret. Default caching is restored and independently verified Active/Ready generation twenty-one. The application remains Healthy/Synced; all three service-only denies are absent. Local credential slots, remote acquisition requests, holder observations and publisher probes are empty. The one holding job [43550427150](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43550427150) is completed with failure; no publisher profile was delivered.

The local creation journal retains its original reserved send (`dispatched/send_claimed`, no acknowledgment). This process did not reach the configuration HTTP-send method; reservation is not proof of a Kubernetes Secret write. Do not reset or reissue that slot. The complete coordinator, claim and distinct delivery are retained. Both cache updates occurred; it would be inaccurate to call the entire window read-only merely because its subsequent independent audit made no writes.

All eighty-four earlier histories, twenty-five catalog snapshots and 418 runtime inputs match. Ninety-six of the ninety-seven intake files match; the current creation record changed only for the authorized reservation. Earlier failed launcher bytes remain intact. No helper replacement/deletion, writer credential sample, service deny installation, SQL proof admission, application removal or shared teardown occurs. [Safe startup diagnostics](../evidence/aws-rebuild/writer-startup/pending-parent-window-startup-diagnostics.json).

## Remaining work

1. Complete verification and controller/delivery/send integration for the separate [recovery preparation](BINDING_RECOVERY_PREPARATION.md). The binding correction itself has passed exact-source hosted verification.
2. Design a separately claimed continuation for the complete but unacquired coordinator and reserved, unreleased configuration send. Existing claims and source/profile selections must remain unchanged; do not infer a reusable session from empty credential records.
3. Complete a new read-only scope before requesting any further live authority. No replay, cleanup or teardown is authorized.
