# Build and publication plan

GitHub Actions is selected for the next build/publishing integration. This document records the intended path; Actions workflows, publisher identity and end-to-end delivery are not yet implemented or verified.

## Intended flow

1. Pull requests run checks and tests without AWS publishing authority.
2. A trusted accepted revision builds and checks the maintained application image on a standard Linux hosted runner. Pin third-party actions to reviewed full commit IDs.
3. A separate, narrowly scoped publisher role accepts GitHub OIDC credentials and permits image upload only to the selected service repository. It receives no IAM administration, Terraform state access or project-destruction permissions. Validate the exact repository/ref or environment subject and audience; inspect the actual subject format rather than assuming the repository-name-only format. GitHub documents immutable owner/repository IDs for newer repositories.
4. Record the image digest, source revision, workflow/run identity, operation and generation. Authenticate the result and reject stale or mismatched releases before updating desired deployment configuration.
5. Argo CD reconciles the approved digest. The platform verifies endpoint identity/readiness before recording application success. Actions success alone does not establish a healthy application.

[GitHub's AWS OIDC guide](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) describes the short-lived authentication and trust conditions. Store no permanent AWS access keys in repository secrets. Permission grants, trusted-result handling, failure/retry behavior and actual publication require their own verification.

## Usage and evidence

Private repositories have plan-specific included Actions minutes and storage. GitHub Free currently lists 2,000 minutes per month and 500 MB artifact storage; the account's actual remaining allowance has not been read. Keep artifact retention short, use scoped path filters/caching and inspect usage before enabling frequent builds. AWS credits do not pay GitHub charges. Included usage is not a guarantee that this project will incur no Actions charges. See [included usage](https://docs.github.com/en/billing/reference/product-usage-included) and [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions), checked October 15, 2026.

After the first actual pipeline, record the workflow/run/source, tests, build result, published digest, current-generation acceptance and subsequent GitOps/endpoint result separately. Give manual screenshot instructions before each visible checkpoint. Keep credentials and raw OIDC tokens out of logs and screenshots. A workflow file or a successful build alone does not prove deployment.

## Retain the working environment

Keep the project running after the demonstration for additional feature work. Final project teardown requires explicit owner approval. Prepare a concrete resource inventory, data/backups and retention choices, cleanup order and expected charge changes, then ask before executing that removal. A completion message, demonstration recording, scheduled date, budget warning or lack of reply does not authorize teardown.

Do not add automatic project destruction to Actions, a schedule, a budget event or a completion hook. Cleanup of disposable verification fixtures remains scoped to those fixtures and must preserve the retained environment. Retained EKS, worker, networking and storage resources continue to incur AWS charges. Until approval is given, report retained resources and costs accurately rather than marking final teardown complete.
