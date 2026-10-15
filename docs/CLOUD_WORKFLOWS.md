# Catalog requests and AWS runners

A current create request can now reach one approved Terraform Job through Temporal. The verified template creates only the service's ECR repository. Application deployment, release and developer deletion are still required before this becomes the complete AWS lifecycle.

## Follow the request

1. The catalog transaction accepts a request and stores its outbox entry. Acceptance records intent, not a running application.
2. An operator routes that unstarted request to the separate `AwsServiceRequestWorkflowV1` type and cloud queue. The existing `ServiceRequestWorkflowV1` definition stays unchanged.
3. Operator preparation creates the four-resource service identity through its separate Terraform state, then creates the namespace/service accounts/network policy. It selects an exact maintained plan, immutable bundle and admission rules bound to the catalog service, operation and generation.
4. Only the cloud worker receives the selected Job record and a 15-minute Kubernetes submitter token. Its image excludes operator modules and AWS credentials. Its database role cannot route requests, change desired state or replace approvals.
5. The dispatcher leases the committed outbox entry and starts the recorded workflow identity. The cloud activity checks the current operation/run/generation and validates the selected Job hash and approval binding.
6. The worker commits `submission_pending` before contacting Kubernetes. A second transaction holds the service/selection row locks across the bounded external submission and Job UID recording. The first permitted submission may create the selected Job. An attempted submission reads and adopts the original; a missing or changed original requires reconciliation.
7. The EKS Job receives its own AWS Pod Identity role. The trusted runner validates the exact approved plan and applies it under the service's S3 state lock. Observing the Job does not grant the worker permission to edit or delete its writer.
8. Successful repository provisioning records `waiting_deployment`; the operation remains running and application health unknown. A later trusted delivery path must register and verify the expected endpoint before application success can be recorded.

`migrations/versions/catalog_cloud_runner.py` owns the permission/fencing functions. `scripts/cloud_request.py` is an operator preparation function, currently called by the verification driver; it is not a public developer command or an automatic approval service. `src/platform_worker/cloud.py` implements the isolated worker. `src/platform_core/cloud_runner.py` restricts direct Kubernetes requests to the selected namespace and validates the original Job.

## Keep the authorities separate

| Component | Can do | Cannot do through this path |
| --- | --- | --- |
| Catalog API role | Accept an authorized, deduplicated request | Select a runner or mutate execution results |
| Dispatcher role | Lease/acknowledge its outbox and bind workflow identity | Approve plans or provision AWS resources |
| Operator | Manage exact identity state, prepare plans and admission, issue scoped submitter material | Delegate arbitrary IAM creation to the service runner |
| Cloud worker | Execute its workflow functions, submit/read the selected Job through scoped RBAC/admission | Read Kubernetes secrets, use another namespace, run operator modules or receive operator AWS credentials |
| Terraform Job | Apply the maintained service plan to its own repository/state | Administer IAM, pass roles, access another service or erase state history |

The worker's short-lived Kubernetes token and the Job's AWS Pod Identity credentials serve different APIs. Do not copy the operator kubeconfig or AWS credentials into the worker. Its development container uses a read-only root, dropped capabilities and no-new-privileges. Only the scoped token and cloud catalog password are mounted read-only; scratch space is temporary. Docker image construction uses a source allowlist and locked dependency hashes.

This is a development deployment: PostgreSQL and isolated Temporal are local Docker peers, with Temporal's UI/API host ports bound to loopback. It does not establish authenticated remote hosting, high availability or capacity for many simultaneous runners.

## Reproduce the isolated verification

Use the configured local PostgreSQL, owned AWS foundation and dedicated `idp-aws` context. Preserve other Kubernetes contexts. The helper requires committed reviewed inputs and refuses an unresolved original fixture. Image preparation creates a temporary tagged ECR repository; it incurs usage until cleaned up.

```sh
make cloud-worker-image
make terraform-runner-image
make cloud-workflow-check
```

The driver creates an isolated local Temporal server/catalog and one real catalog create request. It prepares that exact request, starts the scoped worker, delivers the outbox, and kills the worker after Job creation but before catalog UID commit. The replacement recovers the same Job. It checks AWS repository existence, catalog state, six isolation outcomes, both workflow replays and owned cleanup. It uses the API database role directly; the separate catalog experiment covers HTTP/device login.

Only after all writer Jobs are terminal and removed:

```sh
make terraform-runner-cleanup
make cloud-workflow-cleanup
make cloud-workflow-review
```

The last two commands are a read-only inventory audit and a recorded-event summary respectively. The image cleanup removes only the owned temporary regional image repository/local tag. The audit preserves new private copies of final empty state. It does not remove shared infrastructure or retained history.

The October 15 run passed 18 checks. A later independent cleanup reader passed 13. The 281 local unit/PostgreSQL cases separately cover generation/role fences, immutable selection, lost responses, changed/missing original Jobs and endpoint input restrictions. Their source snapshots and timing limits are in [the evidence index](../evidence/aws-foundations/README.md).

## Handle uncertainty before retrying

A timeout can occur after Kubernetes accepted a Job. The durable attempt prevents that uncertainty from becoming permission to create another writer. The worker reads the deterministic name, validates the selected content and binds its original UID. Once recorded, a different UID is rejected. The verified interruption left the remote Terraform writer running; it did not test killing Terraform mid-apply.

If the original Job is missing, replaced, failed or has an unknown outcome, preserve its evidence and inspect the actual Job/pods, S3 state/lock, process journals and AWS resources. Establish whether the original writer stopped before preparing any repair. Do not delete the lock/state or start a new writer to clear a waiting status. There is no general interrupted-writer repair command yet.

`runner_ready` wakes a waiting cloud workflow; the signal is not itself an approval. Owner-selected valid records still control execution. Refreshing an expired immutable selection, atomic admission revocation before future desired-generation changes, and safe automated repair remain additional work. Current developer APIs do not implement release/delete transitions; their future implementation must coordinate those boundaries.

Repository-only fixture cleanup stops the observer, terminates its isolated waiting workflow, records fixture cancellation/absence, runs a fresh approved repository delete, verifies empty state, removes the namespace/admission objects, then deletes the identity. Operator identity deletion separately refuses live consumers, an existing repository or nonempty service state. Shared state, encrypted empty version histories and private Temporal/state copies remain for final owned teardown.

## Manual capture

After the recorded experiment, open Terminal in the project folder, clear with Command–K and run `make cloud-workflow-review`. Include source/worker source, fixture/operation/service IDs, original start/end times, 18/18, 6/6 isolation, timings and limits. Use Shift–Command–4 to capture that output and save the unchanged original as `evidence/aws-foundations/screenshots/cloud-workflow-review.png`. This summary reopens history; the fixtures are already removed.

Review original pixels before publication, then record image hash/dimensions/file time and exact report binding. Keep account identifiers, ARN, credentials, tokens and full private paths outside the capture. Capture time remains unknown unless independently recorded. The final narrated demonstration still needs a real AWS endpoint, subsequent release, recovery and developer deletion before shared teardown.

The owner supplied this capture; original pixels were reviewed against the recorded IDs, times and results. It is published unchanged with [capture metadata](../evidence/aws-foundations/cloud-workflow-captures.json). No repeat is needed.

Final removal of the project environment now waits for explicit owner approval; see [the delivery and retention plan](CONTINUOUS_DELIVERY.md). The preceding fixture cleanup records remain historical evidence, not authorization to remove the retained environment.
