# AWS Preparation and Cost Estimate

[cost-estimate.json](cost-estimate.json) records dated official prices, source revision/checksum, product filters, SKUs, units, quantities, and calculation. This is a proposed size and usage estimate, not measured spending or provisioned capacity. Price queries create no AWS resources.

The one-node proposal totals about $7.83 per 24 hours with its $0.60 variable-use allowance. Traffic, addresses, logging, snapshots, and retained storage can exceed the assumptions. Node capacity and persistent platform hosting need validation. The initial application lifecycle has no optional application database or portal.

The configured non-root operator passed an STS identity read; account details stay private. Credit coverage and expiry, budget activation, quotas, deployment, and actual costs remain unverified. Follow [AWS setup](../../docs/AWS_SETUP.md) and refresh with `make aws-cost-estimate` before changing topology or creating the foundation.
