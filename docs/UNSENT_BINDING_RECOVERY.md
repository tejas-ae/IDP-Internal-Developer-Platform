# Offline recovery planning for the unsent binding attempt

Source [`f6522c5`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/f6522c59f78e9acb63f380b5327d39b5474ab644) adds `UnsentBindingRecoveryReview`. It holds the retained files and directories under existing-object locks, validates the consumed attempt and returns deterministic successor paths. It creates no sender, nonce, approval, reservation or execution capability.

| Retained state | Offline decision | Future execution requirement |
| --- | --- | --- |
| Reserved, unsent configuration record | Preserve its exact hash, original Pod and unclaimed send flags | Separate one-use reservation under `writer-unsent-secret-successors/<binding>/<parent digest>` |
| Failed binding-delivery journal | Preserve its expired grant, checked dispatch and first-attempt failed job | Separate delivery under `writer-binding-delivery-successors/<binding>/<failed digest>`, with a fresh grant, nonce and job |
| Empty operator directory | Preserve its inode, empty inventory and absent claim | Initialize its first claim only through a newly approved controller |
| Consumed window | Preserve the stopped execution and restoration records | Distinct canonical window bound to the consumed scope and both parent digests |

The review checks the original creation record, full reservation schema, body digest, Pod identity, consumed approval/execution, verified restoration to default caching, expired grant/TLS binding, failed job repository/workflow/source/attempt, prior nonce/job uniqueness and historical native readback. Rehashing a progressed or mismatched record does not make it valid. File identity, permissions, content and directory inventories are checked again while locks stay held. Existing candidate paths stop planning; there is no random alternate path.

## Actual offline review and tests

The retained-state file-only review passes with **136 file handles and three directory locks**: 116 original files, eighteen partial-attempt files and both manifests. Original records and all three candidate paths remain untouched; 418 retained runtime source inputs match. The output explicitly records `fresh_native_observation: false` and `execution_ready: false`.

A clean committed snapshot passes **three regression tests**, covering thirteen rehashed invalid-record variants plus lock contention, closed-review use, candidate reuse, directory progress and symlink replacement. Lint and formatting pass for 377 files. [Local proof](../evidence/aws-rebuild/writer-startup/unsent-binding-recovery-local.json).

The prior freshness CI did **not** fully pass. It retained 4,936 passing Python tests, then ended cancelled during Terraform at the configured 45-minute boundary; both image checks were skipped. Its terminal log reports only “The operation was canceled.” The partial artifact is preserved and is not a full source-verification receipt. With a 60-minute CI allowance, [source `f6522c5` verification passes](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43673224987): **4,939 Python tests, 49 Terraform mock checks and 28 container checks**, matching 473 source inputs. The four-report artifact digest and exact-source archive are retained in the [verification receipt](../evidence/aws-rebuild/writer-startup/unsent-binding-recovery-source-verification.json). Runtime freshness, startup, release and session limits are unchanged.

## Remaining integration

The planner is complete for file-only custody and path selection. The [offline controller integration](UNSENT_BINDING_INTEGRATION.md) connects a separate one-use reservation, failed-delivery successor and exact workflow-allowance compatibility check. The default planner still creates no execution capability. The [bounded driver and fresh intake](UNSENT_BINDING_WINDOW.md) are now prepared; its own source verification and fresh native driver review remain before a concrete new scope is published for owner approval. Historical readback establishes ancestry; live writer exclusion still requires the actual credential tests.

No live retry, native mutation, proof admission, resource deletion or teardown occurs here. The consumed launcher and its approval cannot be replayed.
