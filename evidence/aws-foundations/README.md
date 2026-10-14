# AWS Preparation and Cost Estimate

[cost-estimate.json](cost-estimate.json) records dated official prices, source revision/checksum, product filters, SKUs, units, quantities, and calculation. This is a proposed size and usage estimate, not measured spending or provisioned capacity. Price queries create no AWS resources.

The one-node proposal totals about $7.83 per 24 hours with its $0.60 variable-use allowance. Traffic, addresses, logging, snapshots, and retained storage can exceed the assumptions. Node capacity and persistent platform hosting need validation. The initial application lifecycle has no optional application database or portal.

The non-root operator created state storage and the separate [daily tracker](budget-status.json), excluding credits/refunds. Notifications are not configured yet. Coverage is owner-confirmed; expiry was not independently audited. [Owned resources](owned-resources.json) list the retained bucket and tracker with review deadline and cleanup action. Quotas, EKS deployment/capacity, runner roles, and measured costs remain pending. Follow [AWS setup](../../docs/AWS_SETUP.md).
