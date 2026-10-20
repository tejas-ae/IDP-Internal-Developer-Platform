# Developer workspace

An interactive local portal for the existing platform API. The first slice provides a request journey, step inspector, timeline, service catalog, request controls and deterministic demo replay. Demo examples are illustrations, not recorded deployments.

## Run it

Use Node 22.12 or newer. From this repository's `portal` directory:

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

Open **http://127.0.0.1:5173/**. The server binds only to loopback. Demo mode needs no identity server, catalog or AWS access. Create/release/delete demo requests change browser memory only; reload restores the examples. Theme and mode are public local preferences.

```sh
npm test
npm run build
npm run format:check
```

The [portal workflow](../.github/workflows/portal.yml) installs the lockfile, checks formatting, tests request/projection contracts and builds the production bundle. It neither publishes the site nor assumes an AWS role.

## Connect a live catalog

This wiring is prepared; live authentication has not yet been exercised. Keep the existing CLI identity and retained runtime unchanged until the dedicated browser configuration is reviewed.

1. Review [the example public client](identity/platform-portal.example.json) in the existing local `idp` realm. It enables authorization code with PKCE S256, one exact loopback redirect/origin, and the `platform-api` access-token audience. It enables no password, implicit or service-account grant. Do not import or overwrite the retained realm wholesale.
2. Confirm the realm's existing `platform:read` and `platform:write` client scopes, team claims and audience mapping for this client. Verify reader/writer and cross-team denials with designated test users. The example does not grant membership or access by itself.
3. Prepare a separate loopback API on **127.0.0.1:58001**, using the existing restricted API database identity and `OIDC_CLIENT_ID=platform-portal`. Keep issuer/audience verification enabled. The existing API requires an exact authorized-party client ID; the default CLI instance therefore cannot be used unchanged. Do not broaden it to arbitrary clients, migrate a retained catalog, or copy owner credentials into the browser.
4. Copy `.env.example` to `.env.local` in this directory. These are public identity coordinates, never secrets. Restart the portal server, choose **Demo workspace → Sign in to workspace**, and complete the normal browser login.
5. Verify `/api/v1/teams`, a bounded service page and the selected service/operation. Vite proxies only `/api` to the fixed loopback API. The signed-in badge proves browser authentication only; a successful list refresh separately establishes catalog connectivity. Neither proves deployment health.

The SDK keeps tokens in memory. No CLI session file is read, and no token is stored in local/session storage. A reload requires the normal identity flow. Requests omit cookies and refuse redirects. Do not put credentials in any `VITE_` variable: these values become public bundle content. Production hosting needs a reviewed HTTPS origin, API gateway/session design and headers; the local proxy is not a production ingress.

## Supported contracts and limits

| Experience | Current implementation |
| --- | --- |
| Catalog | Team-scoped list, 50 records per page; detail on selection |
| Current request | Selected operation snapshot; unknown states remain unknown |
| Journey | Conceptual dependencies; intermediate completion is never inferred from a later step |
| Timeline | Available acceptance/completion timestamps; no invented live event feed |
| Replay | Explicit illustrative demo events only; real replay needs a history API |
| Create | Maintained `python-http`, `dev`, writer team; service name validated |
| Release | Exact lowercase 40-character commit and expected generation |
| Delete | Named service confirmation and expected generation; request acceptance proves no removal |
| Retry | Owner-bound saved immutable inputs/key in session storage; never mint another key after an unknown reply |
| Health | Last observed service health and timestamp; no global uptime or invented costs |
| Evidence | Link to historical repository records, clearly separate from the selected request |

An unresolved request is retained before sending. A timeout, unknown reply, conflict or catalog error does not clear it. Reopening a request dialog offers the same saved request regardless of the dialog's title. Inspect its displayed label and current catalog state; do not create another key or clear the saved record to work around uncertainty. A successful acceptance clears it before a separate refresh, so a failed refresh is reported as accepted with stale observation. This browser record is not a durable cross-device operations journal.

Live polling is bounded, pauses in hidden tabs and aborts navigation requests; failures retain stale observations with a notice. Current requests cannot activate held executors, reconcile an uncertain cloud write, or tear down the shared environment. Permission enforcement stays in the API. No live mutation was sent while building this slice.

## Capture the first portal evidence

Use your own original screenshots; keep filename, case and bytes. Destination: **`evidence/developer-portal/screenshots/`** in the main repository. Do not include identity tokens, credentials, private catalog rows or unrelated windows.

1. Open the URL above in a wide browser. Keep **Demo workspace** visible. On **Overview**, select **inventory-api** and the **Provision infrastructure** node, with the inspector's **Overview** tab open. Capture the journey and its demo notice.
2. Click **New service**, choose the Python template, configure a demo name, continue to **Review**, and capture the review with **Demo action · browser only** visible. Close it without needing a cloud request.
3. Optional responsive proof: use a narrow browser, open **Architecture**, choose a step and capture its visible inspector below the map. Optional replay proof: **Explore demo replay**, scrub to an early event and capture the labeled event position.

Screenshots establish rendered UI only. They do not prove live login, deployment, removal, costs or learner proficiency. Await review before staging originals. The final demonstration video and live end-to-end evidence remain open.
