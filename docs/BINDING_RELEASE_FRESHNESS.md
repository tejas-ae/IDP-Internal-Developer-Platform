# Fresh runner observations at configuration validation

The approved attempt stopped before configuration delivery because its original runner observation exceeded the unchanged 30-second freshness limit during custody, attachment and durable-reservation preparation. [Actual stop and restored state](BINDING_HELPER_REVIEW.md#actual-approved-attempt).

Source [`15d0ba3`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/15d0ba3f5f31f2ff06aff65c35c9b916ecd110d7) takes fresh role/policy, identity-state and Pod-association observations immediately before configuration validation. The refresh is limited to the exact binding-successor and separate-reservation path while the handoff is new. Ordinary release paths retain their original validation behavior.

All new reads must satisfy the existing freshness and ordering checks on both sides of the original guard. The role and state version must match, the runner deny must be absent, and the selected association must remain unchanged and unreused. A temporary source view carries those observations into the ordinary configuration renderer. Its output must equal the frozen original Secret body; the original source bundle, timestamps, scope and saved records stay unchanged. Operator assembly still performs its own guarded refresh, and one-use sending and lost-response rules remain intact.

## Offline verification

The control regression reproduces `delete_guard_stale_observation` before the correction. The corrected full composition passes with original source observations aged 31 and 90 seconds, using real temporary journals, locks and the actual resource binder/release machinery, with native replies and the Secret POST simulated.

A clean committed snapshot with only the three reviewed source/test edits passes **286 related regressions**, including **23 freshness cases** and sixteen added cases. Coverage includes changed role/state/policy/association, stale role/state/association rereads, a slow final validation guard, wrong refresh phase, ordinary release behavior, fixed startup/release bounds, lost acknowledgments and refusal to resend. Lint and formatting pass for 376 files. [Detailed local evidence](../evidence/aws-rebuild/writer-startup/binding-freshness-local.json).

The initial post-fix assertions instrumented a callback attribute after its bound method had been captured. Correcting instrumentation to observe the actual native-call seam preserved production code and produced the passing composition cases. A separate restricted run could not bind local loopback fixtures; the clean run with those fixtures enabled passes. All earlier reports remain retained.

The source's [hosted run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43664872907) completed all 4,936 Python tests but ended cancelled during Terraform at the 45-minute job boundary; image checks were skipped. This is partial verification. The successor source has a 60-minute CI allowance and [a new run in progress](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43673224987). This correction has no live AWS timing result or successful end-to-end startup claim. The 30-second freshness guard and existing process, release and session bounds are unchanged.

## Retained state and remaining recovery

All 116 original metadata/hash pins, eighteen partial-attempt file pins and 418 retained runtime source inputs remain unchanged. No live retry, new approval, cloud mutation, SQL proof admission, resource removal or teardown occurs.

The consumed window, reserved-but-unsent record, empty operator directory and failed delivery branch are retained. The existing launcher cannot be replayed. A future attempt needs source verification and an explicitly reviewed recovery path for that partial history before a new concrete scope and owner approval.

The separate [unsent-recovery planner](UNSENT_BINDING_RECOVERY.md) now holds the retained partial records and derives canonical successors offline. It grants no execution authority; reservation/delivery/controller integration and fresh native checks remain.
