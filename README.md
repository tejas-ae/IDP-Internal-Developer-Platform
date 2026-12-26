# Internal Developer Platform

**A free, self-hosted internal developer platform for organizations of any size.**

Designed and built by **Tejas Attarde** · [github.com/tejas-ae](https://github.com/tejas-ae)

Give developers one place to request, release, and inspect a service. Give platform operators a record of what changed, what is running, and how to recover when delivery is interrupted.

[Why this exists](#why-this-exists) · [Try the demo](#try-the-demo) · [Explore the architecture](#architecture) · [Review the evidence](#what-we-verified) · [Evaluate for your organization](#adoption-guide)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/portal-dark.jpg">
  <img src="docs/images/portal-light.jpg" alt="The demo of the developer portal in white and navy: a strip with the speed, four numbers about all services, and one line through six icons for the six steps of a request, with the current step in orange and its details below">
</picture>

*A service on its way through the demo, rendered from this source. **[Try it online](https://idp-tejas-ae.vercel.app)**. It needs no account and creates nothing on AWS. [What the demo can do](docs/PORTAL_DEMO.md) · [How the portal looks, and why](docs/PORTAL_DESIGN.md)*

## Why this exists

Platform teams keep rebuilding the same connections between identity, service templates, infrastructure, CI, and deployment. The hard part shows up after the first successful release, when permissions drift, a worker loses its reply, or the deployment system and the endpoint disagree. A proprietary control plane can also tie that workflow to a vendor's APIs, licensing, and release schedule.

**The goal is to give every organization an end-to-end platform it can own.** This repository connects the developer portal and CLI to durable workflows, reviewed Terraform execution, digest-pinned builds, GitOps delivery, and endpoint verification. It also deletes services in a fixed order, and only calls them deleted when a separate search finds nothing left. Teams can run the reference stack, integrate individual components, or use the architecture and runbooks to build their own.

The platform code is licensed under [Apache 2.0](LICENSE). Organizations can use and adapt it without license or seat fees, with their own infrastructure and operating costs. The verified cloud implementation uses AWS and GitHub Actions, and the local demo is available to anyone with Node.js.

## What teams can use

| Team | What the platform gives them |
| --- | --- |
| Application developers | A team-scoped catalog, [one form for any kind of service](docs/SERVICE_TEMPLATES.md) from a web service to a machine or a database, [their own code from a GitHub repository](docs/OWN_APPS.md) online without knowing the cloud, [every push released by itself](docs/OWN_APPS.md#release-every-push) if they want that, and release history that connects a source revision to the observed endpoint |
| Platform engineers | A transactional request handoff, durable workflows, reviewed Terraform execution, and GitOps reconciliation they can inspect independently |
| Security and operations | Separate identities for developers, infrastructure runners, artifact publishers, and deployment readers, with scoped permissions and recorded evidence |
| SRE and incident responders | Stable operation IDs, explicit checks before resuming uncertain work, and timestamped observations that show what was actually verified |

A request can be accepted while an image is still building. An image can be published while the endpoint is still serving the previous release. The platform records **accepted intent**, **execution progress**, **desired deployment state**, and **observed health** separately so each can drive the right decision.

## Try the demo

The quickest way is **[idp-tejas-ae.vercel.app](https://idp-tejas-ae.vercel.app)**. Or start it on your own machine, which requires **Git and Node.js 22.12 or later**. The demo runs in your browser, sends nothing and creates nothing.

```sh
git clone https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git
cd IDP-Internal-Developer-Platform/portal
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

Open **http://127.0.0.1:5173/** and choose **Start the demo**. You are the developer and the operator of a small platform. Request a service, watch its infrastructure appear part by part, open it and release a new version. Push a commit and let the platform do the rest, also when the new version is broken. Then delete it all again. Everything takes as long as it did in the [recorded runs on AWS](evidence/aws-install/README.md), about seven minutes for a new web service, or 60 times less if you are in a hurry. [What is real in the demo, and how to put the site online](docs/PORTAL_DEMO.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-dark.jpg">
  <img src="docs/images/demo-light.jpg" alt="Behind the scenes of the demo: the log of the platform on the left, and next to it the parts of the infrastructure in GitHub, AWS and the cluster as they are created">
</picture>

The other way in, **Sign in**, leads your team to its own services once a catalog is connected.

For an authenticated local catalog, follow the [local prerequisites](docs/LOCAL_SETUP.md), start Docker Desktop, and run `make setup`, `make catalog-init`, and `make identity-up` from the repository root. Follow the [catalog and CLI guide](docs/CATALOG_API.md) for the default API or the [portal connection guide](portal/README.md#connect-a-live-catalog) for browser sign-in.

## Architecture

### 1. Control plane and runtime

The control plane accepts requests and coordinates work. A release reuses the service infrastructure. Creation can provision service-owned resources through a separately scoped Terraform job. In the recorded AWS workflow, an operator activated and coordinated the external integrations.

```mermaid
flowchart LR
    Dev["Developer portal / CLI"] --> API["FastAPI"]
    IdP["Keycloak"] -->|OIDC identity| API
    API -->|Commit request and outbox together| Catalog[("PostgreSQL catalog + outbox")]
    Catalog --> Dispatcher["Outbox dispatcher"]
    Dispatcher --> Temporal["Temporal workflows"]
    Temporal --> Worker["Platform workers"]
    Operator["Reviewed operator execution"] --> Terraform["Restricted Terraform jobs"]
    Operator --> Actions["GitHub Actions"]
    Operator --> Git["Desired deployment in Git"]
    Terraform --> EKS["Amazon EKS"]
    Actions --> ECR["Amazon ECR"]
    ECR -->|Pull digest-pinned image| EKS
    Git --> Argo["Argo CD"]
    Argo --> EKS
    EKS --> Observer["Deployment and endpoint verifier"]
    Observer -->|Verification result| Worker
    Worker -->|Record operation result| Catalog
```

PostgreSQL owns the accepted request and team membership. Temporal owns execution history. Terraform state and inventories identify cloud resources. Git declares the desired deployment. Timestamped observations establish what the endpoint served. [Architecture and ownership](docs/ARCHITECTURE.md) · [Workflow contracts](docs/WORKFLOWS.md)

### 2. Release and verification

A release binds the requested source, the published image digest, and the observed endpoint to one service generation. This diagram follows the recorded operator-assisted path.

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant API as API and catalog
    actor Ops as Operator
    participant Worker as Dispatcher and Temporal
    participant Build as GitHub Actions and ECR
    participant CD as Desired Git and Argo CD
    participant Verify as Deployment and endpoint verifiers

    Dev->>API: Request a release with source SHA and expected generation
    API->>API: Validate team access and commit held request with outbox
    API-->>Dev: Return accepted operation ID
    Ops->>API: Review ownership and activate the release
    API->>Worker: Deliver the activated request and start the release workflow
    Ops->>Build: Dispatch a build for the exact selected revision
    Build-->>Ops: Return image digest and publication evidence
    Ops->>API: Admit the verified build result through the scoped verifier
    Ops->>CD: Publish digest-pinned desired state
    CD->>CD: Reconcile the named Kubernetes application
    Ops->>Verify: Check the expected service, generation, and source
    Verify->>API: Submit timestamped deployment and endpoint proof
    Worker->>API: Validate admitted proof and commit the operation result
    Dev->>API: Inspect the recorded result
```

The release experiment reused the service identity and infrastructure. Its report binds the source through to the endpoint and records recovery after interrupted completion. [Build result admission](docs/BUILD_RESULTS.md) · [Release execution](docs/RELEASE_EXECUTION.md) · [Endpoint completion](docs/ENDPOINT_COMPLETION.md)

### 3. Identity and trust boundaries

Each integration uses an identity scoped to its responsibility. The portal and CLI authenticate separately, and the API checks team membership before accepting requests.

```mermaid
flowchart TB
    Browser["Portal OIDC client"] --> API["API · team authorization"]
    CLI["CLI OIDC client"] --> API
    API --> Catalog[("Catalog · restricted application role")]
    Foreign["GitHub Actions · build of a developer's app, no identity at all"] -->|Image, compared by checksum| GH
    GH["GitHub Actions · repository and main-branch trust"] -->|AWS OIDC| Publisher["Service publisher identity"]
    Publisher --> ECR["Service ECR repository"]
    Job["Scoped job on EKS"] -->|EKS Pod Identity| Runner["Service infrastructure identity"]
    Runner --> State["Service Terraform state and intended resources"]
    GitPublisher["Desired-state publisher"] -->|Expected parent revision| Git["GitOps repository"]
    Argo["Argo CD · separate read access"] -->|Read desired revision| Git
```

[Browser identity](docs/PORTAL_CONNECTION.md) · [Code of a developer](docs/OWN_APPS.md#what-keeps-this-safe) · [Image publisher permissions](docs/IMAGE_PUBLICATION.md) · [Runner permissions](docs/RUNNER_PERMISSIONS.md) · [Git publication and recovery](docs/GIT_PUBLICATION.md)

### 4. Application traffic on AWS

Terraform owned the load balancer and network rules in the recorded experiment. A restricted registrar maintained target membership as Pods changed.

```mermaid
flowchart LR
    Client["External health and version check"] --> ALB["Application Load Balancer"]
    ALB --> Targets["IP target group"]
    Targets --> Pod["Application Pod"]
    Slices["Kubernetes EndpointSlices"] --> Registrar["Restricted target registrar"]
    Registrar -->|Update target membership| Targets
    Terraform["Reviewed Terraform"] -->|Own routing infrastructure| ALB
    Terraform --> Targets
```

The historical route served sample health and version endpoints over HTTP. An enterprise rollout needs its own HTTPS, ingress, and network policy review. [Routing design and recorded experiments](docs/PUBLIC_ROUTING.md)

### 5. Interrupted writes and removal

When a write loses its acknowledgement, recovery starts with the original operation and its recorded scope. The operator can only continue where resource identity and the available evidence support that decision.

```mermaid
flowchart TD
    Record["Record intended change and ownership"] --> Write["Attempt external write"]
    Write --> Reply{"Acknowledgement received?"}
    Reply -->|Yes| Verify["Verify the resulting state"]
    Reply -->|No| Read["Read the original resource and operation records"]
    Read --> Match{"Exact outcome established and continuation allowed?"}
    Match -->|Yes| Verify
    Match -->|No| Block["Preserve the records and stop for review"]
    Verify --> Result["Record verified result on the original operation"]
```

The removal protocol first blocks new service changes and reconciles outstanding work. It then orders deployment cleanup, resource removal, and independent absence checks before retaining a catalog tombstone. [Recovery contracts](docs/WORKFLOWS.md) · [Removal guide](docs/SERVICE_REMOVAL.md) · [Proof protocol](docs/DELETION_EXECUTION.md)

## What we verified

| Scenario | Recorded result | Evidence |
| --- | --- | --- |
| AWS create | A real request reached a verified public endpoint through a scoped EKS runner, hosted image publication, and digest-pinned deployment. | [Completion report](evidence/continuous-delivery/aws-completion-check.json) |
| AWS release and recovery | A subsequent generation deployed to the same service. A replacement worker recovered the original workflow result after an interrupted completion. | [Release report](evidence/service-releases/aws-release-check.json) |
| AWS routing recovery | After a Pod replacement and IP change, the registrar updated the target group and the external endpoint returned the expected version. | [Routing evidence](docs/PUBLIC_ROUTING.md) |
| Deleting a service | A deletion that was confirmed in the portal removed a live service. AWS first refused both writers, the program was killed halfway and continued, and a separate search found nothing left. A later one ran from the request to the end without help, in 8 minutes and 14 seconds. | [Guide](docs/SERVICE_REMOVAL.md#the-first-live-removal) · [First](evidence/aws-install/portal-deletion-check.json) · [Later](evidence/aws-install/end-to-end-repeat-check.json) |
| Service from the portal | A developer's request in the portal became a running web service in about seven minutes, without a typed command. | [Guide](docs/SERVICE_REQUESTS.md#the-first-one) · [Report](evidence/aws-install/portal-request-check.json) |
| A developer's own code | An app from a public repository was built and tried out without access to the cloud, then put online, released and deleted through the portal. Two broken versions were refused before anything was created or changed. The creation stopped once at its last check and was continued after a correction. | [Guide](docs/OWN_APPS.md#the-first-app-on-aws) · [Report](evidence/aws-install/own-app-check.json) |
| Every push, and the way back | A second app was created without help and then followed its branch. Two pushes went online by themselves in under four minutes. A version that failed only inside the cluster was taken back, and an earlier version came back by hand. All 1,309 requests were answered meanwhile. | [Guide](docs/OWN_APPS.md#the-first-pushes-on-aws) · [Report](evidence/aws-install/push-check.json) |
| Other kinds of services | A machine, a database, a bucket and a queue were each requested in the portal, created on AWS, tried out and deleted again. The first runs showed that a full bucket lost its protection while its deletion was refused, and that nothing could reach a database. Both are corrected, the second one is not yet tried on AWS. | [Service templates](docs/SERVICE_TEMPLATES.md#the-first-run-of-each-kind) · [Report](evidence/aws-install/other-kinds-check.json) |
| Automatic health check | The API asks each web service every 30 seconds and the portal shows the current answer. Tried with the running service in the new account. | [Health check](docs/HEALTH_CHECK.md) |
| Portal verification | 564 tests and the production build pass. Automated accessibility rules find nothing on the home page, the sign-in page and in the demo, in both themes and on a phone layout. A screen reader session is still open. | [Portal design](docs/PORTAL_DESIGN.md) · [Earlier checks](evidence/developer-portal/README.md) |

**A release took about 70 seconds** in each of three accounts: 68.7, 70.4 and 69.8 seconds from the accepted request to the recorded result. That includes operator activation, worker setup, publication, deployment and endpoint verification. It ends before the later recovery from a worker that is stopped on purpose, which took 16 seconds each time. Three runs are a consistent path and not a promise, and a comparable manual baseline is still missing. [Measurement definitions and intervals](docs/MEASUREMENTS.md#second-release-in-the-third-account)

**Deployment status.** The platform was [rebuilt in a new AWS account](evidence/aws-install/README.md) on December 25, 2026, and it is still there. Eight web services, two of them from [a developer's repository](docs/OWN_APPS.md#the-first-app-on-aws), and one of each [other kind](docs/SERVICE_TEMPLATES.md#the-first-run-of-each-kind) have been created in it since. Four of the web services got new versions while they ran. All twelve were deleted from the portal, so no service runs at the moment. Two creations needed help: `main` had moved during one, and the last check of the other was wrong. The other linked AWS reports come from earlier environments that were torn down. The local demo is available for evaluation. [Project checkpoints](docs/PROJECT_STATUS.md)

## Adoption guide

1. **Evaluate locally.** Try the sample portal, then connect the authenticated catalog and inspect team access, request generations, and operation history.
2. **Choose the parts that fit.** Teams can reuse the catalog/outbox contract, workflow recovery pattern, scoped build and Terraform identities, or evidence model independently.
3. **Pilot in a sandbox.** The reference deployment uses one AWS account and region, a shared EKS cluster, one development environment, and six [kinds of services](docs/SERVICE_TEMPLATES.md), which have all run on AWS. The [installation guide](docs/AWS_INSTALL.md) lists every command in order, with its cost. Operators own any infrastructure and runner costs.
4. **Review before shared production use.** Establish your requirements for HTTPS and enterprise identity, tenant isolation, backups and restoration, secret rotation, observability, and incident ownership. Verify removal and recovery with your own infrastructure and policies.

[Local setup](docs/LOCAL_SETUP.md) · [AWS installation](docs/AWS_INSTALL.md) · [Cloud background](docs/AWS_SETUP.md) · [Terraform plan and execution](docs/TERRAFORM_JOBS.md) · [Evidence index](docs/EVIDENCE.md)

## Contributing

Reproducible issues, improvements to the developer experience, new template proposals, and deployment or recovery observations are welcome. Include the expected and observed result, the command or scenario used, and whether the check used a fixture, a local service, or AWS. Keep credentials and private state out of issues and pull requests.

| Area | Checks |
| --- | --- |
| Python | After `make setup`, run `make check` and `make test` from the repository root. |
| Portal | Run `npm run format:check`, `npm test`, and `npm run build` from `portal/`. |

[Platform CI](.github/workflows/verify.yml) · [Portal CI](.github/workflows/portal.yml) · [Learning and design decisions](https://github.com/tejas-ae/internal-platform-learning)

## License

[Apache License 2.0](LICENSE). Copyright 2026 Tejas Attarde. Whoever passes this work on keeps the [notice](NOTICE) with it.
