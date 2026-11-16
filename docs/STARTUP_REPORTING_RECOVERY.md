# Report real preparation events and retain the acknowledged child

The stopped `0fb6f228…97dbe1` attempt delivered configuration successfully, then asserted while reporting `secret_created`. The driver expected `operator_assembled` and `resources_bound_before_release`, but its delegated controller never emitted them. The runner connection was not opened. [Actual failure and unchanged trace](UNSENT_BINDING_WINDOW.md#actual-approved-attempt).

## Offline correction

The concrete controller accepts an optional reporting callback. It emits `operator_assembled` immediately after the original operator enters successfully, then `resources_bound_before_release` immediately after resource binding and before configuration delivery. The driver passes its existing sequence-checked checkpoint function to this callback and records `secret_created` only after acknowledged release returns. Default callers retain their existing behavior.

The regression now uses the real trace and the real controller/release objects with simulated external transports. It reproduces the original assertion before the fix and passes afterward with all six events in order. Callback-failure cases check both real boundaries, verify that the helper is not released, and refuse replay of the consumed preparation. Invalid callbacks are rejected before reservation. No recorded historical checkpoint or timestamp is changed, and startup, freshness, authentication and session limits remain unchanged.

Source [`6a0024b`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/6a0024bac8cbc96d20dcffa2146c6daf848a7c23) passes **142 related clean-source tests**, including two new callback-failure cases and three new recovery cases. The recovery tests cover eleven rehashed invalid-history variants, lock contention, closed-review use, candidate reuse and unexpected directory progress. Lint/formatting pass for 380 files and the auxiliary driver. The five committed input hashes match the tested snapshot. An intermediate fixture was missing the Pod manifest after validation was tightened; the corrected fixture passes without relaxing production checks. [Local evidence](../evidence/aws-rebuild/writer-startup/startup-reporting-recovery-local.json). Its [normal CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43801629541); a full hosted receipt is pending for this source.

## Recovery custody

`AcknowledgedBindingRecoveryReview` is a read-only view of the state that actually remains. It validates the consumed scope/approval/execution, complete coordinator and claim, empty acquisition/probe histories, exact acknowledged reservation and original creation, failed delivery/job, restored cache and retained native observations. Existing file/directory locks and repeated metadata/content checks preserve custody. It returns deterministic review paths based on the consumed scope, claim, acknowledgment record and failed-delivery digests; it creates none of them.

The retained helper has started and its configuration send is acknowledged. Reading these records does not restore a sender, startup deadline, holding session, credential or permission to replace the helper. The default old unsent-recovery adapter cannot accept this separate review type. A locally empty acquisition journal also does not prove that remote credentials never existed.

The file-only review treats the saved Running helper observation as historical. It makes no fresh native observation and does not claim that the current helper is Running, Failed or safe to reuse. Native configuration-body verification remains pending because the previous audit deliberately retained only Secret metadata. No private Secret data is published.

An actual file-only review holds **169 files and three directory locks**, preserving 116 original pins, eighteen earlier partial pins, twenty-eight latest-attempt pins and their supporting manifests/observations. All 418 retained runtime source inputs match. Every proposed review path remains absent, and the old unsent execution adapter refuses this new read-only type. The plan records `execution_ready: false`, `sender_restored: false` and `fresh_native_observation: false`. The helper, configuration, coordinator, failed delivery and original three-event trace are untouched.

## Before any live continuation

Retain the existing helper, configuration, completed coordinator, consumed sender and failed delivery. First verify the corrected source independently. Then collect fresh authenticated helper/Secret/job/cache/policy observations, compare the actual immutable configuration to the acknowledged body, and determine the current process's terminal state and credential boundary. Any successor coordinator, delivery or helper action needs its own concrete integration, reviewed scope and explicit owner approval. There is no automatic restart, reattachment, replacement, cleanup, SQL proof admission or teardown in this preparation.
