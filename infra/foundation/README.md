# Shared Network and Cluster Identities

This root prepares the network, EKS control plane, private worker, operator access and separate system addon identities. It has not been applied. Workload isolation, flow logging, restricted service runners and platform hosting still need implementation or live verification. Review the complete initial plan before starting hourly resources.

## Layout

The default network is `10.42.0.0/16`, split into two public `/24` subnets and two private `/24` subnets. Physical zone IDs `use1-az1` and `use1-az2` avoid account-specific zone-name mappings. EKS currently disallows `use1-az3`; validation also requires both chosen zones to be available.

Public subnet routes use the internet gateway. Private default routes use one NAT gateway in the first public subnet. Subnets do not automatically assign public addresses. Both private route tables use an S3 gateway endpoint for the existing state bucket and regional private ECR layers. Its resource filter restricts endpoint requests; identity/bucket policies still decide whether a caller may access an object. It does not grant state ownership access.

One NAT gateway lowers recurring cost but creates a shared failure point. Traffic from the other zone can incur cross-zone transfer costs. One future worker cannot provide availability-zone recovery or continuous availability during replacement. These are demonstration tradeoffs, not production guarantees.

The default security group has no ingress or egress. Future nodes, control plane, and load balancer need dedicated security groups. Private routing alone does not enforce application isolation, metadata restrictions, or Kubernetes NetworkPolicy.

## Identities

The cluster role trusts `eks.amazonaws.com` and receives AmazonEKSClusterPolicy. The separate node role trusts `ec2.amazonaws.com` and receives AmazonEKSWorkerNodePolicy plus AmazonEC2ContainerRegistryPullOnly. No CNI policy, state access, administrator grant, or image-push policy is attached to the node in this configuration. AWS managed policies can change; inspect their effective documents before cloud execution.

The prepared CNI and EBS CSI roles use Pod Identity. Their trust requires exact cluster ARN, kube-system namespace and addon service account session tags. They receive the policies recommended by the pinned addon configuration API; those managed policies are broader than service-owner permissions and can change. Node, CNI, storage, load-balancer controller, CI publisher, service runner and application identities must remain separate. Restricted runner boundaries/PassRole/admission and actual denied-request tests remain open.

## State and checks

Use the exact private `foundation_backend` output from the existing bootstrap state for initialization, including its account guard, key, workspace-discovery prefix, encryption, and lockfile setting. Keep that backend file, private variables, plans, and state outside Git. Use the default workspace only. Service runners must never read this foundation state; distribute a validated allowlist of non-sensitive outputs instead.

`make terraform-check` validates this root with a mock provider and no real AWS credentials. It checks routing, subnet discovery, exact node policies, endpoint filtering, and invalid/unavailable zones. It creates no cloud resources. `make cloud-preflight` makes authenticated read-only calls for the proposed defaults, compatible versions, regional overlap, selected instance offerings, and sampled quotas. Neither command authorizes apply, reserves capacity, or proves pod/network/IAM behavior.

Alert configuration and the legacy-active recipient are verified. Before apply, refresh prerequisites/prices, check name collisions and node capacity assumptions, and inspect an exact saved plan. Foundation teardown later removes service workloads/controllers and retained volumes first, then nodes, cluster, and network. Preserve state-storage/operator access until inventories and cleanup finish. ExpiresAt tags are review reminders rather than automatic deletion.

## References

- [EKS VPC and subnet requirements](https://docs.aws.amazon.com/eks/latest/userguide/network-reqs.html)
- [Node role and separate CNI permissions](https://docs.aws.amazon.com/eks/latest/userguide/create-node-role.html)
- [S3 gateway endpoints](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints-s3.html)
- [ECR endpoint policy and S3 layer bucket](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html)
- [Project cost assumptions and operator steps](../../docs/AWS_INSTALL.md)

## Cluster access and compute

The cluster uses API access entries with implicit creator administration disabled. One private operator IAM user/role receives explicit administration of this cluster. Public API access requires the current operator's exact IPv4 /32; private API access is also enabled. Account IDs, ARN, address and connection outputs remain private. A network change requires refreshed inputs and another review, not a broad CIDR fallback.

The profile uses standard-support Kubernetes 1.36, one On-Demand m7i.large AL2023 worker in the first private zone and pinned addon/AMI versions. Control-plane log export is disabled for this learning environment to limit CloudWatch ingestion; the existing log group keeps its seven-day retention. This leaves a gap in future control-plane audit and diagnostic history. Enable only the needed log types for a bounded troubleshooting window, then disable export again. Local structured logs and saved project evidence remain separate; they do not replace cluster audit logs. The launch template enforces IMDSv2, hop limit one, hidden metadata tags and an encrypted 30 GB gp3 root disk deleted with the instance. Host-network/privileged workloads can still reach node credentials; restrict them and prove ordinary-pod denials on AWS.

The owned node group has no internet ingress or SSH. Security groups permit control-plane HTTPS/kubelet connections, node/pod traffic, VPC DNS and outbound HTTPS. EKS also owns a managed cluster security group; this root does not remove its service-managed rules. Controller-specific rules still need validation. Minimal node updates terminate before replacement and can cause downtime. One node and one DNS/storage replica are demonstration settings, not high availability.

## Strict networking bootstrap

The initial plan enables strict VPC CNI policies and installs the host-network Pod Identity/CNI/proxy agents. CoreDNS and EBS CSI remain disabled. Install and inspect the [prepared system policies](../../deploy/aws/README.md), then review a separate plan enabling system_addons_enabled. This avoids waiting for ordinary addons whose traffic is denied before their policies exist. The boolean alone does not prove that policies were installed or enforced.

## Operator planning commands

1. `make cloud-preflight` refreshes dated compatibility and sampled quotas.
2. `make foundation-prepare` privately records the non-root actor, exact current IPv4 allowlist, pinned versions and the existing protected backend.
3. `make foundation-plan` binds committed source, account/actor/address, exact backend, selected private inputs, fifty allowed resource addresses, unchanged/create actions and a thirty-minute review window. It checks role/cluster/template/log name collisions.
4. `make foundation-plan-review` prints only the recorded scope/checksum summary for manual review. A reopened report is historical evidence, not a renewed review window.

Apply with `.venv/bin/python scripts/cloud_foundation.py apply --plan-sha256 EXACT_REVIEWED_CHECKSUM`. It rechecks committed source, account/principal identity, exact address, backend/input digests, plan bytes and the thirty-minute window. An operator lock rejects competing preparation/planning/apply commands. The initial scope rejects system addon activation, updates, replacement and deletion.

Exact state versions, the immutable selected plan, raw logs and the apply receipt are preserved privately outside the checkout under `/private/tmp/idp-foundation-state-*`, with directory mode 0700 and file mode 0600. An absent initial state is recorded honestly. A failed or interrupted apply preserves partial state and reports recovery required; it does not roll resources back. Inspect the original operation and state before planning a repair. Never force-unlock a running operation. Copy required private recovery files to durable private storage before clearing temporary files.

`make foundation-apply-review` reopens the sanitized receipt. `make foundation-status` observes cluster/addon/node readiness through the dedicated `.local/cloud/kubeconfig`, context `idp-aws`. It does not change any other Kubernetes context. Readiness and allocatable resources are separate from DNS/storage, effective IAM boundaries and application capacity experiments.

System addon activation is a separate `--operation system-addons` selection. Install/verify the [four system policies](../../deploy/aws/README.md), prepare private addon inputs, inspect the saved two-addition plan and apply its exact checksum. All existing foundation addresses must remain unchanged. The same source/account/actor/backend/age/byte guards and state preservation apply. Initial deployment reports and their captures are preserved independently. After activation, use `make system-addons-status` for the five-addon profile; the initial status checkpoint deliberately expects ordinary addons disabled.

Additional sources: [Pod Identity trust/session tags](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-role.html), [strict networking](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html), [launch templates](https://docs.aws.amazon.com/eks/latest/userguide/launch-templates.html), and [minimal update strategy](https://docs.aws.amazon.com/eks/latest/APIReference/API_NodegroupUpdateConfig.html).
