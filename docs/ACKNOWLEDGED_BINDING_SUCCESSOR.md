# Recovery after an acknowledged helper start

The retained helper started and failed. Its configuration send and local coordinator initialization are consumed. Reading those records cannot recreate the old sender or restart its clock. Preserve the complete original coordinator, acknowledged configuration, failed job and creation predecessors while preparing a separate attempt.

## Separate ownership

`AcknowledgedPreparationSuccessor` borrows the existing concrete recovery context's root locks. It requires the exact acknowledged helper review and a complete, consumed predecessor. Its new directory is fixed by the original binding and claim digest; a new timestamp, object wrapper or changed observation cannot select another retry location. Entering checks custody and native unowned fences without creating a child. Explicit operator initialization consumes the normal exclusive claim before writing its nine files. A consumed claim or partial child cannot be reset or reopened as a fresh attempt. Closing this view leaves original owners open.

The acknowledged replacement review accepts this concrete successor for a new same-image helper creation journal. The old preparation and report-shaped objects remain insufficient. This is a local construction capability, not permission to remove the retained helper or create another live Pod. Existing-only inspection remains read-only.

The original context already checks the creation, acknowledgment, pins and held locks on every call. The successor also checks the exact helper selection, field types and report digest, without recursively traversing that same acknowledgment a second time. This avoids duplicate work; it does not retain a successful native observation across calls or omit the original context check.

## Separate delivery

`AcknowledgedPublisherDelivery` owns only a new delivery lock and record. All original delivery locks remain owned by the concrete context, avoiding duplicate lock acquisition. The new path uses the original delivery digest. Require the old fetch grant to have expired, retain all old nonces and run IDs, and freshly read every known old run before a new grant, secret or dispatch. Each old run must still be a failed, completed first attempt of the exact workflow, repository, branch and source.

The new attempt cannot reuse an old nonce or run reply. An unexpected or lost dispatch reply remains in its new record; the existing one-send protocol forbids resending. The successor binds this exact open delivery once. Its source checks accept only that delivery's checked job and source. Claiming the local operator blocks new grant/secret/dispatch work while retaining the checks needed for the later original publication protocol.

## Prepare before release

`prepare_acknowledged_holder` composes the new creation journal, delivery-bound sources, prepared attachment and original operator. It reserves the new creation journal's own configuration slot, initializes the separate coordinator, and binds resource adapters before the one configuration send. The original release gate and startup budget remain in force. A lost configuration response retains both the send claim and coordinator; no fallback reconstructs them or sends again.

Configuration validation rereads the unchanged runner identity, state version and associations immediately before checking freshness. The original source bundle and configuration body stay frozen. This carries the existing binding-path correction into the new creation-slot path; it does not renew old timestamps, lengthen the observation window or permit refreshing after reservation.

The trusted caller must supply a separately approved window, authenticated clients, freshly observed native identities and a new acknowledged Pending helper. This composition does not retire a helper, dispatch a job, change shared caching, collect credentials, install denies or admit SQL proof by itself. The bounded live execution adapter and exact owner approval remain separate gates. No actual live recovery is established by simulated tests.

The subsequent [bounded execution adapter](ACKNOWLEDGED_EXECUTION_ADAPTER.md) is now implemented and verified offline. Its review, entry and execution claims remain separate; full adapter-source verification, native-hook wiring, timing and approval are still required before actual use.

## Offline verification

The isolated final source passes 35 related cases with no failures, errors or skips. Four new cases cover exclusive successor claims and metadata drift, separate delivery with nine changed-history variants/reused identifiers, preparation before one configuration send, and a lost configuration acknowledgment that cannot be resent. The release case first reproduces failure with a ninety-second-old frozen bundle, then passes with fresh original collector reads and unchanged bundle/body. The existing thirty-one- and ninety-second binding-path cases and acknowledgment/replacement checks also pass.

Source checks pass for the clean snapshot; all six changed input hashes match and the complete collection has 4,994 unique cases. The source input set grows from 480 to 483. Separate offline file reads match all 162 retained pins and 418 runtime inputs. No current native observation, catalog query, live journal initialization, AWS write or deletion occurs. Preserve initial test-harness failures, the local HTTPS port restriction and the slower pre-correction freshness failure separately from this completed pass. [Local evidence](../evidence/aws-rebuild/writer-startup/acknowledged-successor-local.json).

[Original retained-state review](CONCRETE_BINDING_RECOVERY.md), [acceptance still outstanding](COMPLETION.md), [resource retention](RESOURCE_RETENTION.md).

Source `944eda6` now passes full hosted verification: 4,994 Python tests (4,466 parallel unit / 528 serial database), 49 Terraform mocks and 28 container checks. Verify the original artifact digest, all four reports and 483 source inputs before retaining its immutable receipt. Publishing identity is skipped on the push; no AWS resource or registry upload is created. This verifies the composition source, not a subsequent adapter change or an actual native recovery attempt. [Complete source receipt](../evidence/aws-rebuild/writer-startup/acknowledged-successor-source-verification.json).
