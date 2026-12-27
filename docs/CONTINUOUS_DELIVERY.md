# Build and publication plan

GitHub Actions now has a committed verification workflow for source checks, unit/PostgreSQL tests, Terraform mock tests and an isolated application-image check. A separate manual-only job verifies signed GitHub OIDC claims. A separate manual publisher now obtains a short-lived service-specific AWS session, uploads the tested image and verifies its actual manifest/configuration digests. Real foreign-branch/wrong-audience and resource-permission denials pass. Candidate validation against locked isolated catalog intent rejects stale generations. Persistent selected-build admission and one atomic pending deployment handoff now pass a real verifier-exit/replay experiment. A separate Git consumer now uses a durable intent gate and fixed-candidate expected-parent lease. AWS Argo now reads the private source and deploys the admitted digest; an authenticated operator tunnel verifies the exact release response. Public routing, unattended workflow completion, subsequent release and developer deletion remain subsequent work. [The AWS operating guide](AWS_GITOPS.md) records the boundary. Actual hosted results and limits belong in [the evidence index](../evidence/continuous-delivery/README.md).

## Delivery flow

1. Pull requests run checks and tests without AWS publishing authority.
2. A trusted accepted revision builds and checks the maintained application image on a standard Linux hosted runner. Pin third-party actions to reviewed full commit IDs.
3. A separate, narrowly scoped publisher role accepts GitHub OIDC credentials and permits image upload only to the selected service repository. It receives no IAM administration, Terraform state access or project-destruction permissions. Validate the exact repository/ref or environment subject and audience; inspect the actual subject format rather than assuming the repository-name-only format. GitHub documents immutable owner/repository IDs for newer repositories.
4. Record the image digest, source revision, workflow/run identity, operation and generation. Authenticate the result and reject stale or mismatched releases before updating desired deployment configuration.
5. Argo CD reconciles the approved digest. The platform verifies endpoint identity/readiness before recording application success. Actions success alone does not establish a healthy application.

[GitHub's AWS OIDC guide](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) describes the short-lived authentication and trust conditions. Store no permanent AWS access keys in repository secrets. Permission grants, trusted-result handling, failure/retry behavior and actual publication require their own verification.

[Restricted publication instructions](IMAGE_PUBLICATION.md) cover issuer/role/boundary ownership, exact state keys, the real fixture, credential handling and recovery. The publisher currently receives three temporary fixture configuration secrets; it is not yet the automated Temporal-to-release handoff.

[Build-result admission](BUILD_RESULTS.md) explains the immutable selection, original-run binding, authenticated attempt/artifact reads, separate verifier DB role and current-intent recheck at commit. [The Git consumer](GIT_PUBLICATION.md) now reserves one fixed candidate, keeps unresolved writers gated and reconciles the original branch outcome.

## Usage and evidence

This repository is public since December 26, 2026, and GitHub's standard machines are free for public repositories. A private copy has plan-specific included Actions minutes and storage. GitHub Free listed 2,000 minutes per month and 500 MB artifact storage when this was checked. Keep artifact retention short, use scoped path filters/caching and inspect usage before enabling frequent builds. AWS credits do not pay GitHub charges. Included usage is not a guarantee that this project will incur no Actions charges. See [included usage](https://docs.github.com/en/billing/reference/product-usage-included) and [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions), checked October 15, 2026.

After the first actual pipeline, record the workflow/run/source, tests, build result, published digest, current-generation acceptance and subsequent GitOps/endpoint result separately. Give manual screenshot instructions before each visible checkpoint. Keep credentials and raw OIDC tokens out of logs and screenshots. A workflow file or a successful build alone does not prove deployment.

## Retain the working environment

Keep the project running after the demonstration for additional feature work. Final project teardown requires explicit owner approval. Prepare a concrete resource inventory, data/backups and retention choices, cleanup order and expected charge changes, then ask before executing that removal. A completion message, demonstration recording, scheduled date, budget warning or lack of reply does not authorize teardown.

Do not add automatic project destruction to Actions, a schedule, a budget event or a completion hook. Cleanup of disposable verification fixtures remains scoped to those fixtures and must preserve the retained environment. Retained EKS, worker, networking and storage resources continue to incur AWS charges. Until approval is given, report retained resources and costs accurately rather than marking final teardown complete.


## Run verification

`.github/workflows/verify.yml` runs for relevant main-branch pushes and pull requests. Documentation/evidence-only updates do not start another build. Use GitHub → Actions → Verify platform → Run workflow on main for the manual verification that also checks the publishing identity. Standard checks have only `contents: read`; the manual identity job additionally has `id-token: write`. It makes no AWS role request. The repository uses immutable owner/repository IDs in its subject; `deploy/ci/trust.json` records the exact observed configuration. Signature, issuer, audience, time, repository IDs, ref, workflow/source and run identity are all checked before selected claims are retained. The raw token is never written or printed.

The hosted Linux job installs pinned Python/uv and locked dependencies, generates fresh disposable catalog credentials, starts only PostgreSQL, runs the full test suite, then validates seven Terraform roots with mock providers. No real AWS credentials are supplied. The application build context contains only the maintained Dockerfile and app source. The smoke container uses no external network, a read-only root, non-root identity, dropped capabilities and bounded CPU/memory. It checks readiness and the baked source version, then removes its owned container/tag. This is local execution on the runner, not an AWS deployment or reproducible-image claim across machines.

Actions are pinned to full commit IDs; tool/runtime versions and the application/PostgreSQL base images are pinned. Dependency caching is disabled for the initial verification. The checks job has a 20-minute limit and the manual identity job five minutes; superseded verification can be cancelled because it does not own a remote AWS writer. Artifacts retain only three explicit verification files plus the manual selected-claims receipt, for one day. Do not upload `.local` broadly: it contains credentials and private diagnostics. Copy source-bound summaries into durable project evidence before those artifacts expire.

Local checks use `make check`, `.venv/bin/python -m pytest`, and, after committing image inputs, `.venv/bin/python scripts/ci_image_check.py`. Terraform can write an isolated report with `.venv/bin/python scripts/terraform_check.py --output .local/ci/terraform-check.json`; the default dated evidence destination is preserved for existing operators. The signed identity check runs inside GitHub, where its token endpoint exists. Local fabricated claims only exercise rejection logic; they do not establish real GitHub authentication.

For the manual capture, wait for the main-branch manual run to finish. Open its GitHub summary with both jobs and the branch/short source/run number visible. Use Shift–Command–4 and save the original as `evidence/continuous-delivery/screenshots/actions-checks.png`, excluding account menus, emails and token output. Inspect original pixels and bind the run/source before publication. No screenshot is implied by a passed automated report.

The owner supplied the run #2 job-detail image; it is now reviewed and published unchanged with its [capture metadata](../evidence/continuous-delivery/captures.json). That view omits branch/source, whose binding comes from the API report. No repeat is needed.

## Public AWS response observed

Source `546259f` passes actual exact-source CI and the disposable experiment with 20/20 overall, 8/8 Git, 12/12 AWS and 12/12 public-routing conditions. The external HTTP sample route checks the baked release, wrong-tag registration denial, current healthy target, replacement and withdrawal. Fixture resources are removed and 34/34 independent absence/retention checks pass. [Public routing](PUBLIC_ROUTING.md) records timing boundaries, failed installation, original reports and the reviewed unchanged manual capture. This is still an operator experiment; workflow completion, subsequent release/developer deletion and publisher isolation remain before optional scope. The working environment remains deployed.

The Application publisher now adds durable reservation, current-intent checks and UID/version-conditional updates to a pre-created anchor. Its paused local experiment uses synthetic build/Git rows and verifies actual Kubernetes/SQL recovery, not a new hosted publication or AWS deployment. The named role excludes create/delete/other-Application/Secret access; field admission, continuous hosting and endpoint completion remain open. [The maintained commands and recovery contract](APPLICATION_WRITER.md) explain this boundary.

## Completion handoff verified locally

Source `a66737a` adds an owner-selected endpoint, separate proof role, atomic observation/notification transaction and freshness/current-intent gate at completion. An actual local HTTP/PostgreSQL/Temporal experiment passes 18/18 and independent cleanup 9/9 after verifier/notifier/worker process exits. The V1 history replays without changing its definition. Source-bound hosted checks pass 646 Python tests, 49 Terraform mocks and six image conditions; original run/job/artifact digests match. The manual identity job is correctly skipped on this push. Synthetic build/Git/Application-health inputs do not establish new AWS completion. [The guide](ENDPOINT_COMPLETION.md) records the next actual AWS boundary and remaining hosting/identity limitations.

## AWS create observation

One actual hosted publication `38887456438` at source `362bf89` is admitted and reaches the selected public endpoint and original workflow result. This is separate from Verify runs: initial integration 688/49/6, startup-corrected experiment source 690/49/6 and final corrective source 693/49/6. Push verification skips the manual identity job as intended; it does not itself assume the publisher role or upload an application. [Selected reports and failure checkpoints](../evidence/continuous-delivery/README.md#original-aws-create-completion) preserve those distinctions. Developer release/deletion and continuously isolated publisher hosting/credentials remain open; shared infrastructure is retained.
