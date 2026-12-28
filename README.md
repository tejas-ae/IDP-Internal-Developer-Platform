<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/logo-dark.svg">
    <img src=".github/assets/logo-light.svg" alt="IDP" height="52">
  </picture>
</p>

<h1 align="center">Internal Developer Platform</h1>

<p align="center">
  <b>The open source internal developer platform for AWS.</b><br>
  Self-service infrastructure, push to deploy and automatic rollbacks, running in your own AWS account.
</p>

<p align="center">
  <a href="https://idp-tejas-ae.vercel.app/demo/">Live demo</a> ·
  <a href="https://idp-tejas-ae.vercel.app/docs/">Documentation</a> ·
  <a href="docs/AWS_INSTALL.md">Install on AWS</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="#roadmap">Roadmap</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-004474" alt="License: Apache 2.0"></a>
  <a href="https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/workflows/verify.yml"><img src="https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/workflows/verify.yml/badge.svg?branch=main" alt="Platform checks"></a>
  <a href="https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/workflows/portal.yml"><img src="https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/workflows/portal.yml/badge.svg?branch=main" alt="Portal checks"></a>
  <a href="#contributing"><img src="https://img.shields.io/badge/PRs-welcome-004474" alt="Pull requests welcome"></a>
</p>

<p align="center">
  <a href="https://idp-tejas-ae.vercel.app/demo/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset=".github/assets/demo-dark.gif">
      <img src=".github/assets/demo-light.gif" alt="The demo at 60 times the speed. A developer creates a service from a GitHub repository, submits the request and watches six steps until the app is healthy." width="100%">
    </picture>
  </a>
</p>

## What is IDP?

IDP gives developers self-service access to AWS and keeps platform teams in control. Pick a template in the portal, on the command line or through a coding agent. The platform provisions with Terraform, builds on GitHub Actions, deploys to Amazon EKS with Argo CD, and tests the live endpoint before it reports success.

[Nine out of ten organizations](https://dora.dev/capabilities/platform-engineering/) report using an internal developer platform. Building one means connecting these tools and handling every failure between them. IDP does this in one open source codebase, with no license fee and no telemetry.

## Features

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/OWN_APPS.md"><img src=".github/assets/feature-push-to-deploy.png" alt="A new version is tested on GitHub and then starts next to the old one in the AWS account"></a>

**Push to deploy**

Connect a GitHub repository with a Dockerfile and turn on automatic releases. Each push is built, tested and started next to the running version. Unhealthy versions are rolled back.

</td>
<td width="50%" valign="top">
<a href="docs/DATABASES.md"><img src=".github/assets/feature-databases.png" alt="A PostgreSQL server with a separate room for each app, and a key in a small safe"></a>

**Databases for apps**

Attach a PostgreSQL database in one step. The app receives `DATABASE_URL`, and the password never appears in Git, the portal or the logs.

</td>
</tr>
<tr>
<td valign="top">
<a href="docs/CODING_AGENTS.md"><img src=".github/assets/feature-coding-agents.png" alt="An agent hands its proposal over at a counter, and a person reads it at a desk"></a>

**MCP server for coding agents**

Agents list services, follow requests and propose changes. A person approves every proposal in the portal. Agents cannot approve or delete.

</td>
<td valign="top">
<a href="docs/ACCESS.md"><img src=".github/assets/feature-least-privilege.png" alt="A building with six rooms, each with its own door and its own key"></a>

**Least privilege by design**

Builds, Terraform and deployments use separate identities. AWS access is short-lived, no cloud keys are stored, and app code is built without credentials.

</td>
</tr>
<tr>
<td valign="top">
<a href="docs/RECOVERY.md"><img src=".github/assets/feature-crash-recovery.png" alt="A second program reads the journal, finds the finished house and does not build it again"></a>

**Crash recovery**

Every change is recorded before it runs. After a crash, the platform checks what exists in AWS and continues from there. If the result is unclear, it stops and asks.

</td>
<td valign="top">
<a href="docs/DELETING.md"><img src=".github/assets/feature-verified-deletion.png" alt="A service is taken away in a fixed order, and a surveyor checks the empty ground"></a>

**Verified deletion**

Resources are removed in a fixed order. A separate process searches the account, and a service counts as deleted only when nothing is left.

</td>
</tr>
</table>

Also included:

- Templates for web services, your own apps, EC2, PostgreSQL, S3 and SQS
- One API for the portal, the CLI and MCP, with reader and writer roles per team
- Terraform plans pinned by checksum and rejected if they contain an unexpected resource
- Health checks every 30 seconds, live cost estimates and a monthly budget
- Sign-in through Keycloak, which supports OpenID Connect, SAML and LDAP
- A full history of every request

## Quick start

### Try it locally

The demo runs in the browser, without an AWS account. It needs Git and Node.js 22.12 or later.

```sh
git clone https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git
cd IDP-Internal-Developer-Platform/portal
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

Open http://127.0.0.1:5173/demo/ and create a service.

### Run it on AWS

[24 commands](docs/AWS_INSTALL.md) lead from an empty AWS account to a running platform. AWS charges about $7.83 a day for the platform and $24 a month for each web service.

Then use the portal or the CLI:

```sh
uv run idp login

# Deploy an app from GitHub
uv run idp create guestbook --team demo-team --template own-app \
  --set repository=tejas-ae/idp-example-app --set health_path=/healthz

# Deploy every new commit automatically
uv run idp every-push SERVICE_ID --on
```

## How it works

<p align="center">
  <img src=".github/assets/platform.gif" alt="The platform as six floors. A request enters at the top, passes the sign-in, is recorded by a workflow, is built with Terraform and GitHub, is declared in a Git branch and starts in the AWS account. A separate check then reports the result back to the catalog." width="100%">
</p>

1. **Ask:** a request comes from the portal, the CLI or a coding agent.
2. **Check in:** the API verifies the user and the team, and PostgreSQL stores the request.
3. **Remember:** a Temporal workflow records each step and continues after a crash.
4. **Make:** Terraform applies the checked plan, and GitHub Actions builds the image.
5. **Declare:** the image digest goes into Git, and Argo CD syncs the cluster.
6. **Run:** the service starts on Amazon EKS, and a separate check confirms the version and the address.

Read more: [Architecture](docs/ARCHITECTURE.md) · [Access model](docs/ACCESS.md) · [Failure handling](docs/RECOVERY.md)

## Measured on AWS

| Operation | Time |
| --- | ---: |
| New web service, from request to verified endpoint | 6 min 59 s |
| `git push` to verified deployment | 3 min 31 s |
| Rollback, once a broken version is detected | 34 s |
| Database attached to a running app | 52 s |
| Empty AWS account to running platform | 26 min |

The test app answered 1,309 of 1,309 requests during five version changes in a row, one of them to a broken version. These are single runs from December 2026, with [reports](docs/MEASUREMENTS.md). More than 6,000 automated tests run for every code change.

## Add your own templates

A service type is a folder. Add one, and it appears in the portal, the API and the CLI.

```text
templates/message-queue/
├── template.json              form fields, price, and every resource a plan may create
├── main.tf                    Terraform configuration
└── tests/template.tftest.hcl  tests for encryption, access and tags
```

[Write a template](docs/SERVICE_TEMPLATES.md#add-a-kind)

## Is it the right tool?

- **IDP** handles requests, infrastructure, delivery and deletion as one system in your AWS account.
- **[Backstage](https://github.com/backstage/backstage)** fits better if you already have provisioning and delivery, and need a software catalog with many plugins.
- **[Coolify](https://github.com/coollabsio/coolify)** or **[Dokploy](https://github.com/Dokploy/dokploy)** fits better if you run apps on your own servers, without AWS services or Kubernetes.

## Roadmap

IDP runs the full service lifecycle on AWS today, for one team in one region. Planned before a company-wide rollout:

- [ ] HTTPS with custom domains
- [ ] Company single sign-on with MFA, and Keycloak in production mode
- [ ] Control plane on a dedicated server
- [ ] Scheduled backups, restore tests and alerts
- [ ] Private repositories and secrets for apps
- [ ] Multiple environments and regions

[Status](docs/STATUS.md) lists what is tested and what is open.

## Contributing

Bug reports, ideas and new templates are welcome. Start with the [development guide](docs/DEVELOPMENT.md), and run the checks before you open a pull request:

```sh
make setup && make check && make test
```

## Security

Please report vulnerabilities [privately](SECURITY.md), not in a public issue.

## License

[Apache 2.0](LICENSE). Keep the [notice](NOTICE) if you redistribute it. Created by [Tejas Attarde](https://github.com/tejas-ae).
