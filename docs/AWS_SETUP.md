# AWS Access, Cost, and State Preparation

The working region is `us-east-1`. The configured non-root operator passed a read-only STS identity check. Account details and credentials stay private. No project AWS resources have been created by the preparation checks.

## Cost envelope

The proposed demonstration uses standard-support EKS, one nonburstable `m7i.large` Linux worker, one NAT gateway, and one application load balancer. EKS needs subnets in two availability zones; a single worker and its persistent storage do not provide high availability or recovery from an availability-zone outage. Verify capacity before relying on this size. Keep development local until the cloud integration is ready.

Official us-east-1 prices queried October 14, 2026 give this estimate for 24 hours:

| Assumption | USD/day |
| --- | ---: |
| EKS standard-support control plane | 2.4000 |
| One m7i.large worker | 2.4192 |
| One NAT gateway | 1.0800 |
| One ALB plus one continuously used capacity unit | 0.7320 |
| Three public IPv4 addresses | 0.3600 |
| 90 GB gp3 across node and platform volumes | 0.2400 |
| Allowance for small storage, logging, snapshots, and data charges | 0.6000 |
| Total planning estimate | **7.8312** |

Actual capacity, addresses, traffic, logging, and retained storage can exceed these assumptions. Storage uses a 30-day equivalent. [Price inputs](../evidence/aws-foundations/cost-estimate.json) record SKUs, filters, quantities, and units. No RDS application database, domain purchase, optional portal, Auto Mode, or managed EKS capabilities are included. Refresh with `make aws-cost-estimate`; ambiguous or incomplete price results fail instead of supplying an assumed rate.

Treat $8/day as a review threshold. Review gross usage and remaining credits daily; retain recovery funds. Scaling workers to zero leaves control-plane, NAT, load-balancer, and storage charges. Delete the shared foundation to end its hourly resources.

## Before paid cloud work

1. Billing and Cost Management → Credits: verify expiry and eligible services for the actual grant. Keep balance, credit codes, and account details private. Report the expiry date and coverage result.
2. Budgets → Create budget → Customize: create an $8 daily cost budget with actual alerts at 50%, 80%, and 100%. Exclude credits and refunds from its calculation so offsets cannot conceal usage. Use the owner's address. Account-wide alerts also count unrelated projects; delayed alerts do not terminate infrastructure.
3. Review the exact plan, account/region, ownership, retention, and cleanup order. `allowed_account_ids` rejects an accidental account change. Save state and plans privately.

Grant coverage, an active budget, quotas, and live policy enforcement remain unverified before EKS creation.

## State storage

`infra/bootstrap` owns one private bucket and five configuration resources. It enables versioning, AES256 encryption, owner-enforced ownership, all four public-access blocks, and denial of non-TLS access. `prevent_destroy` and `force_destroy = false` protect cleanup. Its own state stays in ignored `.local/terraform/bootstrap.tfstate`, outside the bucket it manages; preserve a private backup outside this checkout before real use.

Private inputs at `.local/cloud/bootstrap.tfvars.json` specify account, region, unique bucket name, owner, and UTC review deadline. Credentials come from the existing AWS credential chain, never Terraform inputs or backend files.

From the project root:

    make terraform-check
    terraform -chdir=infra/bootstrap init -input=false -lockfile=readonly
    terraform -chdir=infra/bootstrap plan -var-file=../../.local/cloud/bootstrap.tfvars.json -out=../../.local/cloud/bootstrap.tfplan

The check uses a mock provider and dummy credentials. The plan reads AWS and creates nothing. Apply is a separate reviewed operator action with a fresh validity check; automated runner approval remains later work.

Foundation and service roots will use S3 with `use_lockfile = true`, `encrypt = true`, and the default workspace. Use `foundation/development/terraform.tfstate` for shared resources and `services/SERVICE_UUID/terraform.tfstate` for each service. S3 lock files replace the older DynamoDB approach.

The state-access module gives Get/Put on the exact state and adds Delete only for its `.tflock`. ListBucket is limited to those keys and the matching workspace-discovery prefix. The backend must use the emitted `workspace_key_prefix`; discovery grants no workspace object access. These documents are not attached roles or complete runner boundaries. Other policies can broaden authority; effective permissions and real allowed/denied actions still need verification.

## Manual captures

Use Shift–Command–4 to select relevant content. Keep account IDs, recipients, credentials, raw state, and full plan JSON out of published images.

| When | Required page/command and visible result | Destination |
| --- | --- | --- |
| Before EKS | Billing → Credits: expiry and eligible services; keep private | `.local/cloud/captures/credit-coverage.png` |
| Budget configured | Selected budget: $8 daily, thresholds, calculation excluding credits/refunds; exclude account and recipient | `evidence/aws-foundations/screenshots/budget-alert.png` |
| Local checks complete | `make terraform-check`: four plus six passed, zero AWS resources created | `evidence/terraform-storage/screenshots/configuration-check.png` |
| Before bootstrap apply | Sanitized reviewed summary: source revision, checksum, account match, six creates | `evidence/terraform-storage/screenshots/bootstrap-plan.png` |
| Storage and restricted-session experiments complete | Actual encryption/versioning/public-access settings, same-key lock contention, and other-state denial | `evidence/terraform-storage/screenshots/storage-and-locking.png` |

Future captures remain pending until observed and reviewed. Record exact capture time separately; modification time alone does not establish it.

## Cleanup

Remove services first, then the shared foundation while state storage and operator access still work. Verify inventories and preserve required final state/evidence privately before retiring bootstrap storage. Removing bucket protection requires a reviewed change and does not empty a versioned bucket. Account for all versions and delete markers. The deadline tag does not schedule deletion.

## Sources

- [EKS](https://aws.amazon.com/eks/pricing/), [EC2](https://aws.amazon.com/ec2/pricing/on-demand/), [VPC](https://aws.amazon.com/vpc/pricing/), and [load-balancer pricing](https://aws.amazon.com/elasticloadbalancing/pricing/)
- [Price List Query API](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-price-list-query-api.html)
- [Credit terms](https://aws.amazon.com/awscredits/), [Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html), and [credit calculation](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_CostTypes.html)
- [S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3) and [IAM boundaries](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html)
