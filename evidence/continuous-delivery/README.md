# Hosted verification and GitHub identity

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

The smoke container runs as UID 10001, without external networking, with a read-only root, dropped capabilities and no-new-privileges. It serves the exact fixture service/generation and baked source version; its owned container/tag are removed afterward. That endpoint exists inside the verification machine. Nothing was uploaded to ECR, accepted as a catalog release or deployed to AWS.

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

The [operating guide](../../docs/CONTINUOUS_DELIVERY.md) explains events, permissions, pins, artifacts and local commands. Next are the scoped AWS publisher, real image upload and digest, catalog operation/generation acceptance, then GitOps and an actual endpoint/release/developer deletion. Shared AWS infrastructure remains running and charging. Final project teardown still requires explicit owner approval; this CI step removed only its disposable verification resources.
