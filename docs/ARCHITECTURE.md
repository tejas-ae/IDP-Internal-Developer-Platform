# Architecture and Ownership

The API validates identity, team membership, and supported choices. PostgreSQL stores services and accepted operations. The dispatcher delivers committed outbox entries to Temporal. Workers execute integrations; restricted Jobs run Terraform. Trusted builds publish images to ECR, and workers publish desired application configuration to Git. Argo CD reconciles that configuration into Kubernetes.

## The platform in four diagrams

### Control plane and runtime

The control plane accepts requests and coordinates work. A release reuses the service infrastructure. Creation can provision service-owned resources through a separately scoped Terraform job. The diagram shows the first recorded runs, in which an operator started each step. Today [a program](SERVICE_REQUESTS.md) does that for every request from the portal.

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

PostgreSQL owns the accepted request and team membership. Temporal owns execution history. Terraform state and inventories identify cloud resources. Git declares the desired deployment. Timestamped observations establish what the endpoint served. [Workflow contracts](WORKFLOWS.md)

### Release and verification

A release binds the requested source, the published image digest, and the observed endpoint to one service generation. This diagram follows the first recorded path. The steps of the operator are the ones that the program takes over today.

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

The release experiment reused the service identity and infrastructure. Its report binds the source through to the endpoint and records recovery after interrupted completion. [Build result admission](BUILD_RESULTS.md) · [Release execution](RELEASE_EXECUTION.md) · [Endpoint completion](ENDPOINT_COMPLETION.md)

### Identity and trust boundaries

Each integration uses an identity scoped to its responsibility. The portal and CLI authenticate separately, and the API checks team membership before accepting requests. Coding agents have [a door and a sign-in of their own](CODING_AGENTS.md): their tokens are made for one address, carry no right to change anything, and the rest of the API refuses them.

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

[Browser identity](PORTAL_CONNECTION.md) · [Code of a developer](OWN_APPS.md#what-keeps-this-safe) · [Image publisher permissions](IMAGE_PUBLICATION.md) · [Runner permissions](RUNNER_PERMISSIONS.md) · [Git publication and recovery](GIT_PUBLICATION.md)

### Interrupted writes and removal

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

The removal protocol first blocks new service changes and reconciles outstanding work. It then orders deployment cleanup, resource removal, and independent absence checks before retaining a catalog tombstone. [Recovery contracts](WORKFLOWS.md) · [Removal guide](SERVICE_REMOVAL.md) · [Proof protocol](DELETION_EXECUTION.md)

## Facts and authority

| Fact | Authority | Rule |
| --- | --- | --- |
| Service ownership and accepted operations | Catalog | Enforce team scope and database constraints |
| Workflow execution progress | Temporal | External work belongs in retry-safe activities |
| Cloud resource ownership | Terraform state and resource inventory | Use one state per stable service ID; verify actual resources after failures |
| Desired application configuration | GitOps repository | Publish direct-child commits with an explicit expected-parent lease |
| Current application health | Timestamped deployment and endpoint observations | Reconcile the catalog without rewriting completed operation history |

## Lifecycle contract

An accepted request has been committed, including its pending outbox entry; it is not yet a ready service. Operation status records the progress and result of that request. Desired service state records intent. Observed state records current evidence and its age.

Creation, release, migration, and deletion share service-level coordination. A stale operation must not publish changes after a newer operation has taken control. An observer timing out does not establish that the underlying cloud action stopped.

Deletion first blocks new changes and settles active work. It then removes desired application configuration, verifies workload and load balancer cleanup, applies the data-retention policy, and destroys service-owned infrastructure. Completed deletion keeps a tombstone. Disposable verification services exercise this path without removing the retained project environment. Final project/shared-resource teardown requires explicit owner approval after review of its resource and data-retention plan; finishing the demonstration does not authorize it.

## Implementation boundaries

| Path | Responsibility |
| --- | --- |
| src/platform_api | HTTP routes, authentication, team authorization |
| src/platform_core | Shared models, configuration, catalog access |
| src/platform_dispatcher | Durable outbox delivery |
| src/platform_worker | Workflows, activities, external integration adapters |
| src/platform_cli | Developer commands |
| deploy | Local dependencies and platform deployment configuration |
| infra | Bootstrap, shared foundation, and service Terraform roots |
| templates | Maintained application and deployment templates |
| tests and evidence | Executable checks and reviewed observations |

Detailed alternatives and open design choices remain in the learning repository. This contract will be refined before implementing API transitions and workflow coordination.

## Implemented local delivery

The local verification supplies the operator publication step while the request workflow waits for a target. Argo CD manages the application's Kubernetes resources; the worker verifies the endpoint before completing the request. The source and cluster are isolated development resources. Automated publication, trusted builds, release/delete transitions, and cloud authority remain subsequent integrations.

```mermaid
flowchart LR
    Request[Developer request] --> Catalog[API and catalog]
    Catalog --> Outbox[Committed handoff]
    Outbox --> Workflow[Temporal and worker]
    Workflow --> Wait[Wait for a target]
    Operator[Operator build and publication] --> Git[Local desired configuration]
    Git --> Argo[Argo CD]
    Argo --> Workload[Deployment and Service]
    Workload --> Verify[Worker endpoint verification]
    Wait --> Verify
    Verify --> Catalog
```

## Verified registry publication boundary

A separate operator fixture now connects a real isolated catalog request to GitHub dispatch and a service-specific AWS publisher. The role is separate from the Terraform runner. Signed main-branch identity, exact successful source checks, restricted image execution, actual resource-permission denials and manifest/configuration digest comparisons pass. The candidate validator reads locked current intent and rejects a superseded generation. The fixture leaves operation state accepted and application health unknown.

```mermaid
flowchart LR
    Request[Isolated catalog request] --> Dispatch[Operator dispatch]
    Dispatch --> Checks[Exact source checks]
    Checks --> Build[Build and test image]
    Build --> Role[Scoped GitHub OIDC session]
    Role --> ECR[Service ECR repository]
    ECR --> Candidate[Digest and locked intent checks]
    Candidate --> Admission[Immutable build and durable handoff]
    Admission --> Gate[Current-intent reservation and fixed Git candidate]
    Gate --> Git[Desired deployment Git]
    Git --> Application[Operator checks current request and binds repository]
    Application --> ArgoAWS[Restricted AWS Argo CD]
    ArgoAWS --> Endpoint[Verified release through authenticated tunnel]
```

Persistent build-result admission now creates its immutable digest record and one pending deployment handoff in the same transaction. A separate verifier authenticates the original GitHub attempt/job/artifact and the database rechecks current intent at commit. A deliberate post-commit verifier exit recovers the same result. The Git consumer now commits a durable current-intent gate before an exact leased branch update. It retains one immutable candidate across uncertain replies; service intent and operation completion stay blocked until resolution. This is separate from the database admission transaction. AWS Argo now reads the private repository and binds the selected ECR repository without replacing the admitted digest. The actual endpoint is verified through an authenticated operator tunnel. A disposable public route now verifies the current application response, target denial, Pod replacement and withdrawal. Durable unattended Application creation/deletion, catalog completion and developer release/deletion remain required. [Publication ownership and recovery](IMAGE_PUBLICATION.md) and [dated reports](../evidence/continuous-delivery/README.md) record the current boundary.

[Git publication ownership and recovery](GIT_PUBLICATION.md) describes the separate publisher DB role, candidate cache, monotonic-branch assumption and remaining dedicated-credential/hosting work. A published Git commit alone cannot complete the cloud service operation.

## Public sample route

```mermaid
flowchart LR
    Browser[External HTTP client] --> ALB[Public ALB listener 80]
    ALB --> TG[Owned IP target group]
    TG --> Pod[Private application Pod 8080]
    TF[Operator Terraform] --> ALB
    TF --> TG
    Service[Kubernetes Service and EndpointSlices] --> Registrar[Restricted target registrar]
    Registrar --> TG
    Kubernetes[Kubernetes workload controllers] --> Pod
```

Terraform owns the ALB, groups and network rules; the registrar changes only allowed target membership. Applications and administrative APIs keep separate exposure and identities. The real fixture establishes external release identity and withdrawal, while the complete unattended developer lifecycle remains open. [Routing guide and actual evidence](PUBLIC_ROUTING.md).

## Conditional Application update boundary

```mermaid
flowchart LR
    Selected[Published digest and full Git commit] --> Reserve[Lock current intent and commit write record]
    Anchor[Operator-created Application UID and version] --> Reserve
    Reserve --> Patch[Named JSON Patch with UID and version tests]
    Patch --> Read[Read actual Application]
    Read --> Resolve[Adopt exact write or resolve fenced conflict]
    Resolve --> Catalog[Durable catalog result]
```

An unresolved record blocks newer generation, absent intent and terminal transitions. The named publisher can read/patch its existing anchor but cannot create or delete it. A changed version, replacement UID or confirmed absence fences a delayed conditional patch; an unchanged version or unavailable read retains uncertainty. The selected spec points at an immutable Git commit. This protocol is verified against a paused local Application with synthetic build/Git rows. `Applied` describes the stored update, not Argo health, an AWS deployment or workflow success. Admission field restrictions, isolated hosting and endpoint completion remain next. [Operating contract](APPLICATION_WRITER.md).

## Selected endpoint proof and workflow result

```mermaid
flowchart LR
    Application[Exact Application and Argo revision] --> Verifier[Separate endpoint verifier]
    Endpoint[Ready and baked version responses] --> Verifier
    Verifier --> Transaction[Lock current intent; commit proof and notification]
    Transaction --> Notifier[Describe pinned execution; signal then acknowledge]
    Notifier --> Workflow[Existing V1 workflow and bound worker]
    Workflow --> Gate[Recheck fresh proof and current intent]
    Gate --> Result[Immutable operation result]
```

The verifier cannot complete operations and the worker cannot admit its own evidence. The endpoint client never receives Kubernetes credentials. A signal is a wake-up, not a deployment result. Opted-in workers consume a current catalog proof; terminal activity recovery returns the committed result without reprobing. The local HTTP/SQL/Temporal experiment verifies these recovery boundaries with synthetic build/Git/Application-health inputs. The V1 workflow definitions and existing non-opted-in behavior remain unchanged. Actual AWS completion, continuous hosting and stronger runtime/field isolation remain open. [Contract and commands](ENDPOINT_COMPLETION.md).

## Observed AWS create path

The recovered integration now observes the whole create path: accepted catalog operation → original Temporal execution → selected approved EKS Terraform Job → service repository → authenticated hosted image/build admission → pinned Git commit → durable named Application write → separate read-only Application/public endpoint observation → atomic notification → original workflow result. Catalog and actual history independently confirm the joined identities. [Recorded boundaries and limits](ENDPOINT_COMPLETION.md#recorded-aws-create-result) distinguish this operator-launched local-control-plane experiment from continuously hosted self-service and the still-pending release/delete interface.

## Developer portal boundary

The [portal](../portal/README.md) is a React/TypeScript client that reads and submits through the authenticated platform API. It signs in with its own `platform-portal` PKCE client and has no direct Temporal, PostgreSQL, Kubernetes or AWS authority. Live state, dated history and labeled demo data stay distinct, and replaying a recorded run performs no writes.

The API provides bounded, team-scoped reads for services, operation history, reviewed workflow events, evidence and published reports. There is no global operation feed. An accepted request does not activate a held executor or prove a deployment. [Supported contracts and limits](../portal/README.md#supported-contracts-and-limits) · [Design record](DEVELOPER_PORTAL.md)
