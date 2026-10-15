# Architecture and Ownership

The API validates identity, team membership, and supported choices. PostgreSQL stores services and accepted operations. The dispatcher delivers committed outbox entries to Temporal. Workers execute integrations; restricted Jobs run Terraform. Trusted builds publish images to ECR, and workers publish desired application configuration to Git. Argo CD reconciles that configuration into Kubernetes.

## Facts and authority

| Fact | Authority | Rule |
| --- | --- | --- |
| Service ownership and accepted operations | Catalog | Enforce team scope and database constraints |
| Workflow execution progress | Temporal | External work belongs in retry-safe activities |
| Cloud resource ownership | Terraform state and resource inventory | Use one state per stable service ID; verify actual resources after failures |
| Desired application configuration | GitOps repository | Publish controlled changes without force pushes |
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
