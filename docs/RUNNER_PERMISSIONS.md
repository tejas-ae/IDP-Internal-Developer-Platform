# Runner Permissions and Live Identity Experiment

The first database-free service needs one image repository and its own Terraform state/lock. Its provisioner needs no IAM administration, PassRole, EC2/EKS mutation, secrets access or image uploads. The operator owns identity creation; a future trusted CI identity owns publication. Optional database permissions require a separate reviewed change.

## Contract and experiment

[The runner-access module](../infra/modules/runner-access/README.md) renders exact trust, access and boundary documents. Access grants useful operations; the boundary caps them. Its explicit denials prevent a resource-policy or extra identity grant from silently opening the selected cross-owner paths. This is an AWS boundary; protecting Kubernetes Job creation is a separate requirement.

The experiment creates a unique tagged temporary boundary/role, a namespace/service account and an EKS Pod Identity association. A digest-pinned official AWS CLI 2.34.45 image is mirrored through temporary regional ECR. The restricted ordinary-network Job obtains credentials through Pod Identity. Its default Kubernetes API token is absent; the separately projected Pod Identity token is present. No static AWS keys are mounted.

The Job writes/reads an owned state marker, exercises its lock and workspace-discovery prefix, creates/reads/deletes its correctly tagged repository, and attempts cross-service/shared-state reads, state deletion, broad listing, incorrect ownership, repository escape, tag removal, image upload, IAM administration and node-role assumption. Denials must be authorization errors; missing resources, invalid requests and connectivity failures do not count.

The operator also attaches temporary extra read grants for a harmless other-service marker, the temporary image repository and the test role. If those requests remain denied, the boundary is actively limiting an identity policy that otherwise allows them. IAM simulation separately evaluates escalation actions including PassRole; simulation is not an actual downstream service request. A failed node-role assumption also encounters that role's trust policy, so it does not independently isolate a single denial mechanism.

## Commands and recovery

Commit the reviewed source before collecting evidence, then use:

    .venv/bin/python scripts/cloud_probe_image.py prepare --purpose runner
    make runner-identity-check
    .venv/bin/python scripts/cloud_probe_image.py cleanup --purpose runner
    make runner-identity-review

The helper binds the operator/account/address and dedicated `idp-aws` context to the selected foundation. Before use, it verifies fresh fixture state keys have no existing versions. A private recovery journal records exact identity, namespace, repository and state targets before changes. Cleanup stops on changed ownership and verifies marker bodies before deleting exact versions. It removes the namespace/pods before IAM authority, then removes the role/association/boundary and owned state versions. Raw API responses and logs remain private.

Association creation is eventually consistent. The first real attempt started before admission injected credential configuration and stopped without proving the intended access checks. Its report and private diagnostics were preserved, and its fixtures removed. Setup now polls server dry-run pod admission for both Pod Identity environment entries before creating the actual Job. The running Job still verifies its exact role. The bounded setup observation fails closed; no default Kubernetes token or node credentials are enabled. [AWS documents the propagation delay](https://docs.aws.amazon.com/eks/latest/APIReference/API_CreatePodIdentityAssociation.html).

The second attempt verified the intended role and reached state read/write, then stopped because the official CLI image does not include `cmp`. The marker comparison now uses the shell's string comparison and the available `cat` command. Its failed receipt and successful fixture cleanup are preserved separately; reaching identity alone is not counted as a complete permission test.

If a process stops before cleanup, inspect the private journal and original processes first. Reopen the report; recover its exact targets with `.venv/bin/python scripts/cloud_runner_identity_check.py cleanup`. Repeated cleanup accepts already absent targets. Never delete unrelated state or replace an active writer. Preserve a failed report before another experiment overwrites its destination.

The permission probe has a short deadline and no retry. That is suitable for these bounded fixtures. A Terraform apply Job must instead preserve writer ownership, state locks, exact plan approval and recovery/adoption behavior; an observer timeout must not trigger a competing apply or automatic Job deletion. These execution controls and delegated admission are still required before this identity becomes the platform runner.

## Manual evidence

After the actual experiment and cleanup, open Terminal in the project directory, clear with Command–K and run `make runner-identity-review`. Use Shift–Command–4 to select the sanitized source/fixture/times, passing-check count, verification groups, simulation results and limitations. Save `evidence/aws-foundations/screenshots/runner-identity.png`. The image reopens recorded evidence; it does not imply fixture roles or pods still exist. Keep account numbers, ARN, public IP, credentials, raw errors and full workspace paths outside the selection. Images remain pending until original pixels are inspected.

Official references: [Pod Identity's trust and session tags](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-role.html), [boundary evaluation and resource-policy limits](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html), [ECR supported conditions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecr.html), [official CLI containers](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-docker.html).

## Recorded outcome

Source 4c13889 passed all 25 expected report checks, including 22 in-pod outcomes. The five simulation actions were all explicitly denied by the boundary. Extra fixture-only identity allows did not open cross-owner reads. Injection observation took 4.074 seconds; Job observation took 62.960 seconds, excluding setup and cleanup. Manual effort/baseline remain unknown. Both earlier failures and their cleanup results remain separately recorded in [the evidence](../evidence/aws-foundations/README.md).

The temporary identity, association, namespace resources, repository and exact state versions/delete markers are removed. The regional probe-image repository and local private tag were also removed. The shared foundation remains running. Permanent identity provisioning, delegated admission, exact-plan execution, Job adoption/cancellation and full service create/release/delete remain subsequent work. The owner's first failed-attempt and later successful 25/25 screenshots were both visually reviewed and published unchanged with [exact report bindings](../evidence/aws-foundations/runner-captures.json). They need no repeat.

The later [selected-plan Job experiment](TERRAFORM_JOBS.md) advances delegated admission, exact-plan execution and existing-Job adoption with real EKS results. The paragraph above describes the earlier permission-only checkpoint. Permanent identity provisioning, deliberate interrupted/partial-apply recovery and the full application lifecycle remain open.
