# Internal Developer Platform

**Open source, self-hosted, and yours.** A developer asks for a service, and minutes later it runs in your own AWS account, with a record of every step.

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-004474)](LICENSE) [![Checks](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/workflows/verify.yml)

**[Try it online](https://idp-tejas-ae.vercel.app)** · [Install it](docs/AWS_INSTALL.md) · [How it works](docs/ARCHITECTURE.md) · [Reports from AWS](evidence/aws-install/README.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/portal-dark.jpg">
  <img src="docs/images/portal-light.jpg" alt="The demo of the developer portal in white and navy: a strip with the speed, four numbers about all services, and one line through six icons for the six steps of a request, with the current step in orange and its details below">
</picture>

## Why it is needed

90% of organizations use an internal developer platform, and 76% have a team for it ([DORA, 2025](https://dora.dev/capabilities/platform-engineering/)). Still, half of the developers in a survey of 3,500 developers and managers say that they lose ten hours a week or more, largely to friction inside their own organization ([Atlassian, 2025](https://www.atlassian.com/blog/developer/developer-experience-report-2025)).

Every platform team connects the same parts again: sign-in, templates, Terraform, builds, deployment, and whatever has to hold when one of them fails halfway. The ready-made answer is often a closed product with a price per seat.

**This is the open answer.** One platform for the whole life of a service, from the request to its deletion. You own the code, the data and the cloud account. It has no license fee, no price per seat, and nothing in its code reports back to anybody.

## What your teams get

| Team | What it gets |
| --- | --- |
| **Developers** | One form for [six kinds of services](docs/SERVICE_TEMPLATES.md): a web service, [their own app from GitHub](docs/OWN_APPS.md), a machine, a database, a bucket, a queue. Every push can go online by itself, and a broken version goes back by itself. An app gets [a database of its own](docs/OWN_APPS.md#use-a-database) with one choice, and nobody copies a password |
| **Coding agents** | [A door of their own](docs/CODING_AGENTS.md) through the Model Context Protocol. An agent may ask for everything and decide nothing: a person confirms exactly what it has proposed, and only a separate check can call it done |
| **Platform** | Reviewed Terraform instead of tickets. A new kind of service is a folder with a form, a Terraform file and a list of what it may create |
| **Security** | A separate, short-lived identity for each step and no stored cloud keys. Only the exact plan that was checked is applied |
| **Operations** | Every step is on record. Work survives a killed program and is never repeated blindly. *Deleted* means that a separate search found nothing left |

## Plug it in

It connects to what your organization already has:

| You have | How it connects |
| --- | --- |
| An AWS account | [24 commands](docs/AWS_INSTALL.md) from an empty account to the running platform, 26 minutes in the recorded run |
| GitHub | Your own copy of this repository. Its builds sign in to AWS without a stored key |
| A company sign-in | Through Keycloak, which speaks OpenID Connect, SAML and LDAP |
| Apps with a Dockerfile | Name the repository and the branch. An app that [follows a few common rules](docs/OWN_APPS.md#what-an-app-has-to-do) needs no change |
| Your own standards | [Add a folder](docs/SERVICE_TEMPLATES.md#add-a-kind) for each kind of service that you allow |

To look at it first, all you need is Git and Node.js 22.12 or later:

```sh
git clone https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git
cd IDP-Internal-Developer-Platform/portal
npm ci --ignore-scripts --no-audit --no-fund && npm run dev
```

You pay AWS and nobody else: about $7.83 a day for the platform and $24 a month for each web service. The portal counts live [what every service costs](docs/SERVICE_REQUESTS.md#what-a-service-costs).

## How it works

```mermaid
flowchart LR
    Dev["Developer<br/>portal or command line"] --> API["API and catalog<br/>who may ask for what"]
    API --> Flow["Durable workflow<br/>remembers every step"]
    Flow --> Infra["Terraform<br/>only the checked plan"]
    Flow --> Build["GitHub builds<br/>and tests the image"]
    Build --> Git["Git says<br/>which image runs"]
    Git --> Argo["Argo CD<br/>starts exactly this one"]
    Infra --> Service["Your service<br/>in your AWS account"]
    Argo --> Service
    Service --> Check["A separate check asks<br/>the public address"]
    Check -->|only now it counts| API
```

What was asked for, what should run and what really runs are three different facts, and the platform never takes one for the other. FastAPI, PostgreSQL, Temporal, Terraform, Argo CD and Amazon EKS do the work. [Architecture, identities and recovery](docs/ARCHITECTURE.md)

## Measured on AWS

| What | Result |
| --- | --- |
| From the request to a running web service | [7 minutes](evidence/aws-install/portal-request-check.json) |
| Release of a new version | [70 seconds](docs/MEASUREMENTS.md#second-release-in-the-third-account) |
| Requests answered during five changes in a row, a broken version among them | [1,309 of 1,309](evidence/aws-install/push-check.json) |
| Connecting an app with a database of its own | [52 seconds](docs/OWN_APPS.md#the-first-app-with-a-database-on-aws) |
| The way back, once a version turned out to be broken | [34 seconds](docs/OWN_APPS.md#the-first-pushes-on-aws) |
| Deletion, until a separate search found nothing left | [8 minutes](evidence/aws-install/end-to-end-repeat-check.json) |

These are single runs from December 2026 and not a promise. More than 6,000 automated tests run for every change to the code of the platform.

## For large organizations

The foundations are made for many teams. This is what stands, and what you add before the whole company depends on it:

| | Tried on AWS | Before company-wide use |
| --- | --- | --- |
| **Access** | Sign-in with OpenID Connect, rights for each team, separate identities for machines | Your company sign-in with a second factor, and Keycloak in its production mode |
| **Network** | Private machines, closed by default, a load balancer for each web service | HTTPS under your own domain. Services answer over plain HTTP today |
| **Operation** | Recovery after an interruption, a health check every 30 seconds, a monthly budget | The control plane on a server of its own. Today it runs where the operator is signed in |
| **Data** | Catalog and Terraform state are backed up before a web service is deleted | Regular backups, restore tests and alerts |
| **Reach** | One region, one cluster, one environment | More environments, private repositories, secrets for apps |

The [current status](docs/PROJECT_STATUS.md) says what is finished and what is open.

## Contribute

Ideas, new kinds of services and reports from your own installation are welcome. Say what you expected, what happened, and whether it was local or on AWS. Leave credentials out. Please [report security problems privately](SECURITY.md), not as an issue.

Before a pull request, run `make setup`, `make check` and `make test`, and in `portal/` also `npm test` and `npm run build`.

## License

[Apache 2.0](LICENSE). Use it, change it and run it in your company, free of charge. Whoever passes it on keeps the [notice](NOTICE). Designed and built by [Tejas Attarde](https://github.com/tejas-ae).
