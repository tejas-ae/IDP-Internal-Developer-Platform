# Hosted verification and scoped publication

Latest checkpoint: [durable build admission](#durable-verified-build-admission) verifies an actual selected artifact, recovers a post-commit verifier exit and records one pending deployment handoff. Desired Git publication and the AWS endpoint remain next. Earlier reports below retain their original scope.

Source [345484c](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/345484c8383bd78e11c5c52b5135909aba7b1c15) adds the first GitHub Actions workflow. The repository's Actions setting was already enabled. Its OIDC configuration explicitly uses immutable owner/repository IDs; the committed trust contract matches the actual signed manual-run token. No repository token scopes or billing settings were changed.

## Actual hosted runs

| Run | Event and UTC interval | Observed result |
| --- | --- | --- |
| [1 / 38754589498](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38754589498) | Main push, October 15, 2026, 14:47:47–14:50:05 | Source checks, 301 unit/PostgreSQL tests, 39 Terraform mock cases and 6 restricted-image checks passed; manual identity job correctly skipped |
| [2 / 38754969421](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38754969421) | Main manual dispatch, October 15, 2026, 14:50:20–14:52:43 | All the same checks passed again; separate signed GitHub identity verification also passed |

Both used source 345484c, attempt 1 and standard Ubuntu 24.04 hosted runners. [push-run.json](push-run.json) and [manual-run.json](manual-run.json) bind source inputs, actual GitHub run/job metadata, conclusions, test counts and exact artifact archive hashes. All three downloaded archives matched the GitHub artifact digest and original run/source association. Original archives, JUnit and raw metadata remain private; selected summaries are durable here. One-day remote artifact expiry does not erase these summaries or establish backup restoration.

## Identity and authority

[github-identity-check.json](github-identity-check.json) records successful RS256 signature verification using GitHub's issuer keys, expected issuer/audience and time checks, then exact immutable subject, repository IDs, main branch, workflow/source SHA, dispatch event, hosted-runner type, run ID and attempt. Only selected claims are retained. No raw JWT or token-endpoint response was printed or saved. The job requested no AWS role, and AWS effective permissions remain untested by this check.

The ordinary checks job has repository read permission, without OIDC or AWS publishing grants. The identity job is manual/main-only with OIDC request permission. Twenty local guard cases reject altered execution claims and the legacy name-only subject. They are comparisons against local fixtures, separate from actual signature/issuance verification. The full local suite passed 301 cases, and the two hosted runs independently passed that same 301-case suite; these are repeated executions, not 903 distinct test cases.

## Image and Terraform checks

[push-image-check.json](push-image-check.json) and [manual-image-check.json](manual-image-check.json) preserve each actual Linux/amd64 image ID, six checks, source inputs, build timing and owned container removal. [local-image-check.json](local-image-check.json) separately records the matching maintained-source check on Docker Desktop. Each uses its own fixture label/image ID. Different image IDs do not establish a source mismatch, and these builds do not claim byte-for-byte reproducibility.

The smoke container runs as UID 10001, without external networking, with a read-only root, dropped capabilities and no-new-privileges. It serves the exact fixture service/generation and baked source version; its owned container/tag are removed afterward. That endpoint exists inside the verification machine. Those verification runs uploaded nothing to ECR, accepted no catalog release and deployed no AWS application.

[push-terraform-check.json](push-terraform-check.json) and [manual-terraform-check.json](manual-terraform-check.json) preserve 39 cases across seven roots with mock providers and explicit fake/no-real AWS credentials. Source state is committed. The earlier AWS-foundation configuration evidence is unchanged; the helper's new output option prevents CI from presenting that old report as a fresh result. Workflow syntax passed the checksum-verified official actionlint 1.7.12 before publication. Source lint/format passed locally and in both hosted runs.

## Measured intervals and limits

| Interval | Push | Manual | Interpretation |
| --- | ---: | ---: | --- |
| Run created to last successful job complete | 138 s | 143 s | Includes queue/setup/checks/cleanup; GitHub API timestamps, not deployment latency |
| Checks job | 134 s | 119 s | Includes dependency/provider/base-image download and cleanup |
| Python test suite | 8.259 s | 8.231 s | JUnit execution interval only |
| Image build | 9.617 s | 10.482 s | One hosted build per run; not a manual baseline comparison |
| Identity job | Skipped | 16 s | Separate signature and execution-claim verification |

The warm local image build took 0.938 s and excludes hosted startup/download differences. Active human effort, a comparable manual baseline, AWS deployment time and actual billed charges remain unknown. The account billing API required an unavailable token permission; no broader scope was requested. The run timing endpoint returned 143000 ms and zero currently reported billable milliseconds for the manual run, which is not used as proof of zero spending or remaining free allowance. Standard job timeouts and one-day artifact retention bound this initial verification; they do not guarantee free account usage.

## Manual capture and next boundary

Open the completed manual run 2 above, with both green jobs, branch, short source and run number visible. Use Shift–Command–4 to capture that summary, excluding account menus, email and token output. Save the original as `screenshots/actions-checks.png`. The supplied original [actions-checks.png](screenshots/actions-checks.png) is now visually reviewed and published unchanged. It shows the correct repository/run #2, both green jobs, the checks job at 1m59s and all its steps successful. It is a job-detail page, so branch and source are absent; the separate run/job API supplies that correlation. [Capture metadata](captures.json) records the original hash/dimensions/file time and exact report binding. It was relocated from the AWS-foundation folder without changing pixels. Public handle/avatar are visible; no email, AWS account, ARN, IP, credential or token appears. Capture time is not independently established by file modification time. No automatic capture or generated proof is used; no repeat is needed.

The [operating guide](../../docs/CONTINUOUS_DELIVERY.md) explains events, permissions, pins, artifacts and local commands. The subsequent scoped publication result below advances the registry boundary. Persistent product build-result admission and desired Git publication, then GitOps and an actual endpoint/release/developer deletion, remain required. Shared AWS infrastructure remains running and charging. Final project teardown still requires explicit owner approval; this CI step removed only its disposable verification resources.


## Actual scoped AWS publication

Implementation [0c38e06](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/0c38e06b16cb1dfa08138a755eb5a4fa62d34585), readback correction [9446711](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/94467111f1716f5c617ebfa267ecc448ef3bb470) and regional token transport [f65a803](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/f65a80371628554da43f491b817a534db9216d09) separate shared issuer configuration, per-service bounded image authority and operator cleanup. The final fixture uses source f65a803 and an isolated actual catalog request; the operator prepares the repositories rather than running the complete Temporal/GitOps lifecycle.

| Run | Result and evidence |
| --- | --- |
| [Verify platform #5 / 38779487798](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38779487798) | 359 Python unit/PostgreSQL tests, 43 Terraform mock cases across nine roots and six container checks passed; [source/run receipt](publisher-source-run.json), [image report](publisher-source-image-check.json), [Terraform report](publisher-source-terraform-check.json) |
| [Publish service image #2 / 38780149385](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38780149385) | Actual signed temporary-branch identity; STS returned AccessDenied; both checks passed |
| [Publish service image #3 / 38780225744](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38780225744) | Main-branch session uploaded the tested image; fourteen publication checks passed, including actual permission denials and both digest comparisons |

[publisher-check.json](publisher-check.json) preserves the complete ten-check experiment, original signed selected claims, two digest-verified publication artifacts, principal-incarnation hash, image/configuration digests, current locked catalog candidate check, stale-generation rejection and fixture cleanup. No raw JWT, AWS session keys or registry password is retained in the reports. Docker login briefly used private temporary configuration that was removed; the evidence does not claim no credential file ever existed.

The actual registry digest was `sha256:c93cec7cc2209dc3fd828340717dc1d7896731f897de9e0ce4543c95560a6028`. Its manifest bytes hashed to that value, its configuration digest matched the tested local image and an independent operator read matched ECR. The immutable tag binds generation, source, run and attempt; service/operation identity is separately bound in the receipt. This proves the selected upload, not an AWS workload or endpoint. The fixture operation remained accepted and health unknown. Persistent product result admission and atomic desired Git publication still need implementation.

The allowed session received actual denied responses for IAM administration, service-state metadata read, other-repository read/upload and image deletion. The deletion probe used a nonexistent digest. Wrong audience received InvalidIdentityToken; the separately signed foreign branch received AccessDenied. These are real service responses, distinct from local guard tests or simulated policy decisions. The role had no cleanup rights.

[Measured intervals](publisher-measurements.json) bind actual run/job API timestamps to original script times. Main publication took 22.908 seconds inside the script, 35 seconds for its job and 40 seconds from run creation to job completion. The entire fixture took 220.825 seconds including preparation, both runs, candidate checks and cleanup. The foreign-ref script took 0.239 seconds. Each is one guided sample; manual effort/baseline, actual charges and application deployment time remain null.

## Preserved publisher failures and cleanup

[The first attempt](initial-publisher-check.json) stopped before dispatch because AWS represented one trust action as a string while the expected document used a one-item list. The correction accepts equivalent action/resource forms without changing permission values, principals or conditions. [Its cleanup](initial-publisher-cleanup.json) removed two empty repositories, identity and isolated database; no temporary branch or secrets had been created.

[The next branch attempt](branch-publisher-check.json) verified signed identity but failed the required authorization-denial check. Its original receipt did not retain the unexpected CLI error code. [A local invalid-token diagnosis](publisher-transport-diagnosis.json) observed stdin JSON ParamValidation before a service call; that supports an inference about the hosted cause rather than proving its exact error. Direct regional HTTPS then reached STS with an invalid fixture token and received InvalidIdentityToken. Fresh final signed-token runs establish the actual trust/permission results above. [The failed branch fixture cleanup](branch-publisher-cleanup.json) removed its temporary resources only after the original run completed. [Readback-source checks](readback-source-run.json), [image](readback-source-image-check.json) and [Terraform](readback-source-terraform-check.json) retain the earlier 347-test source verification separately.

[An independent read-only audit](publisher-cleanup-check.json) passes sixteen conditions after the final experiment. Both repositories/image, publisher role/boundary, temporary GitHub secrets/branch and isolated database are absent. Service/publisher states are empty at serial 2 with two retained versions and verified private backups; current state locks are absent. The shared provider and its state remain, and the working EKS cluster plus Ready node remain deployed. Raw archives/metadata/state copies stay private. Final project/shared-resource teardown still requires explicit owner approval.

## Reviewed publisher capture

In Terminal opened at the project directory, clear with Command–K and run `make publisher-review`. Capture the completed recorded experiment using Shift–Command–4, with source f65a803, fixture/service/operation IDs, original 17:45:17–17:48:58 UTC times, 10/10, both run IDs, image digest and limitations visible. Save the unchanged original as `screenshots/publisher-checks.png`. This reopens the completed experiment and does not launch another upload. The supplied original is now visually reviewed and published unchanged. Its source, UUIDs, times, 10/10, digest, run IDs and all four limitations match the saved report. [Capture metadata](captures.json) records its original hash, dimensions, file time and exact report binding. The local username/computer name are visible; no AWS identifiers, credentials or tokens appear. No repeat is needed. [The operating guide](../../docs/IMAGE_PUBLICATION.md) explains recovery and the remaining integration boundary.


## Durable verified-build admission

Source [022d4de](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/022d4de0726dff4259a0cbb0ae7f1981c846ed23) now persists an approved build selection and original run binding. A separate DB identity imports the actual successful GitHub attempt/job/artifact, checks its byte digest and strict receipt, then admits the result and one pending deployment handoff in a single current-intent-checked transaction. The local operator-launched verifier has no mutation methods in its GitHub adapter; dedicated hosting/OS isolation is not established.

[Hosted source verification](build-result-source-run.json), [Terraform](build-result-source-terraform-check.json) and [image](build-result-source-image-check.json) record [run 38787100251](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38787100251): 421 Python tests, 43 credential-free Terraform mocks and six container checks passed. The 62 new Python cases include 24 real local PostgreSQL transaction/permission tests and 38 artifact/identity parser tests. Those failure fixtures are distinct from hosted cloud operations.

[The migration report](build-catalog-migration.json) records a private exported-snapshot backup, readable custom-archive listing, eight unchanged retained catalog table row sets and three initially empty new tables. Row-set checksums compare this observation; the exact private backup has its separate SHA-256. Restoration remains untested. Existing workflow function contracts are unchanged; the cloud worker image needs rebuilding before use with the new catalog revision.

[The fresh experiment](build-result-check.json) passes 17/17 from 18:40:31.913308 through 18:44:23.438931 UTC on October 15. Service/operation IDs, selection/source, exact admitted normalized proof and original digest-verified artifacts are preserved. [Foreign-ref run 38787791201](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38787791201) passes its two checks; [main publication run 38787872374](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38787872374) passes fourteen. The registry digest is `sha256:77083105cbc605c612104857496167f3b71906a631abc65b4cfca4e1513b1bc9`.

After the real upload, the independent verifier reads the original attempt, its successful job, matching artifact metadata/time window and exact archive. It commits admission, then deliberately exits with code 73 before returning a reply. A new connection finds the admitted result; a second verifier rechecks the original artifact and returns the same proof as a duplicate. The operator query confirms one result and one pending handoff. A conflicting digest fails, all three API/local/cloud worker admission calls receive database permission denials, and the database rejects the old proof after current generation advances. The earlier admitted row and pending handoff remain history, requiring a future Git consumer to fence current intent again. Operation state stays accepted and health unknown.

[Measurements](build-result-measurements.json) record 231.526 seconds for the complete fixture. Main publication took 23.413 seconds inside its script, 38 seconds for the job and 42 seconds from run creation to job completion. The isolated verifier-recovery interval, manual effort/baseline, endpoint deployment time and actual charges remain null. The successful recovery outcome is not a recovery-speed claim. Counts overlap: do not add the overall 17 to the nested publication, role-denial or cleanup groups as independent cases.

[The independent cleanup audit](build-result-cleanup-check.json) passes sixteen resource/state/lock/retention checks. The exact disposable image, two repositories, publisher role/boundary, temporary GitHub secrets/branch and isolated catalog are absent. Empty serial-2 states each have two retained versions; fresh backup hashes match cleanup receipts. Shared-provider state is unchanged from creation. The working EKS cluster and Ready node remain deployed. Final project/shared-resource teardown still requires explicit owner approval.

The prior publisher report and reviewed original screenshot are preserved separately. The original [build-result-checks.png](screenshots/build-result-checks.png) is now visually reviewed and published without pixel changes. It shows `make build-result-review`, source 022d4de, all fixture/service/operation IDs, original UTC times, both run IDs, digest, 17/17, success and all four limitations. [Capture metadata](captures.json) records the original filename, matching before/after rename hash, dimensions, file time and exact report binding. The local username/computer name are visible; no AWS identifiers, credentials or tokens appear. This is the reopened recorded experiment, not a fresh upload or timing sample. No repeat is needed. [The guide](../../docs/BUILD_RESULTS.md) explains selection, admission, recovery and the pending Git integration.
