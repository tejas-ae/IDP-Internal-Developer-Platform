# Dashboard drilldowns and service control center

Overview's service and health cards open **Services**. **Awaiting operator** and **Needs attention** open **Requests** with the corresponding filter. Requests shows only current operation snapshots already loaded for services on this catalog page, with the loaded-request/service counts and an explicit coverage warning. No matching loaded rows does not mean the team has no matching requests. Demo mode uses the same filters over labeled illustrative records.

## Current service facts

On **Services**, use **Control center service** to select a loaded service. The control center shows owner team, environment, template, desired presence/generation and catalog creation time. It separates these intent fields from recorded health, observation time and approximate age according to the browser clock. Invalid or missing dates stay unavailable; future dates show a clock difference. No freshness objective is inferred from age.

Resource presence, verified generation and resource inventory are explicitly **Not supplied by this API**. A recorded healthy value, desired absence or successful request cannot fill those gaps. No new workload or cloud observation runs.

The latest-request section uses the service's current generation and operation identity. A separately selected older Journey does not replace it. It shows acceptance/finish dates, recorded status and catalog interval. **Inspect latest request** returns to the current Journey; **Inspect proof** opens its Evidence tab. Earlier-operation selection keeps mutation controls disabled until the current request is selected again.

Recorded source/image references use the existing evidence endpoint with a separate current-operation selection. Service, operation and generation must match before rendering them. Executor source alone has this platform repository's validated link; application revisions have no invented repository destination. Source/image values describe the recorded current request, not a fresh observation of the running workload. Raw results and private connection details are not displayed.

Existing team permissions, expected-generation checks, pending immutable retries and read-only AWS controls remain authoritative. The control center adds no request-submission path or permission. Existing release/removal buttons retain their original callbacks and restrictions. They cannot unhold executors or remove shared project infrastructure.

## Verification and limitations

Source checks cover current-request identity, older/off-page/duplicate snapshots, held/failure/reconciliation categories, terminal priority, evidence selection and observation-age boundaries. Actual browser review covers the local pending request, original AWS release, historical selection, proof navigation, disabled controls and nonzero demo filters. Groups and synthetic fixtures remain distinct from actual catalog evidence.

The review found and corrected a narrow demo-header overflow without hiding page overflow: allow the breadcrumb to shrink and keep the hidden skip link within the viewport. Both themes and the actual narrow 319-pixel view are inspected. A fresh wide/tablet, screen-reader or reduced-motion review remains part of final portal verification.

This frontend increment reuses existing API contracts and introduces no dependency, endpoint, schema, grant, identity change or worker replacement. Backend/configuration/workflow source identities are compared with their previously verified revision; earlier backend checks retain their original source binding.

Owner screenshots remain deferred until the explicit final portal walkthrough reminder. Internal previews are separate from owner evidence. No new service request, AWS/Temporal/CloudWatch query or teardown is needed for these views.
