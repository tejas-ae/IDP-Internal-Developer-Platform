# Infrastructure Ownership

Bootstrap owns initial state storage and operator access. Foundation owns shared networking, EKS, and platform dependencies. Each service owns a separate Terraform root and state identified by a stable service ID.

A service deletion workflow must never destroy shared foundation or bootstrap resources. Cloud provisioning starts after the local workflow and deployment path are verified.
