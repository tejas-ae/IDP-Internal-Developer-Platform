# AWS Preparation and Cost Estimate

[cost-estimate.json](cost-estimate.json) records dated official prices, source revision/checksum, product filters, SKUs, units, quantities, and calculation. This is a proposed size and usage estimate, not measured spending or provisioned capacity. Price queries create no AWS resources.

The one-node proposal totals about $7.83 per 24 hours with its $0.60 variable-use allowance. Traffic, addresses, logging, snapshots, and retained storage can exceed the assumptions. Node capacity and persistent platform hosting need validation. The initial application lifecycle has no optional application database or portal.

The non-root operator created state storage and the separate [daily tracker](budget-status.json), excluding credits/refunds. The first console edit configured only an 80% actual-cost notification. The latest sanitized report verifies all three actual-cost percentage thresholds and one recipient each; the later [recipient-status observation](budget-recipient-status.json) verifies the same recipient as Active (legacy). Actual threshold delivery remains untested. A supplied full-page image included the account header and remains private. The owner skipped an additional public recipient-status capture. The supplied recipient table remains private because its email address is visible; the threshold capture is a separate checkpoint. Coverage is owner-confirmed; expiry was not independently audited. [Owned resources](owned-resources.json) list the retained bucket and tracker with review deadline and cleanup action. Quotas, EKS deployment/capacity, runner roles, and measured costs remain pending. Follow [AWS setup](../../docs/AWS_SETUP.md).

[configuration-check.json](configuration-check.json) covers local validation and mock-provider tests across storage, state access, and the prepared network/cluster-node identities. The earlier storage-only report remains in its original evidence directory. Mock success does not prove AWS enforcement.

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

The system network policies are prepared but uninstalled. CoreDNS/storage are initially disabled until those policies are checked, then require a fresh reviewed plan. The dated live deployment/status records below establish operator connectivity and initial node/addon readiness. Metadata/network/IAM denials, workload performance, real partial-action recovery and cleanup remain unverified.

The recorded initial plan proposed 50 creates, zero updates and zero deletes. Account, exact state destination, operator identity/address and selected-name checks passed. No apply was performed. Fifty counts Terraform-managed resource addresses; AWS-created node/cluster dependencies require their own inventory after deployment. The plan's review window is historical once it expires and must be regenerated before apply.

[foundation-plan-review.png](screenshots/foundation-plan-review.png) is the original owner's terminal capture of the initial plan at source d927c0e. Its displayed checksum, time, fifty additions and checks match [the preserved planning event](initial-foundation-plan-review.json). [Capture metadata](foundation-plan-capture.json) records the unmodified image hash and file time; exact capture time is not independently verified. No account number, ARN, public IP or credentials are visible. This historical image is not deployment proof or a renewed plan selection.

## Live foundation session

[foundation-apply-guards.json](foundation-apply-guards.json) records 89 local guards and simulated recovery cases against committed source 7c829ee. The [fresh selected plan](foundation-plan-review.json) retains the same infrastructure configuration with 50 additions, zero updates and zero deletes; it supersedes the expired initial selection for this deployment. [cluster-quota.json](cluster-quota.json) is a separate dated cluster-count read, using `service-quotas list-service-quotas --service-code eks` and `eks list-clusters`. It does not reserve capacity.

[foundation-apply.json](foundation-apply.json) records successful execution from 20:56:57.240471 to 21:10:09.224205 UTC on October 14. The 791.984-second interval covers saved-plan process execution, excluding prior preparation/review and the final state copy. One sample is not a performance guarantee. Manual effort and an independently observed manual baseline remain unknown. No direct runtime repair was needed. Initial state was absent; the final exact state version was copied privately, with 50 tracked resources, serial 5 and five observed retained versions. Raw state, identifiers, backend inputs, plan and logs are private. A second recovery copy was preserved outside the repository and temporary directories.

[foundation-status.json](foundation-status.json) observes ACTIVE cluster/node group and managed networking/identity/proxy addons, one Ready worker, no reported external worker IP, and allocatable CPU/memory/pod slots through the dedicated `idp-aws` context. The initial system pods report ready containers. CoreDNS/storage remain disabled. The apply receipt's readiness field records that the apply alone did not verify Kubernetes; the later status report is that distinct observation.

[foundation-inventory.json](foundation-inventory.json) accounts for the actual worker, encrypted disposable root disk, instance profile, Auto Scaling group, interfaces, security groups, NAT/allocation and four distinct foundation roles. It checks metadata settings and the assigned node policies. Those settings do not prove actual pod credential denial. Newly observed service-linked roles are teardown-review candidates, not permission to remove shared account roles.

[running-cost-estimate.json](running-cost-estimate.json) derives the current fixed profile from refreshed official rate inputs. Actual billed usage, application capacity, DNS/storage, policy enforcement, runner boundaries, service create/release/delete and final teardown remain subsequent evidence.

[foundation-apply.png](screenshots/foundation-apply.png) reopens the successful original deployment at source 7c829ee, matching checksum, times, 50 resources and private backup result. Its readiness flag correctly describes the apply alone. [foundation-ready.png](screenshots/foundation-ready.png) shows the later live readiness check at source f3cdcd8, observed 21:35:56 UTC, with one Ready worker and ordinary addons still disabled. [Capture metadata](foundation-deployment-captures.json) records unmodified image hashes and file times. Exact capture times are not independently verified. No credentials, AWS account identifiers, ARN or public IPs are visible. [initial-foundation-status.json](initial-foundation-status.json) preserves the earlier 21:10 observation.

[system-policy-schema-check.json](system-policy-schema-check.json) records server dry-run against the dedicated local kind API. The validation ran before the implementation commit, and its unchanged manifest bytes were matched afterward. No policy was installed and no AWS enforcement was tested.
