# Infrastructure Ownership

Bootstrap owns initial state storage and operator access. Foundation owns shared networking, EKS, and platform dependencies. Each service owns a separate Terraform root and state identified by a stable service ID.

A service deletion workflow must never destroy shared foundation or bootstrap resources. Cloud provisioning starts after the local workflow and deployment path are verified.

[Bootstrap](bootstrap/README.md) has created protected storage. [State access](modules/state-access/README.md) passed real S3 locking and denial experiments using temporary scoped sessions. Permanent IAM roles/boundaries and foundation deployment remain pending. Follow [AWS setup](../docs/AWS_SETUP.md).

[Foundation configuration](foundation/README.md) now prepares two-zone public/private routing, one NAT, the S3 gateway endpoint, and separate EKS cluster/node service roles. It is not applied; cluster resources and bounded workload identities remain pending.
