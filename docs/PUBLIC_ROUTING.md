# Public application routing

Terraform owns the public load balancer and its network access. A restricted Kubernetes controller keeps the target group pointed at the current application Pod. A Pod replacement changes its address; a fixed address in Terraform would become stale.

The first route serves the generated sample application's health and version endpoints over HTTP at an AWS-generated hostname. Do not send credentials or confidential data. A custom domain is unnecessary for this experiment. TLS, platform API access, identity administration and Argo administration are outside this route.

## Ownership and permissions

`infra/routing-controller` holds six retained resources: an IAM boundary, role, inline policy, one EKS Pod Identity association, and two TCP 9443 webhook rules between the selected control plane and worker security groups. Shared deletion is blocked. Final shared removal requires explicit owner approval.

The registrar can read regional routing metadata and register or remove IP targets only in `idp-public-*` target groups tagged `Project=idp`, `ManagedBy=terraform`, `Cluster=idp-development`. Its boundary denies other AWS authority. It cannot create a load balancer, change security groups or access Terraform state. The node role still pulls images; application Pods receive neither this identity nor an API token.

The registrar runs in `idp-routing`, watching `idp-apps`. Its Kubernetes permissions allow reading workload discovery, updating TargetGroupBindings and status, and writing its exact leader lease and events. It cannot read Secrets or change application Services, Pods or RBAC. Only its own TargetGroupBinding validation webhook is registered. The operator creates the TLS Secret; the process reads the mounted files. The certificate lasts 90 days and needs reviewed rotation before expiry.

`infra/routing` holds eight disposable resources per service: frontend security group, public TCP 80 ingress, frontend-to-node TCP 8080 egress, matching node ingress, ALB, two IP target groups, and HTTP listener. One target group is the real route. The other deliberately has the wrong Cluster tag for a negative permission test. Terraform and the reviewed source are the operator's authority; this is not yet a developer-facing routing workflow.

NetworkPolicy permits application TCP 8080 only from the two selected ALB subnets. The registrar can reach DNS, the Kubernetes API, the EKS Pod Identity agent and public AWS HTTPS endpoints. Its webhook accepts TCP 9443 only from observed control-plane interfaces. Interface replacement requires a fresh selection and policy review. AWS instance metadata remains outside the permitted traffic.

## Prepare and review

From the project directory:

```sh
make routing-prepare
.venv/bin/python scripts/operator_terraform.py plan --profile routing-controller
```

Preparation reads the retained cluster and exact foundation backend. It writes selected network identifiers privately. Planning checks the exact resource set, trust, boundary, ports, tags and references, and rejects existing untracked resources. Review the saved plan checksum and six create/no-op actions. Apply that exact checksum:

```sh
.venv/bin/python scripts/operator_terraform.py apply --profile routing-controller --checksum <reviewed-plan-sha256>
make routing-install
make routing-install-review
```

Do not substitute a new plan after approval or remove a stuck state lock. An interrupted writer must be reconciled first. Operator state has versioned storage and verified private recovery copies. Installation requires committed source and the exact pinned upstream manifest and image digest in `deploy/aws/routing-lock.json`.

## Evidence and limits

Installation proves only the retained controller and permissions. A separate actual experiment must establish registered healthy targets, an external HTTP response with the exact service/generation/baked source, denial on the wrong-tag group, Pod replacement, target withdrawal and owned fixture cleanup. Do not infer public availability from a Ready Deployment or a successful Terraform apply.

Capture evidence only after the actual report is complete. Clear Terminal, run the supplied review target, use Shift–Command–4 on the output, and save the original at the requested evidence path. Do not include AWS console account details, credentials, raw controller errors or signed image URLs. Raw diagnostics stay under `.local/`.

An ALB adds hourly, capacity-unit, public IPv4 and possible data charges. AWS bills a partial ALB hour as a full hour. Short experiments still have a cost. Credits offset eligible billing; they do not stop resources. The $8/day threshold is a review threshold, not a hard spending cap. The shared registrar uses the existing worker's capacity. Disposable routing cleanup does not authorize final shared teardown.

References: [TargetGroupBinding](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/targetgroupbinding/targetgroupbinding/), [controller configuration](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/deploy/configurations/), [ELB IAM actions and resource conditions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_elbv2.html), [load balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/).
