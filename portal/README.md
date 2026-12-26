# Developer workspace

An interactive portal for the platform API, with a home page in front of it and a [demo](../docs/PORTAL_DEMO.md) that needs neither an account nor a server. It has a request journey, step inspector, timeline, service catalog and request controls. What the demo shows is made up in the browser and proves no deployment.

The first screen shows the journey of one request as a line through six flat shapes. A filled shape is recorded, an orange one is in progress and a dotted one is not established. Each shape is a button, and the details of the selected step are below it, with arrow-key tabs. [How it looks, and why](../docs/PORTAL_DESIGN.md)

## Run it

Use Node 22.12 or newer. From this repository's `portal` directory:

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

| Address | What opens |
| --- | --- |
| **http://127.0.0.1:5173/** | The home page with both ways in |
| **http://127.0.0.1:5173/demo/** | The demo. It needs no identity server, catalog or AWS access |
| **http://127.0.0.1:5173/login/** | The sign-in for people with an account |
| **http://127.0.0.1:5173/app/** | The portal, or the sign-in page as long as nobody is signed in |

The server binds only to loopback. What somebody does in the demo stays in the session storage of that browser tab. A reload keeps it, **Start over** and closing the tab end it. The theme is a public local preference. [How to put the site online](../docs/PORTAL_DEMO.md#put-the-site-online)

```sh
npm test
npm run build
npm run format:check
```

The [portal workflow](../.github/workflows/portal.yml) installs the lockfile, checks formatting, tests request/projection contracts and builds the production bundle. It neither publishes the site nor assumes an AWS role.

## Connect a live catalog

The dedicated client and local connection are now exercised. [Connection details and the recorded setup limitation](../docs/PORTAL_CONNECTION.md) preserve the additive update, temporary-account removal, permission checks and the unchanged CLI boundary.

1. Start the existing local database and identity server using the project's setup guide. Keep their persisted volumes and existing realm. Do not re-import or reset the realm for portal startup.
2. From the repository root, start the separate portal API:

   ```sh
   OIDC_CLIENT_ID=platform-portal .venv/bin/uvicorn platform_api.app:create_app --factory --host 127.0.0.1 --port 58001 --no-access-log
   ```

   It uses the existing restricted API database identity and the default local catalog, without migration or worker startup. The CLI's `platform-cli` configuration remains unchanged.
3. Copy `.env.example` to ignored `.env.local` in this portal directory, then run `npm run dev`. These are public identity coordinates, never secrets.
4. Open **http://127.0.0.1:5173/login/** and choose **Continue to sign-in**. Use the existing local developer account and its private local password. Readers can inspect their own team; their create/release/delete controls are disabled. An outsider sees only their own team. No new membership is granted by the client.
5. Confirm the authenticated team listing and real catalog. An empty catalog is valid. Vite proxies only `/api` to the fixed loopback API. Your name in the top bar proves browser authentication; a successful refresh separately establishes catalog connectivity. Neither proves deployment health.

A new installation gets [the portal's public client](identity/platform-portal.example.json) with `make identity-up`. Keycloak imports a realm only once, so an existing realm needs it added by an authorized Keycloak administrator. Confirm its exact redirect/origin, PKCE S256, `platform-api` audience and existing `basic`, `platform:read`, `platform:write` default scopes. Do not overwrite the realm or reuse CLI session files. The example grants no team membership. Existing setup has no retained administrator account; any future privileged change needs its own reviewed recovery path.

The SDK keeps tokens in memory. No CLI session file is read, and no token is stored in local/session storage. A reload requires the normal identity flow. Requests omit cookies and refuse redirects. Do not put credentials in any `VITE_` variable: these values become public bundle content. Production hosting needs a reviewed HTTPS origin, API gateway/session design and headers; the local proxy is not a production ingress.

## Supported contracts and limits

| Experience | Current implementation |
| --- | --- |
| Catalog | Team-scoped list, 50 records per page; detail on selection |
| Dashboard cards | Open Services or the filtered current requests of the services on this page |
| Service control center | Current intent/ownership, dated health and age, current request/source/image references, proof navigation and explicit missing observation fields |
| Current request | Selected current or historical operation snapshot; unknown states remain unknown |
| Operation history | Per-service stored requests, 25 per page, up to 200 loaded; explicit refresh and generation cursor |
| Journey | Conceptual dependencies; intermediate completion is never inferred from a later step |
| Timeline | Catalog snapshots plus bounded reviewed saved workflow events when configured; each source is labeled |
| Replay | Any finished request of the demo, and separately the read-only recorded workflow playback with original IDs, timestamps, attempts and explicit omissions |
| Create | Maintained `python-http`, `dev`, writer team; service name validated |
| Release | Exact lowercase 40-character commit and expected generation |
| Delete | Named service confirmation and expected generation; request acceptance proves no removal |
| Retry | Owner-bound saved immutable inputs/key in session storage; never mint another key after an unknown reply |
| Health | Last observed service health and timestamp; no global uptime or invented costs |
| Evidence | Catalog timestamps/source references plus reviewed operation-report summaries when configured; historical outcomes remain separate from current health |

An unresolved request is retained before sending. A timeout, unknown reply, conflict or catalog error does not clear it. Reopening a request dialog offers the same saved request regardless of the dialog's title. Inspect its displayed label and current catalog state; do not create another key or clear the saved record to work around uncertainty. A successful acceptance clears it before a separate refresh, so a failed refresh is reported as accepted with stale observation. This browser record is not a durable cross-device operations journal.

Live polling is bounded, pauses in hidden tabs and aborts navigation requests; failures retain stale observations with a notice. Current requests cannot activate held executors, reconcile an uncertain cloud write, or tear down the shared environment. Permission enforcement stays in the API. One real local create request was accepted and retained as `portal-connection-api`; its local workflow remains undelivered with unknown health. No cloud deployment, service removal or shared teardown ran. This is separate from the retained AWS experiment catalogs.

[History and evidence contracts](../docs/PORTAL_HISTORY.md) describe the new read-only routes, cursor/permission boundaries and explicit history gaps. Earlier operations disable release/removal controls. The [new capture guide](../docs/PORTAL_HISTORY.md#capture-the-new-views) covers Requests and the selected operation's Evidence tab without submitting another request.

## Capture the first portal evidence

Capture timing: portal screenshots are deferred until the final walkthrough. The following instructions and later capture guides are a checklist for the explicitly announced final capture session. No interim screenshots are requested.

Use your own original screenshots; keep filename, case and bytes. Destination: **`evidence/developer-portal/screenshots/`** in the main repository. Do not include identity tokens, credentials, private catalog rows or unrelated windows.

1. Open the demo in a wide browser and keep the strip at the top visible. On **Overview**, select **inventory-api** and the **Provision infrastructure** node, with the inspector's **Overview** tab open. Capture the journey.
2. Click **New service**, choose a kind of service, configure a demo name, continue to **Review**, and capture the review with **Demo, nothing leaves this browser** visible.
3. Optional responsive proof: use a narrow browser, open **Architecture**, choose a step and capture its visible inspector below the map. Optional replay proof: open a finished service, choose **Watch replay**, scrub to an early line and capture its position.

Screenshots establish rendered UI only. They do not prove live login, deployment, removal, costs or learner proficiency. Await review before staging originals. The final demonstration video and live end-to-end evidence remain open.

## Capture connected workspace evidence

Use the same `evidence/developer-portal/screenshots/` destination and preserve original names/bytes. The [demo images](../evidence/developer-portal/README.md#original-demo-workspace-captures) and [signed-in local Overview images](../evidence/developer-portal/README.md#original-live-overview-captures) are reviewed. The live Overview does not need repeating. Reader Services controls and the request timeline remain outside the current images. Use the live workspace; the shared Developer persona does not identify an account or team role.

1. Reader proof: sign in as the existing `reader`, open **Services**, and capture **Signed in**, `portal-connection-api`, its disabled release/delete controls and **Read-only team access**. Never include the password form or credential file.
2. Timeline complement: as the existing `developer`, open **Overview**, select `portal-connection-api` and scroll below the journey to **Request timeline**. Capture the accepted-request row and its timestamp. The banner's Last list observation time is a different observation. The top-of-page accepted request and inspector already have reviewed originals. Health remains **unknown / No observation**; do not call this a deployment screenshot.

Do not submit another request just to reproduce a screenshot. Reopen the retained generation-one record. Current access proves only this local catalog connection; no new AWS observation is established.
## Inspect recorded AWS work

Open the button with your name in the top bar after sign-in and choose **Retained AWS · Read only** when the server advertises it. This separate view reads existing records, including the original create and release. All lifecycle controls are disabled. Health uses its original observation date; refreshing the catalog does not check AWS. The [workspace guide](../docs/PORTAL_WORKSPACES.md) covers optional private server binding, read-only enforcement, switching and exact owner captures.

The [saved-event guide](../docs/PORTAL_EVENTS.md) adds the optional private history manifest, source labels, event omissions, recorded attempts and safe timeline/inspector behavior. It reads original exports without contacting Temporal or AWS. Raw payloads and artifact files are not exposed.

The [operation-report guide](../docs/PORTAL_ARTIFACTS.md) adds the optional private report manifest. In **Overview → Evidence**, expand **Recorded verification reports** for the selected operation. The original create retains two stops, an earlier readback and final verification; the release has its own twelve-check report and one recorded recovery interval. Fixed links open committed originals through separate GitHub access. Raw private files are not served, and these historical reports do not establish current health. Owner captures remain deferred until the final walkthrough.

The [recorded-replay guide](../docs/PORTAL_REPLAY.md) covers **Recorded replay** on Overview, Requests and Activity. Open a reviewed operation, then play, pause, step or scrub through included workflow events. Reading pace skips recorded time gaps. The prefix retains original IDs/timestamps/attempts and omissions; current catalog, health, full timeline and final reports remain separate. This sends no execution or retry request. Changing operation/workspace or leaving replay pages clears the cursor. The local pending request has no saved history and explicitly has no replay. Final owner captures remain deferred.

The [control-center guide](../docs/PORTAL_CONTROL_CENTER.md) explains dashboard drilldowns and current service details. **Services** keeps desired presence/generation separate from dated health, approximate age and missing presence/verified-generation/inventory data. Source/image references bind to the current request, even while the Journey inspects an older generation. **Inspect proof** opens current Evidence. Request filters show only loaded current snapshots and their coverage. Existing team, historical-selection and read-only AWS restrictions remain in force.

The [architecture explorer guide](../docs/PORTAL_ARCHITECTURE.md) covers **Architecture → Systems / Trust boundaries / Resource scope**. Choose a service and stored operation, inspect a role or designed relationship, then open its operation evidence or full timeline. Design links do not establish live connectivity, execution order or effective policies. Resource categories supply no independently verified native ownership or current presence. The desktop graph and narrow component list share keyboard-accessible selection. Owner captures remain deferred until the explicit final-walkthrough reminder.

The [request comparison guide](../docs/PORTAL_COMPARISON.md) covers **Requests → Compare requests**. Choose two different loaded generations of one service, swap them or inspect either exact Journey. Original references and timestamp strings stay bound to each operation; missing values remain comparison-unavailable. Acceptance-to-finish intervals include waits and differ from deployment-only measurements. The single create/release pair establishes no speedup or trend. Owner screenshots remain deferred until the explicit final-walkthrough reminder.

The [navigation guide](../docs/PORTAL_NAVIGATION.md) covers **Cmd/Ctrl-K** search and **Copy view link**. Search loaded pages, services and requests with arrow keys, Enter and Escape. Copy a historical request's exact step/tab without including sign-in query parameters. Links select an existing workspace/mode and resolve through authorized loaded records; unavailable records/steps show a notice rather than a different request. Normal sign-in can restore a validated destination for up to ten minutes. Loopback links require the local portal and independent access. Owner captures remain deferred until the explicit final-walkthrough reminder.

## Final review and walkthrough

History refresh retains the last successful window and observation time only for the same active service/client. Explicit 401/403/404 refresh/pagination replies withdraw it. The [review guide](../docs/PORTAL_REVIEW.md) distinguishes 271 source cases, the separate [26-scenario production-hook harness with simulated transport](qa/README.md), actual signed-in observations and remaining manual checks. The harness has its own loopback port and no API proxy or identity login; `npm run build` checks its types without bundling it into the product.

The [screenshot/video route](../docs/PORTAL_WALKTHROUGH.md) is prepared, with planned offsets rather than actual recording chapters. Owner captures remain deferred until the explicit reminder after remaining phone/tablet, motion and accessibility checks. A script is not a published recording or proof of independent mastery.

Explicit sign-in checks the SDK’s current authenticated state after initialization, so a previously successful initialization cannot suppress login after a session ends. Passive authentication checks do not redirect. The reproduced regression, normal-login follow-up and actual expiry-test limits are retained in the review evidence.

The final screenshot session is now explicitly announced after scoped responsive/reduced-motion review; the owner keeps VoiceOver pending. Begin with Retained AWS Services and preserve original filenames/bytes using the [capture route](../docs/PORTAL_WALKTHROUGH.md). [Whole-project status](../docs/PROJECT_STATUS.md) separates this local portal from unfinished live deletion/recovery and independent reproduction.
