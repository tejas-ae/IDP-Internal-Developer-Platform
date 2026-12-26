# Local and retained AWS workspaces

The portal can read the existing AWS experiment catalog alongside local development. **Retained AWS · Read only** shows the saved create and release, their timestamps and safe evidence references. Reading a healthy record from October 16 does not check whether its workload is healthy today.

## Use the view

1. Open the local portal and sign in with an existing team account.
2. Open the button with your name in the top bar. Under **Which catalog**, choose **Retained AWS · Read only**.
3. Open **Requests** to select generation two (release) or generation one (create). Return to **Overview** for the selected operation's journey and **Evidence** tab.
4. Open **Services** to see recorded health and its observation date. New service, release and deletion controls are disabled even for a team writer.
5. Choose **Local development** to return to the separate local request. Switching discards displayed services, operations, history and evidence; it preserves saved local retry identities. No AWS operation is submitted by switching.

## Server selection

AWS routes are optional. The dedicated local API starts with `OIDC_CLIENT_ID=platform-portal` and `PORTAL_AWS_BINDING` pointing to a reviewed JSON file inside the repository's ignored `.local/` directory. Never put database names or credentials in browser configuration. The normal local API remains usable without this option.

The private binding contains schema version 1, SHA-256 digests named `selection_sha256`, `report_sha256` and `journal_sha256`, and the previously reviewed `database`, `database_oid` and `database_owner`. Prepare it from the existing selection, successful adoption receipt, original release journal and a read-only database identity observation. This file selects existing records; preparing it does not authorize migrations, permission changes or worker replacement.

Startup verifies the fixed `.local/catalog-cutover/current.json` selection, its referenced receipt, and `.local/cloud/aws-release-fixture.json`. They must agree on the canonical database, successful create/release journal, receipt revision, source and selected workers. Receipt paths must stay inside `.local/`. Historical source hashes identify the earlier adoption; they are not compared to newly changed portal source files.

A separate pool uses the existing API database identity with read-only transactions. Startup and each AWS read check the pinned files, database OID, owner and schema revision. A changed/missing binding returns unavailable; no alternative catalog is selected. There is no schema upgrade or new grant. Read-only transactions block accidental writes through this pool; the API identity's other existing privileges are not revoked globally.

## Recreated account without historical adoption

A catalog initialized directly in a recreated account has no historical adoption or cutover receipt. Binding schema 2 selects its actual initialization result and original initialization selection, account context and successful generation-two service journal. All files are private and hash-pinned. It checks the original database name/OID, loopback host/port, schema revision, fresh initialization, matching source hashes, account/principal context and verified create/release. The ordinary native owner/revision/read-only check still runs on startup and every read. This path performs no migration or permission update and cannot substitute the local workspace database.

Use a separate API with `PORTAL_AWS_ONLY=1` and its reviewed binding. It opens only the retained read-only pool, refuses local routes and every write method, and checks that pool for readiness. The ordinary API remains unchanged. Its local connection settings are not opened in this mode; an unused primary database name is a configuration placeholder, not a created or copied catalog.

The development proxy keeps `/api` on the existing local API. The more specific `/api/v1/workspaces` prefix uses `PORTAL_AWS_API_ORIGIN` when configured. These server-only values may come from the ignored portal environment file; they are not `VITE_*` browser settings. Both targets accept only an explicit HTTP port on `127.0.0.1`, without credentials, paths, queries or fragments. Local records and saved local retry identities therefore keep their original API, while AWS discovery and reads use the new observer.

Local verification passes twenty-nine focused backend cases, including fifteen initialization-binding cases and six AWS-only API cases, with two existing PostgreSQL integration cases reserved for hosted verification. All 281 portal cases, the production build and formatting pass; ten new cases cover proxy-origin selection. Initial local test-double and formatting failures are corrected before these passing checks. Subsequent hosted verification passes 3,939 Python cases, 49 Terraform mocks, 28 container checks and 281 portal cases. The actual observer, proxy and browser checks now pass; [the connection receipt](../evidence/aws-rebuild/portal-connection/README.md) preserves the original failed preparations, restored stopped listeners and unchanged catalog snapshots. Fresh report-card binding remains separate because this create has no historical recovery chain.

## HTTP and browser boundaries

`GET /v1/workspaces` advertises fixed workspace IDs and whether they are read only. It exposes no database address or credentials. AWS appears only when configured and the caller has current membership there.

The six read routes use `/v1/workspaces/aws` followed by `/teams`, `/services`, `/services/{id}`, `/services/{id}/operations`, `/operations/{id}` or `/operations/{id}/evidence`. They require the existing read scope and database membership. There are no write handlers under this prefix. Operation details use an allowlist; raw worker results, request bodies and retry keys are excluded. The local routes retain their existing behavior.

Each browser client captures one fixed prefix. Switching remounts the workspace and cancels its reads, preventing late responses or equal identifiers from mixing catalog state. Discovery is separate from the service polling loop. Mutation submission requires local mode and the correct team role; the request validator also rejects AWS write paths before sending them. Switching is blocked while a submission is in progress.

## Verification and limits

The initial local verification passes 63 portal cases, formatting and production build, 40 focused backend cases and 39 actual PKCE/HTTP conditions. Disposable databases exercise read-only SQL enforcement, catalog isolation, scopes, membership and write-method refusal. Actual HTTP checks read the original AWS create/release and compare both retained catalogs' row and identity digests before and after. No new request or AWS call runs.

The browser separately verifies writer sign-in, scoped switching, two real recorded generations, historical evidence, recorded health dates and disabled AWS controls. These records do not establish fresh cloud health, detailed intermediate event collection, artifact retrieval, recovery playback or independent learner proficiency. Original cloud deletion/recovery obligations, final video and explicitly approved shared teardown remain separate work.

## Owner screenshots

The owner has deferred portal captures until the final walkthrough. Keep this checklist for the explicitly announced final capture session; no interim recapture is needed. The later [saved-event timeline](PORTAL_EVENTS.md) belongs in that final checklist too.

Save the original files, with their original names and bytes, in `evidence/developer-portal/screenshots/`. Do not include credentials, identity login pages, address bars with authorization codes or private configuration.

1. **Retained AWS → Services:** include **AWS / RECORDED**, the dated health record and the control center with disabled release/deletion buttons.
2. **Retained AWS → Requests:** include both generation-two release and generation-one create, their recorded intervals, the observation label and coverage note.
3. Select generation one, then **Overview → Request accepted → Evidence**. Include the historical-generation notice and dated evidence. Source references identify recorded code; the capture should retain that limitation.

These complement earlier local request captures. Internal browser previews are verification aids and are not owner-supplied screenshot evidence.
