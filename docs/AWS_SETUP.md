# AWS Access, Cost, and State Preparation

Current execution has moved to a new account. Read [the migration guide](ACCOUNT_MIGRATION.md) and [current status](PROJECT_STATUS.md) before running commands below. The original default profile and `.local/cloud` context are historical; account-safe command integration remains part of the rebuild. Existing old-context operator commands do not automatically select the new deployment.

The working region is `us-east-1`. The non-root operator created and verified the protected state bucket and daily cost tracker. The EKS foundation is deployed with one private Ready worker and all five managed addons active. DNS, traffic denials, restricted admission and persistent storage passed disposable runtime checks. Scoped runner permissions, operator-managed identities and catalog-to-Job repository provisioning have separate live evidence. The complete application lifecycle remains pending. Account details and credentials stay private.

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

1. Billing and Cost Management → Credits: review eligible services and grant validity. Keep balance, credit codes, and account details private. Coverage can be recorded from the owner's confirmation; distinguish it from an independently inspected grant.
2. Budgets → Create budget → Customize: create an $8 daily cost budget with actual alerts at 50%, 80%, and 100%. Exclude credits and refunds from its calculation so offsets cannot conceal usage. Use the owner's address. Account-wide alerts also count unrelated projects; delayed alerts do not terminate infrastructure.
3. Review the exact plan, account/region, ownership, retention, and cleanup order. `allowed_account_ids` rejects an accidental account change. Save state and plans privately.

Grant coverage is owner-confirmed. The tracker, all three alert thresholds, active recipient, and state-session isolation are verified. Regional prerequisites are sampled in the preflight report; permanent runner roles, cluster capacity, and actual delivered alerts require separate checks.

The owner confirmed selected-service coverage and accepted proceeding without an expiry audit. `make cloud-budget` creates or reads a uniquely named $8 daily gross-cost tracker excluding credits/refunds. It adds no recipients and sends no messages. Add 50%, 80%, and 100% actual-cost email alerts manually in the console. The tracker alone is not an alert or spending cap. The first console edit saved only the 80% actual-cost notification, with the summary showing 0/1 email verified; the recipient status row had not yet been inspected. A later read verifies all three 50%, 80%, and 100% notifications and their recipients. The later recipient-status capture shows Active (legacy), correlated privately to all three live subscribers. No new email confirmation is required; actual delivery remains untested. `make cloud-budget` verifies both legacy CostTypes and current FilterExpression/Metrics settings, validates a referenced billing view as the selected account's primary view, then reads each threshold and subscriber count without publishing addresses. Subscriber presence does not prove email activation or delivered alerts.

AWS requires new Pending recipients to confirm their address while signed in to the account that added it. Active (legacy) recipients continue receiving notifications without a new confirmation. Inspect the recipient row rather than treating the summary count as an activation decision. See [recipient verification](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-email-recipients.html) and [budget filter/metric formats](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_UpdateBudget.html). The owner skipped an additional public recipient-status screenshot; retain the reviewed original privately and use the sanitized observation. The separate threshold capture can show only the three actual percentage thresholds using Shift–Command–4, excluding the account header and email address, saved as `evidence/aws-foundations/screenshots/budget-thresholds.png`. The initially supplied full-page image stays private because its account header was visible.

## State storage

`infra/bootstrap` owns one private bucket and five configuration resources. It enables versioning, AES256 encryption, owner-enforced ownership, all four public-access blocks, and denial of non-TLS access. `prevent_destroy` and `force_destroy = false` protect cleanup. Its own state stays in ignored `.local/terraform/bootstrap.tfstate`, outside the bucket it manages; preserve a private backup outside this checkout before real use.

Private inputs at `.local/cloud/bootstrap.tfvars.json` specify account, region, unique bucket name, owner, and UTC review deadline. Credentials come from the existing AWS credential chain, never Terraform inputs or backend files.

From the project root:

    make terraform-check
    terraform -chdir=infra/bootstrap init -input=false -lockfile=readonly
    terraform -chdir=infra/bootstrap plan -var-file=../../.local/cloud/bootstrap.tfvars.json -out=../../.local/cloud/bootstrap.tfplan

The check uses a mock provider and dummy credentials. The plan reads AWS and creates nothing. Apply is a separate reviewed operator action with a fresh validity check; automated runner approval remains later work.

Operator commands reject changed source/inputs, expired plans, another account/region, extra resources, and update/delete actions:

    make cloud-plan
    uv run --locked python scripts/cloud_bootstrap.py show-plan
    uv run --locked python scripts/cloud_bootstrap.py apply --plan-sha256 EXACT_REVIEWED_CHECKSUM
    make cloud-status

The first command plans from committed inputs. `show-plan` reopens the recorded event; caption a later screenshot as that earlier event. Apply preserves private state backups outside this checkout at `/private/tmp/idp-bootstrap-state-backups/`. This is operator bootstrap, not the service runner's approval mechanism.

After storage exists, `make cloud-state-check` exercises real S3 backends using two fifteen-minute federation sessions. Credentials stay in process memory. Sessions use the generated state policies; no permanent IAM role is created. The check holds independent applies, rejects a same-state contender, verifies cross-service/shared-state denials, checks version retention, then removes exact fixture versions and delete markers. The bucket remains for foundation work. These built-in data-resource fixtures do not prove EKS runner boundaries, Job adoption, or partial service provisioning.

    uv run --locked python scripts/cloud_bootstrap.py state-report

This opens the recorded experiment after fixture cleanup, without injecting another fault. Diagnostics remain private. A shared-state placeholder is conditionally created only when that key is absent; cleanup removes only its exact version, never an existing foundation state.

Foundation and service roots will use S3 with `use_lockfile = true`, `encrypt = true`, and the default workspace. Use `foundation/development/terraform.tfstate` for shared resources and `services/SERVICE_UUID/terraform.tfstate` for each service. S3 lock files replace the older DynamoDB approach.

The state-access module gives Get/Put on the exact state and adds Delete only for its `.tflock`. ListBucket is limited to those keys and the matching workspace-discovery prefix. The backend must use the emitted `workspace_key_prefix`; discovery grants no workspace object access. These documents are not attached roles or complete runner boundaries. Other policies can broaden authority; effective permissions and real allowed/denied actions still need verification.

## Manual captures

Use Shift–Command–4 to select relevant content. Keep account IDs, recipients, credentials, raw state, and full plan JSON out of published images.

| When | Required page/command and visible result | Destination |
| --- | --- | --- |
| Before EKS | Billing → Credits: expiry and eligible services; keep private | `.local/cloud/captures/credit-coverage.png` |
| Budget configured | Selected budget: $8 daily, thresholds, calculation excluding credits/refunds; exclude account and recipient | `evidence/aws-foundations/screenshots/budget-alert.png` |
| Local checks complete | `make terraform-check`: four plus six passed, zero AWS resources created | `evidence/terraform-storage/screenshots/configuration-check.png` |
| Before apply, or reopening its recorded event | `show-plan`: timestamp, source, checksum, account match, six creates; caption a later image as the recorded plan | `evidence/terraform-storage/screenshots/bootstrap-plan.png` |
| Storage created | `make cloud-status`: live encryption, versioning, ownership, public-access blocks, transport policy | `evidence/terraform-storage/screenshots/storage-controls.png` |
| Restricted-session experiment complete | `state-report`: recorded source/time, contention, denials, fixture cleanup, role limitation | `evidence/terraform-storage/screenshots/locking-and-isolation.png` |

Future captures remain pending until observed and reviewed. Record exact capture time separately; modification time alone does not establish it.

## Cleanup

Remove services first, then the shared foundation while state storage and operator access still work. Verify inventories and preserve required final state/evidence privately before retiring bootstrap storage. Removing bucket protection requires a reviewed change and does not empty a versioned bucket. Account for all versions and delete markers. The deadline tag does not schedule deletion.

## Sources

- [EKS](https://aws.amazon.com/eks/pricing/), [EC2](https://aws.amazon.com/ec2/pricing/on-demand/), [VPC](https://aws.amazon.com/vpc/pricing/), and [load-balancer pricing](https://aws.amazon.com/elasticloadbalancing/pricing/)
- [Price List Query API](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-price-list-query-api.html)
- [Credit terms](https://aws.amazon.com/awscredits/), [Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html), and [credit calculation](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_CostTypes.html)
- [S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3) and [IAM boundaries](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html)
- [Federation session permissions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_temp_control-access_getfederationtoken.html) and [GetFederationToken](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetFederationToken.html)

## Shared network preparation

[The foundation root](../infra/foundation/README.md) defines the deployed network and separate cluster/node roles. `make terraform-check` runs credential-free mock tests across storage, state policies, and this root. `make cloud-preflight` records dated read-only checks for the proposed us-east-1 defaults: physical zones, regional VPC overlap, standard-support Kubernetes, addon/AMI compatibility, node offerings, and sampled quota headroom. Its report does not establish reserved capacity, workload sizing, cluster connectivity, or enforced IAM boundaries.

The public API endpoint uses a privately recorded operator CIDR allowlist. Preserve account/ARN values and access details in ignored input files. Node registration, addon readiness, regional ECR pulls and the limited runtime checks below are verified. Outsider API access denial, runner authority and broader credential boundaries remain live experiments. Capture outcomes only after actual execution, using the checkpoint instructions provided with that run.

## EKS plan and access preparation

The [prepared cluster profile](../infra/foundation/README.md) includes explicit operator access, one private worker, IMDSv2 settings and separate CNI/storage roles. Run `make cloud-preflight`, `make foundation-prepare`, `make foundation-plan`, then `make foundation-plan-review`. Preparation records account/ARN/current public IPv4 privately; a broad API allowlist is rejected. Planning creates no hourly resources and does not apply infrastructure. Backend locks can write/delete transient lock objects in the existing bucket. Keep plans, backend inputs and connection details ignored and private.

For manual plan proof, first change to the project directory, clear the terminal, and run `make foundation-plan-review`. Select only the sanitized output with Shift–Command–4: source revision, checksum, planning/review times, region, create/update/delete counts, account/state/operator checks, disabled ordinary addons and apply_performed=false. Save it as `evidence/aws-foundations/screenshots/foundation-plan-review.png`. Do not include shell history, full workspace paths, account identifiers, IP addresses, ARN or raw Terraform output. A reopened summary identifies the original planning event; it does not renew validity.

Strict networking needs [system policy bootstrap](../deploy/aws/README.md) before enabling DNS/storage through a fresh reviewed plan. The installed policy set now has four exact rules, including a separate storage-node DNS/API allowance. Subsequent capture checkpoints record the real results below. The skipped budget-recipient recapture remains skipped.

Foundation apply accepts only an explicit current saved-plan checksum. Follow [the foundation command and recovery guide](../infra/foundation/README.md). It preserves exact private state versions and reports partial failure without automatic rollback. `make foundation-apply-review` prints the sanitized recorded initial result. `make foundation-status` is for the initial profile with ordinary addons disabled; use `make system-addons-status` for the currently enabled five-addon profile. Both use only the dedicated `idp-aws` context.

The initial successful apply/readiness captures are already reviewed and recorded in [capture metadata](../evidence/aws-foundations/foundation-deployment-captures.json). They preserve the initial configuration; do not replace them with a different configuration's observation. New addon/runtime captures use the distinct names below. Exclude shell history, full workspace paths, account IDs, ARN, personal IPs and credentials.

The October 14 live run completed in 791.984 seconds from saved-plan execution start to process completion. Fifty tracked resources and five retained state versions were observed. A second private recovery copy was preserved outside the checkout and temporary directories. `make foundation-status` observed one Ready worker with 1930m CPU, 7276460Ki memory and 110 configured pod slots. The latter is a scheduling limit, not proof that 110 application workloads fit.

`.venv/bin/python scripts/cloud_foundation_inventory.py` reads actual EC2, EKS, IAM and network dependencies. The inventory observes one worker/root disk/Auto Scaling group/instance profile, four interfaces, four security groups, one NAT/allocation and four foundation roles. Three newly observed AWS service-linked roles need ownership review at teardown; other workloads can share those roles. The verified root disk is encrypted 30 GB gp3 and deleted with its worker. Metadata requires tokens with hop limit one; the separate runtime experiment observes an ordinary pod's blocked metadata HTTP request, without isolating hop-limit enforcement or proving all credential boundaries.

The currently deployed fixed profile estimates **$6.0992 per 24 hours**, before traffic, logging and other usage: EKS, one worker, one NAT, one public IPv4 and 30 GB gp3 using the recorded 30-day storage conversion. The fuller proposed demonstration remains $7.8312/day. Neither figure is measured spending or a cap. The foundation continues charging while retained; scaling the worker alone does not remove the control plane or NAT.

## Verified addon and runtime results

The initial EBS addon creation failed on a duplicate AWS_REGION value. Its first replacement then timed out because the node plugin lacked a permitted metadata/API path. The final correction uses Kubernetes node metadata, disables IMDS in that plugin and installs a separate DNS/API policy. It replaced only the confirmed failed EBS addon; the fresh selected plan left the other 51 resources unchanged. Successful execution took 45.933 seconds. All five addons and all six system pods subsequently became ready. [Failure and recovery records](../evidence/aws-foundations/README.md) preserve each attempt and its state backup.

The runtime experiment passed nine checks, including actual permitted/blocked traffic and encrypted claim content surviving pod replacement. The initial probe attempt was also preserved: its invalid privilege fixture did not prove admission, and Docker Hub's layer redirect hit the narrow S3 endpoint restriction. The corrected attempt used a temporary regional ECR mirror of the same image digest without broadening that restriction. Test namespace, storage class, AWS disk and ECR repository are removed. This is not the complete service lifecycle or backup restoration.

For new manual captures, open Terminal in this project directory, clear the screen with Command–K, and run one summary at a time. Use Shift–Command–4 to select only the sanitized output. Save under `evidence/aws-foundations/screenshots/`:

| Command | Include | Filename |
| --- | --- | --- |
| `make system-network-review` | Source/time, four policies, exact content/context checks; installation alone is not traffic proof | `system-network.png` |
| `make system-addons-status` | Observation time, ACTIVE addons, one Ready worker, ready system pods and checks | `system-addons-ready.png` |
| `make cloud-runtime-review` | Recorded source/time, nine passing checks, measurements and cleanup limits | `runtime-checks.png` |

The runtime review reopens the recorded experiment; its fixtures are already removed. Inspect new image pixels and match them to the reports before publishing. Keep independent learner exercises, scoped runner denials, requested/actual platform capacity, the database-free AWS create/release/delete demonstration, narrated video, billed-cost observations and final inventory-based teardown on the remaining checklist.

The owner supplied `system-addons-ready.png` and `runtime-checks.png`. Both have now been visually reviewed against source b4def6c and their exact report timestamps/results, with original pixels preserved and [capture metadata](../evidence/aws-foundations/runtime-captures.json) recorded. These two captures need no repeat. The separate network-installation image is optional; exact installation/readback is already recorded in JSON.

## Controlled Terraform execution

The later [runner identity](RUNNER_PERMISSIONS.md) and [selected-plan Job](TERRAFORM_JOBS.md) experiments verify scoped AWS authority and restricted delegated execution separately. The Job experiment passed 30 checks including real repository creation/deletion, altered-plan rejection, original-Job adoption after a lost response, observer timeout without writer deletion, private state backups and exact owned cleanup. Its image repository was also removed. The shared foundation remains running.

For the new manual proof, clear Terminal, run `make terraform-job-review`, and capture the sanitized source/fixture/times, 30/30 results, measurements and limits with Shift–Command–4. Save the unchanged original under `evidence/aws-foundations/screenshots/terraform-jobs.png`. The original capture is now visually reviewed and published unchanged with exact report bindings. Earlier reviewed captures need no repeat. Workflow integration, permanent identities, partial-apply repair, database-free endpoint/release/deletion, final video, actual billing and teardown remain required.


## Operator identity and failed-apply recovery

The [identity root](../infra/runner-identity/README.md) now owns four exact service identity resources in separate operator-only state. The [isolated recovery root](../infra/experiments/repository-recovery/README.md) verifies a real apply-time postcondition failure, actual repository/state retention, a reviewed zero-mutation repair, and actual repository removal. Source 9579a69 passed twenty AWS checks. A later read-only audit verifies no current lock and actual identity/repository absence. Empty identity/recovery state histories retain two/three versions with private exact copies; they are intentionally retained for final owned teardown.

For the new manual capture, clear Terminal with Command–K and run `make operator-recovery-review`. Include source/service/times, 20/20, verification groups, timings and limitations. Use Shift–Command–4 and save the original to `evidence/aws-foundations/screenshots/operator-recovery.png`. The supplied original is now visually reviewed and published unchanged with exact report binding; no repeat is needed. The reviewed `terraform-jobs.png` image needs no repeat. Shared infrastructure continues charging; workflow/CI/GitOps, interrupted writers, the full database-free service lifecycle, final video and billed-cost/teardown proof remain required.


## Catalog-to-AWS integration

[The cloud workflow guide](CLOUD_WORKFLOWS.md) describes the separate worker, migration, exact request binding, isolated verification commands and reconciliation limits. The October 15 experiment passed 18 live checks, including a worker kill after Job creation and recovery of that same Job. Repository provisioning leaves application health unknown and the operation waiting for deployment. A separate read-only cleanup audit passed 13 checks. Empty service and identity state histories each retain two versions with private copies; temporary repositories, identities, admission objects, namespace, local containers and isolated catalog are removed.

For the next manual image, clear Terminal with Command–K, run `make cloud-workflow-review`, and use Shift–Command–4 to include source/worker source, fixture/request/service IDs, original times, 18/18, 6/6 isolation, timings and limits. Save the original to `evidence/aws-foundations/screenshots/cloud-workflow-review.png`. This reopens the completed experiment, not another AWS run. The supplied original has now been visually reviewed, bound to the exact report/renderer and published unchanged; no repeat is needed. CI publishing, AWS GitOps, a verified endpoint, release and developer deletion are the next priority; optional database/portal work waits.

## Development telemetry

[The development profile](CLOUDWATCH_COSTS.md) disables optional EKS control-plane log export to reduce continuous telemetry overhead. The logging-only update completed and matches Terraform source. The original log group keeps seven-day retention; future control-plane audit and diagnostic history has a collection gap. No general Terraform apply or project teardown ran.
