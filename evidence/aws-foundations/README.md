# AWS Foundation and Runtime Evidence

[cost-estimate.json](cost-estimate.json) records dated official prices, source revision/checksum, product filters, SKUs, units, quantities, and calculation. This is a proposed size and usage estimate, not measured spending or provisioned capacity. Price queries create no AWS resources.

The one-node proposal totals about $7.83 per 24 hours with its $0.60 variable-use allowance. Traffic, addresses, logging, snapshots, and retained storage can exceed the assumptions. Node capacity and persistent platform hosting need validation. The initial application lifecycle has no optional application database or portal.

The non-root operator created state storage and the separate [daily tracker](budget-status.json), excluding credits/refunds. The first console edit configured only an 80% actual-cost notification. The latest sanitized report verifies all three actual-cost percentage thresholds and one recipient each; the later [recipient-status observation](budget-recipient-status.json) verifies the same recipient as Active (legacy). Actual threshold delivery remains untested. A supplied full-page image included the account header and remains private. The owner skipped an additional public recipient-status capture. The supplied recipient table remains private because its email address is visible. Coverage is owner-confirmed; expiry was not independently audited. [Owned resources](owned-resources.json) record the retained foundation, review deadline and cleanup action. The sections below advance the initial preparation records with actual deployment and runtime results. Runner roles, application sizing and measured costs remain pending. Follow [AWS setup](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/AWS_SETUP.md).

[configuration-check.json](configuration-check.json) records 30 local validation/mock cases across storage, state access, network/cluster-node identities and the service runner permission contract. The earlier storage-only report remains in its original evidence directory. Mock success does not prove AWS enforcement.

[preflight.json](preflight.json) records read-only prerequisites for the proposed defaults and their committed inputs. Quota headroom is sampled at one observation; availability is not reserved and Kubernetes pod capacity remains unmeasured. No network, IAM role, EKS cluster, worker, NAT gateway, or load balancer was created by these reads/tests.

[budget-check-tests.json](budget-check-tests.json) records the local cost-basis, billing-view, alert-privacy, and saved-plan guard cases with committed source checksums. The direct budget read verifies configuration, not email activation or delivery.

## Reviewed manual capture

[budget-overview.png](screenshots/budget-overview.png) is the original user capture, renamed from budget-alerts-verified.png without pixel changes because it does not establish recipient verification. It shows the project tracker saved successfully, an $8 daily amount, and the Alerts summary at 0/1 email verified. The lower email-section heading is not used to override that summary. Threshold rows, exclusions, and verified delivery are not visible. The account number and recipient address are outside the image; no redaction was applied.

Original file modification time: `2026-10-14T18:38:40.512577+00:00`. This is file metadata, not an independently measured capture timestamp. SHA-256: `53b71c1111ddcfdf706123ba1c09b927c2a5ba255daf1d3d0903d4588f93b9a7`. The separate API read in budget-status.json verifies cost settings and all three thresholds. A $0 display immediately after budget editing is not proof of zero account spending; AWS resets calculated spend while recalculating.

Capture environment: AWS Billing and Cost Management → Budgets → project tracker detail page. The image is a console observation, not a deployed source revision. The separate budget read used committed checker `59282ba7b365eb77da6ebe5d39d173cd80e1b876`; network mock/preflight reports identify `0cd3063` and their own observation times.

## Active legacy recipient

[budget-recipient-status.json](budget-recipient-status.json) records the owner-supplied console table showing Active (legacy) and 3 alerts. The pictured address was matched privately to all three live project notification subscriber lists. AWS documents that legacy-active recipients require no further confirmation. This resolves eligibility even though the older overview summary showed 0/1 email verified; that summary was insufficient to infer inactivity.

The original image remains private because its email address is visible. Its recorded SHA-256 and modification time identify the reviewed input; the file timestamp is metadata rather than an independently measured capture time. The image omits the budget title, so the subscriber comparison supplies the project correlation. No address or raw subscriber response is published, and no image was edited. The earlier SDK report describes configuration only; its false confirmation field is not a claim that a legacy recipient is inactive.

The owner chose to skip the additional public recipient-status capture. The reviewed private original and sanitized observation remain the evidence for recipient eligibility. Actual inbox receipt of a threshold alert has not been tested. [AWS status definitions](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-email-recipients.html) describe the legacy exception.

## EKS configuration and planning

[network-configuration-check.json](network-configuration-check.json) preserves the earlier fifteen-case storage/network-only mock report. The current configuration report covers the expanded EKS/access/node/addon profile with exact committed inputs. Mock success establishes neither live permissions nor provisioned capacity.

[foundation-plan-guards.json](foundation-plan-guards.json) records the local operator profile/backend and saved-plan guard cases. [foundation-plan-review.json](foundation-plan-review.json) records the actual provider plan, fifty reviewed addresses, selected source/checksum and original review interval. Account/ARN/personal IP/raw state remain private. Plan preparation may create transient S3 lock versions; it creates no hourly foundation resources and performs no apply. Role, cluster, launch-template and log-group collision checks are observations rather than adoption of existing resources.

The initial plan deliberately disabled CoreDNS/storage until system policies were installed and inspected. The dated activation and runtime records below supersede that initial condition. Per-service IAM denials, workload performance and the complete application lifecycle remain unverified.

The recorded initial plan proposed 50 creates, zero updates and zero deletes. Account, exact state destination, operator identity/address and selected-name checks passed. No apply was performed. Fifty counts Terraform-managed resource addresses; AWS-created node/cluster dependencies require their own inventory after deployment. The plan's review window is historical once it expires and must be regenerated before apply.

[foundation-plan-review.png](screenshots/foundation-plan-review.png) is the original owner's terminal capture of the initial plan at source d927c0e. Its displayed checksum, time, fifty additions and checks match [the preserved planning event](initial-foundation-plan-review.json). [Capture metadata](foundation-plan-capture.json) records the unmodified image hash and file time; exact capture time is not independently verified. No account number, ARN, public IP or credentials are visible. This historical image is not deployment proof or a renewed plan selection.

## Live foundation session

[foundation-apply-guards.json](foundation-apply-guards.json) records 89 local guards and simulated recovery cases against committed source 7c829ee. The [fresh selected plan](foundation-plan-review.json) retains the same infrastructure configuration with 50 additions, zero updates and zero deletes; it supersedes the expired initial selection for this deployment. [cluster-quota.json](cluster-quota.json) is a separate dated cluster-count read, using `service-quotas list-service-quotas --service-code eks` and `eks list-clusters`. It does not reserve capacity.

[foundation-apply.json](foundation-apply.json) records successful execution from 20:56:57.240471 to 21:10:09.224205 UTC on October 14. The 791.984-second interval covers saved-plan process execution, excluding prior preparation/review and the final state copy. One sample is not a performance guarantee. Manual effort and an independently observed manual baseline remain unknown. No direct runtime repair was needed. Initial state was absent; the final exact state version was copied privately, with 50 tracked resources, serial 5 and five observed retained versions. Raw state, identifiers, backend inputs, plan and logs are private. A second recovery copy was preserved outside the repository and temporary directories.

[foundation-status.json](foundation-status.json) observes the initial ACTIVE cluster/node group and managed networking/identity/proxy addons, one Ready worker, no reported external worker IP, and allocatable CPU/memory/pod slots through the dedicated `idp-aws` context. CoreDNS/storage were disabled at this historical observation. The apply receipt's readiness field records that the apply alone did not verify Kubernetes; the later status report is that distinct observation.

[foundation-inventory.json](foundation-inventory.json) accounts for the actual worker, encrypted disposable root disk, instance profile, Auto Scaling group, interfaces, security groups, NAT/allocation and four distinct foundation roles. It checks metadata settings and the assigned node policies. Those settings do not prove actual pod credential denial. Newly observed service-linked roles are teardown-review candidates, not permission to remove shared account roles.

[running-cost-estimate.json](running-cost-estimate.json) derives the retained fixed profile, $6.0992 per 24 hours before variable usage, from recorded official rate inputs and the current inventory. Actual billed usage, application capacity, runner boundaries, service create/release/delete and final teardown remain subsequent evidence.

[foundation-apply.png](screenshots/foundation-apply.png) reopens the successful original deployment at source 7c829ee, matching checksum, times, 50 resources and private backup result. Its readiness flag correctly describes the apply alone. [foundation-ready.png](screenshots/foundation-ready.png) shows the later live readiness check at source f3cdcd8, observed 21:35:56 UTC, with one Ready worker and ordinary addons still disabled. [Capture metadata](foundation-deployment-captures.json) records unmodified image hashes and file times. Exact capture times are not independently verified. No credentials, AWS account identifiers, ARN or public IPs are visible. [initial-foundation-status.json](initial-foundation-status.json) preserves the earlier 21:10 observation.

[system-policy-schema-check.json](system-policy-schema-check.json) records server dry-run against the dedicated local kind API. The validation ran before the implementation commit, and its unchanged manifest bytes were matched afterward. No policy was installed and no AWS enforcement was tested.

## System addon failures and recovery

[initial-system-network-install.json](initial-system-network-install.json) preserves the original three-policy installation. [system-network-install.json](system-network-install.json) records the corrected four-policy set, including the storage node's DNS/API path, read back from the dedicated AWS cluster. Presence and exact content are separate from the traffic experiment below. Host-network system agents remain trusted.

| Attempt | Observation | Result |
| --- | --- | --- |
| Initial two-addon creation | [Plan](system-addons-plan-review.json), [apply receipt](initial-system-addons-apply.json) | Failed after 31.677 seconds: the extra AWS_REGION duplicated the managed EBS controller template's value. CoreDNS remained created; partial state was preserved. |
| First storage-only replacement | [Plan](initial-storage-repair-plan-review.json), [apply receipt](initial-storage-repair-apply.json) | Failed after 1214.445 seconds, including the provider creation timeout. The controller was ready but the ordinary-network node plugin could not initialize through its missing metadata/API path. |
| Corrected storage-only replacement | [Plan](storage-repair-plan-review.json), [apply receipt](storage-repair-apply.json) | Succeeded in 45.933 seconds. The node plugin uses Kubernetes metadata with its own DNS/API allowance; IMDS and host networking remain disabled. |

Each replacement required a fresh exact saved plan, confirmed CREATE_FAILED status and no unrelated changes. The successful result retained 52 Terraform resource addresses, serial 10 and ten observed state versions; exact-version private backups and an additional durable private copy were preserved. These are apply-process intervals, excluding investigation, review and later readiness. Manual effort remains unknown.

[system-addons-apply.json](system-addons-apply.json) deliberately retains the original failed activation receipt. `make system-addons-apply-review` reopens that failure. Use `.venv/bin/python scripts/cloud_foundation.py show-apply --operation storage-repair` for the successful repair receipt. [system-addons-status.json](system-addons-status.json) separately observes all five addons ACTIVE, all six system pods ready and one private Ready worker at 23:56:25 UTC on October 14.

[system-addon-guards.json](system-addon-guards.json) preserves the earlier 106 local cases. [storage-repair-guards.json](storage-repair-guards.json) records 113 passing cases, including rejection of replacement when the addon is healthy or still running. [addon-configuration-check.json](addon-configuration-check.json) preserves the 22 credential-free Terraform mock cases used at that checkpoint. Those checks did not render the entire managed addon or prove actual connectivity; the real failures above supplied that evidence.

## Runtime experiment and fixture cleanup

[initial-runtime-check.json](initial-runtime-check.json) preserves an unsuccessful first attempt. Its privileged-pod fixture failed schema validation before reaching admission, so it did not prove admission enforcement. Image downloads also failed when Docker Hub redirected layers to an S3 location outside the endpoint's permitted buckets. No network/storage success is claimed for that attempt. The fixture was corrected and the image copied by exact digest to a temporary regional ECR repository; the S3 endpoint policy was kept narrow.

[runtime-check.json](runtime-check.json), source b4def6c, records **9/9 passing checks** from 23:52:55 to 23:54:11 UTC on October 14: restricted admission rejects privilege, DNS resolves, the permitted client receives the exact server response, the unapproved client times out, an ordinary pod's metadata request times out, the owned disk is encrypted 1 GiB gp3, data survives pod replacement, the actual AWS disk disappears, and the namespace/storage class disappear. Ordinary probes use controller-owned Deployments.

| Single-run interval | Seconds | Interpretation |
| --- | ---: | --- |
| DNS command | 1.073 | Includes remote execution/API overhead; not DNS packet latency |
| Permitted HTTP command | 1.101 | Includes remote execution/API overhead; not server latency |
| Blocked HTTP command | 3.763 | Expected timeout after a positive control reaches the same server |
| Metadata HTTP command | 3.984 | Ordinary-pod timeout; does not independently prove IMDS hop-limit behavior |
| Volume provision and mount | 7.933 | Disposable encrypted claim becoming usable by its writer |
| Pod replacement and data check | 6.836 | Replacement reads the same claim's marker; not backup restoration |

[probe-registry.json](probe-registry.json) records the identical source/regional manifest digest and deletion of the temporary ECR repository after testing. The runtime namespace, storage class, disk and image repository are removed. Shared EKS/network/storage-backend resources remain running. One sample establishes neither a performance guarantee nor a speedup over an unmeasured manual baseline. Runner IAM isolation, application release/delete, backup restoration, zone recovery, actual billing and final teardown remain open.

## Reviewed addon and runtime captures

[system-addons-ready.png](screenshots/system-addons-ready.png) shows the source b4def6c live summary observed at 23:56:25 UTC: ACTIVE cluster/node group, one Ready worker, allocatable capacity and successful aggregate addon/pod/version/policy checks. It does not display each addon version or pod individually; those details are in the corresponding JSON report.

[runtime-checks.png](screenshots/runtime-checks.png) reopens the recorded source b4def6c experiment, matching fixture 8f67b8ad24d9, start/end times, nine passing checks, measurements and stated limits. This is a summary of the completed experiment with its fixtures removed, not a second run.

[Capture metadata](runtime-captures.json) binds both original images to the report bytes, source, observation time, image hash, dimensions and file modification time. The original pixels were visually reviewed and left unchanged. File time is not an independently verified capture timestamp. Owner shell username/computer name are visible; account identifiers, ARN, recipient address, public IP, credentials and full workspace paths are absent. No automatic images or image edits were used.

## Service identity and permissions boundary

[runner-identity-check.json](runner-identity-check.json), source 4c13889, records **25 passing checks**: 22 executed in the EKS pod, boundary attachment, a separate simulation group and owned fixture cleanup. The actual pod obtained its exact service role with no default Kubernetes API token. Its own state/lock/discovery and tagged repository operations worked. Other-service/shared-state reads, state deletion, broad listing, bad ownership/name, ownership-tag removal, image upload, IAM role operations and node-role assumption returned authorization denials.

Temporary extra identity policies explicitly allowed reads of a harmless other-service marker, the image fixture repository and the test role. The attached boundary still blocked them. This verifies a cap on extra grants rather than merely observing missing allows. The node-role attempt also encounters that role's trust; it does not isolate one denial mechanism. The five IAM simulations, including PassRole, returned explicitDeny and allowed_by_boundary=false. These simulations are not downstream service calls; PassRole has no standalone API operation.

| Attempt | Observation | Outcome |
| --- | --- | --- |
| Initial source 4f18e0a | [Initial report](initial-runner-identity-check.json) | Association creation returned before admission injected credential configuration. The pod stopped; fixtures were removed. |
| Readiness gate at d6aaeb5 | [Second report](runner-identity-injection-attempt.json) | The pod obtained the intended role but stopped at a missing `cmp` utility in the minimal CLI image. Fixtures were removed. |
| Portable comparison at 4c13889 | [Successful report](runner-identity-check.json) | All expected results passed. Admission-injection observation took 4.074 seconds; Job observation took 62.960 seconds. |

The Job interval begins after Job creation returns and includes status polling and result collection; it excludes role/policy/association setup, the preceding admission observation and cleanup. The injection interval measures dry-run visibility, not credential issuance latency. Single samples, unknown manual effort and no manual baseline do not establish a speedup.

[runner-image-check.json](runner-image-check.json) records the actual credential-free pinned-container command/comparison check. [runner-identity-guards.json](runner-identity-guards.json) records 132 local cases, including 19 fixture/recovery/injection guards; [configuration-check.json](configuration-check.json) adds eight permission-contract cases to the prior 22. Local checks remain distinct from the live pod and simulation observations.

The temporary namespace/Job/ConfigMap/network policy/service account, role/inline policies/boundary, Pod Identity association, service repository, state versions and lock delete markers are removed. [runner-probe-registry.json](runner-probe-registry.json) separately confirms deletion of the exact-digest CLI image repository; its local private Docker tag was removed too. Shared AWS infrastructure remains running. Detailed commands and recovery are in [runner permissions](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/RUNNER_PERMISSIONS.md).

[runner-cleanup-repeat.json](runner-cleanup-repeat.json) records a second successful exact cleanup against the already absent targets. It created no fixture resources. This verifies the helper's completed-fixture recovery path, not Terraform apply adoption.

This is an operator-submitted permission probe. It does not complete permanent identity setup, delegated Job admission, exact-plan approval/execution, existing-Job adoption, Terraform partial-apply recovery, CI publication or the service lifecycle. Use `make runner-identity-review` only after the actual report exists, and keep source/time/results/simulation limits visible.

[runner-identity-initial-failure.png](screenshots/runner-identity-initial-failure.png) is the owner's original capture of the first failed attempt, source 4f18e0a and fixture1371cb14a491. Its 3/25 count, success=false, simulated denials and cleanup match the preserved report. False verification groups mean the attempt did not establish those behaviors. The preceding review error and truncated repository-relative path are visible; they are not an error from the later successful experiment. The image was renamed without pixel changes to identify its actual result. [Capture metadata](runner-captures.json) binds hash/dimensions/file time/source/report; exact capture time is unverified. Account/ARN/recipient/IP/credentials/full workspace paths are absent; the owner's shell username/computer name are visible.

[runner-identity.png](screenshots/runner-identity.png) is the separately supplied successful summary: source 4c13889, fixture1393c5e588c3, exact recorded start/end times, 25/25 checks, all verification groups true and success=true. It shows the simulations separately and keeps the limitations visible. Its original pixels were visually reviewed unchanged, with hash/dimensions/file time/report bindings in the same metadata file. It is a reopened result, not another experiment. Only the owner's shell username/computer name are visible; no account/ARN/recipient/IP/credentials/full workspace paths appear. No repeat of these reviewed captures is needed.

## Selected-plan Terraform execution

[terraform-job-check.json](terraform-job-check.json), source da140ba and fixture 8bdfe6c60f02, records **30/30 successful checks** between 01:44:29 and 01:47:32 UTC on October 15, 2026 (October 14 evening in New York). The selected runner image records source 7688346 and digest e973752d. The delegated submitter could create only the selected Job shape; fourteen altered manifests were rejected by admission and five unauthorized operations by RBAC. The actual controller-created pods passed the separate Pod Identity-aware rule.

A deliberately changed plan failed its checksum before AWS execution, with no state/repository created. The next approved create deliberately discarded the submission response, adopted the original Job, timed out its observer without deleting the writer, and reconnected with the same UID. That Job created the exact service repository and saved state. A fresh approved delete Job removed it. This is repository provisioning, not an endpoint or application release.

| Single-run observation | Create | Delete |
| --- | ---: | ---: |
| Terraform apply interval, seconds | 3.761 | 3.647 |
| Container cgroup memory peak, bytes | 561,598,464 | 539,099,136 |
| Tracked state resources afterward | 1 | 0 |
| State serial afterward | 1 | 2 |
| Retained state versions before fixture cleanup | 1 | 2 |

Apply timing excludes image preparation, fixture setup, initialization, the deliberate fifteen-second pre-apply observation delay, diagnosis and cleanup. Container memory accounting is not isolated provider heap usage. Manual effort/baseline remain unknown and no speedup is claimed. The real run requested 256 MiB under a 1 GiB limit; source 21fbd1b later raises the scheduling request to 768 MiB based on the observed peak. That changed profile is locally verified rather than presented as the historical AWS run. Larger templates/concurrency need further measurements.

[selected-plan-runner-image.json](selected-plan-runner-image.json) verifies pinned archives, offline non-root/read-only initialization and validation, regional publication by digest, and later image-repository removal. The immutable approval bundle binds plan bytes, owner, operation/generation, private backend/inputs, template/image source, approver and age. [terraform-job-cleanup.json](terraform-job-cleanup.json) independently reads absence of the namespace, role/boundary/association, state histories, policies/bindings and both repositories. Private exact state backups remain outside the checkout. The shared hourly foundation remains running.

### Preserved setup failures and local verification

| Record | Actual observation |
| --- | --- |
| [Initial image check](initial-terraform-runner-image-check.json), c616b9f | Offline provider initialization rejected the binary-only unpacked package. Adding the package license repaired its directory hash; checksum verification stayed enabled. No AWS fixture was created by the failed build. |
| [Initial local admission](initial-runner-admission-local.json), c616b9f | A wrong image was briefly accepted before enforcement became visible. The fixture was removed. |
| [Readiness attempt](runner-admission-readiness-attempt.json), 7688346 | An unsafe rejection did not establish the intended rule because a good Job also failed parameter lookup. The fixture was removed. |
| [Parameter attempt](runner-admission-parameter-attempt.json), 15aa5fc | Explicit namespace still failed the paired good/bad gate. The fixture was removed; the upstream cause was not established. |
| [Execution-profile local check](runner-admission-execution-profile.json), da140ba | With selection values in operator-owned policy expressions, all 22 local API/admission/RBAC/cleanup checks passed. This is the profile used by the AWS experiment. |
| [Current local check](runner-admission-local.json), 21fbd1b | Rechecks the changed 768 MiB request against the isolated local API; this creates no AWS resources or actual workload. |

[terraform-job-guards.json](terraform-job-guards.json) records 153 local guard cases, including 21 approval/adoption cases. The module form of pytest passed; an earlier direct-entrypoint invocation failed collection because the scripts import was missing. [configuration-check.json](configuration-check.json) now contains 34 credential-free Terraform mock cases across five roots, including four service-template cases. [runner-permission-configuration-check.json](runner-permission-configuration-check.json) preserves the prior 30-case report. These are distinct from real EKS execution and actual cloud permissions.

The [operating/recovery guide](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/TERRAFORM_JOBS.md) describes commands and limits. `make terraform-job-review` reopens the existing report without executing another Job. [The owner's original manual screenshot](screenshots/terraform-jobs.png) was visually reviewed unchanged: source/runner source, fixture, times, 30/30, six true groups, measurements and limits match the report. [Capture metadata](terraform-job-captures.json) binds hash, dimensions, file time and report bytes; exact capture time is unverified. Owner shell username/computer are visible; no account/ARN/IP/email/credentials/full workspace path appears. Trailing lines of an earlier output remain above the command. No image was generated or edited. Permanent identities, API/workflow/CI/GitOps integration, deliberate partial-apply recovery, full service lifecycle, final video, billed costs and shared teardown remain open.


## Operator-managed identities and retained-state recovery

[operator-recovery-check.json](operator-recovery-check.json), source 9579a69 and service fa0e000e-719c-40ef-9274-c51c9c5b70e2, records **20/20 actual AWS checks** from 12:35:08 to 12:36:51 UTC on October 15, 2026 (08:35–08:36 New York). This is operator Terraform execution, distinct from the preceding EKS Job experiment.

The new identity root creates exactly a boundary, role, inline access policy and Pod Identity association in operator-only state. Actual trust/access/boundary documents match the maintained contract; the association keeps its exact role/namespace/service account/tags and session tags. No unexpected role policies appear. A fresh replan is unchanged. Exact deletion succeeds only after consumers, repository and service state are absent/reconciled; actual IAM/association absence is verified.

The separate repository root deliberately fails a postcondition after AWS creation. The required diagnostic appears, the original process stops, AWS shows the repository, and private state backup verifies one tracked resource at serial 1. Disabling only that fixture condition produces a fresh no-resource-change plan. Apply reports 0 added/changed/destroyed, succeeds at serial 2, and the repository ARN matches. A final reviewed delete yields empty serial 3 and actual repository absence. This does not establish interrupted EKS execution, loss before state persistence, import or backup restoration.

| Apply interval | Seconds | Outcome |
| --- | ---: | --- |
| Managed identity create | 3.229 | Four tracked resources, serial 1, one version |
| Managed identity delete | 2.822 | Empty state, serial 2, two versions retained |
| Deliberate repository failure | 2.117 | Specific postcondition failed; repository/state remain |
| Reviewed repository recovery | 1.792 | Zero resource mutations; one tracked resource, serial 2 |
| Repository delete | 2.102 | Empty state, serial 3, three versions retained |

Intervals measure the apply process wait, excluding planning, review/inventory and exact-version backups. One guided sample, unknown active manual effort and no manual baseline establish no speedup. Repository ARN comparison plus the no-mutation plan/apply is the observed recovery proof; an external recreation race was not separately injected.

[operator-recovery-cleanup.json](operator-recovery-cleanup.json) independently reads final absence, verifies empty backed-up state and no current locks, and checks the zero-mutation apply receipt. Operator state history is intentionally **retained**, with private copies outside the checkout. The shared foundation/backend remain running. Final state-history and shared-resource removal still need owned teardown after the narrated video.

[initial-operator-configuration-check.json](initial-operator-configuration-check.json) preserves the failed mock experiment: reusing prior test state made the computed registry ID known and blocked planning rather than failing during apply. Isolated fresh test files fixed that mismatch. [configuration-check.json](configuration-check.json), source f0bcc8b, now has 39 mock cases across 7 roots. [terraform-job-configuration-check.json](terraform-job-configuration-check.json) preserves the prior 34-case result. [operator-recovery-guards.json](operator-recovery-guards.json) records 176 local guards including 23 operator cases. Configuration/unit cases create no AWS resources and do not replace the actual experiment.

See [the identity operating guide](../../infra/runner-identity/README.md) and [failure/recovery sequence](../../infra/experiments/repository-recovery/README.md). `make operator-recovery-review` reopens this recorded experiment. The original [operator-recovery.png](screenshots/operator-recovery.png) is now visually reviewed, unchanged, and bound to this exact report in [capture metadata](operator-recovery-captures.json). It displays 20/20, all five groups, source/service/times, measurements and limits. Owner shell username/computer/project folder are visible; account/ARN/IP/email/credentials and full workspace paths are absent. File modification time does not independently establish capture time. This is a reopened historical summary, not another failed apply. Workflow/CI/GitOps integration, deliberate interrupted-writer recovery, the full application lifecycle, final video, billed costs and shared teardown remain open.


## Catalog, Temporal and scoped AWS execution

[cloud-workflow-check.json](cloud-workflow-check.json), source 8406f70, records **18/18 live checks** from 14:10:16 to 14:12:37 UTC on October 15, 2026. Fixture `425583610446` binds service `61692a5a-83f5-419a-875c-2d3b7ac64832` and operation `1635cc94-a605-4319-b284-a1be60be43aa` to the catalog-selected plan and original EKS Job. The request uses the real API database role; this experiment does not repeat HTTP/device login. A deliberately killed observer worker leaves the Terraform Job running. The replacement adopts the same Job UID, with one create Job observed, and the actual repository exists. This does not establish exactly-once container execution or deliberately interrupted Terraform execution.

The operation remains **running / waiting_deployment**, with **unknown** application health. Repository readiness does not complete application delivery. The worker's six actual isolation checks verify a non-root process, no AWS CLI/operator module/credential files, and denied secret/cross-namespace access. [cloud-worker-image.json](cloud-worker-image.json) binds allowlisted source 9f2cda6 and local image bytes. [terraform-runner-image.json](terraform-runner-image.json) binds source 97b559c and the fresh regional runner digest used here; that temporary image repository is removed. The preceding selected-plan experiment keeps its separate [historical image receipt](selected-plan-runner-image.json).

| Single-run interval | Seconds | Boundaries |
| --- | ---: | --- |
| Acceptance to repository recorded | 72.176 | Includes operator preparation, admission, worker startup and deliberate fault; excludes image builds and pre-acceptance fixture startup |
| Worker kill to repository recorded | 13.196 | Includes heartbeat timeout, retry and observation; not a recovery guarantee |
| Terraform create | 3.638 | Apply process interval; excludes plan preparation, initialization and cleanup |

Manual effort and application deployment time are unknown; no manual baseline was measured. Both the new cloud history and a previously completed local V1 history replayed successfully. [cloud-workflow-tests.json](cloud-workflow-tests.json) separately records 281 passing unit/PostgreSQL cases with 58 source/test input bindings; AWS execution is outside that test count.

[initial-cloud-workflow-check.json](initial-cloud-workflow-check.json) preserves the first zero-check failure: the isolated Temporal development server did not start because its static runtime resource detector required USER. No service request/identity/Job was created by that attempt. [Its cleanup](initial-cloud-workflow-cleanup.json) verifies the owned stopped container removed and isolated database absent. The corrected runtime supplies USER/HOME while preserving the non-root profile.

[cloud-catalog-migration.json](cloud-catalog-migration.json) records the existing local catalog's private logical backup and forward migration to `catalog_cloud_runner`, with unchanged counts and row hashes across five business tables. Backup restoration remains untested. [cloud-workflow-cleanup.json](cloud-workflow-cleanup.json), source 46bbd1c, independently passes 13 conditions: actual fixture absence, empty backed-up service/identity state, no current locks, no owned containers and no isolated database. Each state retains two versions at serial 2; private state/Temporal histories remain for final owned teardown. Existing local demonstration resources and shared AWS foundation are retained.

See [the operating guide](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/CLOUD_WORKFLOWS.md) for reproduction and recovery limits. `make cloud-workflow-review` reopens this recorded event. The original [cloud-workflow-review.png](screenshots/cloud-workflow-review.png) was visually reviewed and published unchanged. It matches both source revisions, fixture/operation/service IDs, original times, 18/18, 6/6 isolation, all three rounded intervals and all five limits. [Capture metadata](cloud-workflow-captures.json) records original hash/dimensions/file time and exact report/renderer binding. Owner shell username/computer/project folder are visible; no account/ARN/IP/email/credentials or full workspace path appears. File time does not independently verify capture time. This is a reopened summary, not another run; no repeat is needed. Product approval refresh/revocation, authenticated hosted Temporal, CI publisher trust, stale release rejection, GitOps endpoint/release/developer deletion, deliberately interrupted writers, restoration, capacity, actual billing, video and shared teardown remain required.


## Controller image-layer route repair

[The saved plan](registry-egress-plan-review.json) and [actual apply](registry-egress-apply.json), source 6617d9f, preserve an exact policy-only S3 endpoint update: no resource creation/deletion, unchanged routes and existing state/ECR statements, and two read-only public registry layer prefixes. Exact state versions are privately backed up. [Initial direct-JSON readback](initial-registry-egress-readback.json) stays failed at 4/5 because AWS returned single actions as strings. [The normalized independent observation](registry-egress-observation.json) passes 5/5, using only existing Action/Resource scalar/list equivalence. Controller image startup is separate actual evidence in [AWS GitOps](../continuous-delivery/README.md). Shared infrastructure is retained and continues charging; actual billed cost is not measured here.

## Retained public routing dependencies

The separate operator registrar root now retains six identity/webhook resources alongside the existing foundation. The disposable public route is removed after its actual endpoint, denial, replacement and withdrawal experiment. AWS created its load-balancing service-linked role; the independent inventory records that shared role as retained. [Public routing evidence](../continuous-delivery/README.md) separates per-service absence from retained shared resources. This does not authorize final project teardown or establish actual billed cost.


The [current operating snapshot](current-operating-check.json) records dated original regional resource/workload metadata and official AWS list-price quotes, with all variable-cost exclusions stated. It changes no resource, observes no billing balance and makes no endpoint-health guarantee. Private reader/output hashes are retained separately; those private readers are not claimed as committed source.
