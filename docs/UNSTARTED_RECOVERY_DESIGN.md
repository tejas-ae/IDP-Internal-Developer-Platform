# Recovery from unstarted preparation

Status: design only. No live scope or approval exists.

The current helper is Pending, never started, with the required Secret absent. Its original creation record has a reserved, unacknowledged configuration send. The coordinator has three files and a separate consumed claim. The holding job failed without a published profile. Default cache restoration is verified at generation thirteen.

## Preferred path

Retain the same unstarted helper if a separately implemented review can establish its original creation UID, complete selected definition, namespace/account identity and current never-started state. Recheck exact Secret absence at review and before any future send. This avoids another helper replacement, but it does not authorize reuse of the original sender.

A successor needs its own durable one-use send record and canonical coordinator claim, derived from the original binding and retained parent record/claim digests. It must preserve the old reserved slot and lost in-memory handoff. No loader may treat saved metadata as that original capability. New authority must distinguish reuse of an acknowledged Pod from creation of a new Pod, and cannot fabricate a configuration acknowledgment.

## Custody and refusal requirements

The private intake pins fifty files: the forty-two earlier records plus the new three-file coordinator, claim, creation record, delivery record, execution record and cache record. Existing ancestor locks must remain held during review. The latest partial owns only an operator lock; its missing acquisition lock and journals must stay missing. Validate empty publisher intent and exact failed delivery/source lineage. Unknown inventory, changed files, busy locks, started/restarted Pods, an unexpected Secret or changed role/state/association must refuse.

Future initialization must use actual fresh runner observations at their use boundary. Preserve the original frozen configuration identity and all historical timestamps. The thirty-second evidence limit and sixty-second native startup budget remain unchanged. Replay and uncertain-send behavior need explicit tests before a new controller can be source-verified.

## Remaining work

Implement and test the historical partial view, original-Pod custody review and separate successor sender/coordinator. Bind them into a new reviewed controller with fresh job/delivery/TLS/tool/cache inputs. Independently reconstruct its native scope, publish exact bounds, then seek explicit approval. The existing Failed-Pod replacement contract is not applicable to this unstarted state.

SQL proof admission, application removal and final shared teardown remain outside this design. The current runtime remains retained.
