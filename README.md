# Internal Developer Platform

A learning project for a controlled service lifecycle: request a Python service, follow provisioning, release changes through Git, and remove its environment when finished.

The target is one AWS account and region, one shared EKS cluster, one development environment, and one maintained Python template. The first AWS lifecycle is database-free. Optional PostgreSQL follows that lifecycle. The local developer portal now supports authenticated local catalog work and separate read-only AWS records under the current project priority.

## Current status

[The current whole-project checkpoint](docs/PROJECT_STATUS.md) separates completed work from remaining obligations. Original AWS create/release and the local interactive portal are demonstrated. Latest portal verification passes 271 cases/build; scoped 390/768 demo-frame and actual reduced-motion checks are recorded. Screenshots/video are deferred until remaining implementation is ready, while VoiceOver stays pending by owner choice. The [writer holder runtime](docs/WRITER_RUNTIME.md) adds a runnable command and bounded private listener; actual bootstrap/connectivity, live denial/native-handoff/removal/recovery and independent reproduction remain unfinished. Current AWS health/billing are not refreshed, and final shared teardown is unapproved.

### Earlier checkpoints

The platform is an operator-assisted learning prototype. Real AWS service creation and a subsequent release were verified on October 16; current AWS health and billing have not been refreshed. Local Kubernetes delivery, authenticated requests, durable workflows, reviewed Terraform Jobs, scoped GitHub publication and AWS GitOps/public routing have recorded evidence. [Create result](docs/ENDPOINT_COMPLETION.md#recorded-aws-create-result) and [release result](evidence/service-releases/aws-release-check.json).

On October 18, the newly approved [local admission upgrade](evidence/service-deletions/README.md#approved-operator-admission-upgrade) completed in one attempt. Both catalogs preserve their original 24 tables, 174 columns and five/36 rows, adding the owner-only operator journal. Both compatible cloud/release workers have fresh workflow/activity pollers; sixty read-only permission checks pass. Seven unrelated containers and all forty original capture/report pairs remain unchanged. The older completed window and its failures remain separate historical evidence.

Exact corrected-source [hosted run #64](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39128191030) passes **1,882 Python tests, 49 Terraform mock cases and six application-image checks**. Before maintenance, four isolated image probes verified Python interruption behavior and 73 focused guard cases passed. Counts overlap; hosted tests do not establish live AWS removal.

The publisher policy component is now [bound to the original current deletion action](evidence/service-deletions/README.md#publisher-barriers-bound-to-the-current-deletion-action), with refusal of stale/changed requests after dispatch persistence and no-resend recovery. Local checks pass 300, including 34 new cases; exact-source hosted run #65 passes **1,918/49/6**, including two real disposable SQL refusal cases. IAM/ECR responses are simulated and no retained policy or runtime is changed.

The existing writer components are now [connected in one original-action path](evidence/service-deletions/README.md#combined-original-writer-checks), with readonly preflight, the three ordered policy barriers, fresh final writer/policy observations and original-journal recovery. Local checks pass **424** (30 new); exact-source hosted run #66 passes **1,950/49/6**, including two disposable SQL refusals. External APIs remain simulated; no retained or AWS effect runs.

The [current identity-state and deployment readers](evidence/service-deletions/README.md#current-writer-state-and-deployment-readers) now connect concrete read paths to the existing writer checks. Focused local verification passes **522** cases (49 new, including two real disposable Git tests); exact-source hosted run #67 passes **1,999/49/6**. S3/Kubernetes/IAM responses remain simulated, and no retained or AWS operation runs.

A [fresh read-only retained-writer review](evidence/service-deletions/README.md#fresh-retained-writer-review-and-endpoint-correction) passes **15/15**: original IAM roles, two image digests/tags, 20 terminal publication attempts and unchanged 25-table/36-row canonical catalog. It found and corrected a real GitHub endpoint timestamp mismatch while preserving the failed observation. The corrected review made **37 AWS reads / zero writes**; effective denial and full accepted-request reconciliation remain unverified. Exact-source run #69 passes **2,010/49/6**.

[Frozen writer-session checks](evidence/service-deletions/README.md#original-role-and-frozen-session-checks) now verify supplied original-role identity and credential lifetime; 249 focused cases include 42 new cases, and exact-source CI passes 2,052/49/6. Trusted issuers and actual valid-request denial/accepted-work checks remain open.

[Writer issuer collectors](evidence/service-deletions/README.md#writer-credential-issuer-collectors) now connect the original credential paths in code; local 134 includes 60 new cases and exact-source CI passes 2,112/49/6. Live holding contexts and the durable driver remain unconnected; no credentials or denial probes ran.

[Original-action acquisition journaling](evidence/service-deletions/README.md#original-action-credential-acquisition-journal) now serializes credential requests in process; 225 focused cases include 59 new cases and exact-source CI passes 2,171/49/6. Its remote holding connection remains unconnected; no live issuance or denial ran.

[Holder observation journaling](evidence/service-deletions/README.md#one-shot-holder-session-observations) connects the existing token verifier and current holder readers to durable one-shot session observations; final local 412 includes 64 new cases and exact-source CI passes 2,422/49/6. This established the internal sender seam with simulated external responses.

[TLS exchange and holder execution](evidence/service-deletions/README.md#verified-local-holder-tls-exchange) now connect that seam to an actual frozen session object over real loopback TLS. Local 494 includes 52 new cases; exact-source run #77 passes **2,474/49/6**. External issuer/context/cloud responses remain simulated. Actual endpoint/certificate distribution and remote acquisition/bootstrap remain open; no live holder profile or listener is installed.

[Holder purpose-token providers](evidence/service-deletions/README.md#holder-purpose-token-providers) now connect GitHub runtime requests and the runner's dedicated projected token to the existing local TLS client. Focused 580 includes 86 new cases; exact-source run #78 passes **2,560/49/6**. Real file rotation and TLS checks use simulated external responses. Remote acquisition/bootstrap and actual endpoint/profile installation remain open; no live token request or AWS change ran.

The [developer portal](portal/README.md) runs locally at **http://127.0.0.1:5173/** after startup. Dedicated browser sign-in, local catalog access, request acceptance, reader controls and logout work. [Per-service operation history and safe evidence references](docs/PORTAL_HISTORY.md) now extend the connected workspace: **57 local portal tests, 30 focused backend cases and 21 actual local read conditions** pass. Earlier [identity verification and its setup limitation](evidence/developer-portal/README.md#authenticated-local-catalog-connection) remain recorded separately. One actual local request stays accepted and undelivered with unknown health, separate from retained AWS experiment catalogs. Full workflow event history, external step artifacts and the reviewed AWS workspace view remain open.

[Exact-source hosted receipts](evidence/developer-portal/portal-history-source-run.json) verify portal **57 tests/build** and platform **2,690 Python / 49 Terraform mock / six image checks**. Original archive digests are verified; hosted mocks establish no new AWS deployment.

The owner's October 19 priority brings this local UI work forward from the earlier roadmap restriction. Complete the existing physical-writer barriers, accepted-work reconciliation, reviewed continuous native lock handoff and actual ordered service removal/recovery/absence. Deletion remains verified locally with synthetic external absence; no live removal adapter is connected. Application database, broader visibility/recovery, hosting/token rotation, actual billing, video and independent learner reproduction remain open. Keep the environment until explicit final teardown approval.

[Build log](docs/BUILD_LOG.md), [evidence index](docs/EVIDENCE.md), [measurements](docs/MEASUREMENTS.md) and [learning repository](https://github.com/tejas-ae/internal-platform-learning) retain detailed historical checkpoints. [Three reviewed originals](evidence/service-deletions/README.md#original-completed-window-captures-reviewed) document run #64 and the replacement rows. Seventy original image/report pairs verify after adding the [acquisition TLS verification originals](evidence/service-deletions/README.md#original-acquisition-tls-captures-reviewed); no repeat backend capture is needed.

[Development telemetry](docs/CLOUDWATCH_COSTS.md): optional EKS control-plane log export is disabled to reduce continuous logging overhead. Existing logs keep seven-day retention; future control-plane audit history has a collection gap.

## Local setup

Follow [the local setup guide](docs/LOCAL_SETUP.md), then run:

    make setup
    make imports
    make db-check

Continue with [catalog, login, and developer commands](docs/CATALOG_API.md):

    make catalog-init
    make identity-up
    make api

The database check inserts an isolated probe, restarts PostgreSQL, replaces its container, verifies the same record twice, and writes timing evidence. It preserves the named database volume.

## Project map

- [Architecture and ownership](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Planned interactive developer portal](docs/DEVELOPER_PORTAL.md)
- [Deletion ownership, proof and tombstones](docs/DELETION_EXECUTION.md)
- [Measurement definitions](docs/MEASUREMENTS.md)
- [Build log](docs/BUILD_LOG.md)
- [Catalog API and developer commands](docs/CATALOG_API.md)
- [Durable workflows and recovery](docs/WORKFLOWS.md)
- [Local Kubernetes delivery and capture commands](docs/LOCAL_DELIVERY.md)
- [AWS cost, access, and state setup](docs/AWS_SETUP.md)
- [Runner permissions and identity experiment](docs/RUNNER_PERMISSIONS.md)
- [Selected Terraform plans, restricted Jobs and recovery](docs/TERRAFORM_JOBS.md)
- [Operator-managed service identity and recovery](infra/runner-identity/README.md)
- [Catalog-to-AWS workflow and recovery](docs/CLOUD_WORKFLOWS.md)
- [GitHub Actions delivery plan and environment retention](docs/CONTINUOUS_DELIVERY.md)
- [Restricted image publication and recovery](docs/IMAGE_PUBLICATION.md)
- [Verified build results and atomic deployment handoff](docs/BUILD_RESULTS.md)
- [Desired Git publication and uncertain-writer recovery](docs/GIT_PUBLICATION.md)
- [AWS GitOps, private source access and recovery checks](docs/AWS_GITOPS.md)
- [Public application routing and target ownership](docs/PUBLIC_ROUTING.md)
- [Conditional Application updates and interrupted publishers](docs/APPLICATION_WRITER.md)
- [Selected release evidence and workflow completion](docs/ENDPOINT_COMPLETION.md)
- [Screenshots and demonstration evidence](docs/EVIDENCE.md)
- [Workflow recovery results](evidence/workflows/README.md)
- [Local foundation checks](evidence/local-foundation/README.md)

Learning explanations, exercises, and detailed decision reasoning live in the separate private [learning repository](https://github.com/tejas-ae/internal-platform-learning). This repository holds implementation, operating instructions, and reviewed verification evidence.

## License

MIT. See LICENSE.

[Read-only AWS observation](docs/ENDPOINT_COMPLETION.md#observed-aws-observer-boundary) records named Application permission, token overlap/revocation, owned cleanup and compatible worker-image evidence. Actual proof-bound AWS create completion is now recorded below.

## AWS create result

The actual scoped EKS runner, hosted image publication, pinned Git/Application update and public endpoint now complete the original Temporal workflow. [Selected evidence](evidence/continuous-delivery/aws-completion-check.json) passes 9/9 grouped checks with 12/12 AWS and 12/12 public-routing checks. Groups overlap. Independent catalog/history readbacks pass 7/7 and 9/9; cleanup/retention passes 46/46. Failures and operator recoveries remain recorded. This uses an isolated local catalog/Temporal and retained AWS foundations; continuous unattended hosting is still open.

Experiment source `362bf89` passes hosted 690 Python tests. Corrective source `c95f298` passes 693 Python tests, 49 Terraform mocks and six image checks; it has not been rerun as a fresh AWS experiment. [Operating and capture instructions](docs/ENDPOINT_COMPLETION.md#recorded-aws-create-result) explain the boundaries. Developer release/deletion precede optional database/portal work. Shared resources remain available until explicit final teardown approval.

[Developer change requests](docs/SERVICE_CHANGES.md) now add generation-checked release/delete acceptance, shared retry keys, immutable prior results and explicitly held delivery. Execution and actual subsequent AWS release/deletion remain pending; accepted intent does not mean deployment or removal.

[Release execution](docs/RELEASE_EXECUTION.md) adds an operator-activated release profile, pinned previous ownership and a separate worker without provisioning credentials. Local recovery verification is prepared with explicitly synthetic external deployment evidence; actual subsequent AWS release and developer deletion remain pending.

The [local release recovery experiment](evidence/service-releases/README.md) now passes 18/18 with independent audit 34/34. An actual release worker recovers the same original run after result-commit exit; deployment inputs remain synthetic. Actual subsequent AWS release/deletion remain pending. The original manual summary is reviewed and published unchanged with exact source/report/renderer binding and visible limitations; all twelve pairs verify and the earlier eleven are unchanged.

The fresh actual-release integration preserved a stopped request after an exact operator-address refusal. The connection now passes after the VPN was disconnected. [Recorded evidence](evidence/service-releases/README.md#actual-aws-integration-preparation-and-connection-refusal) preserves the accepted unbound request, eight no-effect readbacks, verified source/images and tracked retained fixtures. Actual subsequent AWS release/deletion remain pending; access restrictions are unchanged.

The retained real create baseline now passes 5/5 with independent audit 17/17 at `3c06fe6`. The same original request/run completes after pre-dispatch connection and identity-read recovery; both failed reports remain unchanged. [Evidence](evidence/service-releases/README.md#actual-create-retained-for-subsequent-release) distinguishes this verified generation-one baseline from the pending actual generation-two release.

## Actual subsequent AWS release verified

See the [actual release record](evidence/service-releases/README.md#actual-subsequent-aws-release-verified) for original identities, 33-event replay, timing boundaries and remaining work. The [original manual capture](evidence/service-releases/screenshots/aws-release-checks.png) is reviewed and published unchanged, with exact source/report/renderer binding and all limitations visible. Thirteen pairs verify; the previous twelve are unchanged.

## Deletion completion protocol

[Dedicated deletion completion](docs/DELETION_EXECUTION.md) now pins owner-reviewed service scope, requires ordered durable action/absence receipts from a separate verifier, and commits a retained tombstone through its own workflow/SQL role. Local observation and hosted source checks are recorded separately when complete. This supplies the guarded completion boundary; the actual AWS removal adapter and live deletion remain pending. The shared environment remains retained and final project teardown requires explicit owner approval.

## Local deletion proof recovery observed

The [local deletion completion result](evidence/service-deletions/README.md#original-local-deletion-run-recovered) passes 15/15 with independent audit 36/36; exact-source hosted verification passes 933/49/6. A same-image worker replacement recovers the original run/tombstone after an actual result-commit exit, and its 43-event history independently replays. External resource removal remains synthetic; the real service/shared project stay retained. Actual AWS removal adapter work remains next. The original manual summary is reviewed and published unchanged with exact image/report/source-renderer bindings and visible limitations; fourteen pairs verify and the thirteen earlier captures are unchanged.


## AWS deletion ownership preparation observed

The [read-only ownership/backup observation](evidence/service-deletions/README.md#fresh-aws-preparation-observed) passes 20/20 with independent presence/backup review 25/25, preserved first failure and 10/10 initial reconciliation. Exact-source hosted checks pass 1,001 Python / 49 Terraform mock / 6 image conditions. The retained catalog and service stay unchanged; private catalog/state/Git backups and exact resource identities are recorded. This creates no delete request, physical fence or removal. Actual AWS fencing/removal/recovery and independent absence proof remain next. The original manual summary is reviewed and published unchanged with exact image/report/source-renderer bindings and all limitations visible; fifteen pairs verify and the fourteen earlier captures are unchanged. The actual service/route and shared project remain retained, with final shared teardown requiring explicit approval.


The [remote acquisition protocol core](docs/WRITER_PROBES.md#coordinate-acquisition-without-moving-credentials) now keeps actual old/later session objects in their original holders while the operator durably records bounded messages. Local verification passes 623 cases including 73 new cases; issuer and acquisition transport responses remain simulated. Partial paired journals block the existing observation path. The dedicated acquisition TLS adapter and actual endpoint/holding-profile integration remain next; actual AWS denial/removal is still pending. All 66 original screenshot/report pairs remain unchanged.


Exact-source [hosted run #79](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39206395348) passes **2,633 Python / 49 Terraform mock / six image checks**, with digest-verified artifacts. Focused and hosted groups overlap. [Source evidence and capture instructions](evidence/service-deletions/README.md#remote-acquisition-protocol-core) distinguish this protocol core from the pending acquisition TLS adapter and actual holder installation.

The [acquisition TLS adapter and completion handoff](evidence/service-deletions/README.md#acquisition-tls-and-completion) now carry the original request, durable begin acknowledgement, bounded result and final saved metadata on one verified local connection. Credentials stay in the original holder; a failed exchange exposes no client executor. Final focused checks pass **666**, including **43 new cases**. Exact-source [run #80](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39255145938) passes **2,676 Python / 49 Terraform mock / six image checks** with digest-verified artifacts. Groups overlap. Real local TLS uses simulated external responses; actual listener/holding profiles and endpoint/certificate distribution remain next. All 68 original screenshot/report pairs stay intact; no AWS change or teardown occurred.
## Recorded AWS catalog

The local portal now offers a separate **Retained AWS · Read only** workspace for the saved create and release records. Health retains its original observation date. See the [workspace guide](docs/PORTAL_WORKSPACES.md) for setup, access boundaries and exact screenshot instructions.
