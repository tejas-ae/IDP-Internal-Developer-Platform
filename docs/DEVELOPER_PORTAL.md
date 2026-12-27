# Interactive developer portal plan

Status: the first local implementation is available October 19, 2026. The owner's latest priority starts portal work now, superseding the earlier deletion-first restriction for this local UI slice. The existing roadmap entries and backend deletion/recovery obligations remain in place. No cloud hosting, identity change or retained runtime migration is included.

[Run the portal](../portal/README.md) · [verified capabilities and limits](../portal/README.md#supported-contracts-and-limits) · [evidence](../evidence/developer-portal/README.md).

Implemented: responsive React/TypeScript workspace, interactive Journey/inspector, selected request timeline, service catalog, create/release/delete request forms, search, themes and labeled demo replay. Twenty-five local checks and a production build pass; browser checks cover desktop/mobile, demo actions and disconnected live mode. The dedicated PKCE browser client and separate compatible local API are now connected: 39 unit tests and 30 actual identity/API/catalog checks pass, including reader UI controls and logout. One accepted local request remains undelivered with unknown health, separately from retained AWS experiment catalogs. [Connection evidence and setup limitation](../evidence/developer-portal/README.md#authenticated-local-catalog-connection). Real history/replay, step proof links, continuous recovery/hosting, video and independent learning exercises remain open.

The next implemented increment adds [per-service operation snapshots and catalog evidence references](PORTAL_HISTORY.md): 57 portal unit cases, 30 focused backend cases and 21 actual local read conditions pass. Selecting earlier operations preserves current service intent/health and disables lifecycle controls. This is stored operation history, not a complete workflow-event stream or external artifact explorer; those capabilities remain open.

The October 20 increment adds a separate [retained AWS read-only workspace](PORTAL_WORKSPACES.md) using the existing canonical catalog and memberships. The original successful create/release, historical selection, dated health and safe evidence are now visible. Local verification passes 63 portal cases, 40 focused backend cases, 39 actual local PKCE/HTTP conditions and eighteen browser observations; source-bound hosted checks pass 63 portal and 2,700 Python / 49 Terraform mock / six image checks. Counters overlap. No new cloud observation, request, migration, grant or worker replacement occurs. The broader event/artifact/replay, deletion/recovery, video and independent exercise work remains open.

The following [saved workflow-event view](PORTAL_EVENTS.md) reads the original create/release exports through a reviewed private manifest. Timelines distinguish catalog facts from dated workflow events, preserve recorded attempts and show omission counts. Local checks pass 81 portal cases, 68 focused backend cases, 63 actual PKCE/HTTP conditions and nineteen browser observations. These groups overlap. No event collector or external artifact reader is installed. Owner screenshots are deferred until the explicitly announced final portal walkthrough; keep existing capture guides as the checklist for then.

The [operation-report view](PORTAL_ARTIFACTS.md) now connects reviewed published reports to their original operations. It preserves both earlier create stops and the absence readback alongside the final verification; the release shows its own twelve checks and one bounded recovery measurement. Original links use a fixed repository snapshot and separate GitHub access. Local checks pass 107 portal cases/build, 102 focused backend cases, 101 actual PKCE/HTTP conditions and twenty browser observations. Groups overlap. Arbitrary private artifact downloads, recorded playback and the remaining portal scope are still open. No fresh cloud observation or lifecycle execution follows from displaying these reports.

[Recorded workflow replay](PORTAL_REPLAY.md) is now implemented as a separate read-only prefix view. Play/pause, first/previous/next, keyboard scrubbing and reading pace retain original order, IDs, timestamps, attempts and omission counts. The full timeline, current catalog/health and final reports remain outside the cursor. Local and hosted portal checks pass 128 cases/build, including 21 new cursor cases; fifteen actual browser observations cover original create/release and selection clearing. The 329 backend/configuration/workflow blobs match the previously verified source, whose checks remain separate. Dashboard/control-center depth, remaining exploration scope, final responsive/accessibility/failure checks, owner captures/video and original backend lifecycle obligations remain open.

[Dashboard drilldowns and current service details](PORTAL_CONTROL_CENTER.md) now connect cards to useful loaded-service/request views. The control center presents intent/ownership, dated health/age, current-request references, identity details and proof navigation while leaving unavailable observation fields explicit. Local and hosted checks pass 156 portal tests/build, including 28 new cases; twenty-two actual browser observations cover local/AWS records, historical selection, demo filters and both themes in a 319-pixel view. Backend source remains unchanged. Broader exploration/comparison tools, final wide/tablet/accessibility/reduced-motion/failure checks, owner captures/video and original backend lifecycle obligations remain open. No new cloud observation or execution is implied.

Deliver a functioning application that runs locally and integrates with supported platform capabilities. The signature experience is an interactive, evidence-backed view of the service lifecycle: orchestration, infrastructure, build, deployment, reconciliation and recovery. Visual polish supports understanding and diagnosis. A static mockup or disconnected dashboard does not meet this plan.

## Starting point and dependency checks

Re-audit the repository when portal work begins: architecture, roadmap, build log, API/authentication, catalog queries and migrations, CLI, dispatcher/Temporal workers, cloud execution, publication, release/deletion, tests and original evidence. Record a capability matrix distinguishing implemented, experimentally verified, operator-mediated, held and planned behavior.

The current baseline already includes an actual AWS create and subsequent generation-two release, with the original service ownership preserved and worker recovery verified. Release acceptance initially holds delivery until owner activation; this is not an unattended developer release pipeline. Developer deletion acceptance and a local executor with synthetic external absence are verified; actual ordered cloud removal remains pending. The older requirement summary describing all release execution as missing is superseded by [the verified release record](../evidence/service-releases/README.md#actual-subsequent-aws-release-verified). Recheck deletion and all other capabilities at implementation time.

Existing V1 workflow definitions, authorization, generation/idempotency checks, unresolved-writer gates and immutable evidence remain authoritative. UI work adds no direct unhold, arbitrary workflow retry or infrastructure-management shortcut.

## Visual and interaction direction

> The current design is described in [How the portal looks, and why](PORTAL_DESIGN.md). It replaces the first interface from October. The direction below still holds.

Create a distinctive engineering control center: dark-first charcoal/graphite surfaces, a carefully designed light theme, readable typography, generous spacing, soft borders, restrained gradients/shadows and blue/violet/cyan/emerald accents. Use glass effects sparingly. Match the clarity and interaction quality of Linear, Vercel and Stripe without copying their identity. Avoid generic admin templates, excessive neon, oversized cards, clutter and decorative metrics.

Support desktop, tablet and mobile. Provide accessible contrast, focus management, keyboard operation, meaningful loading/error/empty states and reduced-motion support. Important information and every action must remain usable without animation. Keep operational decisions clear in Simple mode; technical diagnostics belong in Engineer mode.

Motion follows observed state: connected SVG paths, subtle active signals, node expansion, navigation transitions and event arrival. Settle animations for held, unknown, disconnected and idle states. Pause off-screen or background activity and measure rendering, payload and polling cost; select performance budgets during implementation. Never animate invented execution progress or suggest a successful external action before evidence exists.

## Product scope

| Experience | Required behavior |
| --- | --- |
| Request Journey — highest priority | Animated connected lifecycle nodes, active-component focus, expandable nodes, useful zoom/pan, and failure/retry/recovery branches. Separate create, release and deletion journeys derived from their actual executors. |
| Step inspector | Overview, Activity, Technical and Evidence tabs. Explain purpose, completion conditions, observed facts and expected next steps separately. Show recorded times/durations, operation/workflow IDs, safe resources, attempts, dependencies, blockers, errors and selected proof where available. Simple/Engineer modes share the same facts. |
| Live timeline | Timestamped events with source, category, status/severity and concise explanation; search/filter, pause auto-scroll, expand allowlisted structured details, copy safe fields and jump to the related step. Handle reconnects and event gaps explicitly. |
| Time Machine | Select historical operations; play, pause, scrub and change speed through actual recorded events; inspect the state known at that point and compare original attempts with recovery. Label history gaps and unavailable playback. Do not invent transitions, timestamps or continuous event coverage. |
| Execution map | Interactive curved SVG system connections and active-system highlighting; click for role, evidence and related events. Adapt to operation type. Distinguish dependency edges from chronological execution edges. |
| Dashboard | Team services; active, recent, held/blocked and failed operations; deployment activity, pending actions, recent events and timestamped health. Every card opens useful details. Show measured durations only; mark unavailable data. API readiness alone is not whole-platform health. |
| Service Control Center | Owner/environment/template, current and historical operations, desired and last verified generations, desired versus observed presence/image/health, source/digest, safe owned-resource references, deployment history, evidence and current restrictions. Display unknown/stale observations and their age explicitly. |
| Request wizard | Supported template → configuration → environment → review → submit, with inline validation, permissions, confirmation, duplicate/lost-response handling and navigation to the accepted operation. Support release/delete forms only through their authorized backend contracts. |
| Failure anatomy | Failed and last verified steps, actual error evidence, known versus suspected impact, possibly created resources, reconciliation status, manual actions and whether a safe supported retry exists. Show uncertain external writes; do not invent a retry action. |
| Exploration tools | Cmd/Ctrl-K command palette, keyboard navigation, deep links to operations/selected steps, evidence explorer, resource ownership graph, trust chain, release comparisons, contextual explanations and purposeful empty states. |
| Operational insights | Bottlenecks, durations, retries and failure trends only when the necessary observations and sample counts exist. Preserve measurement boundaries and distinguish overlapping intervals; never infer speedup or an objective from the existing single experiments. |

The create journey may explain authentication/authorization, durable acceptance/outbox, Temporal/worker, approved Terraform Job and scoped permissions, hosted verification/build, ECR, build admission, Git publication, conditional Application update, Argo/workload, endpoint proof and workflow result. A conceptual component is not automatically a separately timestamped backend step. Render only what the data supports. Release reuses existing ownership; deletion must follow its eventual verified removal protocol rather than the create journey in reverse.

## State and evidence contract

Keep operation state, execution step, handoff status, service intent, health and observation age separate. A held request displays `Accepted — awaiting executor`. A ready/delivered handoff still does not mean deployed or deleted. Historical success does not prove current health, and desired absence does not prove resource removal.

The presentation vocabulary may include pending, running, waiting, held, retrying, recovering, failed, completed, cancelled and unknown. Define a tested projection from actual backend records for each label; leave unsupported classifications unavailable. Do not infer recovering from an increased attempt counter, cancelled from an interrupted browser connection, or completion from elapsed time. Display uncertain interpretation as unknown with its source and observation time.

Each event/evidence projection needs an origin, stable identity, relevant operation/generation, source time when recorded, observation time, safe payload and authority classification. Preserve the distinction among live responses, dated historical proof, explanatory architecture and explicitly synthetic fixtures. Delayed/duplicate events cannot regress a newer observed generation. Keep recorded occurrence order separate from arrival order; show gaps rather than silently filling them. Store no invented start/end times, attempt details or logs.

Existing exported histories and reviewed screenshots are evidence artifacts, not automatically a complete, browser-safe event service. Private Terraform state, raw logs, connection identities and worker configuration must never be served wholesale. Provide explicit safe-field projections and authorized links; browser access to another team's identifiers must not reveal its records.

## Backend integration and gaps

Inspection on October 16 confirms these routes in `src/platform_api/app.py` and team-scoped reads in `src/platform_core/catalog.py`:

| Current contract | Portal use and limits |
| --- | --- |
| `GET /v1/teams` | Caller membership; authorization remains server-enforced. |
| `GET /v1/services?limit=&offset=&archived=` | Visible service list; current maximum page size 100. It is not a global operations or event feed. What is in the archive is left out, and `archived=true` shows only that. |
| `GET /v1/services/{id}` | Desired/observed fields and current operation summary, including observation age. |
| `GET /v1/operations/{id}` | One operation's state/step, generation, accepted/finished times, result, workflow IDs, handoff/attempt/error fields and selected source. It does not expose a complete chronological event stream. |
| `GET /v1/services/{id}/operations?limit=&before_generation=` | Newest-first team-scoped operation snapshots, bounded generation cursor and explicit observation/coverage. |
| `GET /v1/operations/{id}/evidence` | Allowlisted catalog timestamps and validated references; executor source links are fixed to the platform repository. No raw worker results or arbitrary artifact URLs. |
| `GET /v1/templates` | The kinds of services that can be requested. The portal builds its form from this list. An older API without it still offers the web service. |
| `GET /v1/proposals`, `POST /v1/proposals/{id}/confirm`, `POST /v1/proposals/{id}/decline` | What [coding agents](CODING_AGENTS.md) have proposed, with its price. A yes carries the checksum of what the person has read, and exactly that becomes a request. Only the sign-in of the portal can decide. |
| `GET /v1/agents`, `PUT /v1/agents` | Where agents connect, and the switch with which a person stops all of theirs. |
| `GET /v1/spending` | The monthly price of every service of the user's teams, since when it costs that and until when, with the time of the API. The portal multiplies. It is [an estimate, not the bill](SERVICE_REQUESTS.md#what-a-service-costs). |
| `PUT /v1/archive` | The IDs of up to 100 deleted or cancelled services, and whether they go into the archive or come back: all of them or none. It only changes the lists, and repeating it changes nothing. |
| `POST /v1/services` | One of those templates with checked settings, the `dev` environment, real team/name validation and `Idempotency-Key`. No unsupported template options. |
| `POST /v1/services/{id}/releases` | Exact expected generation and `Idempotency-Key`. A full lowercase 40-character source commit is optional, without it the newest checked version is taken. Acceptance is distinct from activation/execution. |
| `PUT /v1/services/{id}/database` | Exact expected generation, `Idempotency-Key` and the ID of a ready database of the same team, or `null` to end its use. The running version is released once more with it. |
| `DELETE /v1/services/{id}?expected_generation=` | Exact current generation and `Idempotency-Key`; never label accepted intent as confirmed removal. |

Persist one request identity through transport retries and reconnects; do not mint another key after a lost response. A definite 409 requires inspecting current state before deciding on a new request. Distinguish 401, 403/404, 409, 422 and temporary 503 responses. Preserve prior verified facts while clearly marking disconnected/stale data.

There is now a local frontend, a per-service operation-list route and a catalog-summary evidence route. There is no general operation feed, complete chronological workflow-event stream, external artifact explorer or detailed telemetry endpoint. Recorded replay and global dashboard totals still need additional trustworthy inputs. Do not estimate global counts from a partially loaded service page or repeatedly scan every service to simulate an event feed.

Design the smallest secure read-only extensions when this work reaches its existing roadmap position: server-side team authorization, field allowlists, bounded pagination/cursors, stable event IDs, explicit history coverage, response-size/rate bounds and tested cross-team denial. Additional collection/storage requires a reviewed migration and truthful collection start; a current snapshot cannot reconstruct missing history. Prefer resilient bounded polling initially where adequate; use SSE only when its event source, authentication, cursor/reconnect behavior and operational load justify it. Cancel on logout/navigation, back off with jitter on failure and pause/background-throttle where appropriate. SSE should resume from a cursor and report retention gaps; do not put bearer tokens in URLs.

The browser talks only to the platform API. Temporal, PostgreSQL, Kubernetes, AWS and privileged GitHub integrations remain behind existing server-side boundaries. Do not bypass the API by embedding operator credentials or querying control planes from the browser.

## Browser authentication

The current CLI uses device authorization and a private local session file. `TokenVerifier` currently pins both issuer/audience and a configured authorized-party client ID. A browser client therefore needs an explicitly reviewed integration; copying CLI tokens or broadly accepting arbitrary clients is not sufficient.

Choose an appropriate OIDC browser flow at implementation time, such as Authorization Code with PKCE through a dedicated client or a same-origin server session. Review issuer/audience/client binding, exact redirects, state/nonce, logout/expiry and token exposure. A cookie session also needs secure cookie and CSRF controls. Constrain origins and avoid wildcard credentialed CORS. Never embed a client secret, reuse the CLI session file, or persist access/refresh tokens in browser local storage by default. Preserve scopes, team isolation and server-side authorization; the UI hiding a control is not a permission check.

## Frontend architecture preferences

React and TypeScript are the preferred starting point; choose Vite or Next.js from actual local/hosting needs when work begins. Consider Tailwind, accessible component primitives, Motion for React, TanStack Query, a small typed API client and Playwright. Add React Flow only if the graph needs exceed simpler SVG; add charts only for measured data. These are preferences to validate, not installed dependencies or fixed versions. Recheck official documentation, compatibility, maintenance and licensing during implementation.

Separate application shell/design tokens, authentication/API client, domain types, lifecycle projection/event normalization, animated primitives, Journey/inspector/timeline, service/dashboard views, replay, diagnostics/evidence, fixture adapters and tests. Domain logic must be testable without rendering or animation. Generate or validate client types against the actual API schema; handle unknown fields/states safely.

## Live and demo experiences

Live mode uses authenticated responses: no fake metrics, fabricated events, simulated request progress or unsupported actions. Display unavailable evidence and capabilities intentionally.

> Implemented on December 26, 2026. [What the demo does today](PORTAL_DEMO.md). It has an address of its own, and there is no switch between the two any more.

Demo mode uses deterministic, visibly labeled local fixtures isolated from live controls and credentials. Include successful creation, slow provisioning, real-shaped worker interruption/recovery, deployment failure, held release and held deletion scenarios. Derive examples from reviewed records where safe, retaining their historical/synthetic classification and source bindings. A demo clock may animate playback; it cannot drive live side effects. Switching to live requires an explicit context change and clears fixture state. Demo mode must work without AWS credentials or new cloud spending.

## Work order inside the existing portal item

1. Audit current contracts, capability support, history gaps, browser authentication and sensitive fields. Record the proposed read model and supported/unsupported interactions.
2. Build the design system and accessible responsive shell, including light/dark themes, motion/reduced-motion behavior and labeled fixture mode.
3. Complete the Request Journey, inspector, timeline and truthful lifecycle projections. This is the primary experience, before expanding the screen count.
4. Connect live API/authentication, supported actions, service/request reads and narrowly scoped secure read-model extensions where required. Show unavailable integration boundaries until implemented.
5. Complete dashboard and Service Control Center using actual data and authorized actions.
6. Add recorded Time Machine replay, architecture/resource/trust graphs, comparisons, command palette, deep links and measured insights; identify unsupported history explicitly.
7. Verify rendered pages and real interactions, fix defects, document startup/integration/limits, and capture reviewed evidence.

These steps describe the portal's internal work. The owner's current priority brings local portal work forward, as recorded above; the overall roadmap entries and unfinished developer deletion/recovery obligations remain in place. Earlier optional capabilities retain their existing positions.

## Verification and completion

- Run type checks/lint, projection/event-ordering and component tests, meaningful browser tests and relevant existing backend authorization/transaction regressions. Preserve original workflows, source-bound reports and previous captures.
- Exercise slow/disconnected API, backend restart, expired session, permission denial, stale generation, lost response/same-key retry, duplicate/out-of-order/gapped events, long waits, held/unknown operations, partial history, empty pages and resumed polling. Verify no duplicate action or unsafe retry appears.
- Inspect actual desktop/tablet/mobile pages, both themes, keyboard/focus/screen-reader behavior, contrast, overflow, reduced motion, graph controls and replay. Motion must not conceal status or degrade responsiveness.
- Demonstrate a locally runnable application with working navigation, supported service reads/create submission, operation observation, contextual inspection, authorized release/delete forms, historical replay when supported, and isolated demo exploration. No claim of unattended production readiness follows from visual completeness.
- Commit working code/configuration and reproducible local setup, API/auth/read-model contracts, supported interaction inventory, explicitly unsupported backend capabilities, verification results and limitations. Keep learning/decision explanations in the separate learning repository.
- Before each manual capture, provide the exact command/page, visible state and destination. Cover dashboard, real request/Journey, inspector/evidence, desired-versus-observed state, failure/hold/recovery, recorded replay, demo label and mobile/reduced-motion behavior. Publish only reviewed original images with report/source/hash bindings; use the existing evidence rules. Add a portal walkthrough to the existing final narrated video, with timestamps/transcript and clear live versus replay/demo labels.

Portal development changes no Terraform/AWS resources and runs no destructive cloud actions. No new cloud deployment, paid hosting or chargeable resource is authorized by this plan addition; obtain explicit approval for such additions when needed. Retain the working environment. Final shared teardown still requires its separate inventory/data-retention/cost review and explicit owner approval.

## Architecture exploration implemented

**Architecture** now has Systems, Trust boundaries and Resource scope perspectives, with a component inspector, designed relationship selection, fixed component guides and exact selected-operation record/reference context. Current catalog intent remains separate from historical inspection. Missing native inventory and effective permission observations remain explicit; this adds no live probes or lifecycle actions. [Contract](PORTAL_ARCHITECTURE.md) and [verification](../evidence/developer-portal/README.md#architecture-roles-and-boundaries). Remaining comparison/navigation/measurement tools will use supported records, followed by final usability/failure checks and the explicitly announced owner screenshot/video walkthrough. Original backend deletion/recovery obligations remain open; final shared teardown has no approval.

## Recorded request comparison implemented

**Requests → Compare requests** compares two different loaded generations of one service through existing read-only evidence summaries. It preserves exact identities, missing-value semantics, original timestamps and requested-versus-admitted references. Intervals include waits; catalog handoff counts are distinct from workflow attempts. The real create/release pair supplies no speedup or trend claim. [Contract](PORTAL_COMPARISON.md) and [verification](../evidence/developer-portal/README.md#compare-recorded-requests). Remaining navigation/deep links and supported insights precede final usability/failure checks and the explicit owner screenshot/video walkthrough. Original backend obligations remain open; final shared teardown still needs explicit approval.

## Keyboard navigation and view links implemented

**Cmd/Ctrl-K** now searches loaded pages, services and exact stored requests, with keyboard selection, focus handling, explicit counts and empty states. **Copy view link** preserves supported workspace/service/operation/step/tab context through strict parsing and bounded resolution; the normal sign-in callback can restore a short-lived validated destination without adding token storage. Unknown records or unsupported steps do not substitute another Journey. [Contract](PORTAL_NAVIGATION.md) and [verification](../evidence/developer-portal/README.md#keyboard-navigation-and-exact-view-links). Supported measurements remain the explicitly bounded intervals and report recovery observation already available; the dataset establishes no trend or speedup. Final usability/accessibility/failure checks precede the explicitly announced owner screenshot/video walkthrough. Original backend obligations remain open, and final shared teardown still needs explicit approval.

## Final read handling reviewed; manual capture checks pending

Temporary history-read failure now retains the last loaded page/time only inside its original active service/client scope. Explicit 401/403/404 refresh/pagination responses clear cached rows; messages match whether records remain. Documentation headings no longer reuse the modal title ID. [Review](PORTAL_REVIEW.md) separates 271 source cases/build, 26 actual React/synthetic-transport scenarios and nineteen earlier-source actual portal observations, including real logout/relogin and an actual 1280-pixel side-by-side Architecture view. [Evidence](../evidence/developer-portal/README.md#final-read-handling-and-walkthrough-preparation) retains original failures and verified hosted reports. Backend/configuration source and both catalogs remain unchanged.

The [final walkthrough plan](PORTAL_WALKTHROUGH.md) now gives exact screenshot states, original-file destination and planned video narration. Fresh phone/tablet, reduced-motion-true and screen-reader checks remain pending. It is not yet the owner capture reminder or a completed recording. Original backend obligations and independent exercises remain open; final shared teardown still requires explicit owner approval.

The final handoff also corrects explicit sign-in after an ended session: await initialization, then check current SDK authentication rather than its old result. A failing adapter regression is preserved; 271 local/hosted cases and four fresh normal reader sign-in observations pass. Original history/report records and the exact linked g1 Evidence view restore. No deliberately forced real expiry or identity-configuration change is claimed.

## Capture session open after scoped layout review

The [responsive follow-up](PORTAL_REVIEW.md#responsive-and-motion-follow-up) checks actual 390/768 demo frames, corrects closed-drawer and palette focus, and verifies actual owner-enabled Reduce Motion through computed styles and zero running animations. Local/exact-source hosted checks pass 271 cases/build with original artifact digests verified. [Evidence](../evidence/developer-portal/README.md#responsive-focus-and-actual-reduced-motion) distinguishes initial dark observations from final light/reduced checks and preserves failures. Physical-device/signed-in narrow comparison and screen-reader behavior remain unverified.

The owner chooses to keep VoiceOver pending and start final screenshots; the explicit reminder and first-state/destination instructions are given. Preserve original filenames/bytes using the [walkthrough route](PORTAL_WALKTHROUGH.md). No new original video/transcript is claimed. [Whole-project status](PROJECT_STATUS.md) retains unfinished live deletion/recovery, optional scope and unanswered exercises. Final shared teardown still needs explicit approval.
