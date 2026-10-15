# Selected-plan Terraform Jobs

The first runner template manages one empty service ECR repository and its separate S3 state. This is a bounded execution experiment, before connecting the catalog workflow, image publisher and GitOps release path.

```mermaid
flowchart LR
  O[Trusted operator] --> P[Plan from maintained template]
  P --> A[Review bytes, owner, source and expiry]
  A --> B[Immutable approval bundle]
  A --> V[Operator-owned admission policy]
  S[Restricted submitter] --> J[Deterministic Job]
  V --> J
  B --> R[Pinned Terraform runner]
  J --> R
  R --> I[Scoped Pod Identity role]
  I --> T[Own state and lock]
  I --> E[Own repository]
  W[Read-only observer] --> J
```

## What is approved

The operator prepares a saved plan from `infra/service`, with Terraform 1.15.8 and AWS provider 6.68.0. The approval binds the service UUID, operation UUID, generation, create/delete mode, exact plan hash, template hash, image source, private backend and inputs, reviewer identity and a thirty-minute expiry. There is no arbitrary HCL, module download or caller-selected command.

An immutable ConfigMap contains the saved plan and approval. A protected `runner-contract` ConfigMap records selection; the actual admission rules contain the selected values directly. Only the operator rotates selection, after all previous Jobs are terminal. The submitter can create/get/list Jobs and get/list pods, plus read the selection record. It cannot change approval, service accounts, roles, network rules, policy, Job contents or writer lifetime.

Admission fixes the image digest, entrypoint, environment, service account, mount sources/paths, CPU/memory profile and unprivileged settings. A separate pod rule checks the Job controller and the expected EKS credential injection. Failure handling remains `Fail` with `Deny`. Before submission, the API must accept the selected Job and reject a wrong image with the intended rule message. Merely installing a policy or getting any rejection is insufficient.

Inside the container, input hashes and bindings are checked before AWS or Terraform execution. The process verifies its exact Pod Identity role, uses the fixed default workspace and private S3 backend, initializes from a complete local provider mirror with the lockfile read-only, inspects the saved plan, rechecks approval age, and applies those same bytes. The template permits exactly one correctly named/tagged immutable AES256 repository, without forced deletion of images.

## Reconnection and recovery

The Job name derives from its operation UUID. Before create, the submitter saves a private attempted-submission journal. If the response is lost, it reads the existing Job, checks its UID and selected fields, and adopts it. A missing original or changed UID requires reconciliation; it does not issue another create.

An observer timeout only stops observation. Apply Jobs have no automatic deadline, TTL or retry. A Kubernetes Job can still execute a program more than once under some controller failures: deterministic submission is not an exactly-once guarantee. S3 state locking, saved-plan state freshness and reconciliation remain necessary. See [Kubernetes Job behavior](https://kubernetes.io/docs/concepts/workloads/controllers/job/) and [Terraform S3 locking](https://developer.hashicorp.com/terraform/language/backend/s3).

If an experiment stops, first inspect `.local/cloud/terraform-job-fixture.json`, the original Job/pod conditions and private logs. The check refuses another incomplete fixture. Do not delete a running writer, remove its lock or start a replacement apply. After a confirmed terminal result, preserve exact state versions and reconcile the repository before preparing a fresh repair plan. A cleanup function exists for a completed owned fixture; there is no automatic general repair or resume command yet.

The fixture operator removes only verified owned empty state histories, role/boundary/association, namespace resources and admission policies. Private recovery copies remain outside the checkout. Production service state needs retention rather than this disposable-fixture policy.

## Commands and manual capture

Commit reviewed inputs, then use `make terraform-runner-image`, `make runner-admission-check`, `make terraform-job-check`, and finally `make terraform-runner-cleanup` after all consumers are terminal and removed. Image preparation creates a temporary tagged regional ECR repository. Cleanup does not stop the shared EKS foundation.

After the report exists, use `make terraform-job-review` to reopen its sanitized summary. Clear Terminal with Command–K first. Capture the source/fixture/times, results, measurements and limits with Shift–Command–4. Save the unchanged original at `evidence/aws-foundations/screenshots/terraform-jobs.png`; inspect original pixels before publication. Keep raw logs, plans, backend values, role/account identifiers and credentials private. A reopened report is not another run.

## Failures already preserved

The initial image smoke test rejected a provider mirror containing only the binary: its unpacked package hash differed because the license file was omitted. Keeping the full package repaired initialization without disabling lockfile checks. The corrected image passed initialization/validation with no network and a read-only root.

The first local admission attempt accepted a wrong image before policy enforcement became visible. A subsequent rejection came from missing ConfigMap parameters rather than the intended rule. The paired positive/negative gate caught that distinction. After explicit parameter namespace did not resolve the local failure, selection values moved into operator-owned policy expressions. The isolated local API then passed all 22 checks and its fixtures were removed. The exact upstream cause of the parameter lookup failure was not established; no cluster upgrade or fail-open workaround was used.

## Recorded EKS outcome

Source da140ba passed 30/30 checks for fixture 8bdfe6c60f02, from 01:44:29 to 01:47:32 UTC on October 15, 2026 (October 14 evening in New York). The runner image records source 7688346. The altered-plan Job failed before AWS execution; no service state or repository appeared. The approved create adopted the original Job after its response was deliberately discarded, timed out only its observer, then completed under the same UID. The next selected plan deleted the repository.

Terraform apply intervals were 3.761 seconds for creation and 3.647 seconds for deletion. They exclude fixture setup, image preparation, initialization, the deliberate fifteen-second observation delay, diagnosis and cleanup. One sample and an unknown manual baseline do not establish a provisioning speedup. Cgroup memory peaks were 561,598,464 and 539,099,136 bytes, respectively, under a 1 GiB limit; these include container memory accounting rather than isolated provider heap usage. No concurrent-runner capacity guarantee is established.

That actual run requested 256 MiB. Source 21fbd1b subsequently raises the scheduling request to 768 MiB while keeping the 1 GiB limit, because the original request understated the measured peak. The changed profile has local admission/unit verification; the historical AWS report still identifies the earlier exact profile. Reassess requests and limits for larger templates before admitting concurrent work.

The create produced one tracked resource, serial 1 and one state version. Delete produced empty state, serial 2 and two retained versions before exact fixture cleanup. Private backups were verified and retained outside the checkout. The namespace, Jobs, service account, approval bundles, network rule, temporary role/boundary/association, state/lock versions and admission policies were removed. The separate image repository and its regional Docker tag were removed afterward. Shared EKS, networking and the protected backend remain running and charging.

[The full report](../evidence/aws-foundations/terraform-job-check.json) and [later absence verification](../evidence/aws-foundations/terraform-job-cleanup.json) retain source, times and limits. The owner’s original manual screenshot was reviewed and published unchanged with exact report bindings in `terraform-job-captures.json`. This does not complete permanent identity provisioning, workflow integration, an application release, deliberate partial-apply recovery or the final service lifecycle.


The later [operator identity root](../infra/runner-identity/README.md) advances identity lifecycle management and separately verifies a real postcondition failure with retained-state recovery. This does not retroactively change the original Job experiment. Deliberately interrupted EKS writers, loss before state persistence and request-workflow/application integration remain open.
