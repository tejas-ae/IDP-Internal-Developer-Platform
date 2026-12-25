# Inspect stored operations and recorded evidence

The portal can now inspect earlier requests for a selected service through the restricted API. This adds a history of stored operation snapshots. It does not reconstruct missing workflow events or enable recorded recovery playback.

## Read contracts

| Route | Behavior |
| --- | --- |
| `GET /v1/services/{id}/operations?limit=25&before_generation=` | Newest generation first; maximum API page size 100. Returns safe operation fields, `next_before_generation`, observation time and `operation_snapshots` coverage. The browser requests 25 rows per page. |
| `GET /v1/operations/{id}/evidence` | Returns acceptance/terminal timestamps and validated source/image references with `catalog_summary` coverage. A finished [service from a template](SERVICE_TEMPLATES.md) adds the names and addresses that its template lists, and a refused one the operator's reason. No raw worker result, arbitrary URL or private log is returned. |

Both routes require read scope and current catalog membership. Another team's record and a missing record return 404. An authorized empty history page returns 200 with no items. Membership checks and the empty-page decision share one SQL statement. No schema or privilege changes are required.

The cursor is the last generation on the previous page. Newer operations inserted between page reads cannot shift the older page or duplicate an already loaded generation. This is bounded keyset pagination, not a frozen database snapshot across requests. The browser validates service/operation identities, decreasing generations, cursor boundaries, page size and source destinations.

## Browser behavior

Open **Requests** or the history panel below **Overview**. Select a service, then an operation. Earlier generations show a visible history notice; release/removal controls stay disabled while inspecting them. Current service intent and health remain separate from the historical request. Return to the current operation before using its supported controls.

History loads when a service is selected. **Refresh history** starts a fresh viewing window and selects the current operation. **Load older operations** extends the window up to 200 records. The observation label refers to the newest page; loading an older page does not silently change its freshness. Errors retain loaded older pages. Navigation, mode changes and logout cancel pending history/evidence reads; signed-out views expose no retained records. Existing current-operation polling continues separately.

Select **Request accepted → Evidence** to inspect the catalog acceptance timestamp. Terminal evidence appears only when a terminal state and finish time are recorded. Safe references may include the requested application revision, recorded executor source, recorded application revision and image digest. Only the executor source links to this platform repository. Application revisions have no invented repository link. A source link identifies code; it does not establish execution or current workload health. References are operation-level unless a recorded timestamp identifies their step.

The profile uses a supplied account username when available, otherwise **Signed-in user**. It does not infer team authority from the old generic Developer persona or from a username. Catalog membership still controls actions.

## Verification boundaries

Local verification passes **57 portal unit cases**, TypeScript/production build, repository source checks and **30 focused backend cases** including the original acceptance regressions. History cases use disposable PostgreSQL catalogs and synthetic earlier generations. They exercise stable pagination after a newer insertion, empty pages, scopes, membership revocation, outsider denial and private-field filtering.

**21 actual local PKCE/API conditions** pass for the existing developer, reader and outsider accounts. The existing generation-one request is returned to developer/reader and refused to the outsider. Before/after read-only row digests match for teams, memberships, services, operations and outbox. Only test-created headless identity sessions are logged out. These checks accept no new request and run no worker or cloud action. Counts overlap in scope and must not be added as unique end-to-end scenarios.

The live catalog contains one pending local operation, so browser inspection establishes its history row and acceptance evidence. Older-generation UI behavior is supported by the read model and unit fixtures, not claimed as a newly observed AWS history. Detailed event collection, external proof artifact retrieval, retained AWS catalog presentation, production hosting, actual deletion/recovery, video and independent exercises remain open. Shared teardown is unapproved.

## Capture the new views

Keep original filenames and bytes in `evidence/developer-portal/screenshots/`. Reuse `portal-connection-api`; submit no new request for a capture.

1. **Requests:** capture Signed in, Service operation history, the named service, generation-one accepted row, observation label and coverage note. With one operation, no older-page control is expected.
2. Click that row, then **Request accepted → Evidence**. Capture the acceptance record and recorded timestamp, the catalog-summary note and the distinction from historical repository evidence. No external execution/source link is expected for this still-pending request.

The earlier reader Services and timeline complement captures can be added separately. No repeated top-of-page Overview capture is required. The [original evidence index](../evidence/developer-portal/README.md) keeps historical screenshots and their original source limits intact.
