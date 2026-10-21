# Read saved workflow events

The portal timeline can now combine catalog acceptance/outcome records with a safe projection of an existing saved AWS workflow history. Each row says **Catalog** or **Saved workflow**. The saved export is dated; opening the timeline does not contact Temporal, AWS or CloudWatch.

## Use the timeline

Choose **Retained AWS · Read only**, select a create or release in **Requests**, then open **Activity** or the timeline below **Overview**. Search by the displayed title or explanation and filter by event status. Clicking a mapped event opens its related inspector Activity view. Unknown activity types remain unmapped rather than being assigned to a misleading step.

Catalog completion and workflow completion have separate timestamps. In the original release, the catalog saved success before the workflow received the activity reply; the saved history later records attempt two. The view shows that recorded attempt without inventing the earlier attempt's individual events or diagnosing its cause from raw error text. Event colors describe individual records, not today's step or workload state. The Journey's current-state projection remains separate.

## Fixed sources and authorization

The optional server setting `PORTAL_HISTORY_MANIFEST` points to a reviewed file inside ignored `.local/`. It requires the existing fixed retained AWS catalog binding. Manifest schema 1 contains `catalog_binding_sha256` and `entries` keyed by operation UUID. Each entry pins `service_id`, `generation`, `workflow_id`, `workflow_run_id`, private `path`, file `sha256` and classification `saved_actual_aws_workflow_history`. Browser input cannot supply a path or source URL.

The manifest bytes are pinned at API startup. Each read rechecks that pin, the existing catalog binding and the selected export's SHA-256. Private paths must resolve inside `.local/`, including symlinks. Reads are bounded to 2 MB and 5,000 raw events; at most 500 safe events are displayed. The current exports are much smaller.

The API authorizes the operation through live database membership and read scope before looking up its history. `GET /v1/workspaces/aws/operations/{id}/events` returns a safe saved view when reviewed evidence exists. `GET /v1/operations/{id}/events` returns explicit unavailable coverage for the separate local operation. Authorized records without a reviewed export have no invented events. Changed sources, identities or inconsistent exports fail unavailable; another team's records return 404.

The history's original operation/generation/workflow input, workflow type and original run ID must match the selected catalog operation. Event IDs must start at one and be contiguous in the raw export; timestamps cannot go backwards, including nanosecond differences. Activity start/completion references must point to their schedule/start records. A terminal export and catalog outcome must agree. These checks establish correspondence to trusted reviewed files, not an independently signed history or new proof that external resources exist.

## What is served

Allowlisted workflow lifecycle, activity lifecycle and signal-receipt records contain stable event IDs, original times, fixed display labels, conceptual step references and recorded start attempts. Worker identities, task queues, inputs, results, credentials, raw errors and failure stacks are omitted. Unknown activity/signal names become fixed generic labels. Internal workflow-task and unsupported event types are omitted with an explicit count. Raw source files are never downloadable through this route.

The browser independently validates operation/run identity, ordering, bounded counts, fixed labels/status/step mappings and terminal consistency. Switching operation/workspace or ending the session cancels the read and clears its event view. Catalog snapshots remain available if the saved view cannot load. This adds no event collection, live event stream, external artifact retrieval, resume/retry action or recorded playback controls.

## Verification and capture timing

The local checks cover source/identity mismatches, missing references, duplicates/gaps, sub-microsecond time reversal, malformed encodings, private-field exclusion, bounded reads, changed manifest/source, path escape, unavailable coverage and scope/team boundaries. Actual API and browser observations are recorded separately from synthetic fixture checks in the evidence index.

Portal owner screenshots are deferred until the final walkthrough. An explicit capture reminder will identify the stable screens, required visible states and original-file destination then. Existing screenshot guides are a checklist for that point; no interim recapture is requested.
