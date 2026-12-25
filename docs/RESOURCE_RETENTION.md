# Retain working resources and verify cleanup candidates

This audit describes the demonstration environment on November 20, 2026. That environment was torn down on November 29, 2026, so the resources listed below no longer exist. The rules for proving that a resource is safe to remove still apply.

The owner permits deletion only when a resource is no longer needed and removal cannot affect the working project. Age, an expired tag, a Failed Pod or an empty repository is not sufficient proof. Preserve recovery inputs, original ownership references, state/backup evidence and shared runtime dependencies. This cleanup permission does not authorize a live writer retry, a service-removal acceptance test or shared teardown.

## Observed inventory

The November 20, 2026 UTC read-only audit verifies both configured project-account identities and the current us-east-1 inventory. The current account has one Auto Scaling-managed instance, one EKS cluster, one NAT gateway, one load balancer, one attached volume, three associated addresses, two target groups, four repositories and one bucket. Five route tables and sixteen retained local state files are compared. There are no unattached volumes, unassociated addresses, unrouted NAT gateways or standalone project instances in this observation.

One target group is not currently bound to a load balancer. Both target groups still belong to the selected service and are covered by its retained ownership/removal preparation, so the unbound group stays. Repository presence or image age alone does not establish safe deletion; all four repositories stay while their live, test and recovery dependencies remain relevant or unproven.

The historical account has zero EKS clusters, non-terminated EC2 instances, load balancers, NAT gateways and EBS volumes in the checked region. This does not claim that the entire account or all regions are empty. Historical artifacts and unrelated resources are not deleted by this audit.

**No safe cost-saving deletion candidate is established. No resource is removed and no savings are claimed.** Current billing is read; grant/balance details and raw account/resource identifiers remain private. [Sanitized inventory and decision evidence](../evidence/aws-rebuild/retention/unused-resource-audit.json).

## Cleanup decision

For a future candidate, verify the exact account/region, explicit project ownership, absence of live attachments/workloads/routes, active and retained state references, recovery/evidence dependencies and any pending lifecycle action. Record the specific proposed deletion and its conditional identity checks before executing within the owner's permission. Unknown ownership or an incomplete read means retain and review. Never delete a managed live resource simply to reduce the baseline while the owner requires the project to remain working.

[Completion boundaries](COMPLETION.md), [account migration/retention](ACCOUNT_MIGRATION.md#cost-and-retention).
