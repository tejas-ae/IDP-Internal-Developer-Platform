# Recovery from unstarted preparation

Status: [foundation source verification passes 4,564 Python / 49 Terraform / 28 container checks](../evidence/aws-rebuild/writer-startup/unstarted-recovery-foundation-source-verification.json). Custody, canonical coordinator, successor sender and controller integration are implemented. [Integrated exact-source verification passes 4,596 Python / 49 Terraform / 28 container checks](../evidence/aws-rebuild/writer-startup/unstarted-sender-controller-source-verification.json), with 446 archived inputs and 1,021 selected cases. Read-only native review and fresh-process scope reconstruction pass. A new [bounded live proposal](CONTINUATION_RECOVERY_WINDOW.md#unstarted-helper-window-prepared-for-review) is prepared; no approval or execution exists.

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

`UnstartedSecretReservation` creates a separate canonical record per original creation scope/record digest. Changing the proposed body cannot create another reservation path. It records the original Pod UID as provenance, not a new creation acknowledgment. Reuse and uncertain synchronization preserve the consumed directory. This journal has no native transport API and cannot serve as a restored sender capability. Its `native_send_authorized: false` field remains a statement about saved metadata: only the original bound in-memory handoff can authorize the fixed client route. Reservation success retains a new nonce; reopening metadata cannot recreate it.

## Integrated send and delivery path

`PreparedSecretRelease` accepts only the concrete successor reservation bound to the same original creation record. For a retained replacement, the new coordinator must be the concrete unstarted successor whose immediately retained preparation is the creation review's historical preparation. The configuration is regenerated from the active plan without preparing or overwriting the old Secret slot. The reservation binds one handoff object; a second object cannot take it over. Dispatch and send claims are persisted before transport. Only the fixed Secret collection POST is authorized, after the empty coordinator assembles. A validated 201 response acknowledges the separate journal; the old unresolved slot remains byte-for-byte unchanged. Uncertain writes, responses and synchronization never release a second attempt.

`UnstartedPublisherDelivery` adds a separate creation gate based on the concrete authenticated custody reader. The normal delivery gate still requires an empty Secret slot. The distinct path accepts the preserved unresolved slot only after rechecking the original never-started Pod and native Secret absence. Historical preparation scopes must match the current coordinator or one of its three locked ancestors. The controller preserves all six failed publishing records, including the latest failed holding job.

The separate [unstarted-helper controller](../evidence/aws-rebuild/writer-startup/unstarted-helper-window.py) composes this path. It reads the current helper; it neither deletes it nor creates a replacement. Its helper wrapper allows GET requests only. One separate reservation, one coordinator, one configuration Secret and one publishing job remain proposed effects; service-only probes/denies and conditional cache restoration follow the existing bounded path. Thirty-second evidence freshness, sixty-second process startup and the 240-second release wait stay unchanged. The previously consumed controller remains untouched.

Verify the integrated source, independently reconstruct its current native scope, publish exact bounds, then seek explicit approval. Implementation and local simulation are not proof of successful live authentication or denial checks. The existing Failed-Pod replacement contract remains inapplicable to this unstarted state.

SQL proof admission, application removal and final shared teardown remain outside this design. The current runtime remains retained.
