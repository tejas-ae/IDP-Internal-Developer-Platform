# Recovery from unstarted preparation

Status: custody, canonical coordinator and reservation metadata implemented locally; native successor-send integration remains pending. No live scope or approval exists.

The current helper is Pending, never started, with the required Secret absent. Its original creation record has a reserved, unacknowledged configuration send. The coordinator has three files and a separate consumed claim. The holding job failed without a published profile. Default cache restoration is verified at generation thirteen.

## Preferred path

Retain the same unstarted helper if a separately implemented review can establish its original creation UID, complete selected definition, namespace/account identity and current never-started state. Recheck exact Secret absence at review and before any future send. This avoids another helper replacement, but it does not authorize reuse of the original sender.

A successor needs its own durable one-use send record and canonical coordinator claim, derived from the original binding and retained parent record/claim digests. It must preserve the old reserved slot and lost in-memory handoff. No loader may treat saved metadata as that original capability. New authority must distinguish reuse of an acknowledged Pod from creation of a new Pod, and cannot fabricate a configuration acknowledgment.

## Custody and refusal requirements

The private intake pins fifty files: the forty-two earlier records plus the new three-file coordinator, claim, creation record, delivery record, execution record and cache record. Existing ancestor locks must remain held during review. The latest partial owns only an operator lock; its missing acquisition lock and journals must stay missing. Validate empty publisher intent and exact failed delivery/source lineage. Unknown inventory, changed files, busy locks, started/restarted Pods, an unexpected Secret or changed role/state/association must refuse.

Future initialization must use actual fresh runner observations at their use boundary. Preserve the original frozen configuration identity and all historical timestamps. The thirty-second evidence limit and sixty-second native startup budget remain unchanged. Replay and uncertain-send behavior need explicit tests before a new controller can be source-verified.

## Remaining work

The historical three-file view now validates exact hashes, claim, private-file identity, receipt ordering and empty publisher intent while holding all seven existing preparation locks. It preserves the absent acquisition lock/journals. A separate coordinator derives its path from the original binding and latest retained claim digest; its exclusive claim does not reopen or complete the old directory. Normal partial reopening remains unsupported.

`UnstartedPodCustody` pins the open original creation record and authenticated reader, verifies the acknowledged Pod UID, unresolved reserved send, current never-started definition and exact native Secret absence. Its read interval is charged to the existing freshness limit. The returned report grants no retry authority and creates no resource.

`UnstartedSecretReservation` creates a separate canonical record per original creation scope/record digest. Changing the proposed body cannot create another reservation path. It records the original Pod UID as provenance, not a new creation acknowledgment. Reuse and uncertain synchronization preserve the consumed directory. This metadata has no native transport API and cannot serve as a restored sender capability.

Implement the live successor handoff and client authorization/acknowledgment path without touching the old slot. Bind the reservation to the exact configuration, original authenticated client and new coordinator, then compose fresh failed-delivery ancestry and a new reviewed controller. Verify it, independently reconstruct its native scope, publish exact bounds, then seek explicit approval. The existing Failed-Pod replacement contract remains inapplicable to this unstarted state.

SQL proof admission, application removal and final shared teardown remain outside this design. The current runtime remains retained.
