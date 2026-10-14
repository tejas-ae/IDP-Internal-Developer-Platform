# AWS Preparation and Cost Estimate

[cost-estimate.json](cost-estimate.json) records dated official prices, source revision/checksum, product filters, SKUs, units, quantities, and calculation. This is a proposed size and usage estimate, not measured spending or provisioned capacity. Price queries create no AWS resources.

The one-node proposal totals about $7.83 per 24 hours with its $0.60 variable-use allowance. Traffic, addresses, logging, snapshots, and retained storage can exceed the assumptions. Node capacity and persistent platform hosting need validation. The initial application lifecycle has no optional application database or portal.

The non-root operator created state storage and the separate [daily tracker](budget-status.json), excluding credits/refunds. The first console edit configured only an 80% actual-cost notification. The latest sanitized report verifies all three actual-cost percentage thresholds and one recipient each; address activation and delivery are separate checks. A supplied full-page image included the account header and remains private. A focused capture of all three thresholds and the verified-recipient count is pending. Coverage is owner-confirmed; expiry was not independently audited. [Owned resources](owned-resources.json) list the retained bucket and tracker with review deadline and cleanup action. Quotas, EKS deployment/capacity, runner roles, and measured costs remain pending. Follow [AWS setup](../../docs/AWS_SETUP.md).

[configuration-check.json](configuration-check.json) covers local validation and mock-provider tests across storage, state access, and the prepared network/cluster-node identities. The earlier storage-only report remains in its original evidence directory. Mock success does not prove AWS enforcement.

[preflight.json](preflight.json) records read-only prerequisites for the proposed defaults and their committed inputs. Quota headroom is sampled at one observation; availability is not reserved and Kubernetes pod capacity remains unmeasured. No network, IAM role, EKS cluster, worker, NAT gateway, or load balancer was created by these reads/tests.

[budget-check-tests.json](budget-check-tests.json) records the local cost-basis, billing-view, alert-privacy, and saved-plan guard cases with committed source checksums. The direct budget read verifies configuration, not email activation or delivery.

## Reviewed manual capture

[budget-overview.png](screenshots/budget-overview.png) is the original user capture, renamed from budget-alerts-verified.png without pixel changes because it does not establish recipient verification. It shows the project tracker saved successfully, an $8 daily amount, and the Alerts summary at 0/1 email verified. The lower email-section heading is not used to override that summary. Threshold rows, exclusions, and verified delivery are not visible. The account number and recipient address are outside the image; no redaction was applied.

Original file modification time: `2026-10-14T18:38:40.512577+00:00`. This is file metadata, not an independently measured capture timestamp. SHA-256: `53b71c1111ddcfdf706123ba1c09b927c2a5ba255daf1d3d0903d4588f93b9a7`. The separate API read in budget-status.json verifies cost settings and all three thresholds. A $0 display immediately after budget editing is not proof of zero account spending; AWS resets calculated spend while recalculating.

Capture environment: AWS Billing and Cost Management → Budgets → project tracker detail page. The image is a console observation, not a deployed source revision. The separate budget read used committed checker `59282ba7b365eb77da6ebe5d39d173cd80e1b876`; network mock/preflight reports identify `0cd3063` and their own observation times.
