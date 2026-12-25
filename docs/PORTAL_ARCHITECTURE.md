# Explore platform architecture

Open **Architecture**, choose a service, then use **Systems**, **Trust boundaries** or **Resource scope**. **Choose request** opens stored operation history. Inspecting an earlier request preserves current catalog intent separately.

## What the three views mean

| View | Meaning | What it cannot establish |
| --- | --- | --- |
| Systems | Maintained responsibilities and designed relationships between identity, API, catalog/outbox, workflow/worker, Terraform runner, build/registry, desired Git configuration, Argo CD/Kubernetes and outcome verification | Live connections, exact execution order or component health |
| Trust boundaries | Where identity, team scope, durable identity, infrastructure authority, image admission, Git publication and independent verification belong | Actual effective IAM, Kubernetes, database or identity-provider permission checks |
| Resource scope | Catalog metadata and eight expected service resource categories | Native identifiers, incarnations, owner bindings, observed presence or completed removal |

A [service that only needs Terraform](SERVICE_TEMPLATES.md) has its own shorter map: the catalog, the operator with Terraform, the AWS resources and the comparison afterwards. It shows no build, Git or cluster, because none of them has a part in it.

Release omits the provisioning relationship. Build results enter the workflow through separately admitted proof; the graph does not claim that the workflow dispatches a build. Removal shows a partial separately gated desired-withdrawal and absence-verification design. It is not the full ordered removal protocol, and it authorizes no action. Final shared teardown still requires explicit owner approval.

## Inspect a component

Select a component or expand **Designed relationships** and choose a connection. The inspector receives keyboard focus and explains its responsibility, authority boundary and limits. Desktop maps scroll within their own container; narrow screens use a component list. Native buttons and a relationship list provide the same selection path without reading the decorative SVG. Scrolling respects reduced-motion preferences; that preference has not yet received an actual browser scenario.

Related saved workflow records use the existing allowlisted projection and exact selected operation. They preserve original event identity, timestamp strings and attempt details; the first four appear here and the full timeline retains the remainder. Mapping a record to a conceptual role does not prove every named system executed. Missing records do not establish absence. Coverage and read time remain visible.

**Operation-wide source/image references** belong to the whole selected request, not the selected component. **Open operation evidence** preserves the historical selection. **Open full timeline** clears stale search/status filters. Guides link to maintained repository documentation and are mutable guidance, not immutable execution proof.

No new API, resource inventory, permission probe, network client or dependency is added. Existing session, team, read-only retained workspace and historical mutation restrictions stay in force. Demo context is illustrative; it supplies no reviewed saved workflow records or native ownership proof.

## Verification and captures

Model tests cover scope rejection, generation identity, operation-specific edges, safe event/reference selection and finite graph geometry. Actual local browser observations and hosted source-bound receipts are recorded separately in the [evidence index](../evidence/developer-portal/README.md). No fresh backend or cloud verification is implied.

Owner screenshots remain deferred until the explicitly announced final portal walkthrough. Internal previews are QA only. At that time the capture instructions will name the exact perspectives, selected operation, inspector state and original-file destination. No interim capture or new request is needed.
