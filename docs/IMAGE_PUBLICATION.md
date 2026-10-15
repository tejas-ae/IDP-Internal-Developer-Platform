# Restricted image publication

The publisher separates GitHub authentication from AWS authority. The shared GitHub OIDC provider names the issuer and STS audience; it grants no repository access by itself. Each service publisher has its own role, attached boundary and inline policy in operator-only Terraform state. The role trusts the repository's actual immutable main-branch subject.

## Follow a publication

1. The operator prepares a current service/operation/generation and its immutable ECR repository. The publication verification fixture uses an isolated real catalog request and operator-created repositories; it does not yet run the complete Temporal/GitOps lifecycle.
2. `.github/workflows/publish.yml` receives the exact IDs through environment variables. The script rejects malformed identifiers and derives the repository/tag itself. It verifies GitHub's signature and exact repository/ref/workflow/source/run identity.
3. On main, an already successful `Verify platform` run must exist for the same full source SHA. A documentation-only head may need a manual verification run because normal documentation pushes are filtered. A green run for an earlier SHA is insufficient.
4. The runner builds the maintained two-file application context, tests that same image in a restricted container, and removes the smoke container before requesting AWS credentials.
5. The job sends its GitHub token in the body of a TLS request to the regional STS API and requests a 15-minute AWS session. No permanent AWS access key or Terraform-state access is provided. The actual AWS principal is checked against the selected role; a hash of its principal ID also binds the operator's observed role incarnation.
6. The publisher verifies its own repository and ownership tags, tests required permission denials, logs into ECR using a temporary private Docker configuration, then pushes the tested image under an immutable source/run/attempt tag.
7. ECR returns the manifest. Its bytes must hash to the recorded registry digest, and its configuration digest must match the image that was tested. The receipt binds service, operation, generation, source, run and attempt. Temporary Docker login material and local tags are removed.
8. The operator verifies the actual GitHub run/source and artifact archive digest, then independently reads ECR and validates the candidate against a locked current catalog row. The initial fixture establishes candidate verification. [Persistent selected-build admission and one pending deployment handoff](BUILD_RESULTS.md) now have separate actual evidence; desired Git publication remains further integration work. It does not mark an application healthy.

## Authority map

| Component | Scope |
| --- | --- |
| Shared provider | `https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`; retained project identity configuration |
| Publisher trust | Exact immutable owner/repository subject on main; actual foreign-branch and wrong-audience requests must be denied |
| Registry login | `ecr:GetAuthorizationToken` uses `Resource: *` because AWS requires it; that token does not grant access to every repository |
| Image operations | Explicit upload/read actions on one `us-east-1` service repository; boundary explicitly denies those actions on other repositories |
| Other AWS authority | Boundary denies all actions outside the selected publisher list; no IAM, service-state or deletion grants |
| Deployment | Publication produces a candidate digest; GitOps and endpoint verification must establish application delivery |

[Required ECR push permissions](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html) explain the global login exception and repository-scoped uploads. [AWS OIDC providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html) and [GitHub AWS trust](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) describe the authentication boundary. Additional GitHub claims are validated by the application; AWS trust here uses supported audience/subject conditions.

## Operator controls and state

`infra/github-oidc` owns only a newly created project provider in `operator/oidc/terraform.tfstate`. A compatible pre-existing provider is reused without adoption or modification. Unknown/incompatible resources block preparation. The operator helper intentionally does not offer shared-provider deletion; final project teardown requires explicit owner approval and a separate concrete removal plan.

`infra/publisher-identity` owns exactly the boundary, role born with that boundary and inline `ImagePublication` policy. Its separate backend is `operator/publisher/services/<uuid>/terraform.tfstate`. The publisher cannot access that state or the service's state. The operator helper retains actor/principal/source/private-input/backend/plan-byte/age bindings and before/after exact state backups. Updates/replacements remain disallowed by this initial profile.

The ordinary service repository root remains unchanged. The operator's new `service` profile uses its exact `services/<uuid>/terraform.tfstate` backend for this isolated fixture. It does not expand runner or publisher permissions. Deleting publisher identity requires consumers/repository gone and service state reconciled; unknown Terraform writers retain their process journals and block new applies.

The fixture refuses existing publication secrets rather than overwriting them. It records each newly installed secret's update time and refuses cleanup if another writer changed it. A temporary denial branch is removed with an exact commit lease. These are disposable verification resources, separate from the retained working project.

## Run and recover

Commit reviewed inputs and wait for their hosted verification to pass, then run `make publisher-check`. It requires the existing private operator configuration, local PostgreSQL and shared AWS foundation. It records its journal before work and refuses another incomplete fixture. It may create the shared provider if absent, two disposable repositories, one publisher identity, three temporary GitHub secrets and one temporary denial branch. It runs foreign-ref denial and real main-branch publication separately, preserves the exact archives privately, then removes only owned disposable resources.

The tests include real denied IAM administration, service-state metadata read, other-repository read/upload and deletion of a deliberately nonexistent image digest. The deletion probe cannot remove a real image even if a permission is accidentally too broad. Wrong-audience and foreign-ref failures are AWS responses, distinct from locally simulated policy decisions. No private AWS identifiers, raw errors, JWT, session credentials or registry password belong in public reports.

A failed/unknown dispatch is not authorization to dispatch again. A timed-out observer leaves the original run and fixture journal for reconciliation. First establish that every original publication run completed; inspect its artifact and actual repository images. The shared state lock belongs to Terraform, and neither failed publication nor a missing browser response justifies deleting it. No general product reconciliation command is implemented yet.

Cleanup removes new secrets only after all publication runs stop. It verifies repository ownership and the one exact known digest/tag, removes that image as the operator, then uses fresh selected repository/identity delete plans. `force_delete` stays false; the publisher receives no cleanup rights. Empty versioned state and private backups remain. Shared OIDC/EKS/network/backend resources remain; final project removal still needs explicit approval.

## Preserved early failures

The first attempt stopped at policy readback: AWS represented the single trust action as a string while the expected Terraform document used a one-item list. Source `9446711` compares equivalent action/resource forms without relaxing principals, conditions or permission values. Its failed report and exact fixture cleanup remain separate.

The next hosted branch run verified its signed identity but did not establish the required AWS denial. The original receipt omitted the unexpected CLI error code. A local invalid-token reproduction observed CLI `ParamValidation` when JSON was read from standard input; the same hosted cause is an inference. Source `f65a803` uses a direct regional TLS POST, validates STS response structure and short expiration, and retains sanitized service error codes. The local invalid token then reached STS and received `InvalidIdentityToken`. That diagnostic establishes transport, not trusted role assumption. Fresh signed-token runs establish the actual boundary separately.

[STS web identity API](https://docs.aws.amazon.com/STS/latest/APIReference/API_AssumeRoleWithWebIdentity.html) documents the credential-free exchange and requested session duration; [IAM action syntax](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_action.html) documents scalar/list policy forms.

## Capture the recorded result

After live verification finishes, open Terminal in the project directory, clear Terminal with Command–K and run `make publisher-review`. Keep source/fixture/service/operation IDs, original times, run IDs, digest, check count and limitations visible. Use Shift–Command–4 and save the unchanged original as `evidence/continuous-delivery/screenshots/publisher-checks.png`. This command reopens a completed experiment; it does not create another cloud run. Review original pixels and bind the report/hash before publication.
