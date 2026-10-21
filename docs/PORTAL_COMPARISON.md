# Compare recorded requests

Open **Requests**, choose a service in **Service operation history**, and expand **Compare requests** below it. Choose two different loaded generations as Request A and Request B, or use **Swap requests**. **Inspect request A/B** opens that exact historical Journey. Merely comparing does not change the Journey selection or service intent.

## Scope and references

The view covers only the selected service's loaded history, at most 200 operations through the existing pagination controls. It shows the newest page observation time and retains its original meaning when older pages are appended. A refresh error warns that retained rows may be older. Future, foreign, duplicate and mismatched current identities are excluded. Selecting the same operation twice hides comparison and cancels its reference reads. If a selected operation disappears from loaded history, it stays unresolved rather than silently selecting another.

The disclosure starts closed. Opening a valid pair uses two existing membership-scoped, GET-only evidence reads; closing it, leaving Requests, changing service/workspace or losing the session cancels/clears comparison context through existing hooks. No endpoint, dependency, grant or mutation is added. The catalog remains authoritative for permissions. Existing read-only AWS and historical-mutation restrictions stay in force.

Requested application revision comes from the selected operation. Recorded executor/application revisions and image digest require exact service, operation and generation evidence identity. Both available values can be labeled **Same recorded value** or **Different recorded values**. If either is missing, comparison is unavailable; two missing values are not called equal. Only executor source links to the fixed platform repository. Application-repository mapping and a file/content diff are not supplied.

## Measurement boundaries

| Field | What it means | Limit |
| --- | --- | --- |
| Accepted / finished | Original catalog timestamp strings | Catalog terminal time is separate from workflow acknowledgement and current health |
| Acceptance-to-finish interval | Nonnegative difference for a recorded terminal request, rounded to whole seconds for display | Includes operator holds, dispatch and other waits; not deployment-only time |
| Catalog delivery attempts | Recorded nonnegative handoff count | Not workflow activity attempts, retries or recovery rate |
| Source / image references | Operation-wide recorded identities | Not an attestation of the live image, policy effectiveness or current resource state |

Different request kinds display an explicit warning. The original dataset has one create and one release. They establish no like-for-like benchmark, trend, bottleneck, speedup or reliability objective. Pending/invalid intervals remain unavailable. Comparing or swapping performs no replay, retry, release or removal.

## Empty states and verification

A single local operation cannot form a comparison. Demo services do not have two-generation per-service history; the page explains this without inventing comparative proof or creating another request. Native selectors, disclosure and buttons work with the keyboard. The table has semantic headers/caption and contained horizontal scrolling; page overflow must be checked separately.

Model tests exercise scope rejection, pair identity, missing/invalid intervals, original values, reference identity and missing-value semantics. Local browser observations and exact-source hosted verification are recorded in the [evidence index](../evidence/developer-portal/README.md). Model tests do not establish actual browser races or authorization scenarios; those remain separate checks.

Owner screenshots remain deferred until the explicitly announced final walkthrough. Internal previews are QA only. At that time capture instructions will identify the exact pair, visible warning, relevant fields and original-file destination. Final shared teardown still requires explicit owner approval.
