# Service Runner Permissions

This module renders an operator-managed identity contract for one canonical service UUID. It creates no AWS resources. The runner namespace, service account, state key and repository name derive from that same UUID.

The access document grants the selected state/lock operations and creation/read/deletion of one tagged ECR repository. The separate permissions-boundary document caps those grants and explicitly denies other state objects/repositories, state/history deletion, IAM administration, role assumption and shared infrastructure operations. A boundary does not grant permissions itself. The runner has no image-publishing grant; CI needs its own identity.

The trust document permits EKS Pod Identity only with the exact cluster ARN, namespace and `terraform` service-account request tags. The operator must attach the boundary, attach the access policy, create the association and protect service-account/Job creation. Rendering these documents does none of those actions.

Run the local contract cases with `terraform test` from this directory. The AWS experiment is documented in [runner permissions](../../../docs/RUNNER_PERMISSIONS.md). Its temporary extra identity grants target harmless fixtures so the real boundary can be tested. It is a permission probe, not an admitted Terraform execution path.

References: [Pod Identity trust conditions](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-role.html), [permissions-boundary evaluation](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html), [ECR action/resource conditions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecr.html).
