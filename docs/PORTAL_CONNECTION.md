# Connect the local developer workspace

The browser uses a dedicated public client in the existing local identity realm. A separate API listens on `127.0.0.1:58001` with `OIDC_CLIENT_ID=platform-portal`; the CLI keeps `platform-cli`. Both validate the trusted issuer and `platform-api` audience. Existing catalog membership decides each user's team access.

## Completed identity update

The retained server's initial setup form is available and there are no configured administrator credentials. After explicit review, the one-time update used that supported local form, briefly created a randomly named setup administrator, added only [the public portal client](../portal/identity/platform-portal.example.json), checked its exact configuration and removed that setup administrator. No server restart or realm import ran. Existing realm, users, scopes and original clients, including the CLI, matched the saved private representations.

The client permits authorization code with PKCE S256, exactly `http://127.0.0.1:5173/`, its matching origin and the existing `basic`, `platform:read`, `platform:write` scopes. It enables no password, implicit or service-account grants and grants no new team membership. No secret belongs in a browser bundle.

Private realm/client/user/scope representations were saved before the client write. Readback verified only `platform-portal` was added and its three default scopes matched. Removing the exact setup account returned HTTP 204. The final check incorrectly expected the initial welcome form to reappear immediately and failed. Reconciliation confirmed that the same account could no longer authenticate (HTTP 400 `invalid_grant`), then removed its recovery credential file. Both the first result and reconciliation remain private. Setup was not replayed and the server was not restarted. This is a recorded verification limitation, not a reason to recreate administrator access.

Generated credentials, tokens and private representations stay outside Git history and command arguments. The temporary account is gone; future administrative changes need a separately reviewed administrator setup/recovery path.

No AWS, IAM, retained database migration, worker replacement, resource removal or shared teardown is part of this update.

## Run and verify the connection

1. Keep the portal on `127.0.0.1:5173` and its API on `127.0.0.1:58001`.
2. Configure the public values from `portal/.env.example` in ignored `portal/.env.local`.
3. Open `http://127.0.0.1:5173/login/`, choose **Continue to sign-in** and use the existing local developer account through normal browser login.
4. Confirm an authenticated team listing and the real catalog. An empty catalog is valid; never substitute demo services.
5. Verify that readers cannot submit writes, outsiders cannot inspect another team's service, and CLI tokens are rejected by the portal API. Check the inverse client boundary too.
6. Inspect acceptance and immutable same-key retry using a separately named local service request. Preserve its actual pending state; do not start workers, force a success result or claim a cloud deployment.

The connection exercises the existing local catalog. It does not start an unattended cloud lifecycle. Real event/history/proof APIs and cloud deletion/recovery remain separate work.

## Recreated-account connection

The later [recreated-account connection](../evidence/aws-rebuild/portal-connection/README.md) restores the stopped local API and portal listeners from verified source while preserving the existing local catalog, settings, credentials and pending request. A separate AWS-only observer reads the new catalog and actual saved histories through a schema-two initialization binding. The proxy keeps local routes on the original API and sends only AWS discovery/read routes to the observer. No identity-client update, database initialization, migration or new grant is performed.

Both direct and proxied checks pass the same 43 actual PKCE/access conditions; counts overlap. Browser sign-in and switching verify both completed new-account generations and the original accepted local request. The old report-artifact recovery bundle is not assigned to the fresh service. Final owner captures remain deferred.

## Recorded local result

Actual browser developer login, local request acceptance and reader UI inspection work. The API/identity/catalog check passes 30 conditions: real PKCE logins for developer/reader/outsider, same-key replay, changed-input conflict, team-scoped reads/write denials, missing-PKCE and wrong-redirect denials, disabled password grant and both client boundaries. The existing CLI device login still works. Only headless test-created sessions were logged out; the separate browser logout was also checked for immediate data/control clearing.

The first SQL verification tried to read the outbox workflow type through the restricted API identity and was denied. Its grants were not broadened. Independent SQL evidence instead used an operator connection in a server-enforced read-only transaction; HTTP tests continued through the restricted API runtime.

Exactly one service, operation and outbox record were added to the existing local catalog. `portal-connection-api` is generation one, accepted, undelivered, with `ServiceRequestWorkflowV1` and unknown health. Same-key replay added no second request; original teams/memberships are unchanged. No worker was started. This local catalog is separate from the retained AWS experiment catalogs and does not establish a new cloud deployment. [Evidence](../evidence/developer-portal/README.md).
