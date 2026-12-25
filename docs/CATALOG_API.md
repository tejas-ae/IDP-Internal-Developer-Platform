# Catalog API and Developer Commands

The local platform accepts a team-owned service request and preserves it across process and database restarts. Keycloak handles login. PostgreSQL stores ownership, service state, operation history, and its workflow handoff. Start the [dispatcher and worker](WORKFLOWS.md) to advance accepted requests through durable execution.

## Start and sign in

Use [the environment setup](LOCAL_SETUP.md) first. From the repository root:

    make setup
    make catalog-init
    make identity-up
    make api

Leave the API running and use another terminal in the same directory:

    uv run --locked idp login
    uv run --locked idp teams
    uv run --locked idp create orders --team demo-team --request-key orders-first-request
    uv run --locked idp list

Login opens the provider's verification page. Confirm the displayed code and sign in as `developer`, using `.local/secrets/developer-password`. View that file privately; exclude credentials and codes from screenshots and recordings. With `--no-browser`, open the displayed address yourself.

The CLI uses a device authorization grant. Password entry happens on the provider page. After approval, the CLI receives an access token, checks that the API accepts it, and saves a private session at `~/.config/internal-platform/session.json`. Set `IDP_TOKEN_FILE` for another location and `IDP_API_URL` for another API address. Tokens last five minutes; sign in again after expiration. Refresh tokens are not persisted. `idp logout` removes the local session; the provider's browser session expires independently.

PostgreSQL listens on `127.0.0.1:55432`, Keycloak on `127.0.0.1:58080`, and the API on `127.0.0.1:58000`. The API refuses startup with an outdated schema. `/health/ready` checks schema readiness; `/health/live` checks whether the process responds. Remote API and issuer URLs must use HTTPS. The loopback HTTP exception and Keycloak `start-dev` profile are for local development.

## Inspect and retry

The create result contains `service_id`, `operation_id`, `accepted_at`, `state`, `replayed`, and `request_key`. Replace the UUID placeholders below with those returned IDs:

    uv run --locked idp inspect SERVICE_UUID
    uv run --locked idp operation OPERATION_UUID
    uv run --locked idp follow OPERATION_UUID --timeout 10

A new service has desired state `present`, observed health `unknown`, and no observation timestamp. Its operation is `accepted`. HTTP 202 records acceptance; it does not establish a running endpoint. `follow` reports execution and delivery changes even within the same operation state. It exits with code 2 when observation times out and leaves execution active. Release and delete commands arrive with their workflow implementations.

Reuse the same request key when a response is lost. The CLI prints it before sending, including when sending fails. Identical normalized inputs return the original operation. Changing inputs with that key returns 409. Keys are scoped to team, issuer, and subject. A different key cannot reserve the same service name within a team and environment.

## Access and storage rules

| Boundary | Implemented rule |
| --- | --- |
| Authentication | Configured provider keys; RS256 signature, issuer, API audience, expiration, issue time, subject, access-token type, and allowed client checked |
| Scopes | `platform:read` for reads; `platform:write` for creation |
| Ownership | Current catalog membership checked on each request; token-supplied team and role claims confer no permission |
| Roles | Readers inspect their team's records; writers also create |
| Isolation | Lists include caller-visible teams only; another team's service or operation returns 404 |
| Inputs | A [reviewed template](SERVICE_TEMPLATES.md) with only the settings and values that its form offers, `python-http` when none is named; `dev` environment; names trimmed and converted to lowercase; unsupported choices and fields rejected |
| Acceptance | Service, operation, and outbox insert commit together; failure rolls back all three |
| Runtime permissions | API reads memberships and records and inserts acceptance fields; it cannot alter ownership, schema, execution results, or delivery acknowledgments |

The demo `outsider` belongs to `other-team`. The demo `reader` can read `demo-team` but cannot create there. Their password files use their usernames. An operator changes membership through `platform_core.admin.grant_member` using the verified issuer and subject, with schema-owner credentials. There is no developer permission-management endpoint. A check already performed by an in-flight request can precede a concurrent revocation; subsequent checks observe the new membership.

`catalog-init` creates separate owner, API, dispatcher, and worker database identities, applies Alembic migrations, and explicitly seeds demonstration memberships. It uses the local administrative identity. The API uses `idp_catalog_api`. Requests have separate operation history, desired service state, and timestamped observations. The outbox has one row per operation and a stable workflow identity derived from service ID and generation. No workflow starts inside the request transaction.

## Endpoints and errors

| Method and path | Result |
| --- | --- |
| `GET /v1/teams` | Caller memberships |
| `GET /v1/templates` | Every kind of service with its form, cost and what a removal does |
| `POST /v1/services` | Durable acceptance, HTTP 202; requires `Idempotency-Key`. Templates other than `python-http` wait for an operator |
| `GET /v1/services?limit=50&offset=0` | Caller-visible services with the state of their current request and the [last answer of the service](HEALTH_CHECK.md); maximum page size 100 |
| `GET /v1/services/{id}` | Desired state, recorded observation, last answer, and current operation |
| `GET /v1/operations/{id}` | Historical operation status and workflow identity |

Missing or invalid credentials return 401; insufficient scope or team write permission returns 403; conflicts return 409; invalid inputs return 422. Temporary catalog or key-fetch failures return 503. Retry uncertain creation with its original key.

## Verification and recovery

    make check
    make test
    uv run --locked pytest -m integration
    make catalog-check

Integration tests create and remove a separate temporary database. The full check also exercises real provider forms and CLI login, tests restricted users, restarts an isolated API process, and restarts the shared local PostgreSQL container. Run it when a brief interruption to local database connections is acceptable. It removes its test database and session files while preserving the main catalog and named volume.

Reviewed results live in [catalog evidence](../evidence/catalog-api/README.md). Raw logs remain under `.local`. The HTML-form helper tests the pinned provider's device verification pages, without browser rendering. Its cookie adjustment is confined to loopback test traffic; the CLI and API do not use it.

For a catalog outage, run `make db-up` and inspect readiness. For a failed migration, resolve the cause and repeat `catalog-init`; committed revisions are retained and transactional migration changes roll back. Back up and review data before a schema repair. Automatic destructive downgrades are disabled. Backup restoration remains later work; a named volume alone does not protect against volume loss.

Keycloak skips importing an existing realm. For an intentional replacement of the disposable local realm:

    make identity-down
    uv run --locked python scripts/identity_local.py prepare
    docker compose --project-directory . --env-file .env -f deploy/local/compose.yaml --profile identity run --rm --no-deps keycloak import --file /opt/keycloak/data/import/idp-realm.json --override true
    make identity-up

This replaces the demo realm and its sessions. Preserve any local configuration changes first. Cloud identity hosting requires production storage, backups, and secured access.

## References

- [Keycloak OIDC endpoints and device authorization](https://www.keycloak.org/securing-apps/oidc-layers)
- [Device grant and polling rules](https://datatracker.ietf.org/doc/html/rfc8628)
- [JWT verification parameters](https://pyjwt.readthedocs.io/en/latest/api.html)
- [PostgreSQL advisory locks](https://www.postgresql.org/docs/16/explicit-locking.html)
