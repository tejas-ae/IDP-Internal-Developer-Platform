# Develop

Everything but AWS runs on your own machine. You need Git, Docker Desktop, [uv](https://docs.astral.sh/uv/) and Node.js 22.12 or later.

## The portal and the demo

```sh
cd portal
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

| Address | What opens |
| --- | --- |
| `http://127.0.0.1:5173/` | The home page |
| `http://127.0.0.1:5173/docs/` | This documentation |
| `http://127.0.0.1:5173/demo/` | The demo. It needs nothing else |
| `http://127.0.0.1:5173/login/` | The sign-in to the real portal |

## The portal with a real catalog

```sh
make setup
make catalog-init
make identity-up
OIDC_CLIENT_ID=platform-portal .venv/bin/uvicorn platform_api.app:create_app \
  --factory --host 127.0.0.1 --port 58001 --no-access-log
```

Copy `portal/.env.example` to `portal/.env.local`, start the portal and sign in as `developer`. The password is in `.local/secrets/developer-password`. If your `KEYCLOAK_PORT` is not 58080, set `VITE_OIDC_URL` to match.

Without an installation on AWS, a request is saved and then waits. The portal says so.

## Where things are

| Folder | What is in it |
| --- | --- |
| `src/platform_api` | Sign-in, teams, requests, and the door for agents |
| `src/platform_core` | The rules that everything else shares |
| `src/platform_worker`, `src/platform_dispatcher` | The workflows, and what hands requests to them |
| `scripts` | What an operator runs |
| `templates` | One folder for each kind of service |
| `infra` | Terraform for the platform itself |
| `migrations` | Every step of the catalog |
| `portal` | Home page, documentation, demo and portal |
| `evidence` | Reports from real runs. Tests compare the numbers on the site with them |

## Tests

```sh
make check
make test
uv run --locked pytest -m integration
cd portal && npm test && npm run build
```

More than 6,000 tests run on GitHub for every change, on five machines at once, in about 13 minutes. A change that touches only documents reuses the last result.

Tests with a real database create one of their own and remove it. None of them needs AWS. What only AWS can show is tried there by hand, and the report goes into `evidence`.

## The drawings

Every drawing is built from the same few parts: ground, walls, doors, ways. A scene is one file in [`portal/src/plan`](../portal/src/plan), and [`portal/qa/plans.html`](../portal/qa/plans.html) shows all of them. A test measures that no name touches another one and that everything stays on its sheet.

## Before you open a pull request

Say what you expected, what happened, and whether it was local or on AWS. Leave credentials out. If something fails on the way, keep that in the description, because it is often the useful part.
