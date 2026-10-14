# Shared Network and Cluster Identities

This root prepares the network and EKS cluster/node roles. It has not been applied. The EKS control plane, node group, addon identities, access entries, workload isolation, flow logging, and service runner are subsequent work. Do not apply an isolated NAT gateway while cloud integration is still being prepared.

## Layout

The default network is `10.42.0.0/16`, split into two public `/24` subnets and two private `/24` subnets. Physical zone IDs `use1-az1` and `use1-az2` avoid account-specific zone-name mappings. EKS currently disallows `use1-az3`; validation also requires both chosen zones to be available.

Public subnet routes use the internet gateway. Private default routes use one NAT gateway in the first public subnet. Subnets do not automatically assign public addresses. Both private route tables use an S3 gateway endpoint for the existing state bucket and regional private ECR layers. Its resource filter restricts endpoint requests; identity/bucket policies still decide whether a caller may access an object. It does not grant state ownership access.

One NAT gateway lowers recurring cost but creates a shared failure point. Traffic from the other zone can incur cross-zone transfer costs. One future worker cannot provide availability-zone recovery or continuous availability during replacement. These are demonstration tradeoffs, not production guarantees.

The default security group has no ingress or egress. Future nodes, control plane, and load balancer need dedicated security groups. Private routing alone does not enforce application isolation, metadata restrictions, or Kubernetes NetworkPolicy.

## Identities

The cluster role trusts `eks.amazonaws.com` and receives AmazonEKSClusterPolicy. The separate node role trusts `ec2.amazonaws.com` and receives AmazonEKSWorkerNodePolicy plus AmazonEC2ContainerRegistryPullOnly. No CNI policy, state access, administrator grant, or image-push policy is attached to the node in this configuration. AWS managed policies can change; inspect their effective documents before cloud execution.

The CNI, storage controller, load-balancer controller, CI publisher, and service runner need separate identities. Trust, boundaries, PassRole restrictions, credential isolation, and actual denied-request tests are not established by these two service roles.

## State and checks

Use the exact private `foundation_backend` output from the existing bootstrap state for initialization, including its account guard, key, workspace-discovery prefix, encryption, and lockfile setting. Keep that backend file, private variables, plans, and state outside Git. Use the default workspace only. Service runners must never read this foundation state; distribute a validated allowlist of non-sensitive outputs instead.

`make terraform-check` validates this root with a mock provider and no real AWS credentials. It checks routing, subnet discovery, exact node policies, endpoint filtering, and invalid/unavailable zones. It creates no cloud resources. `make cloud-preflight` makes authenticated read-only calls for the proposed defaults, compatible versions, regional overlap, selected instance offerings, and sampled quotas. Neither command authorizes apply, reserves capacity, or proves pod/network/IAM behavior.

Alert configuration and the legacy-active recipient are verified. Before apply, add the cluster configuration and bounded identities, refresh prerequisites/prices, check name collisions and node capacity, and inspect an exact saved plan. Foundation teardown later removes service workloads/controllers and retained volumes first, then nodes, cluster, and network. Preserve state-storage/operator access until inventories and cleanup finish. ExpiresAt tags are review reminders rather than automatic deletion.

## References

- [EKS VPC and subnet requirements](https://docs.aws.amazon.com/eks/latest/userguide/network-reqs.html)
- [Node role and separate CNI permissions](https://docs.aws.amazon.com/eks/latest/userguide/create-node-role.html)
- [S3 gateway endpoints](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints-s3.html)
- [ECR endpoint policy and S3 layer bucket](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html)
- [Project cost assumptions and operator steps](../../docs/AWS_SETUP.md)
