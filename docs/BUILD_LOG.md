# Build Log

## Local Development Foundation

Date: October 13, 2026.

The repository now separates API, catalog, dispatcher, worker, and CLI code. Python and the build backend are pinned. Local PostgreSQL uses an immutable image, a named volume, loopback-only access, and an ignored password file.

Locked Python installation, all five package imports, script compilation, and Docker Compose configuration validation passed. The database experiment inserted a probe, restarted PostgreSQL, replaced its container, and recovered the same record after both operations. The container identity changed. Runtime inspection confirmed the named catalog volume at the correct data path.

The single local run measured 11.904 seconds for catalog startup, 0.383 seconds for restart recovery, and 6.092 seconds for replacement recovery. Active human effort was not timed, and application deployment is not yet implemented. These measurements establish an initial local observation, not a service objective or a time-saving claim.

Evidence: [initial storage observation](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/993162f902afed858e7bc76466b18a6e0f549092/evidence/local-foundation/local-catalog-check.json), against foundation commit 73cc51c2c203483328c715bc5b1e13945bae16f5. Original execution checksums are retained alongside the normalized source references.

The first package installation could not reach the package index from the restricted environment. Repeating it with network access completed the installation. Docker Desktop was selected for local containers; no alternate runtime was started.

A new-machine check found that uv 0.11.5 lacked the pinned interpreter in its download catalog. uv was upgraded to 0.12.19 and made a minimum project requirement. Downloading Python 3.14.6 into an ignored local directory, installing from an empty cache into a separate environment, and importing all five packages passed. The guide now includes this prerequisite and the exact clone and setup steps.

The local foundation is verified. Local configuration, secrets, and environment files are excluded from version control. Next: define the catalog schema, authenticated API, and CLI. Cloud resources have not been created.

## Verification Record Refresh

Date: October 13, 2026.

The evidence directory now uses a descriptive name, and documentation refers to capabilities rather than a numbered schedule. The catalog check was repeated against the updated source: the record survived restart and replacement, and the container identity changed. This run measured 0.753 seconds for readiness of the existing catalog, 0.403 seconds for restart recovery, and 6.047 seconds for replacement recovery. Its starting conditions differ from the initial run.

A new isolated Python environment using the pinned downloaded interpreter and cached dependencies imported all five packages successfully. [Current reports](../evidence/local-foundation/README.md) identify their committed input source and checksums.

## Authenticated Catalog Requests

Date: October 14, 2026, UTC.

The API now verifies Keycloak access tokens and checks current catalog membership and scopes. The CLI implements device login, team listing, creation, service inspection, operation inspection, bounded progress observation, and local logout. A create transaction saves the service, operation, and pending workflow handoff together. Normalized retries recover the same operation. PostgreSQL constraints prevent duplicate names and overlapping active operations for a service.

Alembic applies schema and permission revisions with the schema owner. The API uses a separate identity limited to reads and acceptance-field inserts. It cannot edit memberships, schema, execution results, or outbox delivery state. API startup requires the expected catalog revision.

All 44 automated checks passed locally. They cover token rejection, scope and team isolation, permission revocation with an existing token, simultaneous retries, name conflicts, controlled outbox-insert failure and rollback, API replacement, migration repetition, and obsolete-schema rejection. Real CLI login through the local provider's HTML forms also passed for the developer, outsider, and reader. The accepted operation and pending handoff survived API process and catalog restarts.

The initial realm import omitted the subject mapper because listing custom scopes suppressed the expected built-in scope. The import now defines that mapper explicitly. The verification helper also needed to model loopback secure-cookie behavior; the exception is limited to local test code. Production CLI and API cookie handling were not weakened. Test-client dependency and migration-path warnings were resolved.

The [operating guide](CATALOG_API.md) covers setup, request semantics, permissions, commands, failure recovery, and intentional local realm replacement. Detailed learning and decisions remain in the separate learning repository. The final verification report identifies its committed source and local measurements. Human effort and service deployment remain unmeasured. Workflow dispatch, release, delete, cloud identity hosting, catalog backup restoration, and AWS resources remain subsequent work.

## Durable Local Workflows

Date: October 14, 2026, UTC.

The dispatcher now leases pending handoffs, pins routing, and starts or reattaches a stable Temporal execution. Workers prepare one receipt, wait for an operator-owned target, and verify its endpoint identity before completion. Separate database identities use constrained functions with run and generation guards. The CLI reports execution steps; structured events correlate operation, workflow, run, and activity attempts.

Implementation: [3193b71](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/3193b71c2104f86a4e15655bfe46bbde9774db04). All 71 tests and 12 live experiment checks passed against its committed source. Dispatcher interruption recovered the same run. Worker interruption after preparation preserved one receipt; interruption after completion recovered the committed result without replacing newer health. Persisted Temporal restart, completed-history replay, permanent endpoint mismatch, and foreign-workflow quarantine also passed. The [verification report](../evidence/workflows/README.md) records the exact run and timing scope.

Source checks identified import-order and formatting issues; those were repaired before the passing committed-source run. The final experiment exercised the actual operator target helper and removed its temporary database and sessions. The history viewing server was stopped after inspection. The previous workflow images have been removed from the current repository files. Screenshots will be captured manually using the [documented checkpoints](EVIDENCE.md).

The normal local catalog now has `catalog_workflows` applied. Temporal Python SDK 1.34.0 ran successfully with the pinned interpreter. The local HTTP fixture proves recovery and identity checks without provisioning a workload. Next: local Kubernetes application delivery and GitOps reconciliation. AWS, Terraform execution, release/delete workflows, and production control-plane restoration remain to be implemented.

## Real Local Application Delivery

Date: October 14, 2026, UTC.

[af21a96](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/af21a9696445a18a2159f15fcf7f37e10e55a22a) adds the maintained Python container, isolated kind cluster, pinned namespace-scoped Argo CD, read-only local Git source, and operator delivery/capture commands. Existing Kubernetes contexts remain unchanged. Application resources use restricted admission, unprivileged containers, read-only filesystems, dropped capabilities, resource limits, probes, and no service-account token.

The committed-source experiment passed 82 tests and 15 live checks with 56 matching input checksums. A real authenticated request completed against a Kubernetes endpoint. Distinct versions, a failed-image rollout preserving the previous replica, Git repair, replica self-healing, permission denials, project rejection, privileged Pod rejection, immutable initial request history, and repeated dependent-resource cleanup passed. [The report](../evidence/local-delivery/README.md) records single-run interval definitions and results. The 4.624-second local provisioning sample uses a running shared cluster and prepared images; it is not an AWS estimate.

The original Redis registry was rate-limited; the same official version was pinned from Docker Hub. A first negative-resource experiment encountered forbidden Role inspection before it reached the AppProject rejection. Read-only Role inspection was added in the application namespace; Role creation and secret access remain denied and tested. Comparing Docker and node image IDs directly also proved inappropriate for these stores; the verification now checks matching filesystem digests and startup configuration and records each identity separately. Loopback HTTP tests require socket access and passed after the restricted execution context was removed.

The check removed its workload, temporary database, sessions, and processes. Shared local delivery components and a separate capture demo remain, with owner and review time recorded. One manually supplied screenshot covers node and Argo startup; other captures remain pending. The [operating guide](LOCAL_DELIVERY.md) gives exact manual commands and holds the failed-image state until recovery is requested. No automatic screenshots were created. Next: dated AWS cost/access preparation, Terraform state and foundations, IAM boundaries, and controlled provisioning before the database-free AWS lifecycle. Optional database and portal scope remain deferred.

The manually supplied application-status and version-endpoint captures were subsequently reviewed. They show the same demonstration UUID, expected desired revision, Synced/Healthy state, a ready replica, and baked version 1.1.0. They are published with original file timestamps and demonstration-specific captions. Failure/recovery captures were subsequently published; cleanup images remain pending. The executable experiment's results are recorded separately.

Supplied failure and recovery screenshots were reviewed and published. They show a Synced/Degraded unavailable-image update preserving the prior ready container, followed by Synced/Healthy at the repair revision. The recovery image still includes the failed pod during cleanup. A subsequent live check showed one ready pod and no failed replacement pod; workload deletion proof remains pending. The captures supplement the measured experiment without adding a manual timing claim.

## AWS access and state preparation

On October 14, 2026, read-only AWS identity and Price List queries succeeded in us-east-1 using the configured non-root operator. Account details remain private. The proposed one-node standard-support EKS setup is about $7.83 per 24 hours under recorded assumptions, including a $0.60 variable-use allowance. Actual usage and grant coverage remain unverified; the $8 daily review threshold is not a spending cap.

Bootstrap defines protected private state storage with versioning, encryption, ownership, transport restrictions, and an account guard. State access emits exact owner-specific state and lock permissions plus scoped workspace discovery. Four mock storage cases and six policy cases passed. CLI/provider versions and Mac/Linux checksums are pinned. No AWS resources were created by these tests or price reads. Real locking, attached role boundaries, effective permission denials, quotas, and shared infrastructure remain pending. [AWS setup](AWS_SETUP.md) gives private input handling, capture commands, and cleanup order; learning explanations remain in the separate repository.

The final committed-source run identifies 24ef50a and twelve verified input files. A real provider plan proposed only six storage/configuration creates, with zero updates or deletes; account validation passed. Its sanitized checksum/scope record is published with a thirty-minute review window. No apply or approval was performed. Regenerate an expired plan before cloud execution rather than treating a historical planning report as current approval.

## Real state storage and isolation

On October 14, 2026, the owner confirmed selected-service credit coverage and accepted proceeding without an independent expiry audit. Operator code in [34a3603](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/34a3603245519da5d4eea07ac776e17dc953b946) binds saved-plan bytes, private inputs, committed source, account/region, allowed scope, and a thirty-minute window. Eighteen guard cases passed. The refreshed six-create plan applied in one 4.507-second interval including private backup. The resulting bucket's six security/configuration checks passed.

A uniquely named $8 daily account-wide gross-cost tracker was created separately from the existing budget, with credits/refunds excluded. No recipients or notifications were added. The tracker is not a spending cap. The bucket and tracker have recorded ownership, review deadline, and cleanup actions; EKS and service infrastructure remain uncreated.

The first live experiment passed locking and denials but failed an incorrect expectation of three state versions after two writes. The initial report and manually captured failed summary are preserved. [8addf2f](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/8addf2f1a7f908be9fa25e49c0501be837c97a39) verifies saved receipt values 1/2 and the latest version instead. Its twenty-one checks passed against twelve matching committed inputs, including concurrent independent locks, rejected same-key contention, state/lock/shared-state denials, operator version reads, service historical-read denial, and exact version/delete-marker cleanup.

[Evidence](../evidence/terraform-storage/README.md) separates the initial failure from the corrected run. Reviewed original manual captures show the reopened plan, live storage settings, initial failed summary, and corrected successful report with matching fixture IDs. Session credentials were held in memory, CLI history was disabled, and raw output/plans/state stayed private. Shared storage remains for the next foundation; permanent runner roles, Job recovery, and partial service provisioning are still open.

## Budget console compatibility

The October 14 console edit saved an 80% actual-cost notification with one email recipient. The initial screenshot showed 0/1 in the verification summary and included the account header; that count did not establish whether the recipient was active, and its original is retained privately rather than published. A later read verified all three actual-cost percentage thresholds and one recipient each. Email confirmation and delivered notifications remain unverified.

The read checker originally assumed CostTypes existed. The console converted the budget to UnblendedCost with a FilterExpression excluding Credit/Refund, so the read failed without changing AWS. The checker now accepts the two documented representations, rejects narrower or conflicting cost bases, and reads threshold/subscriber counts without disclosing addresses. Local cases check incorrect filters, metrics, limits, incomplete pagination, missing recipients, duplicate thresholds, and forecast alerts. A further read showed that the console also includes its primary BillingViewArn. Rejecting every referenced view was too strict; the corrected checker reads view metadata and verifies its primary type, owner, ARN, and health rather than accepting a custom view. Forty-four budget/plan guard cases passed. Subscriber configuration, email activation, and delivered notifications remain separate claims.

## Private routing and EKS service roles

The prepared foundation root uses two supported physical zones, four distinct subnets, private worker routing through one NAT, public internet-gateway routing, a resource-filtered S3 gateway endpoint, and a closed default security group. Separate EKS/EC2 service trust policies attach the cluster policy and node registration/private-image-pull policies; application, CNI, controller, and Terraform runner permissions remain separate work. This root is not applied.

Mock verification checks the route separation, subnet discovery tags, endpoint layer-bucket filter, node policy set, and rejected duplicate/unsupported/unavailable zones and public network range. An initial CIDR-validation string had invalid HCL escaping; it was corrected before validation passed. A read-only preflight helper records supported versions and sampled regional prerequisites without creating resources. These tests and observations do not establish real connectivity, IAM enforcement, reserved capacity, or sufficient pod resources. Add cluster/access/workload identities before starting hourly resources.

## Legacy budget recipient status

The later owner-supplied recipient table shows Active (legacy) with 3 linked alerts. The earlier 0/1 summary was incorrectly treated as requiring address confirmation; the explicit recipient status and AWS documentation resolve that interpretation. No new confirmation is required for this active legacy recipient. A read-only subscriber check privately matched the pictured address to all three project actual-cost alerts at 50%, 80%, and 100%.

The original contains the email address and is retained privately without edits. [The sanitized observation](../evidence/aws-foundations/budget-recipient-status.json) records its hash, file timestamp, review method, current eligibility, and limits. The owner chose to skip an additional public recipient-status capture; the private original and sanitized observation are retained. No verification email was sent, no notification settings changed, and actual threshold delivery remains untested.

## EKS access and addon preparation

The prepared EKS profile now uses explicit API access entries, no implicit creator administration, private API access plus a current-operator IPv4 /32 public allowlist, standard-support Kubernetes, one pinned private AL2023 worker, encrypted disposable root storage and IMDSv2 hop limit one. Node updates use the minimal strategy and can interrupt this single-node demonstration. API/audit/authenticator logging retains seven days.

CNI and storage use separate Pod Identity roles with exact cluster/namespace/service-account trust tags and policies recommended by the pinned addon schema. Strict startup networking requires system policies before CoreDNS/EBS CSI; the initial plan deliberately leaves those ordinary addons disabled. Prepared system policies allow DNS/API paths and the storage identity agent separately from instance metadata. These are configurations, not live enforcement claims.

Twenty-two Terraform mock cases passed. Early mock fixtures returned invalid role ARN strings and empty certificate collections; fixtures were corrected without relaxing real configuration validation. Saved-plan guards reject changed state destinations, broader inputs, foreign/recreated principals, expired/changed selections and unexpected mutations. The operator planner binds committed source and private inputs, checks names for collisions and accepts only the fifty reviewed resource addresses. No foundation apply has been performed. Live permissions, network policies, pod capacity, recovery, full service lifecycle and narrated demonstration remain subsequent work.

## October 14, 2026 — EKS foundation deployment

The owner's initial plan screenshot was inspected and published unmodified, with its historical checksum/source/time caption. That selection expired. Deployment safeguards in 7c829ee recheck exact plan bytes, source/private inputs, actor identity, backend and age, reject competing operations, and preserve exact state versions outside the checkout. Eighty-nine relevant local cases passed, including simulated partial-state results, observer interruption and backup failure. Those cases do not claim a deliberately interrupted real EKS deployment.

Refreshed official prices, budget thresholds/recipient correlation, compatibility, offerings and sampled quotas passed. The extra EKS cluster-count observation showed limit 100 and zero existing clusters. The fresh plan retained the same infrastructure settings with 50 additions and no updates/deletions. It deployed successfully in one 791.984-second process interval; no direct runtime repair was needed. Manual effort and a manual performance baseline were not measured. Final state contained 50 tracked resources, serial 5 and five retained S3 versions; its exact version and a second private recovery copy were preserved.

Live status observed ACTIVE EKS/node group/addons, one private Ready worker, 1930m allocatable CPU, 7276460Ki memory and 110 configured pod slots. The inventory reader in 4b1d339 verified the private running EC2 instance, encrypted disposable 30 GB gp3 root, metadata token/hop settings and selected node policy bindings, plus AWS-managed dependencies. These are readiness/ownership observations, not application isolation or effective permission-denial tests.

The retained fixed profile estimates $6.0992/day before variable usage; the fuller proposed demonstration remains $7.8312/day. Shared hourly infrastructure is now running. At this initial deployment checkpoint, ordinary DNS/storage addons and system policies were pending. The later results below advance that status; independent learner troubleshooting remains pending.

## System networking, addon recovery and runtime proof

On October 14, the owner's initial apply/readiness captures were inspected and published unchanged with hashes, file timestamps and matching report captions. The system installer then applied and read back the exact policy set through the dedicated AWS context. Addon activation was limited to the two previously disabled addons, preserving all other resource addresses.

Two real failures were preserved. The first EBS creation failed after 31.677 seconds because its controller environment repeated AWS_REGION already supplied by the managed template. Removing the duplicate allowed the controller to run, but the first storage-only replacement failed after 1214.445 seconds when the node plugin could not initialize: ordinary pod networking had no matching node DNS/API allowance, while metadata discovery tried IMDS then Kubernetes. The corrected configuration in [97d595a](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/97d595a7c80a7d065f5a0633248ee81d1ce3cf9a) explicitly selects Kubernetes metadata and disables IMDS, with a fourth policy permitting node DNS/API traffic. Its exact failed-addon-only replacement succeeded in 45.933 seconds. Each attempt preserved private exact-version state; the final state tracks 52 addresses and ten observed versions. Apply duration excludes diagnosis/review and later readiness.

The later status observes all five addons ACTIVE and six system pods ready on one private worker. There are 113 passing local guard cases and 22 credential-free Terraform mock cases; these did not replace the managed-addon/live-network investigation.

The first runtime attempt failed before useful traffic/storage proof. An inconsistent privileged fixture was rejected by schema validation, and Docker Hub's S3 layer redirect was outside the endpoint policy's allowed buckets. [f5595b2](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/f5595b236289ba141db4d6a4300c3a473779b5aa) corrects the fixture and mirrors the exact digest into disposable regional ECR without relaxing the endpoint policy. Registry credentials stayed in isolated temporary configuration.

The corrected source b4def6c passed nine real runtime checks: restricted admission, DNS, permitted HTTP response, blocked unapproved HTTP, ordinary-pod metadata timeout, encrypted 1 GiB gp3 ownership, persistence across pod replacement and actual disk/namespace/storage-class cleanup. Provision-and-mount took 7.933 seconds; replacement-and-data-check took 6.836 seconds. DNS/HTTP timings include API/remote-execution overhead. These are single guided samples, with no measured manual effort or manual baseline. Pod replacement is not backup restoration, and a metadata timeout does not independently establish hop-limit enforcement or runner IAM isolation.

The temporary ECR repository was also removed; the retained foundation inventory was refreshed afterward. [Dated reports](../evidence/aws-foundations/README.md) preserve failed and successful attempts separately. The owner's subsequent addon-readiness and runtime-summary screenshots were visually reviewed, matched to source b4def6c and their exact observations, and published with original pixels, hashes, file times and report bindings. The addon image shows aggregate checks; the complete report holds individual versions/pods. The runtime image reopens the recorded experiment rather than establishing a second run. No repeat of these captures is needed. A separate policy-installation image is optional. Next are scoped provisioning Jobs and the database-free AWS create/release/delete lifecycle, followed by the narrated video, billed-cost observations and verified final teardown. Optional database/portal work remains deferred.

## Service runner identity and effective permissions

[4f18e0a](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/4f18e0a5edd678cfefb8ad40830edafc08d178bd) adds the pure Terraform permission contract and an operator-owned EKS experiment. The initial runner can use only its service state/lock and one tagged image repository. Its boundary explicitly blocks IAM administration, role assumption, shared infrastructure and cross-owner objects/repositories. Publishing images belongs to a separate future CI identity.

The first pod started before the newly created association became visible to admission. [d6aaeb5](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/d6aaeb511c7f191326d9121e2abcb51366100cf1) adds bounded server dry-run observation before actual Job creation. The next attempt obtained the intended role but lacked `cmp` in the minimal official CLI image. [4c13889](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/4c13889b2ed68b9a41f2235ac04b6a3a4662f98b) uses a container-verified shell comparison. Both failed reports and private diagnostics remain preserved; both attempts removed their fixtures.

The corrected run passed 22 actual in-pod outcomes plus boundary attachment, the separate simulation group and verified fixture cleanup. Extra fixture-only identity grants remained bounded. All five simulated escalation actions, including PassRole, were explicitly denied; these are distinguished from real API requests. The admission observation took 4.074 seconds and Job observation 62.960 seconds. The latter includes polling/result collection after Job creation, excluding identity setup and cleanup. Manual effort and a baseline were not measured.

There are 132 local guard cases and 30 Terraform contract/mock cases. Exact-digest regional image mirroring, private credentials/logs, restricted pod settings, marker ownership, exact version removal and already-absent recovery targets are documented. The temporary identities, namespace resources, repository/state fixtures and regional image repository are removed; the source image cache and shared foundation remain. [Evidence and limits](../evidence/aws-foundations/README.md) accompany [the operating guide](RUNNER_PERMISSIONS.md). The owner's first failed-attempt and successful 25/25 captures were inspected, matched to their distinct reports and published unchanged with hashes/file times; no repeat is needed. Independent learner explanation remains pending. Delegated Terraform admission, selected-plan execution, adoption and safe interruption still precede the complete AWS service lifecycle.

## Reviewed plans, restricted Jobs and reconnection

On October 14 evening in New York (October 15 UTC), the controlled runner gained a maintained single-repository Terraform root, a pinned offline-provider image, exact saved-plan/approval checks, delegated Job submission, separate Job/pod admission and journaled original-Job adoption. The operator selects immutable plan bundles and policy values; the submitter cannot change the image, command, identity, mounts or writer lifetime. Admission remains fail closed.

Real setup failures were kept: incomplete provider-package hashing, enforcement visibility immediately after installation, and unresolved ConfigMap approval parameters. The image retains the full verified provider package; admission now contains selected values directly and requires paired good acceptance/bad-image rejection. The upstream parameter-cache cause was not established. Local fixtures, including the diagnostic namespace, were removed.

Source da140ba then passed thirty EKS checks: reject altered plan bytes before execution; observe actual admission/RBAC denials; adopt the same Job after a deliberately discarded response; leave it running on observer timeout; create/delete its repository using exact plans; preserve private state versions; and remove owned fixtures. Terraform apply intervals were 3.761/3.647 seconds, excluding setup/init/delay/cleanup. Actual peak memory exceeded the original scheduling request, so 21fbd1b raises that request to 768 MiB with the 1 GiB limit retained and local admission rechecked. This does not prove concurrent capacity or partial-apply recovery.

The separate image repository was removed and subsequent read-only inventory verified fixture absence. The shared EKS/network/backend continue charging. Evidence preserves every attempt, 153 local guard cases, 34 Terraform mock cases and exact source bindings. The original manual summary capture was reviewed against its source, times and result, and published unchanged. Learning lesson 12 and decisions D066–D071 explain approval authority, provider integrity, admission controls and observer/writer separation. Permanent identity provisioning and API/workflow/CI/GitOps integration remain ahead of optional features; full service endpoint/release/deletion, final narrated video, actual billing and verified teardown remain required.


## October 15, 2026 — Managed identities and a real failed apply

The owner's original `terraform-jobs.png` was inspected against its recorded source, runner source, fixture, times, 30/30, groups, measurements and limits, then published without edits and with exact hash/report bindings. Shell username/computer and trailing prior-output lines are visible; cloud identifiers, credentials and full workspace paths are absent. It reopens the completed experiment and needs no repeat.

Implementation 929597e adds a four-resource operator identity root with its own backend, fixed trust/boundary/access contract, role born with the boundary, and tagged association. Source 9579a69 adds deletion guards for live consumers/resources/state. It grants no extra authority to the service runner. The helper binds exact saved plans, source/private inputs/backend, actor/principal incarnation, scope and age, preserves partial state, and blocks unresolved writers without automatically killing them.

The first configuration test accidentally reused prior registry state, so its deliberate condition failed at planning time. The initial report is preserved; f0bcc8b isolates fresh state. All 39 configuration cases then passed without real credentials. The relevant local guard suite passed 176 cases, including 23 new operator safeguards.

The real experiment ran 12:35:08–12:36:51 UTC (08:35–08:36 New York) with 20/20 checks. It created/read back/replanned/deleted the exact identity. The deliberate repository postcondition then produced a real failed apply with one resource and serial-1 state retained. A fresh reviewed no-mutation plan succeeded, preserving the repository ARN and producing serial 2. Delete produced empty serial 3 and actual absence. Apply intervals were 3.229 s identity create, 2.822 s identity delete, 2.117 s expected failure, 1.792 s recovery and 2.102 s repository delete; planning, review/inventory and backups are outside those intervals. No manual baseline was measured.

Later read-only checks verified identity/association/repository absence, empty backed-up state, no current locks and a zero-mutation recovery apply. Empty identity/recovery histories retain 2/3 versions plus private copies for final owned teardown. This tests retained-state postcondition recovery, not a killed EKS Job, pre-state crash, import or restoration. Lesson 13 and D072–D075 explain those distinctions. The supplied original recovery screenshot was later visually reviewed against its source, times, 20/20 and limits, and published unchanged with a hash/report binding. Request/workflow integration and the complete application endpoint/release/deletion remain ahead of optional features; final video, billing and shared teardown remain required.


## October 15, 2026 — Catalog request reaches an AWS Job

Source 9f2cda6 adds an owner-selected runner record, separate cloud database role, generation/run fences and a separate cloud workflow type. Existing local V1 workflow code is unchanged. A durable submission attempt commits before the Kubernetes request; the bounded submission holds the service row lock, and retries read/adopt the original Job rather than start a replacement. The isolated non-root worker contains only allowlisted source, local catalog credentials and a short-lived namespace submitter token. Operator IAM, plan creation and approval remain outside that worker.

Source 97b559c adds operator preparation and the real fixture driver. The first attempt failed before catalog acceptance because the isolated Temporal CLI required an explicit user environment for its resource detector. Its zero-check failure and owned-container cleanup are preserved separately. Source 8406f70 sets USER/HOME without broadening privileges and then passes 18 live checks from 14:10:16 to 14:12:37 UTC. The original Job survives a worker kill after external creation but before catalog UID commit. The replacement adopts the same UID, the trusted runner creates its exact repository, and cloud plus prior local V1 histories replay. Application state stays running/waiting_deployment with unknown health.

One sample measured 72.176 seconds from catalog acceptance to recorded repository readiness, including operator preparation and the deliberate fault; 13.196 seconds from worker kill to that record; and 3.638 seconds for Terraform create. Image builds and earlier fixture startup are excluded from acceptance timing. Manual effort, a manual baseline and application deployment time remain unknown. These are neither deployment-speed nor speedup claims.

All 281 local unit/PostgreSQL integration tests passed against matching source/test bytes. The existing local catalog was privately backed up and forward-migrated; counts and row hashes of its five business tables remained unchanged. Backup restoration was not tested. The temporary worker/Temporal containers, isolated database, service repository, identity, namespace and admission objects were removed. The separate runner-image repository was also removed. Source 46bbd1c independently verifies 13 cleanup conditions and empty serial-2 service/identity states, each with two retained versions and private exact copies.

The reviewed operator-recovery image is published without pixel changes. The supplied original cloud-workflow summary was also visually reviewed against both source revisions, fixture/operation/service IDs, times, 18/18, 6/6 isolation, timings and limits, and published unchanged with exact bindings. Neither capture needs a repeat. [The operating guide](CLOUD_WORKFLOWS.md), reports and Lesson 14/D076–D080 explain the boundary. CI/GitOps and a real AWS application endpoint/release/deletion remain next. Approval refresh/revocation, interrupted Terraform writers, pre-state crashes, restoration, production hosting and broader capacity remain open. Shared infrastructure continues charging; video, actual billing and final owned teardown remain required.


## October 15, 2026 — Delivery tooling and environment retention

GitHub Actions is selected for the next test/build/publication pipeline. The intended flow uses a scoped OIDC publisher, immutable image digest, authenticated current-generation result, then Argo CD and endpoint verification. No Actions workflow or publisher role has been created by this documentation change. Official billing/OIDC references and the remaining verification are in [the delivery plan](CONTINUOUS_DELIVERY.md).

The working project environment will remain available after the demonstration for further features. Final project/shared-resource teardown now requires explicit owner approval after review of exact resources, backups/data retention and expected charge changes. This supersedes the earlier assumption that demonstration completion would lead directly to final removal. Disposable verification fixture cleanup remains scoped to those fixtures. Shared infrastructure continues charging while retained; final teardown proof remains pending until separately approved and executed.


## October 15, 2026 — Hosted checks and a signed workflow identity

Source 345484c adds a pinned GitHub Actions workflow with read-only push/PR checks and a separate manual main-only OIDC job. The source/runtime/dependency pins, explicit report paths, one-day artifact retention and bounded disposable container keep verification separate from AWS authority. The Terraform helper accepts a separate report destination so hosted runs cannot accidentally reuse historical evidence. No AWS role, publisher permission or image upload was added.

Local source checks and 301 unit/PostgreSQL cases passed, including twenty new identity-binding rejection cases. The Linux application-image smoke check passed six conditions locally. Workflow syntax passed a checksum-verified actionlint 1.7.12. Hosted push run 1 then passed 301 Python cases, 39 Terraform mock cases and six actual container checks. Manual run 2 repeated those checks and verified GitHub's real signed token against the immutable repository/owner subject, main ref, workflow/source and exact run attempt. No raw token was stored or printed. All three downloaded artifact archives matched their GitHub digests and run/source metadata.

Push/manual elapsed intervals were 138/143 seconds from run creation to the final successful job; Python execution took 8.259/8.231 seconds and image builds 9.617/10.482 seconds. Human effort, a manual baseline, actual GitHub charges and AWS deployment time remain unknown. Account billing usage required an unavailable permission; no token scope or billing setting was changed. These are checks/build timings, not application delivery.

[The dated evidence](../evidence/continuous-delivery/README.md) preserves selected reports while raw artifacts/logs remain private. The original manual screenshot is visually reviewed and published unchanged: correct repository/run #2, both green jobs, all checks steps and 1m59s. Source/ref are absent from that job-detail view and bound through the separate API report. Capture metadata records the original hash/file time and exact report binding; no repeat is needed. Lesson 15 and D083–D085 explain job authority, signed identity, immutable pins, bounded artifact collection and observer/writer differences. AWS publication/trusted digest acceptance/GitOps remain next; the working cloud environment is retained for further features and final teardown requires explicit owner approval.


## October 15, 2026 — Scoped AWS image publication

Source 0c38e06 separates the retained GitHub provider from operator-owned service publisher identity. The publisher role is born with its boundary and receives only selected repository image actions plus the required global registry-login action. The workflow verifies actual signed immutable identity, exact successful source checks, builds/tests one restricted image, requests a 15-minute session and verifies actual ECR manifest/configuration digests. Candidate validation binds the actual run/artifact to current locked catalog intent. No permanent AWS keys or IAM/state/cleanup grants enter the job.

The first run stopped at policy readback before dispatch. AWS returned a single trust action as a string rather than a one-item list. Source 9446711 normalizes equivalent action/resource forms while retaining exact principals, conditions and permission values. The next hosted branch run verified signed identity but failed the expected-denial check; its original unexpected CLI code was not retained. A local invalid-token reproduction observed stdin JSON ParamValidation. Source f65a803 uses a direct regional TLS POST with strict response/expiration checks and sanitized error codes. The local reproduction supports, but does not independently establish, the original hosted cause. Both failed reports, digest-verified branch artifact and owned cleanup reports are preserved.

Hosted source f65a803 passes 359 Python unit/PostgreSQL tests, 43 Terraform mock cases across nine roots and six container checks. The fresh publication fixture passes 10/10 overall checks: real foreign-ref denial, actual scoped upload/permission denials, principal incarnation, independent digest, current candidate/stale generation, unchanged application status and owned cleanup. The foreign-ref job passes two checks; the main job passes fourteen. Wrong audience, IAM administration, service-state metadata, other-repository read/upload and image deletion all receive the expected real service errors. All publication archives match their original GitHub digests and source/run metadata.

The main publication script took 22.908 seconds; its hosted run took 40 seconds from creation to job completion. The complete fixture took 220.825 seconds including operator preparation, both runs, candidate checks and cleanup. These are single guided samples, with manual effort/baseline, actual charges and AWS deployment speed unknown. The operation remains accepted and health unknown; persistent product result admission and desired Git publication are still needed.

A separate read-only audit passes sixteen absence/state/lock/retention checks. The exact uploaded image, two repositories, publisher identity, temporary secrets/branch and isolated database are removed. Empty serial-2 states, two versions each and verified private backups remain; the shared provider, working EKS cluster and Ready worker remain deployed. Final project teardown still requires explicit owner approval. The publisher-summary screenshot is pending manual capture and original-pixel review. Lesson 16 and D086–D090 explain the design and failures; learner answers/reproduction remain pending.


## October 15, 2026 — Durable verified-build admission

The original publisher summary capture was reviewed against source f65a803, all IDs, original times, digest, both run IDs, 10/10 and four limitations, then published without pixel edits. Hash/dimensions/file time/report binding are retained. No repeat is needed.

Source 022d4de adds immutable build selection and original-run binding, a constrained build-verifier DB identity, authenticated original attempt/job/artifact reads and bounded strict receipt decoding. The database rechecks current intent and expiry after all network reads, then inserts the immutable result and one pending deployment handoff in one transaction. Same-proof retries recover the existing result; changed proofs fail. API/local/cloud workers cannot admit builds or change the selection. Dedicated verifier hosting/OS isolation and the Git consumer remain separate work.

All 421 Python tests pass locally and on GitHub, including 24 new PostgreSQL transaction/permission cases and 38 artifact/identity parser cases. Real local tests cover simultaneous deliveries, generation changes while admission waits, conflicting/expired/stale proofs, and rollback when the handoff insert fails. Hosted verification also passes the existing 43 Terraform mocks and six container checks.

Before forward migration, an exported-snapshot custom backup and readable archive listing were preserved privately. All eight retained catalog tables have identical counts and row-set checksums afterward; the three new tables are empty. Backup restoration was not tested. Existing workflow function contracts remain unchanged; the cloud worker image must be rebuilt before use with the new revision.

The fresh source-bound experiment passes seventeen conditions using actual GitHub/AWS publication and artifact reads. Its verifier exits after committing and before replying; a second process observes/re-verifies the same proof and returns a duplicate with one pending handoff. Actual runtime-role admission attempts fail, a conflicting digest fails, and the database rejects the old proof after generation changes. The fixture leaves application state accepted/health unknown. This advances durable admission, not desired Git publication or the AWS endpoint. Disposable resources were removed; the working environment remains retained. Independent cleanup/metadata reports and original-source bindings are in the dated evidence index.

The original build-result screenshot was subsequently reviewed against source 022d4de, all IDs, original UTC times, digest, run IDs, 17/17 and four limitations, then published unchanged. Its original and renamed file hashes match, with metadata and exact report binding recorded. No repeat is needed. Lesson 17/D091–D095 explain selection authority, trusted artifact import, transaction atomicity, duplicate delivery and the external Git fence still required. Independent learner answers, actual billing, video, broader restoration/recovery and explicitly approved final teardown remain pending.


## October 15, 2026 — Fenced desired Git publication

Source d2a6410 adds a separate publisher database role, immutable Git destination selection, expected-parent/candidate/bundle reservation and durable unresolved-writer gate. It creates fixed digest-bound manifests in a private object cache, validates their paths/content/parent and publishes only that candidate under an explicit expected-value lease. Unknown replies retain the gate across database disconnection; readback adopts the original commit without another publication. Current intent is rechecked after preparation, before the durable reservation. Branch resets, lost cache reconstruction, dedicated GitHub credentials/protection and deployed hosting remain explicit limitations.

The first real fixture published one desired commit and recovered its catalog record, but correctly failed at 12/18 overall conditions because its completion probe tried accepted directly to succeeded. Two intended gate errors and one existing invalid-transition error were observed. Independent GitHub/catalog readback confirmed the original published result before scoped cleanup; seventeen absence/state/retention conditions passed. Original failed evidence is preserved.

Source 3d5998b corrects the probe to enter running inside the same transaction before attempting success, and saves detailed observations before a helper assertion can fail. Local tests now cover success, failure and cancellation gates; all 445 tests pass. The production publication and migration code are unchanged by this probe correction. The retained catalog was backed up and forward-migrated with eleven original table row sets unchanged and two new empty tables. The backup archive listing was readable; restoration remains untested.

The corrected hosted run passes 445 Python cases, 43 Terraform mocks and six container checks. The fresh actual fixture `482c33213a04` passes eighteen overall conditions and eight nested Git recovery conditions: post-push child exit, committed gate, all three intended denials, original-commit adoption without another write, duplicate recovery, one-commit/five-path comparison and unchanged application status. Independent cleanup passes seventeen conditions. All owned disposable branches/AWS resources/temporary configuration/catalog are gone; the working environment remains retained.

The whole experiment takes 245.194926 seconds. The replay publisher call takes 0.518588 seconds, excluding earlier fault detection/readback/denial work; total fault-to-recovery, human effort/baseline, AWS endpoint speed and actual charges remain unknown. Original failed evidence, corrected proof, source-bound hosted artifacts and actual API intervals are preserved in the dated delivery index. Lesson 18 and D096–D100 explain the design and failed probe; learner answers remain pending. The original manual summary capture is reviewed against source 3d5998b, IDs, original UTC times, digest, both runs, original Git commit, 18/18, 8/8, replay interval and all four limitations. It is published without pixel edits, with hash/dimensions/file time and exact report binding. No repeat is needed. AWS Argo/registry binding and endpoint/release/developer deletion remain the next integration work before optional features.


## October 15, 2026 — AWS GitOps and observed health

The first installation at source 8a6453b stopped on S3 HTTP 403 image-layer downloads. The endpoint filter omitted the observed public registry layer prefixes. Source 6617d9f adds a full-plan guard allowing only an in-place policy update and exact read-only prefixes; 0 creates, 1 update and 0 deletes were applied with exact state backups. The initial direct-JSON readback remained failed because AWS returned single actions as strings; existing narrow scalar/list normalization then verifies 5/5 policy/route/backup conditions. The assisted installation retry reuses the original key and replaces only two verified owned startup pods with UID preconditions. Three controller pods are Ready. This is not unattended installation recovery or a measured total recovery interval.

The first application fixture remains failed at 13/19 with ten completed AWS checks: a terminating Ready predecessor and Ready replacement legitimately overlapped after drift repair. It stopped before pod-loss injection. The corrected source waits for one Ready active Pod and a different UID after loss, with seven regression cases. Explicit reconciliation removes the original Application/dependents before registry cleanup; 23 independent absence/state/retention checks pass. Its endpoint interval is retained, while its drift interval was not saved before the later failure and remains unknown.

A second fixture remains failed at 3/19 after an unknown denied-ref dispatch error. No matching run was visible, and the response detail was not retained. The unique ref is retired, empty repositories removed, then the exact publisher identity and matching secrets removed under existing operator guards. The pending dispatch remains recorded as unknown-aborted; 23 independent cleanup/retention observations pass. This does not prove no delayed denied-ref CI execution or charge can appear. The old resource names are not reused.

Corrected source fd0fe77 passes 484 local/hosted Python cases, 43 Terraform mocks and six container checks. The fresh fixture c6860f1b4bef passes 19 grouped, eight nested Git and twelve nested AWS conditions. Application submission to its first verified tunnel response took 9.098913 seconds; replica-drift repair 7.245856; pod-loss repair 32.710868. The full experiment took 383.539559 seconds. These are single guided samples with distinct boundaries, not manual speedup or availability claims. Twenty-three independent cleanup/retention observations pass. [The evidence index](../evidence/continuous-delivery/README.md) retains every failed attempt separately, source/run/artifact bindings, measurements and exact owned cleanup.

Public routing, unattended workflow completion, developer release/deletion, broader recovery/restoration, independent learner work, video and actual billing remain pending. Existing AWS/local resources and the original Git repository key stay deployed. The owner-supplied original AWS summary is now reviewed against its exact source/report, IDs/times, 19/19, 8/8, 12/12, digest/run/Git identities, response, intervals and all four limitations. It is published unchanged with hash/dimensions/file time and report binding. All five original capture/report pairs are verified; no repeat is needed. Final shared teardown remains unapproved.

## Public routing and target withdrawal

- Implemented operator-owned ALB infrastructure and a separate registrar with regional reads and tagged target registration only. Private workers and administration remain separate from sample HTTP exposure.
- Preserved the first optional-cert-manager discovery failure; corrected selection to the two pinned CRDs and installed one Ready registrar with its own Pod Identity, boundary, RBAC, policies and private webhook TLS.
- Source `546259ff17dcdc808bf283ef9dcfe6cd20c0f7bc`: hosted 523 Python tests, 49 Terraform mock cases and six container checks pass. Original source CI/artifact receipts remain distinct.
- Actual fixture `d4b8cc0a20a0` passes 20/20 overall, 8/8 Git, 12/12 AWS and 12/12 public-routing conditions; independent inventory 34/34. External release identity, actual wrong-tag denial, Pod replacement and real 503 withdrawal pass.
- Observed route preparation-to-response 194.204042s and public Pod recovery 19.379452s. Named intervals exclude different work; human effort, manual baseline and charges remain unknown.
- Disposable ALB/targets/security rules/application/publisher resources removed, state versions/backups retained. Working shared environment, registrar and AWS-managed ELB service role retained. No final teardown approval requested.
- Reviewed the owner-supplied original public summary against source `546259f`, exact report/IDs/times, all counts, release responses, intervals, HTTP/removed-route result and four limitations. Published unchanged with image/report/renderer hashes, dimensions, file metadata and privacy review. All six image/report pairs verify; the previous five are unchanged. This reopens recorded history without a new runtime result.
- Next: durable unattended Application intent/unknown-writer coordination, workflow completion, subsequent release and developer deletion; optional database/portal wait.

## Conditional Application updates and process recovery

- Source `bb58f24` adds an owner-selected existing Application anchor, pinned published Git revision, separate constrained publisher role and durable UID/version-conditional write records. Unresolved attempts block newer generation, absent intent and terminal operation transitions.
- The local suite passes 578 tests, including 41 new PostgreSQL/recovery and 14 HTTP/profile contracts. Exact-source hosted run `38851809525` also passes 578 Python tests, 49 Terraform mocks and six image checks, with original run/job/artifact/source bindings verified. The manual identity job is correctly skipped on push. The paused local Kubernetes experiment passes 21/21 conditions; independent cleanup/retention readback passes 11/11.
- A real scoped token receives create/delete/other-Application/Secret denials. Actual version competition fences a delayed patch. A child exits after accepted-update readback; another process adopts its original write without repatching. Delayed old requests also fail against absence and a replacement UID.
- Recovery readback before exit to catalog resolution: 0.039508s; whole local fixture: 1.741602s. These are single paused metadata observations with synthetic build/Git rows, not workload or AWS deployment timings. Manual effort, baseline and actual bills remain unknown.
- The additive retained-catalog migration preserves all 13 existing table row sets and adds two empty tables. Exact exported-snapshot private archive and listing verify; restoration remains untested. Existing V1 workflow definitions are unchanged.
- Only the disposable local Application/identity/database/token/profile are removed. Shared local and AWS infrastructure remain deployed; no AWS operation or final shared teardown occurred. The owner-supplied original summary is reviewed against source `bb58f24`, exact report/IDs/UTC bounds, synthetic revision, recovery boundary, 21/21 and all four limitations, then published unchanged. Original hash/dimensions/file metadata and report/renderer binding are recorded; all seven image/report pairs verify and the earlier six are unchanged. Reopened paused metadata history adds no new runtime or workflow result.
- Next: integrate endpoint identity/readiness and durable workflow completion, then subsequent developer release/deletion. Admission field restrictions, publisher isolation/hosting and credential rotation remain open.

## Release evidence and durable completion notification

- Source `a66737a` adds immutable endpoint selection, constrained verifier authority, bounded exact-release/Argo observations and one atomic proof/notification transaction. Completion rechecks current intent and fresh evidence, while existing V1 workflow definitions stay unchanged.
- An initial local migration test caught SQLAlchemy interpreting a literal port as a bind parameter; character-class syntax fixes it before any retained migration. Corrected local and hosted suites pass 646 cases, including 36 new real SQL and 32 protocol/worker cases. Hosted Terraform/image checks pass 49/6 with original source/job/archive bindings.
- Actual fixture `dd8597c434fc` passes 18/18; independent absence/history-retention checks pass 9/9. The verifier exits after proof commit, notifier after accepted signal and worker after result commit. The original run recovers one immutable result, performs no HTTP request for terminal recovery and replays. Closed-run notification acknowledgement sends no second signal.
- Worker restart-to-result 12.967269s; proof checkpoint-to-ack 13.880261s; whole local fixture 17.412464s. The actual history records a heartbeat retry and sticky workflow-task schedule-to-start timeout. These are single local observations with synthetic build/Git/Application-health inputs; no AWS completion or latency objective is claimed.
- The retained migration preserves all 15 previous table row sets and adds three empty tables. An exact private 111,011-byte exported-snapshot archive and listing verify; restoration remains open. Five owned processes, the HTTP thread and isolated database are removed; private histories and the shared local/AWS environment remain retained.
- Lesson 22/D117–D123 explain proof authority, atomic handoff, pinned signals, freshness, replay versus external recovery, DNS pinning and historical results. The original summary is reviewed and published with unchanged pixels; the later filename correction has matching before/after hashes, with exact source/report/renderer binding, IDs/UTC bounds, local result, recovery boundaries, 18/18 and complete limitations. Original hash/dimensions/file metadata are recorded; all eight image/report pairs verify and the earlier seven remain unchanged. This reopens local history with synthetic deployment inputs and adds no new timing sample or AWS completion. Independent exercises, actual AWS completion, release/developer deletion, isolation/admission, restoration, billing and video remain pending.

## Read-only AWS Application observer

- Source `b654b8a` adds a separate named GET-only ServiceAccount/Role/binding and a source-bound disposable EKS experiment. Fifteen new contract/cleanup/report-preservation cases pass; the full local suite passes 661 in 76.92s. Source checks and formatting pass.
- Actual EKS fixture `83562cf9162c` passes 17/17: exact Application UID read, two overlapping short-lived tokens, eight real 403 denials, binding removal denying both tokens, account deletion invalidating both and five-object cleanup. Independent absence/unexpired-token readback passes 9/9. No new workload or endpoint is created.
- Probe-only intervals after confirmed binding/account removal are 0.147552s and 7.026770s; deletion calls/readback are excluded. These are single observations, not guarantees. The previous worker evidence is unchanged; the compatible rebuilt image passes eight isolated import/configuration/credential-boundary checks without a live workflow.
- The endpoint recovery capture's later filename correction preserves its exact pixels/hash; earlier seven captures/report pairs remain unchanged. The original observer summary is reviewed against its exact source/report/IDs/UTC bounds, token expiry timestamps, eight denials, both probe intervals, 17/17 and all four limitations, then published unchanged. Original hash/dimensions/file time and renderer binding are recorded; all nine image/report pairs verify and the earlier eight are unchanged. Reopened paused metadata history adds no new timing sample, workload, endpoint or workflow result.
- Actual AWS workflow completion, developer release/deletion, continuous isolated hosting/rotation, field admission, restoration, actual billing, video and independent exercises remain open. Shared local/AWS services remain retained; final shared teardown is unapproved.

Exact-source [GitHub run 38858177106](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38858177106) passes 661 Python cases, 49 Terraform mocks and six application-image conditions. Original run/job/source associations and the artifact archive digest are authenticated. The manual identity job is correctly skipped on push; this run makes no new publisher role-assumption or upload claim.

## Temporal startup flag correction

The first full-completion attempt at source `7bb96b9`, fixture `71ffdb15e664`, stops before runner preparation because the pinned Temporal CLI rejects `--ui-disable`. The earlier substring check incorrectly matched `--ui-disable-news-fetch`. The actual supported flag is `--headless`; startup now checks whole flag tokens before creating the workflow fixture. Two regression cases distinguish exact support from that misleading prefix. All 29 relevant fixture/receipt cases pass, and private traceback capture is added for future failures.

The [original failure](../evidence/continuous-delivery/aws-completion-initial-failure.json) remains unchanged. [Sixteen actual reconciliation checks](../evidence/continuous-delivery/aws-completion-initial-reconciliation.json) verify an accepted but unbound request, zero outbox attempts, no selected runner or request directory, no publication/secret writes, no service repository/roles/namespace and the owned server exited with code 1. The request/outbox/service observations and logs remain private. Only the failed attempt's stopped container and isolated catalog are removed. No workflow is reset or rebound; no successful application result is claimed. The separate fresh runner registry and shared working environment remain retained for the corrected experiment.

## Original AWS workflow completion and cleanup order

Source `362bf89`, fixture `6b6ec80d8eee`, completes the same original AWS workflow after configuration recovery. The worker correctly rejects a container name outside its existing profile. Correcting the name and replacing only its exited worker retains the server/store, original workflow/run, approved Job, image, hardening and credential mounts. The allowlist is unchanged. A contract test now passes the integrator's server name through the actual worker guard; the permanent constructor uses the supported name.

Actual hosted run `38887456438` publishes one image and build admission succeeds. An operator continuation misses a local variable after that checkpoint; the failed checkpoint is preserved, then the same admitted build is used without another request, dispatch or upload. Pinned Git/Application/public endpoint proof completes original run `01a14438-4368-79a4-9670-daed63594e20`. Independent catalog readback passes 7/7 and actual history readback 9/9: one terminal result, one observation/acknowledged notification, one deployment-ready signal, unchanged V1 definitions and the original run.

The identity cleanup guard then correctly refuses removal while the service repository still exists. Reconciliation follows the required repository-before-identity order and retains all safeguards. All nine grouped checks finish successfully. The permanent cleanup callback now runs after service repositories are removed and before publisher/catalog removal; tests cover successful ordering and a failing callback retaining the catalog. Independent final resource absence remains a separate audit. The shared environment is retained.

The existing AWS helper's historical `application_complete` field was not populated by the new callback in this recorded run. Its original false value is retained; actual completion is established by the original workflow result, catalog and history readbacks. Future helper results derive that field from the successful completion callback. The concise review selects status/identity fields, omits connection details and captions the verification-through-history-audit interval accurately.

## Final AWS create readback and evidence

Independent catalog readback passes 7/7; actual original history passes 9/9 with 44 events, one terminal result and one deployment-ready signal. The reconciled final report passes 9/9 grouped with 12/12 AWS and 12/12 public-routing conditions. Independent final absence/retention passes 46/46. The separate fresh runner registry is removed and read back absent, 6/6, without changing the legacy runner-image evidence. Shared EKS/Argo/registrar/OIDC/key and private histories/state backups remain.

The original final raw report is preserved privately. The published selection removes only three endpoint copies with explicit provenance; all measured facts and failures remain unchanged. Exact-source hosted corrective verification passes 693 Python cases, 49 Terraform mocks and six image checks, authenticated by run/source/archive digest. This is source verification, not a fresh live rerun. Named intervals and limitations are documented. The owner-supplied original summary is visually reviewed against the exact source/report, IDs, result, intervals/boundary, counts and limitations, then published unchanged. Its original hash/dimensions/file time and separate experiment/renderer source bindings are recorded; all ten image/report pairs verify and the previous nine remain unchanged. Learning explanations/decisions are maintained separately and six new exercises remain unanswered. Next work is developer release/deletion; final shared teardown remains unapproved.

## Generation-checked developer changes

Added explicit API/CLI release/delete requests and a constrained catalog transition. Current writer membership, shared request-key serialization, expected generation and existing writer guards prevent conflicting intent. One transaction advances generation, resets unverified current health, records immutable inputs and inserts a held handoff. Prior terminal rows are unchanged. API/runtime roles cannot bypass the hold; the dispatcher skips it and existing workers reject the reserved lifecycle types. A failed handoff rolls back all intent changes. Dedicated executors and actual subsequent release/deletion remain pending.

Local verification covers concurrent retries and competing actions, stale/changed inputs, permission/revocation checks, unsupported profiles, transaction rollback, current-health reset and CLI lost-response keys. A source-bound real local login/CLI/HTTP experiment and backed-up retained migration are prepared for observation. No new AWS action is claimed. The previous ten original captures remain unchanged.

An overlapping developer test invocation encountered three setup errors while both suites altered shared PostgreSQL roles. The full suite passes 731 cases. Run integration suites sequentially against this local server; the raw setup logs remain private because SQL diagnostics can contain credential literals. The final strengthened request/CLI subset then passes 48/48 in 8.18s when run alone. The earlier full run was before that fixture strengthening; exact-source hosted verification is recorded separately. This setup issue is not a passed request or AWS recovery observation.

## Actual held-request observation

Source `b5600d0d860cbfa6bdec2359b136b8e2d31aa7d3`, fixture `5e65b88521dc`, passes 18/18 actual local provider/CLI/HTTP/SQL conditions and 14/14 independent catalog/absence/retention readbacks. The release and delete both record generation 2 with held dispatch and unverified current health. One real competing delete receives 202 while its release competitor receives 409. API restart recovers the same release operation; an injected handoff failure rolls back intent and a repaired retry succeeds. Four synthetic prior successful operations remain unchanged, and four current operations each have one zero-attempt held handoff. Neither executor nor an actual AWS release/deletion runs.

The retained migration preserves all eighteen original-column row sets, with an exact 134,912-byte private exported-snapshot backup/listing and 0.068560s migration/readback interval. The retained outbox has zero rows; independent schema readback establishes its new `ready` default. Backup presence/listing is not restore. The experiment records 0.184258s release response, 0.191905s delete response and 0.684310s API restart/replayed acceptance. Active effort/manual baseline remain unknown. Both fixture API processes/listener, isolated catalog and three local session files are absent; shared catalog/provider and all ten earlier image/report pairs remain. The original manually supplied request summary is visually reviewed against its exact source/report/IDs, held intent, conflict results, timings, 18/18 and all limitations, then published unchanged with original hash/dimensions/file time and renderer binding. Eleven image/report pairs verify across both evidence directories; the previous ten are unchanged. Reopened history adds no new experiment, timing sample, deployment or removal. Dedicated executors, actual AWS release/deletion and the remaining broader work remain open.

Exact-source [GitHub run 38901014846](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38901014846) passes 731 Python cases, 49 Terraform mocks and six image checks at `b5600d0`. Run/job/source associations and the retained artifact archive digest are authenticated. The manual identity job is correctly skipped on push; verification performs no publisher role assumption, image upload or application deployment. Later documentation commits have different heads and are not covered by this source-specific run.

## Dedicated release execution

A new immutable activation record joins the next release to the previous verified generation and original provisioning operation. Owner-only activation fixes source, publisher identity, branch, Application UID, endpoint, namespace and queue. A constrained release role cannot create runner Jobs or activate requests. Existing create V1 definitions remain byte-for-byte unchanged.

The local recovery helper uses actual Docker/PostgreSQL/Temporal with explicitly synthetic external deployment evidence. It preserves incomplete journals and original reports, tests signal-only refusal, notification acknowledgement interruption and worker exit after SQL success, then requires original-run recovery and history replay before owned cleanup. Actual execution, retained migration and hosted checks are recorded separately after observation. Actual subsequent AWS release and developer deletion remain pending.

The first local execution attempt at `37933ef` stops at the administrator connection before database creation. The helper incorrectly connects to the not-yet-created fixture database. The failed report is preserved; six independent reconciliation checks confirm no fixture database/container, dispatch or run. The correction connects through the retained administrator database for both creation and deletion. No workflow reset or AWS mutation occurs. The release image passes eight offline checks; the retained migration preserves all eighteen original table row sets with a verified private 141,157-byte snapshot archive/listing. Restoration remains untested. Full local regression passes 788 cases; correction-specific fixture/protocol checks pass 20.

## Local release recovery observed

Corrected source `15a9d9a`, fixture `1c98750f3869`, passes 18/18 local Docker/PostgreSQL/Temporal checks and independent audit 34/34. Earlier create and all external build/Git/Application/endpoint evidence are synthetic; no actual AWS release occurs. A bare signal returns to waiting, valid admitted proof commits generation-two success, and the actual worker exits 47 before its activity reply. A same-image replacement recovers original run `01a1457e-1463-71fe-b692-3b46a40493fc`; the 49-event history independently replays, and closed-run acknowledgement adds no signal. Prior create/runner records are unchanged.

Request-method/pool latency is 0.010610s; acceptance-through-result 8.035302s includes deliberate waits/setup; replacement-launch-through-original-result is 15.759894s. These are local recovery samples, not deployment speed. All eighteen retained row sets, private backups and 275 earlier evidence files remain unchanged, including eleven captures. The owned three containers/catalog are removed after reconciliation; shared local/AWS services remain. [Evidence](../evidence/service-releases/README.md) preserves the pre-execution failure, corrected source, image checks, limits and reviewed unchanged original capture. Actual subsequent AWS release/deletion and independent learner exercises remain pending.

Exact-source [GitHub run 38930335894](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38930335894) passes 788 Python cases, 49 Terraform mocks and six application-image checks at `15a9d9a`. Original source/run/job associations and the artifact archive digest are authenticated. The push identity job is correctly skipped; this verifies source without a publisher role assumption, upload or actual AWS application release. Local full regression was at `37933ef`; the corrected fixture/protocol subset passes 20. Image inputs remain unchanged between the image-build and corrected experiment sources. Later documentation heads are not covered by this exact-source run.

The [owner-supplied original capture](../evidence/service-releases/screenshots/execution-checks.png) is reviewed and published unchanged. Its synthetic-deployment classification, exact source/fixture/service/prior-operation/release-operation/original-run IDs, original UTC bounds, generation-two result with synthetic Git/image identities, all three intervals, 49 history events, same-image flag, success, 18/18 and all four limitations match the saved report. Wrapped text is complete. [Capture metadata](../evidence/service-releases/captures.json) binds original hash, dimensions, file time, exact report and renderer to source `15a9d9a`. File time does not independently establish capture time. Reopened history adds no fresh experiment, timing sample, deployment, resource removal or live inventory. Twelve image/report pairs now verify across the three evidence directories; the earlier eleven are unchanged. No repeat is needed.

## Preparing the actual subsequent AWS release

A separate integration retains a real create through a later verified source release. It reuses the existing durable build/Git/Application/endpoint boundaries and records physical ownership before/after. Publication dispatch now carries the selected generation and journal; create-worker rebuilds refuse to replace original evidence. A retained session reuses its original Temporal port, and a not-yet-selected runner remains a wait condition. Actual cloud readback confirms one Ready node and an available Argo controller; this preflight creates no service. Actual create/release results will be recorded only after observation. Earlier reports/captures and shared infrastructure remain retained.

## Actual release integration connection checkpoint

Source `4c80895` passes authenticated hosted 802/49/6 verification. The rebuilt create worker passes seven offline checks and a fresh owned runner image is pushed. The attempted fresh create stops before runner preparation because the current operator-address observations differ from the selected exact address; operator identity matches. Eight independent readbacks confirm one accepted unbound request, zero outbox attempts and no runner, build, Application or route. The original local catalog/Temporal store and separate runner-image registry remain tracked and retained; no service lifecycle success is claimed. [Reports](../evidence/service-releases/README.md#actual-aws-integration-preparation-and-connection-refusal) preserve the failed attempt and exact-source checks.

Connection validation now precedes runtime/image setup. Narrow recovery guards permit only the same original accepted/unbound checkpoint and preserve the failed report; 34 focused checks pass. After the owner disconnected the VPN, the existing exact connection and all four system-policy checks passed; no access policy or guard changed. Recovery-source verification and continuation of the original request are next. Actual subsequent AWS release/deletion remain pending. All twelve captures and shared infrastructure remain retained; final shared teardown requires explicit approval.

## Actual create retained for subsequent release

The same accepted request now completes at source `3c06fe6`: [actual create](../evidence/service-releases/aws-create-identity-recovery-check.json) passes 5/5 and [independent live readback/history audit](../evidence/service-releases/aws-create-identity-recovery-independent-audit.json) passes 17/17. Service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61`, operation `099ffe7e-af5e-4a75-aabb-17ebaba89b18`, original run `01a145ec-da2e-7cf5-96d3-98ec32fc0bbc`, hosted publication `38946043511`. Its 44-event history replays independently. Real public health/version, registry digest, Argo revision and the SQL/SDK/Temporal result agree. Ownership/result/runner snapshots are retained privately for comparison with generation two.

The original request was accepted at `4c80895`; its operator-address refusal remains failed and unchanged. After the owner disconnected the VPN, the exact existing connection passed without an access-policy change. The next attempt timed out in a read-only IAM policy collision check before Terraform apply. [Five independent absence checks](../evidence/service-releases/aws-create-identity-readback.json) confirmed no identity/state/association effects before continuation. The unchanged maintained source statements then continued the same request/server through normal fresh plan/ownership guards. Both original failed reports remain separate; no request or workflow was reset/replaced. Failure traces now use report-specific filenames for future attempts.

Acceptance through result is 2168.181861s, including the VPN pause, source verification, failed read and operator recovery. Publication-sequence start through result is 285.674321s, including hosted build, Git, Application, new ALB provisioning and endpoint proof. These are overlapping single samples, not an availability objective, speedup or later-release timing. Manual effort, a comparable baseline and actual bills remain unknown.

The real service, public route, two service repositories (one denial fixture), scoped publisher/runner identities, images, local runtime/catalog and private state/history remain retained for release and developer-deletion checks. Shared final teardown is unapproved and retained resources continue charging. The actual subsequent release is still pending; all twelve previous captures remain unchanged. No new capture is requested before the release is audited.

## Actual subsequent AWS release verified

Source `5cf7f14` passes actual AWS release 12/12 and independent live/history audit 22/22; exact-source hosted verification passes 810/49/6. Same-service generation two serves the admitted source/digest through the unchanged route, preserves original create/runner records and recovers the same release run after actual worker exit 47. Its 33-event history independently replays without provisioning activities. [Original identities, intervals and limits](../evidence/service-releases/README.md#actual-subsequent-aws-release-verified) distinguish this operator integration from unattended hosting.

Developer deletion is next and its requests remain held; optional database/portal work stays deferred. The actual service/route, identities, images, scoped publication configuration and local runtime/history remain retained. Shared final teardown is unapproved. The [original release capture](../evidence/service-releases/screenshots/aws-release-checks.png) is reviewed and published unchanged, with exact source/report/renderer binding and all limitations visible. Thirteen pairs verify; the previous twelve are unchanged. TLS, field admission, rotation/hosting, restoration, bills, video and independent exercises remain open.

## Interactive portal requirements recorded

Expanded the existing Developer portal item without moving any roadmap capability. [The plan](DEVELOPER_PORTAL.md) captures the animated Journey/inspector/timeline, recorded replay, execution/resource/trust maps, dashboard/service views, supported forms, live/demo isolation, motion/accessibility and verification/evidence requirements. The actual API/auth/catalog inspection identifies missing operation-list/event/history/evidence read models and an explicit browser-client binding requirement. The already verified release supersedes the older supplied held-only summary; deletion remains the next implementation task.

This is documentation only. No frontend or dependency is created, no API/workflow/infrastructure behavior changes, no new runtime check or cloud operation is claimed, and no historical evidence is modified. Existing sequence and retained-resource/explicit-teardown rules remain in force. Portal browser tests, screenshots and walkthrough are future deliverables rather than completed checks.

## Ordered deletion completion

Added owner-only deletion activation/reservation, an immutable ownership/retention plan, seven ordered action intents, separately admitted recent absence proofs and a retained tombstone result. A dedicated versioned workflow/worker and verifier identity preserve existing create/release definitions. Dispatcher routing recognizes absent intent only for deletion; endpoint-deployment notifications explicitly exclude it. Completion accepts no worker-supplied success payload and cannot proceed from a signal alone.

Initial focused setup exposed SQL text parameter parsing inside an ARN pattern; a subsequent regression exposed an omitted old provisioning state in the additive constraint. Both diagnostics remain private and failed; the pattern and full original state list are corrected. The first corrected full local suite passes 923 cases in 215.412 seconds. Final-inventory refresh adds one regression: the complete final suite passes 924 in 200.776 seconds with no failures/errors/skips. A faulty notification memo test stub in the refresh subset is corrected; its failed diagnostic is retained privately. The two initial transaction/tombstone smoke checks also pass. Hosted regression, image, migration and actual container recovery observations are recorded separately when complete. The actual cloud removal adapter is still pending. No shared project teardown is authorized; all earlier evidence and the real working service remain retained.

## First local deletion admission stopped

Source `17ccaa3` passes hosted 924/49/6 with authenticated artifact bindings, and its deletion worker passes eight offline checks. Both retained catalogs preserve nineteen original-column row sets through backed-up migration; all four new deletion tables are empty. The actual isolated local run reaches its first reserved action, then rejects the first synthetic proof as `STALE_DELETE_PROOF`. The failed report and original running database/server/store/worker remain retained with zero proofs admitted; no actual AWS removal occurs. The historical database clock at admission is not independently recorded, so the cause is unconfirmed.

Added a narrow, independently guarded continuation for the same running request/action/run. It requires committed source, compatible image, original plan/prior records, unchanged zero-proof checkpoint, exact owned runtime/memo and bounded current clock readbacks, with separate immutable recovery evidence. Strict freshness guards and original histories remain unchanged. New focused recovery/profile/fixture guards pass 39 without PostgreSQL initialization; full corrective-source hosted verification is recorded separately when complete. Actual continuation is still pending.

## Local deletion completion recovered

The [guarded original-run continuation](../evidence/service-deletions/README.md#original-local-deletion-run-recovered) at `1668650` passes 15/15, with independent saved-evidence/absence/retention audit 36/36. Seven ordered action intents retain eight synthetic observations, including two final inventories and stale-ack fencing. A real worker exit 47 after SQL tombstone commit recovers the same original run/image; 43 history events independently replay. The first failed report and eight checkpoint readbacks remain separate. The historical first freshness-refusal cause remains unconfirmed.

Exact-source hosted verification passes 933/49/6; local earlier core full regression passes 924 and corrective guards 39. Both retained catalogs preserve nineteen original-column row sets after verified private backup/listing; restoration remains untested. Only owned local fixture containers/catalog are removed after reconciliation. The actual generation-two AWS service/route and shared project remain retained; no actual AWS removal is established. Its external adapter remains next, with optional scope still deferred. Final shared teardown requires explicit owner approval. [The original manual recovery capture](../evidence/service-deletions/README.md#original-recovery-capture-reviewed) is reviewed and published unchanged with exact report/source-renderer bindings and visible limitations. Fourteen image/report pairs verify; all thirteen earlier pairs and records remain unchanged. Reopening the report adds no fresh experiment, timing sample or live inventory.


## Retained AWS ownership preparation

Added a committed-source, read-only observer before external deletion actions. It checks the retained generation-two catalog, fixed resource/state scope, original UIDs/RoleIds/route IDs, all selected image receipts and paginated publication runs; it preserves consistent catalog, versioned state and Git history backups. A saved private selection cannot authorize removal. Fifty-seven focused guard cases pass locally. Full hosted verification and the live AWS preparation result are recorded separately after observation. The actual publisher fence/removal executor and independent AWS absence proof remain pending; shared teardown remains unapproved.


## Correct the network-policy observation contract

Exact-source CI at `56e9ca9` passes authenticated 990 Python / 49 Terraform mock / 6 image checks. The actual read-only observer passes six initial conditions, then refuses a network policy because it checked for the service ID in the wrong metadata label. The existing manifest uses a pod selector and a delivery-owner label; Kubernetes omits empty egress lists. Preserve that failed report and its private archive/state backups. The corrected check compares the real manifest contract and traffic semantics. Eleven new negative/reobservation cases bring the local focused total to 68. A guarded separate observation writes new report/journal/backup paths and binds the original failure; it performs no request/fence/removal. Corrective-source hosted verification and fresh observation remain pending.


## AWS deletion ownership preparation observed

The [separate read-only observation](../evidence/service-deletions/README.md#fresh-aws-preparation-observed) at `8eecb48` passes 20/20 with independent saved-evidence/fresh-presence review 25/25. The first failed six-condition report and separate 10/10 initial reconciliation remain preserved. All 23 catalog tables stay unchanged; a private consistent archive/listing, five owned versioned state copies with 17 managed resources, 17 selected Kubernetes objects, exact prior Git head/bundle and a complete closed publication-run inventory are recorded. Independent review checks 21 selected/shared UIDs and retained repository/publisher/ALB presence, with a Git bundle verified in an empty store. Restoration remains untested.

Exact-source hosted verification passes 1,001 Python / 49 Terraform mock / 6 image conditions. No delete request, activation, physical publisher fence, resource removal or deployment runs. A saved inventory is historical and authorizes no removal; fresh intent/incarnation/specification/writer/lock checks and an effective fence remain necessary before an action. Actual external removal/recovery and independent absence proof remain next in the unchanged sequence. The actual service/route and shared project remain retained and chargeable; final shared teardown requires explicit approval. [The original preparation capture](../evidence/service-deletions/README.md#original-aws-preparation-capture-reviewed) is reviewed and published unchanged with exact image/report/source-renderer bindings and visible limitations. Fifteen image/report pairs verify; the fourteen earlier pairs and records are unchanged. Reopening the summary adds no fresh inventory or removal.


## Publication barrier implementation

Added a service-scoped IAM/repository policy component and an isolated live check, before using it against the retained service. Twenty-eight new fault/ownership guard cases pass locally (96 with the existing inventory subset). These cover lost replies, durable action recovery, absent uncertain readback, replaced identities, authority drift, conflicting policies, ordering, persistence failure and incomplete policy lists. The component does not authorize deletion or replace the pending removal adapter. Hosted verification and actual AWS behavior remain separate pending observations.


### Initial AWS setup timeout

The first isolated attempt at `78b4703` passes its first precondition, creates the new empty repository and operator-trusted role, then its initial `PutRolePolicy` for `PublishOwnImages` times out. Neither physical fence is attempted. Preserve the failed 1/18 report, original journal, resources and private trace. A separate readback finds the same RoleId/repository creation and no visible baseline grant or fence. That readback does not prove whether the timed-out call reached AWS.

`make publication-fence-resume` is restricted to that exact setup-timeout checkpoint and the same fixture. It rechecks original catalog/artifact bytes, exact role/repository incarnations, tags, trust, permissions and absence of fence actions. Only the identical repository-scoped baseline grant may be dispatched again, with a durable repair marker. A delayed first call writes the same policy slot/value and cannot remove the separate unconditional deny installed later. This is an explicitly idempotent setup repair; it is not an exactly-once claim and does not relax the physical fence's no-blind-retry rule. Any foreign policy, advanced action, replacement or new report refuses continuation. The separate recovery report binds the failed source/report/trace; it never overwrites the failed attempt. Ten additional guard cases pass locally (38 new fence cases; 106 with inventory). Corrective hosted verification and actual continuation remain pending.


## Repository policy format correction

The same-fixture continuation at `10295c0` passes twelve conditions: original setup identity/grant reconciliation, baseline uploads, the accepted identity deny with injected lost reply and read-only recovery, and live upload denials for both existing and fresh unexpired sessions. The operator can still upload before the repository barrier. ECR then rejects `SetRepositoryPolicy` with `InvalidParameterException`; the continuation remains failed 12/20. The exact original report, trace, action journal and selected resources remain preserved. Fresh readback sees the original role/repository, installed identity barrier and no repository policy.

The original policy used the repository ARN as `Resource`. The correction follows AWS's [repository-policy examples](https://docs.aws.amazon.com/AmazonECR/latest/userguide/repository-policy-examples.html): `Resource: "*"` is scoped by attachment to the selected repository, while the adapter separately pins the exact ARN/creation identity and sends only that repository name. It is not a wildcard identity grant. Seven additional local cases cover attachment scope and refusal of an unrelated/advanced rejection (45 fence cases; 113 with inventory).

`make publication-fence-repository-resume` requires the exact definitive rejection and original policy fingerprints, unchanged retained catalog/artifacts, original role/repository and a fresh absent repository-policy read. A separate corrected action journal inherits the verified identity observation and binds the rejected predecessor hash; no identity policy is repeated. Old session proofs remain saved at the prior source because those in-memory credentials are not restored. New live checks must separately prove new-session and operator denial, read access, original empty-fixture cleanup and retained resources. Hosted verification and actual corrected continuation are pending. `make publication-fence-review` selects this final separate report only after it exists. Final shared teardown remains unapproved.


## Read-only IAM transport interruption

The corrected source `bbf1c71` passes authenticated hosted 1,046 Python / 49 Terraform mock / 6 image checks. Its actual attempt passes two preconditions, then `ListRolePolicies` exceeds the 35-second command limit before a new policy action is created. Preserve that failed 2/16 report, journal and snapshots. The existing identity barrier and definitively rejected predecessor remain unchanged; no corrected repository write or cleanup runs.

AWS commands now have a 90-second process limit, with automatic CLI request retry still disabled. Only the read-only ownership snapshot may repeat once after a command timeout or unclassified CLI failure. Permission/ownership failures and incomplete lists remain refusals. Policy writes are never retried by this wrapper. `make publication-fence-read-resume` requires the exact two-condition read-timeout checkpoint, an empty dispatch list, no action journal or cleanup, matching source/IDs and the original read-only command trace. It creates separate report/journal paths for the same original fixture and preserves every earlier failure. Seven new local cases pass (52 fence cases; 120 with inventory). Hosted verification and actual continuation remain pending.


## Publication fence: verified identity boundary, unresolved repository policy

Source `e85b860234aeb20d838e2a3e521402ef8ab33f55` passes hosted 1,053 Python / 49 Terraform mock / 6 image checks; focused local verification passes 120 and Ruff passes 176 files. The actual latest continuation remains failed 7/16, following earlier failed 1/18 setup, 12/20 identity/repository and 2/16 read-only attempts. The installed identity barrier, existing/fresh session denials and lost-reply recovery are observed at the earlier named source; the repository barrier is still rejected. Changing ARN to Resource wildcard did not establish a fix. Offline serialization passes 4/4 with no AWS request/credentials, and generic Access Analyzer reports no findings. ECR-specific cause remains unresolved.

The separate partial independent audit passes 22/22: 119 source blobs, preserved failures, fresh isolated identity deny/absent repository policy and retained original service/shared-resource/catalog evidence. This does not make a failed experiment successful or prove repository fencing, cleanup or absence. The same empty isolated fixture remains retained. An exact single-request diagnostic omitting Resource is prepared for explicit operator approval; it is unexecuted and authorizes no shared change or teardown. See [the checkpoint and proposal](../evidence/service-deletions/README.md#publication-fence-checkpoint-and-unresolved-ecr-policy). Actual writer drain/removal/absence remains ahead of optional work in the existing sequence. No new screenshot is requested until an observed checkpoint is ready.


## Approved single-request diagnostic

The owner-approved request at `477cba3` is accepted exactly once with `Resource` omitted. Exact policy readback and three operator/new-session upload-initiation denial rounds succeed. The new session is bound to the original RoleId and unexpired at each denial. The original run then remains **failed 16/17** because its final read assertion wrongly expected the absent layer in `failures`; ECR actually returns `layers: [{layerAvailability: UNAVAILABLE, layerDigest: requestedDigest}]` with an empty failures list. Preserve that report and journal unchanged.

Exact-source hosted verification passes 1,063 Python / 49 Terraform mock / 6 image checks. Local focused verification passes 137, including ten approval-scope/refusal cases and seven corrected-read regressions. The separate **read-only** audit at corrected read source `966ca12` passes 25/25 and verifies the actual empty-image/UNAVAILABLE-layer response plus retained catalog/artifacts that the stopped run did not reach. No request is resent. It checks: committed source and single-dispatch reconciliation, current isolated policy/ownership, all 23 retained catalog tables, original real role/repository/active route and 21 selected/shared Kubernetes UIDs. It independently repeats operator denial; the three new-session rounds remain saved observations. All fifteen earlier capture/report pairs and original failure artifacts stay unchanged. This is not a complete independently reimplemented cloud inventory.

The four earlier failed reports remain failed 1/18, 12/20, 2/16 and 7/16; the new approved run remains failed 16/17 despite its accepted policy and observed denials. Their existing-session/lost-reply evidence stays bound to its earlier source/time; old credentials are not replayed. The immutable preparation proposal still records its original unexecuted state; the separate approved execution receipt records this later action. The corrected assertion is committed separately and is not a rerun of the AWS diagnostic. No identity-policy write, image payload, real-service change, cleanup or shared teardown occurs. The isolated fixture and actual generation-two service/shared environment remain retained and chargeable. Final shared teardown requires separate explicit owner approval after inventory, backup/retention and cost review.

At that recorded diagnostic checkpoint the maintained policy component still generated the rejected Resource form; the subsequent source correction is recorded below. Full writer draining and actual service-removal/recovery/absence remain ahead of optional scope in the existing sequence. Full image push/pull, old registry tokens, all four denied actions, in-flight requests and restoration remain untested here.

Corrected read-assertion source `966ca12` separately passes authenticated hosted **1,070 Python / 49 Terraform mock / 6 image checks**. The accepted AWS request was executed at `477cba3`, whose separate hosted result is 1,063/49/6. The corrected source is not a new live diagnostic: the original failed 16/17 report and the one-request approval remain unchanged.

[Approved diagnostic and retention review](../evidence/service-deletions/README.md#approved-single-request-diagnostic).


## Original diagnostic capture reviewed

The [original diagnostic capture](../evidence/service-deletions/README.md#original-approved-diagnostic-capture-reviewed) is reviewed and published unchanged, with exact image/report/source-renderer bindings and all five limitations visible. It preserves the failed 16/17 result alongside the accepted single policy write and three denial rounds. Sixteen image/report pairs now verify; the fifteen earlier originals and their records stay unchanged. Reopening the summary adds no fresh AWS action or cleanup; the separate 25/25 audit and hosted verification are not newly displayed screenshot checks.


## Accepted repository policy generation

The maintained repository-policy generator at `c08db31` now emits the exact no-`Resource` document accepted by the saved one-request ECR diagnostic. The API request still selects the exact repository; its deny keeps the same four upload/publication actions and every principal. The publisher identity deny, including its `Resource: "*"`, is unchanged. An independent syntax-tree comparison confirms that removing the repository Resource member is the policy module's only code change.

Nine new regression cases bring local focused verification to **146**: six old ARN/wildcard journal cases across intent/dispatched/observed states, new-format repository lost-reply recovery without a second write, uncertain absent readback without resending, and equality with the saved accepted request. Existing checks continue to refuse preexisting policies without owned intent, changed resources, policy disappearance and incomplete reads. The adapter still sends the exact repository name and no force flag. Exact-source hosted verification passes **1,079 Python / 49 Terraform mock / 6 image checks**.

The separate offline comparison passes **9/9**; independent local source/preservation review passes **7/7**, binding eleven committed inputs and preserving all 38 original private fixture artifacts, all 357 earlier non-Markdown evidence files and all sixteen original image/report pairs. A further **3/3 offline reconciliation** feeds both original saved rejected-action journals to the updated controller: both refuse before any API call or journal save. The saved installed-policy snapshot also refuses adoption without durable original intent. This compares source to saved evidence; it makes **zero AWS calls** and establishes no fresh policy acceptance, denial, deployment, inventory or removal.

An old action hash identifies its old exact document. The generator change does not convert that action into a new request: old journals remain refused and unchanged. Even a matching installed policy is not adopted into a controller journal without its original durable intent. The consumed one-request approval is not renewed. No policy is written, no new session is issued, and no cleanup runs. The original approved report remains failed 16/17; its separate saved 25/25 read-only review and all earlier failures remain unchanged.

The next engineering work is the remaining current-intent/writer/state-lock gate and ordered external removal/recovery/absence adapter. Optional features keep their existing position. The real service and shared project remain retained and chargeable; final shared teardown still requires explicit owner approval after inventory, backup/retention and cost review. This source correction grants no new live mutation authority.

[Source and saved-evidence comparison](../evidence/service-deletions/README.md#accepted-repository-policy-generation).


## Current-action and delayed-writer guard

The new operator-side guard at `5bf38d3` reads the original reserved deletion action through the existing owner-only catalog locks. It checks current absent intent, running original workflow, exact generation/plan/action/run/namespace, prior successful/provisioning identities, retention and complete predecessor proofs. It neither reserves actions nor admits proof, changes schema or adds runtime-role grants.

A second check compares the selected service's settled writer rows with fresh Git and Application observations. It refuses an old exact-parent Git push whose parent is the current head, or an old UID/version patch whose expected version is still current, even if the row claims to be settled. Changed branch/head, Application UID/specification/ownership, unresolved/duplicate/foreign rows and old/future observations refuse readiness. Both catalog and physical observations must be within 30 seconds, with no more than five seconds of future clock skew.

Local verification passes **211 unit cases and 14 PostgreSQL cases**. Of these, 65 unit and 14 PostgreSQL cases are new; exact-source hosted verification passes **1,158 Python / 49 Terraform mock / 6 image checks**. The PostgreSQL cases prove runtime-role refusal, action binding, transaction consistency under both autocommit settings, service/operation locks held during collection and released afterward, and preservation of existing action/proof counts. A combined real test-catalog/local-Git/simulated-Application case passes the precondition check but is rejected as complete `writers_fenced` proof by SQL. Its check names intentionally do not satisfy that larger receipt.

This is a current-action and delayed-deployment-request guard, not a complete writer drain or removal executor. It does not prove physical credential fencing, stopped publication/runner work, Terraform state exclusion or AWS absence. Collection locks end on return; a fresh observation is not a durable lease over a later cloud call. The eventual executor must recheck immediately before effects, use conditional requests, serialize its action and reconcile an uncertain reply against the original resource.

The delivery branch can contain multiple services. Later Git retirement must preserve the shared branch and unrelated files, using a fresh expected-parent lease to remove only `services/<service-id>/...`. Another service may advance the branch and require reconciliation. No branch deletion is implemented or authorized here.

All 38 original private fixture records, 363 earlier non-Markdown evidence files and sixteen original capture/report pairs remain unchanged. No AWS API call, policy write, removal or retained-catalog migration runs. The earlier failed 16/17 diagnostic and separate saved 25/25 read-only review are not replayed or relabeled; the one-request approval remains consumed. Full physical fencing, state-lock exclusion and conditional external removal/recovery/absence remain next in the existing sequence. Optional features remain deferred in their existing position; final shared teardown still requires explicit owner approval after inventory, backup/retention and cost review.

[Verification and capture instructions](../evidence/service-deletions/README.md#current-action-and-delayed-writer-guard).


## Original guard capture reviewed

The [original guard verification capture](../evidence/service-deletions/README.md#original-guard-verification-capture-reviewed) is reviewed and published unchanged, with exact image/report/source-renderer and Makefile bindings and all six limitations visible. Seventeen image/report pairs now verify; all sixteen earlier originals and their records stay unchanged. This reopens saved local/hosted tests and adds no fresh experiment, timing sample or AWS inventory. Full writer drain remains unproven and the external removal adapter is not connected. No repeat capture is needed. Remaining physical fencing, state exclusion and conditional removal/recovery/absence keep their existing order; final shared teardown still requires explicit owner approval.


## Read original runner Jobs and stopped containers

Added runner rows to the existing read-only catalog snapshot and a Kubernetes GET-only Job/Pod reader. Stable original identity, complete unfiltered inventories and terminated container statuses are required. Ninety-six new cases pass: 94 unit and two PostgreSQL. Local focused groups pass 173 unit/16 PostgreSQL; hosted exact-source verification passes 1254/49/6. Counts overlap.

The initial sandbox denial and two draft test-envelope failures remain separately saved. No live Kubernetes/AWS inventory or mutation ran. Complete credential fencing, publication closure and Terraform state exclusion remain open. [Implementation, receipts and limits](../evidence/service-deletions/README.md#original-runner-job-and-pod-observations).


## Persist operator intent before launch

Closed the Popen-before-journal crash window in operator apply. Durable starting intent now precedes launch; running binds the original PID, and stopped follows its observed exit. Uncertain launches continue to block after observer loss or later child exit. Native Terraform locking and existing caller serialization remain enabled.

Local 199 cases pass, including 47 new cases and three real owned process faults. Hosted exact-source checks pass 1301/49/6. Apply-path cloud/process dependencies are simulated; no Terraform apply or AWS change runs. [Evidence, limits and manual capture instructions](../evidence/service-deletions/README.md#operator-launch-intent-before-process-creation).


## Original operator review capture saved

Reviewed the owner-supplied original against the saved summary, including the three process-fault results, no-effect flags and all six limitations. Original pixels are unchanged and image/report/source bindings are recorded. Eighteen pairs verify; all seventeen earlier captures and records remain unchanged. No new runtime test or cloud operation ran. [Capture and boundaries](../evidence/service-deletions/README.md#original-operator-writer-capture-reviewed).


## Bind runner denial to current action and state

Added a single-service runner IAM controller with exact RoleId/authority and retained-state-version checks. Durable dispatch precedes the one policy call; uncertain outcomes reconcile through reads without resending. The common IAM reader now refuses duplicate tags/attachments. Seventy new mocked cases and one real catalog refusal pass; final focused local checks are 132 and hosted exact-source verification is 1372/49/6. Initial fixture mistakes were corrected without weakening catalog physical-binding constraints. No AWS operation or cleanup ran. [Evidence and capture instructions](../evidence/service-deletions/README.md#runner-iam-action-and-state-binding).


## Inspect every publication attempt

Added selected-service build rows to the owner-only action snapshot and a GET-only observer for complete publication history, every attempt and stable before/after inventories. Seventy new unit cases and two actual PostgreSQL cases verify conservative refusal and the narrower SQL-proof boundary. Final local checks pass 137; hosted exact-source checks pass 1444/49/6. GitHub responses are simulated; no live history collection, cloud mutation or retained-environment cleanup runs. [Receipts and manual capture](../evidence/service-deletions/README.md#publication-history-and-original-attempt-observation).


## Check EKS association details before runner denial

Added complete configured-cluster association lists/full descriptions, state/owner/trust validation, direct/target-role reuse checks and a fresh association callback in the runner deny controller. Version-two runner journals pin the association; version-one records refuse without rewrite. A post-dispatch ownership read blocks newly observed reuse before the single policy call. Final local checks pass 176, including 44 new mocked cases; hosted exact-source checks pass 1488/49/6. No live AWS operation or retained-environment cleanup runs. [Receipts and capture instructions](../evidence/service-deletions/README.md#runner-association-inventory-and-fence-binding).


## Reserve service state before connecting removal

Added a native S3 service-state reservation bound to the original deletion action and retained current state version. Persist dispatch before the single conditional lock request, then reconcile uncertain replies by reading only; lost journal acknowledgements require a restart with the original record. Tests include 66 new unit cases, two real local catalog refusals and an actual Terraform lock conflict against loopback, with prior regressions preserved. This introduces no AWS write or runtime grant. Lock handoff, physical enforcement, other roots and the live removal executor remain open. [Exact report and boundaries](../evidence/service-deletions/README.md#native-service-state-reservation-verification).


Hosted run #50 verifies source `900056b` with 1,556 Python, 49 Terraform mock and six image checks. The artifact digest and source/run bindings are authenticated; raw reports are retained privately. The identity job is correctly skipped. New screenshot review remains pending; the previous 22 originals are unchanged. [Selected receipts](../evidence/service-deletions/README.md#native-service-state-reservation-verification).


## Keep one reservation journal across controllers

Added an owner-only append-only catalog store and revision-based persistence for native reservation controllers. It preserves the original action/selection/lock identity, refuses stale saves and retains uncertain dispatches after connection or process loss. Final local verification passes 49 new SQL/migration cases plus 244 unit regressions; the broader overlapping catalog pass and corrected harness failures stay recorded separately. An actual client exits after a committed dispatch, without a cloud call. The additive schema and new exact revision are prepared, with no retained migration or runtime restart. Normal launcher admission, native lock handoff and physical enforcement remain open. [Reports and limits](../evidence/service-deletions/README.md#shared-reservation-journal-verification).


Hosted run #51 verifies source `6b90a8f` with 1,605 Python, 49 Terraform mock and six image checks. Authenticated artifact/source/run bindings and private raw reports are recorded. The publishing-identity job is correctly skipped. New capture review remains pending; all 23 earlier originals stay unchanged. [Receipts](../evidence/service-deletions/README.md#shared-reservation-journal-verification).


## Check the original catalog before a rollout

Added read-only original-column and logical row-multiset comparison. An actual disposable exported-snapshot archive restores into a fresh destination and preserves 23 tables, 166 columns and eight fixture rows through upgrade and repeat. Fifteen new PostgreSQL cases plus two existing migration regressions pass. Damaged archives, changed original values/definitions, partial row security and unsafe snapshot contexts refuse; concurrent commits and session formats are checked. No retained catalog/image or cloud operation changes. [Evidence and limits](../evidence/service-deletions/README.md#catalog-restore-and-rollout-preparation).


Authenticated hosted run #53 verifies exact source `648c8e8` with **1,620 Python / 49 Terraform mock / 6 image checks**. Repository/source/run/job/archive digest/JUnit associations and private raw reports are recorded. Publishing identity is correctly skipped. This performs no AWS publication/deployment or retained catalog/image rollout. [Selected reports and pending manual capture](../evidence/service-deletions/README.md#catalog-restore-and-rollout-preparation).


## Prepare new worker images beside the retained ones

Built three local linux/amd64 images from maintained allowlists with 36 offline checks, nine real isolated SQL revision-marker cases and thirteen guard tests. The initial probe-call API error is preserved as a failed attempt; correcting its pool options changes no worker guard or workflow definition. All three current-image selections and nine retained container IDs/images/start times remain unchanged. No retained migration, worker restart, cloud request or image upload occurs. [Results and limits](../evidence/service-deletions/README.md#worker-image-preparation-verification).


Authenticated hosted run #55 verifies corrected source `f397c8b` with **1,633 Python / 49 Terraform mock / six application-image checks**. Exact source/run/job/archive digest/JUnit associations are verified and raw reports saved privately; publishing identity is skipped. The separate actual local worker image/SQL observations and initial failed probe are not relabeled as hosted worker deployment. [Receipts and capture instructions](../evidence/service-deletions/README.md#worker-image-preparation-verification).


## Restore retained data before changing its catalog revision

Restored fresh default/AWS-release catalog archives into two guarded copies, preserving 23 tables, 166 original columns and five/36 rows per selection, plus original catalog object definitions and ACLs. Only copies are upgraded. Prepared images pass 36 read-only revision/grant/refusal checks, and three saved histories replay offline. Seventeen source/identity/object guard cases pass. Both copies are removed without FORCE after unchanged-source checks; archives remain private and retained runtimes/image selections stay intact. A read-only preflight type-cast correction is recorded. [Evidence and limits](../evidence/service-deletions/README.md#retained-catalog-restore-and-compatibility-rehearsal).


Authenticated hosted run #56 verifies source `a6a5f57` with **1,650 Python / 49 Terraform mock / six application-image checks**. Repository/source/run/job/archive digest/JUnit associations are verified and raw reports retained privately. Publishing identity is skipped. This source checkpoint does not relabel the separate actual local retained-data restores, image probes or saved replay as hosted production recovery. [Receipts and manual capture instructions](../evidence/service-deletions/README.md#retained-catalog-restore-and-compatibility-rehearsal).


Reviewed and published both original run #56 captures unchanged: one identifies the repository/title and 1,650 collected tests, while the other visibly records 1,650 passed. Both match saved job/test outcomes and durations. Exact source/run/job associations come from authenticated saved reports because neither image includes an address bar. Thirty-one image/report pairs verify, preserving all twenty-nine earlier originals and records. This adds no experiment, local restore observation, impact sample or retained runtime rollout. [Review and metadata](../evidence/service-deletions/README.md#original-retained-restore-verification-captures-reviewed).


Prepared the retained catalog/worker maintenance controller at `e14150a`. Thirty-four new local checks pass, including five actual disposable PostgreSQL cases for closed admission, successful/repeated migration, transactional failure, wrong destination/transaction and changed identity/session refusal. Authenticated hosted source verification passes 1,684/49/6. Live retained cutover awaits explicit operator approval. Read-only comparisons confirm both original catalog snapshots/object inventories, open admission, nine running containers, historical image selectors, 425 prior evidence files, 38 original private action artifacts and 31 original capture/report pairs remain unchanged. Two completed server-side histories are no longer served; 24-hour configured retention and preserved private histories are recorded separately. [Evidence and capture instructions](../evidence/service-deletions/README.md#coordinated-catalog-maintenance-preparation).


Reconciled one approved retained catalog window after preserving two failures and the unsuccessful original-image restarts. Both catalogs now use `catalog_state_reservations` with original five/36 rows and recorded objects preserved; new journals are empty and admission open. Two prepared replacements have four fresh pollers and twelve passing runtime permission checks. Control now runs outside selected catalogs, and denial verification binds the actual libpq message to admission identity without requiring SQLSTATE. The corrected fixture avoids unnecessary shared-role initialization. Final local cases pass 39; authenticated exact-source hosted run #59 passes 1,689/49/6. The cancelled intermediate run is not counted as passing. [Failures, corrections, measurements and capture instructions](../evidence/service-deletions/README.md#approved-catalog-window-reconciled).


Reviewed and published three original catalog-window captures unchanged: run #59 header/collected-test view, final 1,689-passed view, and the two replacement container rows. Saved authenticated metadata supplies exact source/run/job bindings absent from hosted pixels; the runtime view's short container IDs and image prefixes match the saved replacement receipt. Thirty-four original image/report pairs verify, preserving all thirty-one earlier originals and records. This adds no experiment, timing sample, live inventory or maintenance authority. Both operational failures and the fixture-scope correction remain explicit. [Capture review](../evidence/service-deletions/README.md#original-catalog-window-captures-reviewed).


## Shared admission before operator Terraform launch

Added owner-only immutable SQL launch journals and a reservation-append guard under the same physical bucket/state-key lock. The launcher binds an explicitly selected catalog identity into review, commits intent before its local process starts, and retains starting/running/failed or uncertain attempts without expiry or retry. Native Terraform locking stays enabled; all five service-specific profiles share service admission.

Final focused local cases pass 143, corrected launch/reservation conflicts pass 25, and the five concurrent-role fixture setup errors pass sequentially. The earlier broader local run records 1,770 passes and five setup errors with seven fixed-default-port cases deselected; it began before final test additions. Hosted exact-source verification passes 1,785/49/6. Initial different-bucket fixture failures, the interrupted obsolete run and overlapping role-initializer errors remain private and separately hashed. These are not distinct case totals to add.

Fresh read-only checks preserve the retained catalogs' five/36 original rows, original columns/objects and current revision, plus nine existing running container identities/images/start times. Only the generated, identity-checked disposable test server was removed. The new migration is not retained deployment; the consumed maintenance controller is not rerun. [Operating guide](OPERATOR_ADMISSION.md) and [evidence](../evidence/service-deletions/README.md#operator-launch-admission-verification). No AWS API, IAM write, native live lock/handoff, Terraform apply or resource removal occurred.


The [two original admission verification captures](../evidence/service-deletions/README.md#original-operator-admission-captures-reviewed) are reviewed and published without edits or renaming. Complementary views show run #60 with 1,785 collected/passed tests; neither includes an address bar or repository header. Exact saved report/workflow bindings supply fields outside the images. Thirty-six pairs verify, preserving all thirty-four earlier originals and records. No new experiment, runtime query, retained rollout or cloud operation is established. No repeat capture is needed.


## Prepare the admission revision without replacing retained workers

Build three allowlisted local images and expand schema-marker coverage to target/current/older/empty cases. Require an explicit fresh successful image report for restore rehearsal, preserve the current worker selector alongside all historical pins, and probe the new operator-journal/function/trigger denials on upgraded copies.

The initial cloud-image self-check failed before SQL/restore: a private umask produced unreadable root-owned COPY inputs. Correct only credential-free build-context modes while preserving enclosing private paths; add restrictive-mode and symlink regression cases. Preserve the failed report/cache and superseded cancelled run #61 separately. Final local guards pass 49; exact-source hosted verification passes 1,804/49/6.

Corrected preparation passes 36 offline conditions and twelve actual marker cases. Two fresh retained archives restore and upgrade only in new copies, preserving 24 original tables/174 columns/five and 36 rows plus original object definitions/ACLs. Sixty read-only runtime permission/revision checks and three saved offline replays pass. Only generated copies and the owned probe are removed. Original catalogs, release journal, four worker selection files, nine running container identities/images/start times, 445 earlier non-Markdown evidence files, 38 private original action artifacts and 36 original capture/report pairs remain unchanged. [Evidence](../evidence/service-deletions/README.md#operator-admission-compatible-images-and-restore-rehearsal). No retained rollout, new worker, registry upload, AWS/IAM operation, native handoff or teardown occurred.


The [two original compatibility verification captures](../evidence/service-deletions/README.md#original-compatibility-verification-captures-reviewed) are reviewed and published with filenames/case/bytes unchanged. Complementary views show successful run #62, 1,804 collected/passed tests, an 8m 34s job and 5m 17s Python step. The first includes the private repository header; neither contains an address bar or exact source. Saved run/job/attempt/workflow/JUnit bindings supply fields outside the pixels. Visible 313.63 seconds and JUnit 313.598 seconds remain distinct. Thirty-eight pairs verify, preserving all thirty-six earlier originals and records. Local worker/restore/replay evidence remains separate. No repeat capture, retained rollout, cloud operation or new maintenance approval is established. Final shared teardown remains unapproved.


## Prepare a new window from current worker identities

Add a separate review/execution controller with committed source, exact image/archive/canonical-catalog/actor/inventory bindings, durable dispatch records and no automatic recovery. Keep the consumed updater and original records unchanged. Actual read-only inventory and recollection match 49 original process records, 282 bound files, two catalogs/workers and nine running containers. Local final tests pass 104, including five actual SQL cases and 62 new pure guards plus overlapping regressions. Preserve the initial six fixed-default-port assertion failures and direct-file import diagnostic separately; use the repository module entry point. Remove only the identity-checked new test server, preserving all retained rows/objects/container starts, selectors, private actions and 38 captures. [Procedure](CATALOG_ADOPTION.md), [evidence](../evidence/service-deletions/README.md#new-retained-adoption-window-preparation). No retained execution or AWS operation occurred.


Exact-source hosted run #63 passes **1,871 Python / 49 Terraform mock / six application-image checks**, including all six local fixed-port exclusions. Archive/source/repository/job/attempt/JUnit bindings verify; raw artifacts remain private. Push publishing identity is skipped and no AWS role/deployment action runs. [Receipts and capture instructions](../evidence/service-deletions/README.md#new-retained-adoption-window-preparation).


The [two original adoption preparation captures](../evidence/service-deletions/README.md#original-adoption-preparation-captures-reviewed) are reviewed and published unchanged. Complementary views show successful run #63 and 1,871 collected/passed tests, with 8m 45s job / 5m 26s Python-step durations. The second shows successful collapsed Terraform/application-image steps in 2m 35s / 9s. Exact source/run/job/attempt bindings come from saved metadata; visible 322.29 seconds and JUnit 322.271 seconds remain distinct. Forty pairs verify, preserving all thirty-eight earlier originals and records. Separate local preparation does not establish retained execution or new maintenance approval. No repeat capture is needed; final shared teardown remains unapproved.


Refresh the [retained adoption review](../evidence/service-deletions/adoption-reviews/2cf90c5d2bd1.json) after the original captures are published. Actual inventory and source/archive/image bindings match; all 69 code inputs remain identical to hosted 1,871/49/6. Private import and network-suffix comparison refusals are preserved separately; corrected read-only checks identify both expected worker connections. No client termination, database pause/migration, worker replacement, AWS call or teardown occurs. Prepare the exact new maintenance approval request because the previous one-time window is complete. All 40 captures and prior immutable evidence remain unchanged.

## October 18, 2026 — Adopt operator admission on retained catalogs

The newly approved window completed once at `820d666`, after correcting a blocking PID-1 shutdown mismatch before any retained stop. Four network-isolated image probes and 73 focused guard cases verified explicit SIGINT/expected exit 130 with refusal of forced kill/OOM/errors. Hosted run #64 passes 1,882/49/6 with digest-verified reports.

Both catalogs preserve original data/objects and now use `catalog_operator_launches`. Two exact compatible workers have fresh workflow/activity pollers, sixty actual retained-schema read-only checks pass, and seven unrelated running containers remain unchanged. All sixteen execution steps returned in 6.780 seconds; both old workers and private fresh archives remain retained. Original 461 non-Markdown proofs, 38 private action artifacts, three historical selectors and forty capture/report pairs retain their bytes. The separate current selector is intentionally updated, with its exact previous bytes preserved.

The one local authorization is consumed. Physical barriers, reviewed continuous native lock handoff and actual ordered service removal/recovery/absence remain next; optional scope keeps its position. No AWS/IAM change, removal or final teardown ran. Current status is summarized at the repository entry point; detailed preparation/failure history remains in this log and evidence. [Exact outcome and manual capture instructions](../evidence/service-deletions/README.md#approved-operator-admission-upgrade).

## Review the original admission-window captures

Three unchanged originals now document successful run #64 with 1,882 collected/passed tests and both current replacement rows. Exact source/run/job/attempt/report/workflow bindings and partial image-column limits are recorded. Forty-three image/report pairs verify; all forty earlier originals/records remain unchanged. The saved actual maintenance/SQL/poller receipt remains separate from visible UI status. No new runtime/cloud query, maintenance or removal is performed. [Review and limits](../evidence/service-deletions/README.md#original-completed-window-captures-reviewed).

## Bind existing publisher barriers before live integration

Connect the existing two-policy component to a fresh owner-catalog action guard and immutable plan ownership. Recheck after durable dispatch before the policy call; preserve uncertainty without resend, and poison a controller after failed save acknowledgement. New action envelopes refuse old standalone journals without rewriting them. No migration, runtime grant, workflow definition, worker image or retained selection changes.

Focused local checks pass 300, including 34 new cases; two actual hosted PostgreSQL cases preserve original synthetic actions under both autocommit settings. Exact-source hosted run #65 passes 1,918/49/6. All 469 earlier non-Markdown proofs, 43 capture/report pairs and original private artifacts/selectors remain intact. No live AWS fencing, handoff or removal runs. [Evidence and exact manual capture instructions](../evidence/service-deletions/README.md#publisher-barriers-bound-to-the-current-deletion-action).

## Review the original publisher action verification captures

Two unchanged originals document successful run #65 with 1,918 collected/passed tests. Exact source/run/job/attempt/report/workflow bindings and per-image visible-field limits are recorded; visible 229.37 seconds and JUnit 229.356 seconds remain distinct. Forty-five image/report pairs verify, preserving all forty-three earlier originals/records. Separate local pure and hosted disposable SQL receipts remain distinct from simulated IAM/ECR and live policy effectiveness. No new experiment, runtime query, maintenance or cloud change runs. [Originals and review](../evidence/service-deletions/README.md#original-publisher-action-captures-reviewed).

## Connect existing writer controllers and observations

Compose the existing publisher, runner, publication history, original Job/Pod and deployment checks behind one original-action/canonical-catalog binding. Preserve child journals; order the three policy barriers and recheck policies after final external inventories. Failed or uncertain advancement stops later effects and refuses coordinator reuse; fresh child reloads never clear or resend unresolved dispatches. The aggregate observation remains deliberately insufficient for SQL fencing proof.

Final focused local verification passes 424 cases (30 new); two actual hosted disposable SQL cases preserve original synthetic actions. Exact-source hosted run #66 passes 1,950/49/6. Existing components/config, workflows, all 475 prior non-Markdown proofs, 45 image/report pairs and private artifacts/selectors remain unchanged. No migration, runtime rollout, retained query, live AWS call, handoff or removal runs. [Evidence and precise manual capture](../evidence/service-deletions/README.md#combined-original-writer-checks).

## Review the combined writer verification captures

Two unchanged originals document successful run #66 with 1,950 collected/passed tests. Exact source/run/job/attempt/report/workflow bindings and per-image visible-field limits are recorded; visible 314.91 seconds and JUnit 314.895 seconds remain distinct. Forty-seven image/report pairs verify, preserving all forty-five earlier originals/records. Separate local pure and hosted disposable SQL receipts remain distinct from simulated external responses and live policy effectiveness. No new experiment, runtime query, maintenance or cloud change runs. [Originals and review](../evidence/service-deletions/README.md#original-combined-writer-captures-reviewed).

## Read current writer state before fencing

Add fixed-scope current identity-state GETs and exact branch/Application observations, checked against the original action and explicit canonical catalog. Reuse existing runner/deployment checks without changing controllers, workflow definitions, journals, runtime images or schemas. Refuse incomplete/changed/locked/stale observations; keep sampled reads distinct from effective denial and continuous exclusion.

Focused local verification passes 522 cases, including 49 new reader cases and two actual disposable Git tests. Exact-source hosted run #67 passes 1,999/49/6. Earlier failed test-construction/assertion attempts remain private and separate. All 481 prior non-Markdown proofs and 47 original capture/report pairs remain unchanged. No live cloud or retained-runtime operation runs. [Evidence and capture instructions](../evidence/service-deletions/README.md#current-writer-state-and-deployment-readers).

## Review the current writer reader verification captures

Two unchanged originals document successful run #67 with 1,999 collected/passed tests. Saved source/run/job/attempt/report/workflow bindings and per-image visible-field limits verify. Visible 375.42 seconds and JUnit 375.406 seconds remain distinct; neither view shows Terraform/image steps. Forty-nine image/report pairs verify, preserving all forty-seven earlier originals/records. Separate local/disposable Git receipts and simulated external responses remain distinct from live cloud enforcement. No new experiment, runtime query, maintenance or cloud change runs. [Originals and review](../evidence/service-deletions/README.md#original-current-writer-reader-captures-reviewed).

## Recheck retained writers and fix endpoint timestamp comparison

Run a new read-only canonical catalog/IAM/ECR/publication review without replaying consumed fixtures. Preserve the original 19-read refusal, then diagnose three real one-second list/attempt update-time differences. Keep execution identity/result equality across endpoints and exact timestamp stability within each endpoint, with latest readbacks charged to the existing budget. Eleven regression cases cover acceptance and refusal boundaries.

The separate corrected live review passes 15/15 with 37 AWS reads and zero writes; all 25 catalog tables/36 rows and original role/image/publication identities match. Collection takes 35.540702 seconds and is not thirty-second fencing proof. Focused checks pass 359; exact-source run #69 passes 2,010/49/6. Superseded run #68 is cancelled and preserved without a full-pass claim. Earlier 487 proofs, 49 image/report pairs, original private data and runtime selectors remain unchanged. [Evidence and exact safe capture](../evidence/service-deletions/README.md#fresh-retained-writer-review-and-endpoint-correction).

## Review the saved retained writer summary capture

One original terminal screenshot is reviewed and published unchanged. It shows the complete saved 15/15 review, source/timestamps, 37 reads/zero writes, all six limitations and false fencing/reconciliation/teardown flags. Report and exact-source renderer/entrypoint hashes bind the view. Fifty image/report pairs verify; all forty-nine earlier originals/records and immutable private artifacts/selectors remain unchanged. No new experiment, cloud/catalog query or runtime change runs. [Original and precise limits](../evidence/service-deletions/README.md#original-retained-writer-review-capture-reviewed).

## Limit continuous development log export

Disable optional EKS control-plane log export to reduce ongoing telemetry overhead in the learning environment. The source passes twelve existing local foundation mock cases and exact-source hosted run #70. The logging-only update completes successfully, with the original cluster/access/network settings and seven-day log group retained. Future control-plane audit/diagnostic collection has a gap. Detailed readbacks remain private; no general Terraform apply or teardown runs. [Current profile](CLOUDWATCH_COSTS.md).

## Bind probe credentials to the original service role

Keep each temporary session fixed in memory, validate original RoleId/account/ARN/session name with regional identity reads, and check actual expiry before/after later probes. Remove inherited provider/endpoint overrides and reject replaced roles, expired/slow observations and unsafe raw errors. Forty-two new simulated-transport cases are included in 249 focused cases. Exact-source run #71 passes 2,052/49/6 with digest-verified artifacts. No live credential or denial probe runs; trusted issuer collection, valid ECR request orchestration and accepted-work reconciliation remain open. All 496 earlier proofs and 50 original capture/report pairs are unchanged. [Evidence and manual capture](../evidence/service-deletions/README.md#original-role-and-frozen-session-checks).

## Review the writer session verification captures

Two unchanged originals show successful run #71 with 2,052 collected/passed tests. Saved source/run/job/attempt/report/workflow associations verify; per-image visible-field limits are recorded. Visible Python 304.29 seconds differs from JUnit 304.268 seconds. Only the second shows successful collapsed Terraform/image steps in 2m 54s / 9s. Fifty-two image/report pairs verify while all fifty earlier originals/records remain unchanged. Separate local cases and simulated transport are distinct from live issuer/denial evidence. No new experiment, runtime query or cloud change runs. [Originals and review](../evidence/service-deletions/README.md#original-writer-session-captures-reviewed).

## Connect the original writer credential paths

Reuse the maintained GitHub signature/execution verifier and STS exchange for publishers, and the fixed EKS Pod Identity token/agent path for runners. Require a trusted one-shot acquisition hook, retain the actual old session object and reject cached credentials. Binding version two separates credential identity from mutable expiry text while checking expiry independently. Preserve the initial fixture-routing failure; final local 134 includes 60 new cases and exact-source run #72 passes 2,112/49/6. All external responses are simulated. The holding workflow/Pod, durable original-action driver and live valid-request execution remain open; no live credentials or resources change. [Evidence and precise capture](../evidence/service-deletions/README.md#writer-credential-issuer-collectors).

## Review the issuer collector verification captures

Two unchanged originals show successful run #72 with 2,112 collected/passed tests. Saved source/run/job/attempt/report/workflow associations verify. Visible Python 219.12 seconds remains distinct from JUnit 219.101 seconds. Only the final view shows successful collapsed Terraform/image steps in 1m 35s / 12s. Fifty-four image/report pairs verify while all fifty-two earlier originals/records remain unchanged. Local generated-key and simulated-transport results remain separate from live issuer/denial evidence. No new experiment, runtime query or cloud change runs. [Originals and review](../evidence/service-deletions/README.md#original-issuer-collector-captures-reviewed).

## Persist the original writer credential requests

Add the in-process acquisition coordinator with original publisher/runner/catalog checks, a retained private four-slot journal, nonblocking process serialization and durable save/readback before issuer acknowledgement. Preserve unknown outcomes, refuse replay and retain actual old objects across policy barriers. Recheck lifetime after final persistence. Final local 225 includes 59 new cases; the overlapping earlier 215 and both source snapshots are preserved. Exact-source run #73 passes 2,171/49/6 with simulated remote responses and generated signature fixtures. The authenticated holding connection and concrete context readers remain open. [Evidence and capture](../evidence/service-deletions/README.md#original-action-credential-acquisition-journal).

## Review the acquisition coordinator verification captures

Two unchanged originals show successful run #73 with 2,171 collected/passed tests. Saved source/run/job/attempt/report/workflow associations verify. Visible Python 341.32 seconds remains distinct from JUnit 341.275 seconds. Neither view shows the later Terraform/image steps. Fifty-six image/report pairs verify while all fifty-four earlier originals/records remain unchanged. Separate local file/process/sync checks and simulated remote responses remain distinct from live holding/issuer/denial evidence. No new experiment, runtime query or cloud change runs. [Originals and review](../evidence/service-deletions/README.md#original-acquisition-coordinator-captures-reviewed).

## Read the original credential holding contexts

Connect concrete GitHub and Kubernetes GET readers to the acquisition coordinator. Pin the original action, exact running holding job and namespace/service-account/Pod; compare endpoint-local observations and the running container/image. Fix the GitHub CLI host so a local override cannot redirect reads. One focused execution passes 344 cases including 64 new cases; exact-source run #74 passes 2,235/49/6. Metadata transports are simulated and signature fixtures use generated keys. The authenticated message channel and actual holding profiles remain open; no live holding or AWS call runs. [Evidence and capture](../evidence/service-deletions/README.md#concrete-writer-holding-context-readers).

## Review the holding context verification captures

Publish two unchanged run #74 originals: 2,235 collected/passed, job 8m 20s and Python step 5m 15s. The second shows collapsed Terraform/image success in 2m 19s / 10s. Saved source/run/job/attempt associations verify; visible Python 311.88 seconds stays separate from JUnit 311.843 seconds. Fifty-eight image/report pairs verify while preserving all fifty-six earlier originals/records. [Review and limits](../evidence/service-deletions/README.md#original-holding-context-captures-reviewed). No new runtime or cloud operation runs.

## Verify the original holder tokens

Add an original-action audience, fixed GitHub key/signature and exact job/check-run validation, plus current audience-specific Pod TokenReview/bound-identity checks. Bracket these with concrete holder/catalog readbacks and return bounded receipts without command authority. Final 348 includes 123 new cases; the earlier six failures are preserved test-helper assertions. Exact-source run #75 passes 2,358/49/6. External responses remain simulated. TLS transport, message binding and durable replay handling remain open. [Evidence](../evidence/service-deletions/README.md#original-holder-token-verification).

## Review the holder token verification captures

Publish two unchanged run #75 originals: 2,358 collected/passed, job 7m 30s and Python step 4m 29s. The second shows collapsed Terraform/image success in 2m 13s / 8s. Saved source/run/job/attempt associations verify; visible Python 266.18 seconds stays separate from JUnit 266.152 seconds. Sixty image/report pairs verify, preserving all fifty-eight earlier originals/records. [Review and limits](../evidence/service-deletions/README.md#original-holder-token-captures-reviewed). This adds no execution or cloud operation.

## Keep holder observations from being resent

Add a bounded original-action journal for the fixed already-acquired-session observation command. Share acquisition locking, persist exact challenge/request/barrier state before sending, authenticate bounded replies and refuse duplicate/uncertain dispatch across restart. Real file/directory sync and process contention checks pass. Final local 412 includes 64 new cases; the earlier overlapping 406 also passes. Exact-source run #76 passes 2,422/49/6 with simulated external responses. Reviewed TLS sender, holder execution and remote acquisition integration remain open. [Evidence](../evidence/service-deletions/README.md#one-shot-holder-session-observations).

## Review the one-shot observation verification captures

Publish two unchanged run #76 originals: 2,422 collected/passed, job 8m 24s and Python step 5m 18s. The second shows collapsed Terraform/image success in 2m 25s / 9s. Saved source/run/job/attempt associations verify; visible Python 313.91 seconds stays separate from JUnit 313.869 seconds. Sixty-two pairs verify, preserving all sixty earlier originals/records. [Review and limits](../evidence/service-deletions/README.md#original-one-shot-observation-captures-reviewed). This adds no execution or cloud operation.

## Keep holder messages on a verified TLS connection

Connect the original journal's sender seam to a holder-initiated TLS 1.3 exchange with explicit operator CA/hostname/leaf pin and dedicated protocol. Authenticate before releasing the fixed command, then observe the actual held session object and reauthenticate the reply. Bound frames and total deadlines; refuse replay, concurrency and uncertain retries. Final focused verification passes 494 including 52 new cases; source-bound hosted run #77 passes 2,474/49/6. Real local TLS stays distinct from simulated cloud/context responses. Live endpoint/bootstrap/token providers and holding profiles remain open. All 532 prior proofs and 62 original image/report pairs remain unchanged. [Evidence and capture instructions](../evidence/service-deletions/README.md#verified-local-holder-tls-exchange).

## Review the TLS exchange verification captures

Publish two unchanged run #77 originals: 2,474 collected/passed, job 8m 35s and Python step 5m 26s. Neither view shows later Terraform validation/image results; successful setup alone is narrower. Saved source/run/job/attempt associations verify; visible Python 322.72 seconds stays separate from JUnit 322.685 seconds. Sixty-four pairs verify, preserving all sixty-two earlier originals/records. [Review and limits](../evidence/service-deletions/README.md#original-tls-exchange-captures-reviewed). This adds no execution or cloud operation.

## Read purpose tokens inside their original holders

Add original-action GitHub execution/check-run filtering and dedicated Pod projection reads to the existing TLS client. Bound responses, isolate proxy/root-bundle/key-log environment settings and refuse failure retries. Final local 580 includes 86 new cases and exact-source hosted run #78 passes 2,560/49/6. Preserve the initial 15 failures/two errors from fixture permissions/setup order; only the test fixture changed, and both 224-file input snapshots remain private. Remote acquisition still requires durable begin before issuance without transferring credential objects. All 538 prior proofs and 64 original capture/report pairs remain unchanged. [Evidence and limits](../evidence/service-deletions/README.md#holder-purpose-token-providers).

## Review the purpose-token verification captures

Publish two unchanged run #78 originals: 2,560 collected/passed, job 8m 36s and Python step 5m 38s. The second shows collapsed Terraform/image success in 2m 19s / 8s. Saved source/run/job/attempt associations verify; visible Python 333.44 seconds stays separate from JUnit 333.403 seconds. Sixty-six pairs verify, preserving all sixty-four earlier originals/records. [Review and limits](../evidence/service-deletions/README.md#original-purpose-token-captures-reviewed). This adds no execution or cloud operation.


## Keep acquired credentials in their holders

Add the fixed remote acquisition protocol alongside the original local coordinator. Save the operator request, exact original begin intent and matching acknowledgement before holder issuance. Keep real old/later objects in the holder; accept only bounded authenticated metadata and retain original acquisition schema. Paired incomplete histories block observations, and mixed local collection refuses. Reuse the same observation executor per held sample so its duplicate memory survives lookups.

Final focused checks pass 623 including 73 new cases. Preserve the initial fixture-routing failures, corrected 50-case subset, sandbox socket restrictions and the over-specific assertion, plus all four private 226-file input snapshots. Generated signatures, actual collectors/objects, private files and loopback observation TLS are local checks; acquisition transport and external APIs remain simulated. Dedicated acquisition TLS wiring and exact endpoint/profile review are next. No live holder/issuer, AWS/IAM/catalog mutation, removal or shared teardown occurs. [Selected local receipt](../evidence/service-deletions/writer-remote-check.json).


Exact-source [run #79](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39206395348) passes 2,633 Python/49 Terraform mock/six image checks with digest-verified artifacts. The push publishing-identity job is correctly skipped. This verifies source and disposable CI fixtures; it runs no live holder or AWS release. Later evidence/documentation commits are outside that source revision. [Hosted receipt](../evidence/service-deletions/writer-remote-source-run.json).

## Review the remote acquisition verification captures

Publish two unchanged run #79 originals: 2,633 collected/passed, job 7m 0s and Python step 4m 21s. The second shows collapsed Terraform/image success in 1m 47s / 10s. Saved source/run/job/attempt associations verify; visible Python 257.55 seconds stays separate from JUnit 257.523 seconds. Sixty-eight pairs verify, preserving all sixty-six earlier originals/records. [Review and limits](../evidence/service-deletions/README.md#original-remote-acquisition-captures-reviewed). This adds no execution or cloud operation.

## Confirm acquisitions on the same TLS connection

Connect the original acquisition coordinator and maintained holder collectors through one verified TLS connection. Authenticate the holder before releasing the request, before acknowledging its original durable intent and again before admitting the result. Recheck/read back both histories before the final completion message. The holder checks exact original metadata and retains its actual objects; it exposes the cached observation executor after completion. Extract shared endpoint validation without changing the existing observation path.

The first focused 154-case group passed with 29 new cases. An expanded 666-case run had one mock-stream failure; the fixture returned an already-read HTTP response. The final corrected group passes **666 including 43 new cases**. Three private 228-file snapshots preserve all attempts; production source is identical between them. Exact-source [run #80](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39255145938) passes **2,676/49/6** with digest-verified artifacts; groups overlap and later documentation commits are outside that source claim. Real local TLS/files/objects use simulated external issuer/context/cloud/TokenReview responses. No live endpoint, profile, IAM/RBAC or retained resource is changed. [Evidence and capture instructions](../evidence/service-deletions/README.md#acquisition-tls-and-completion).

## Start the developer workspace

The owner's October 19 priority brings the local portal forward while retaining backend lifecycle obligations. Add the React/TypeScript workspace, interactive journey and inspector, filtered snapshot timeline, service catalog and controls, search, themes and explicit demo replay. Prepare a dedicated public PKCE client example and fixed loopback API proxy; no identity or retained runtime changes run. Tokens stay in SDK memory, live mutations retain immutable retry inputs/keys, and generation/name/commit checks follow the existing API.

Local verification passes 25 tests, formatting, TypeScript and production build. Browser checks cover desktop/phone, inspector arrow navigation, demo request/replay, theme fixes and empty disconnected-live state. Review found and corrected hidden mobile details, light-theme contrast/background and acceptance followed by a failed refresh being reported as an unsuccessful submission. Live authentication, team denials, actual mutations, real history/proof feeds and the final video remain open. [Implementation and limits](../portal/README.md) and [source receipt](../evidence/developer-portal/portal-check.json).

Review the two unchanged run #80 screenshots separately: 2,676 collected/passed and job/Python success 10m41s/6m22s; the second shows collapsed Terraform/image success. Seventy image/report pairs verify, preserving all sixty-eight previous originals/records and protected private data. [Review](../evidence/service-deletions/README.md#original-acquisition-tls-captures-reviewed). This adds no backend/cloud experiment or teardown approval.

Exact-source [portal CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39349786718) passes all 25 tests, formatting, TypeScript and production build at `a3d235c7002d075ed93a0c6bd8f9501a08af4721`. The [hosted receipt](../evidence/developer-portal/portal-source-run.json) preserves verified archive/JUnit digests. This checks frontend source only; it adds no deployment or live API evidence.

## Connect the portal to the local catalog

Add the dedicated public PKCE client with exactly the existing three scopes after explicit review. Preserve the original realm, users, scopes and clients, including device login. Remove the temporary setup account (HTTP 204), independently confirm its credentials are rejected and remove its private recovery record. The final welcome-page assertion failed; preserve that first result and its reconciliation without replaying setup or restarting the server.

Start a separate loopback API with the exact browser client ID and the existing restricted database identity. Implement per-team write controls, original-team retry checks, immediate data clearing on session loss/logout and cancellation of stale mode initialization. A pending queue entry is no longer counted as awaiting operator approval. Actual browser developer creation adds one local service/operation/outbox. The record remains accepted and undelivered, generation one, unknown health. Same-key replay creates no duplicate; readers and outsiders are denied by the API.

Verification: 39 local source tests, formatting, TypeScript and production build; 30 actual PKCE/API/catalog conditions; browser developer login/acceptance, reader controls and logout. [Exact-source CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39367141765) passes 39 tests/build with the original report digest verified. The first SQL probe was denied an outbox column through the API identity; independent verification used an operator transaction forced read-only, leaving grants unchanged. [Evidence](../evidence/developer-portal/README.md#authenticated-local-catalog-connection).

The automated click-to-visible-acceptance observation is 277ms. A separate HTTP replay round trip is labeled in the receipt. Neither measures deployment, provisioning, recovery, manual effort or savings. No AWS, worker startup, retained schema/runtime change, service removal or final teardown runs. Real history/proof APIs, retained AWS catalog presentation, the final video and independent exercises remain open.

## Keep the portal demo captures with their limits

Review two owner-supplied originals: the `inventory-api` creation journey with Request accepted selected, and the `notifications` held-removal example. Both visibly show Demo workspace. Preserve the original filenames and bytes, and record SHA-256 values, dimensions and the visible fixture states. The Developer persona establishes no signed-in identity; removal and resource absence are not established. Exact rendered source and capture time remain unverified. [Capture review](../evidence/developer-portal/README.md#original-demo-workspace-captures).

Seventy earlier image/report pairs and previous proof files remain unchanged; the total is now 72 pairs. Authenticated developer Overview and reader Services captures remain pending. No source behavior, runtime, identity, catalog, cloud resource or teardown changes run.

## Record the signed-in local request views

Review two further unchanged owner originals showing Development / Live, Signed in and the accepted `portal-connection-api` generation-one request. New service appears disabled in one and enabled in the other. Both are Overview; account roles, reader Services controls and the request timeline are outside these views. The visible list-observation time is separate from request acceptance and workload health. The first service UUID matches the original saved request. [Review and limits](../evidence/developer-portal/README.md#original-live-overview-captures).

Preserve all 72 earlier original image/report pairs and capture records. Extend only the portal manifest; the other 563 earlier non-Markdown proof files remain unchanged. The collection now contains 74 pairs. No new runtime, login, database, identity, worker, cloud or teardown action runs.

## Browse stored operations and recorded evidence

Add membership-scoped service history with a decreasing generation cursor, explicit observation time and bounded pages. Keep the empty-page permission check in one SQL statement. Add an evidence projection for catalog timestamps and validated source/image references; only the executor revision links to this platform repository. The portal selects historical requests without changing service intent, disables lifecycle controls for earlier generations, and clears/cancels history and evidence on session/navigation changes. A supplied username or Signed-in user replaces the generic authenticated Developer label. [Contract](PORTAL_HISTORY.md).

Verification passes 57 portal unit cases/build, 30 focused backend cases and 21 actual local read conditions. Browser inspection covers the retained pending request, its acceptance evidence, reader controls, explicit refresh and logout clearing. The live catalog has one operation; older generations use isolated synthetic fixtures. Fix a current-generation label race and a history-row stylesheet specificity issue before the final preview. Restart only the dedicated portal API; default catalog row digests and retained selectors/workers remain unchanged.

Exact-source portal CI passes 57 tests/build and platform CI passes 2,690 Python/49 Terraform mock/six image checks. Preserve direct artifact DNS failures, then verify both connector-returned original archive digests and JUnit reports. All 567 prior proof files and 74 original image/report pairs stay intact. No new service request, catalog migration/grant, worker startup, AWS/IAM call, retained-resource removal or shared teardown runs. [Receipts and limitations](../evidence/developer-portal/README.md#stored-operation-history-and-catalog-evidence).
## Read the retained AWS catalog from the portal

Added fixed GET-only routes and a separate read-only pool selected by pinned private catalog records. Reused existing team membership and exact browser identity without migration or grants. Workspace switching remounts displayed records and cancels reads; all AWS mutation controls remain disabled, including for writers. Recorded health retains its original date. Corrected the release inspector's initial selection so it cannot display a create-only node absent from the release graph.

Local checks pass 63 portal cases, 40 focused backend cases, 39 actual PKCE/HTTP conditions and eighteen browser observations. The original create/release are visible as generations one/two. Both retained catalog identities and five relevant table row digests remain unchanged. Exact-source hosted runs pass 63 portal and 2,700 Python / 49 Terraform mock / six image checks; original artifacts are digest verified. These groups overlap. All 569 earlier non-Markdown proofs and 74 capture/report pairs remain intact. [Evidence and capture guide](../evidence/developer-portal/README.md#separate-retained-aws-workspace). No AWS call, lifecycle request, worker replacement or final teardown occurs; learner exercises remain unanswered.
## Inspect original saved workflow events

Added a reviewed private manifest tied to the existing retained catalog, scoped event reads and bounded allowlisted history projection. Validate original operation/run identity, raw sequence, nanosecond ordering and activity references; show explicit unavailable coverage rather than invented history. The browser combines labeled catalog facts with saved workflow rows, preserves original attempts, filters events and opens mapped inspector activity. Catalog completion and workflow acknowledgement retain their different recorded times. A display review also corrected the history coverage wording and labeled each inspector observation's source.

Local verification passes 81 portal cases/build, 68 focused backend cases, 63 actual PKCE/HTTP conditions and nineteen browser observations. Original create/release exports project 18/44 and 15/33 events, with omissions explicit. Hosted source-bound checks pass portal 81 and backend 2,728/49/6; the backend source is unchanged by the final two-file portal display correction. Original artifacts are digest verified, with a direct authenticated GitHub download recovering from an unavailable connector. Initial type-check errors are preserved privately and corrected. Counts overlap. Both catalogs and all 571 earlier proof files / 74 capture pairs remain unchanged. [Evidence](../evidence/developer-portal/README.md#saved-workflow-events-and-source-labels) and [contract](PORTAL_EVENTS.md). Owner screenshots are deferred until the explicitly announced final portal walkthrough. No new cloud/Temporal query, request or final teardown occurs.

## Connect verification reports to their original operations

Add a fixed reviewed report bundle anchored to catalog service/operation/generation/run and saved result. Link the original create stops and earlier readback through exact digest relationships, keeping stopped outcomes and unrecorded checks visible. Serve bounded summaries after read-scope/team authorization and link to fixed committed originals through separate GitHub access. The release keeps its twelve checks and one recovery interval with measurement limits. [Contract](PORTAL_ARTIFACTS.md).

Verification passes 107 portal cases/build, 102 focused backend cases, 101 actual local PKCE/HTTP conditions and twenty browser observations. Exact-source hosted runs pass 107 portal and 2,762 Python / 49 Terraform mock / six image checks, with original archive/JUnit digests verified. Counts overlap. Browser review covers both themes, keyboard cards and workspace clearing; a wait after operation selection was corrected by opening the intentionally reset Evidence tab. Both catalogs and all 573 earlier proof files / 74 original capture pairs remain unchanged. [Evidence](../evidence/developer-portal/README.md#reports-tied-to-their-original-operations). Owner captures remain deferred until the final walkthrough. No new cloud query, service request, grant, migration, worker replacement or final teardown occurs; recorded playback is next.

## Browse saved execution with a recorded cursor

Add read-only playback over the existing reviewed workflow projection. Preserve original event order, IDs, nanosecond timestamp strings, attempts and omission counts. Keep later records outside an earlier prefix, and keep current catalog/health, full timeline and final reports outside replay. Add play/pause, stepping, keyboard scrubbing, reading pace, terminal stop and timer cleanup. The component adds no network client or backend contract. [Guide](PORTAL_REPLAY.md).

Local and exact-source hosted verification pass 128 portal cases/build, including 21 new cursor cases. Fifteen browser observations cover original create/release, controls, themes, prefix limits and scope clearing. Preserve the initial filename-case build failure, stale preview import, corrected source copies and playback-wait timeout; later observations verify the corrected outcomes. The 329 backend/configuration/workflow blobs match the previously verified source; no fresh backend run is claimed. Both catalogs, original histories, all 575 earlier proofs and 74 original capture/report pairs remain unchanged. [Evidence](../evidence/developer-portal/README.md#browse-recorded-workflow-execution). No cloud query, request, grant, migration, worker replacement or teardown runs. Owner screenshots remain deferred; remaining portal depth and final usability checks are next.

## Open current service facts from dashboard cards

Connect dashboard cards to Services and filtered loaded current requests. Present the selected service's owner/template/environment, desired presence/generation, dated health/age, current request and recorded source/image references. Keep resource presence, verified generation and inventory unavailable rather than inferring them. Bind current references independently of historical Journey selection, retain existing mutation restrictions and add current-proof navigation. [Guide](PORTAL_CONTROL_CENTER.md).

Local and exact-source hosted verification pass 156 portal cases/build, including 28 new cases; twenty-two browser observations cover real local/AWS records, generation separation, disabled controls, nonzero demo filters and both themes at 319 pixels. Correct a narrow demo-header overflow and preserve the initial refused login/account-field correction privately. Backend/configuration/workflow source is unchanged across 329 blobs; prior backend checks remain separately bound. Both catalogs, all 577 earlier proofs and 74 capture/report pairs remain unchanged. [Evidence](../evidence/developer-portal/README.md#dashboard-drilldowns-and-current-service-facts). No new cloud query, service request, grant, migration, worker replacement, runtime restart or teardown runs. Owner captures remain deferred; broader exploration tools and final usability/failure checks remain open.

## Explore platform roles, boundaries and resource scope

Replace Architecture's duplicate Journey with a dedicated explorer using existing service, operation, saved-event and evidence responses. Add selectable system roles, designed trust relationships and expected resource categories; preserve current intent separately from historical operation selection. Keep related event timestamps/attempts original, source/image references operation-wide, missing native ownership/presence explicit and removal separately gated. Native buttons and a relationship list support keyboard selection; narrow views use a component list. [Contract](PORTAL_ARCHITECTURE.md).

Local and exact-source hosted verification pass 185 portal cases/build, including 29 new model cases; twenty-five actual browser observations cover local pending records, retained create/release, trust/resource labels, historical scope, evidence/timeline navigation, service reset, both themes and observed 319/1087-pixel widths. Hosted original archive/JUnit digests are verified. Preserve an initial selector timeout and subsequent unauthenticated Overview observation; normal existing reader sign-in restores access, while the cause of session loss remains unknown. No new identity configuration follows. All 329 backend/configuration/workflow blobs retain their prior verified identities; no fresh backend run is claimed.

Both catalog identities/five table row sets, all 579 earlier non-Markdown proofs and 74 original capture/report pairs remain unchanged. No new request, cloud/Temporal/CloudWatch call, permission probe, grant, migration, runtime/worker restart or teardown runs. [Evidence](../evidence/developer-portal/README.md#architecture-roles-and-boundaries). Owner screenshots remain deferred until the explicit final-walkthrough reminder. Remaining exploration/comparison tools, final usability/failure checks/video, original backend obligations and independent exercises stay open.

## Compare recorded requests without false benchmarks

Add a Requests disclosure comparing two different loaded generations of one service, using two existing scoped evidence reads only while open. Preserve exact identities/timestamps, distinguish requested source from admitted results, and keep missing references comparison-unavailable. Swap identities or inspect either Journey without a lifecycle action. Label acceptance-to-finish intervals and catalog delivery counts by their actual boundaries; different request kinds establish no benchmark. [Guide](PORTAL_COMPARISON.md).

Local and exact-source hosted checks pass 217 portal cases/build, including 32 new comparison cases. Twenty actual browser observations cover original create/release values, swaps, invalid same-request selection, inspection, keyboard controls, empty states and both themes at 1087 pixels. Original hosted archive/JUnit digests match. Preserve the initial filename-case build error, stale preview import and timed-out selector; distinct model/component basenames restore compilation and hot reload without restarting runtimes. Fresh narrow/tablet, screen-reader, reduced-motion and injected race/endpoint-failure checks remain open.

Both catalog identities/five table row sets, all 581 earlier non-Markdown proofs and 74 original capture/report pairs remain unchanged. All 329 backend/configuration/workflow blobs retain prior verified identity; no fresh backend run is claimed. No new request, cloud query, identity change, grant, migration, runtime/worker restart or teardown runs. [Evidence](../evidence/developer-portal/README.md#compare-recorded-requests). Owner screenshots remain deferred; navigation tools, final checks/video, original backend obligations and independent exercises stay open.

## Navigate exact views with the keyboard

Add loaded page/service/request search with combobox/listbox semantics, multi-term matching, arrow/Enter/Escape controls, heading focus and active-form protection. Copy validated workspace/mode/service/request/step/tab links without identity query parameters. Resolve only exact loaded identities, preserve a short-lived validated destination through normal sign-in, and show explicit unavailable states rather than another request. Keep canonical steps separate from compressed operation diagrams. [Guide](PORTAL_NAVIGATION.md).

Local and exact-source hosted checks pass 263 portal cases/build, including 46 new navigation cases. Twenty-six actual browser observations cover original create/release, historical step/Evidence copying, reload/sign-in restoration, unknown records, unsupported release step, explicit-link Back, skip navigation, empty/multi-term search, focus, active-form protection, demo clearing and both themes at 1087 pixels. Original hosted archive/JUnit digests match. Correct and preserve the initial native-dialog Close-button focus; input focus after showModal now works. Fresh narrow/tablet, screen-reader, reduced-motion, denied-account/revocation, delayed-response, storage-refusal and API-outage scenarios remain open.

Both catalog identities/five table row sets, all 583 earlier non-Markdown proofs and 74 original capture/report pairs remain unchanged. All 329 backend/configuration/workflow blobs retain their prior verified identities; no fresh backend run is claimed. No new request, cloud query, identity configuration, grant, migration, runtime/worker restart or teardown runs. [Evidence](../evidence/developer-portal/README.md#keyboard-navigation-and-exact-view-links). Owner captures remain deferred until the explicit final-walkthrough reminder. Final usability/failure checks, video, original backend obligations and independent exercises remain open.

## Review asynchronous reads before final capture

Correct duplicate documentation-card IDs and reproduce history-refresh data loss before changing it. Retain loaded rows/time only within the same active service/client scope during availability failures. Explicit 401/403/404 refresh or pagination responses withdraw cached rows; notices distinguish retained from empty history. Guard rendering as well as late response application. Add seven server-rendered regressions and a separate loopback harness importing the production hooks with controlled promises. The initial markup run fails one of five cases; the initial lifecycle run fails one of 22. Four denial scenarios then fail on the first retention candidate. Preserve those results and correct them before the final pass.

Local and [exact-source hosted verification](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39725788153) pass 270 portal cases, formatting and production build at `98d699a77fc511dd6daa166a4e4b8eef60e30622`; original archive/JUnit digests match. Separately, all 26 actual React/synthetic-transport browser scenarios and nineteen actual read-only portal observations pass. Real logout/relogin is observed, but harness denials/delays are not real permission changes or outages. The 1087-pixel main pane and separate 1280-pixel side-by-side Architecture view have no page overflow. Fresh phone/tablet, reduced-motion-true and screen-reader checks remain pending. [Review](PORTAL_REVIEW.md) and [receipts](../evidence/developer-portal/README.md#final-read-handling-and-walkthrough-preparation).

Both catalogs/five table row sets, all 585 earlier proof files and 74 original capture/report pairs stay unchanged. The 329 backend/configuration/workflow blobs retain their previous verified identity; no fresh backend run is claimed. Stop only the owned isolated harness and close its temporary tab, leaving the existing product API/preview/workers intact. No new request, cloud/Temporal/CloudWatch query, identity change, migration, grant, worker replacement or teardown runs. Prepare the [screenshot/video route](PORTAL_WALKTHROUGH.md) with exact states and planned narration offsets; no new owner capture, recording or transcript is claimed. The explicit owner reminder remains pending final manual checks. Original backend obligations and independent exercises stay open.

The final handoff then reports an ended session and an inert explicit sign-in button. Reproduce stale successful-initialization suppression with a ninth adapter case (eight pass, one fails), then consult current SDK authentication after awaiting initialization. Passive checks still never redirect. [Follow-up source](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/8e3285185c3f0acb8ea68a8e8f1e7f909375dff7) passes 271 local cases/build and [hosted run 39758213331](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39758213331), with both original report digests verified. Four fresh normal-sign-in observations restore the exact original g1 provisioning Evidence view. The real session-ending cause is not established or deliberately injected; no forced-expiry pass is claimed. The earlier 26 lifecycle/nineteen portal observations keep their original source; all eleven hook-harness/record dependency blobs remain identical. Preserve both source/run chains and initial failure diagnostics.

## Finish scoped responsive and motion review

Add a separate loopback frame entry using actual portal source and unchanged demo records at 390/768 CSS pixels. Reproduce off-screen closed-drawer focus, absent Close/Escape dismissal and lost palette focus before correcting them. Hide closed narrow navigation, add close/expanded/control semantics and focus return, preserve the dialog/opener before cleanup, and keep destination-heading focus authoritative. Five drawer and three corrected modal-focus observations pass. Preserve initial failed results/source copies and setup/selector diagnostics.

All six pages fit both widths in an initial dark pass and a final light pass with actual owner-enabled Reduce Motion. The final twelve samples show zero running document animations and sampled no-animation/0s-transition/auto-scroll styles. Narrow palette fits; resource limits and demo comparison empty state remain honest; service-table right columns are reachable inside their own scroll. Source selects instant inspector scrolling under the actual preference, but scroll timing is not instrumented. Physical-device/signed-in narrow comparison and VoiceOver remain unverified.

Local and [exact-source hosted run 39764785990](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39764785990) pass 271 portal cases, formatting and production build; original archive/JUnit digests verify. The 329 backend/configuration/workflow blobs retain prior verified identity. Both catalogs and 587 earlier proof files / 74 original capture pairs stay unchanged. Stop only the owned check server and close its temporary tab; product API/preview/workers remain. No new request, cloud/Temporal/CloudWatch call, identity change, grant, migration, worker replacement or teardown runs. [Evidence](../evidence/developer-portal/README.md#responsive-focus-and-actual-reduced-motion).

The owner chooses to keep VoiceOver pending and begin screenshots. Give the explicit reminder and first Retained AWS Services state, original-file destination and filename/byte preservation instructions. No new owner original, actual video or transcript is reviewed in this increment. [Current project status](PROJECT_STATUS.md) separates the complete create/release path and local portal from unfinished live deletion/recovery and independent reproduction.

## Keep original holders connected and prepare their private route

Implement a runnable holder command and bounded listener around the original controllers/journals. Keep actual old/later credential objects in the holder, authenticate each explicit command, confirm exact persisted completion metadata and recheck current scope after acknowledgement. Reject uncertain results without reconnecting or reissuing.

Initial local verification passes 808 writer cases, including 63 new cases, after correcting two token-count assertions and a handshake-clock fixture. A further test reproduces a real connection-expiry boundary: the old candidate could save an observed result after total expiry, then refuse continuation. Preserve that failure and both changed inputs. Bound every frame/action by the shorter connection/operation deadline and check before token retrieval. The expired result now remains dispatched. The owner confirms no shared private route and requests one prepared; add an explicit local userspace SOCKS5 adapter, a two-port Tailscale proposal and scoped example policy, with official version/action/archive identities. Preserve the end-to-end TLS and original admission checks.

Final local checks pass **832**, including **87 new cases**; a 336-file source archive matches corrected commit `1abdab024a59765594aca14df01cf82a6ea8a3ea`. Exact-source [run #87](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39821157151) passes **2,849/49/6**, with original archive/report digests verified. The earlier 2,825-case hosted pass retains its original scope. No actual VPN, account enrollment, route/access policy, workflow/Pod, AWS credential, IAM/RBAC write, retained worker/catalog update, service removal or teardown is performed. The initial test inputs were not archived; later expiry inputs and all diagnostics are retained. [Evidence](../evidence/service-deletions/README.md#persistent-holders-and-private-route-preparation).

The owner requests remaining implementation before screenshots/video. Keep captures deferred and require a fresh explicit reminder. Separate learning notes explain route versus identity versus permission, lost acknowledgements and deadlines. Actual route/operator/bootstrap, valid-request denial/reconciliation, native handoff/removal/recovery and independent learning remain open.

## Continue without the optional route and prepare valid publisher checks

Honor the owner's choice to continue without Tailscale. Keep its proposal historical, remove account/client setup from prerequisites and select no replacement VPN automatically. Add fixed valid ECR requests with genuine 5 MiB tar bytes, server-issued upload IDs, separate unconsumed part/completion fixtures and accepted manifests with unused immutable tags. Record original action/session/context/request intent durably before I/O; preserve returned identifiers before later freshness checks. Explicit AWS access-denied codes stay distinct from invalid, expired, conflicting and uncertain requests.

Focused verification passes 898, including 66 new cases. Preserve the intermediate sandbox failures and JSON-order test assertion correction. A new regression then exposes inherited TLS key logging in frozen credential children; remove that setting and retain the original failure. The final 339-input archive matches corrected source `cc25e0988ab69835acbbb837db5c9825931acbc4`. [Run #89](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39888456152) passes 2,915/49/6 with original artifact/report digests verified. Source run #88 was superseded and cancelled; its partial result is not a pass. Counts overlap.

All 593 earlier proofs, 74 original capture/report pairs, retained selectors and private histories stay unchanged. No live cloud/identity request, network setup, holder/profile installation, IAM/RBAC write, retained catalog/worker update, removal or teardown runs. Live holder commands, independent denial/reconciliation/native handoff and service removal/recovery remain unfinished. Screenshots/video are deferred. [Evidence](../evidence/service-deletions/README.md#valid-publisher-requests-and-original-one-shot-records).

## Attach one selected Kubernetes holder

Extend the original Pod reader with the exact holder command, one-use non-terminal stdin, action-audience token projection and unshadowed read-only configuration mounts. Add one bounded owned attachment child with reviewed executable/config file pins, a restricted cluster/authentication configuration, a second Pod read before framing, discarded bounded stderr and no retry. The unchanged TLS runtime still authenticates the exact original Pod/SA independently. No real tool/Pod/permission installation or cloud call is made.

Initial checks expose fixture buffering/refusal assertions and later a fixture file mapping/timer assertion; preserve those diagnostics. A sandbox run also refuses existing loopback listeners. After correcting the fixtures and running the local-network subset, 211 checks pass. A further fault test demonstrates a genuine cleanup defect: stream-close failure skips child reaping. Retain the failing test and input archive; make every cleanup stage run independently, then reject any unresolved cleanup. Final local verification passes **2,481 unit cases**, including **54 new attachment cases**, with 518 PostgreSQL integration cases excluded; formatting/lint pass 265 files. Groups overlap. Actual original bootstrap, publisher routing and live denial/reconciliation/handoff/removal remain open. [Contract](HOLDER_ATTACHMENT.md) and [receipt](../evidence/service-deletions/holder-attach-check.json). Final owner captures remain deferred; final shared teardown remains unapproved.

The next bootstrap review finds that a whole Secret directory exposes symlinks, while the unchanged holder profile reader requires a regular file. Preserve a failing directory-mount admission regression and exact inputs; require separate read-only `subPath` profile/CA file binds instead. Keep the purpose-token directory projection rotating. Corrected local verification passes **2,482 unit cases**, including **55 attachment cases**, with 518 integration cases excluded and lint/format unchanged. Actual kubelet file behavior remains part of installation review. [Correction receipt](../evidence/service-deletions/holder-attach-mount-check.json).

Corrected source `7ac2263b42d9665680b10ba3110aa4277aa1c454` passes [hosted run #92](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40060134220): **3,000 Python / 49 Terraform mock / six container checks**. All job steps succeed; publishing identity is skipped. Verify the archive against GitHub's digest, retain original report bytes and match every Terraform/image input against the 344-file source archive. Superseded source run #91 is cancelled and has no full-pass claim. [Receipt](../evidence/service-deletions/holder-attach-source-run.json). No actual holder/permission installation, EKS attachment, AWS request or shared teardown runs.

## Discover the original operator action

Read the retained original service's catalog: generation two remains present with successful create/release, zero deletion executions and no reserved action. Add an explicit read-only operator check using the original private selectors/database and bounded parameterized inventory. Distinguish missing request/activation/workflow/action from a consumed step or synthetic evidence; retain an actual action binding only in trusted memory and keep runtime readiness false. No request, plan, action, holder or journal is created.

The first focused suite passes 35. A further regression shows a consumed writer step could reuse a cached candidate through the initial guard. Preserve the failing test and exact input archive; recheck eligibility before and after the unchanged canonical catalog guard. The corrected focused suite passes 41, including five real PostgreSQL cases using disposable databases and synthetic rows. Both autocommit settings preserve rows, an injected update is rejected and a foreign database refuses. Full local unit verification passes **2,518**, with **523 integration cases excluded**; lint/format pass 269 files. Groups overlap. [Operator contract](WRITER_OPERATOR.md) and [local receipt](../evidence/service-deletions/writer-operator-check.json). Actual service-specific activation, full original controller/journal bootstrap, publisher connectivity and live cloud lifecycle remain open. Final captures stay deferred; final shared teardown remains unapproved.

Run the committed command at `e5d7c5efa47c86b97eeef3daff7382272c4f4d5b` against the original retained catalog. It returns expected exit two with `deletion_request_required`, generation two present and zero executions/actions. Compare all 26 table digests before/after: unchanged. Retain the original bounded command output privately and publish only its hash, source-bound summary and table digests. No raw catalog copy, action, holder, journal, cloud request or teardown is made. [Actual retained observation](../evidence/service-deletions/writer-operator-retained-check.json).

The same exact source passes [hosted run #93](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40103472777): **3,041 Python / 49 Terraform mock / six container checks**, with all steps successful and publishing identity skipped. Download the original archive, verify GitHub's digest and match every Terraform/image report input against the 348-file source archive. [Receipt and original report identities](../evidence/service-deletions/writer-operator-source-run.json). Disposable tests and actual retained observations retain separate scopes; counts overlap.

## Prepare publisher TLS over four S3 objects

Preserve the original GitHub-hosted job requirement and the owner's choice to continue without Tailscale. Implement an outbound HTTPS byte adapter over four exact mutable objects, with the maintained AWS SDK preparing separate GET/PUT capabilities. Keep original journals/catalog on the Mac and holder credentials in the original runtime. There is no new bucket, public listener, runner registration, permission grant or live capability issuance. Actual current action and original bootstrap remain required.

Preserve the initial failures caused by unrealistic mock HTTP responses and a synchronous large-send fixture. A further fault test exposes a genuine relay defect: temporary nonblocking send/receive backpressure stops the route. Preserve that failing input archive and correct it to retain pending bytes and resume. Also close owned sockets on thread-start failure. Final checks pass **2,560 local unit cases**, excluding 523 PostgreSQL integration cases, and **104 focused cases**, including 42 new mailbox cases. Lint/format pass 272 files. Real sockets/inner TLS and official SDK signing use dummy credentials and simulated S3/identity/catalog/issuer responses; counts overlap.

Document reusable bearer URLs, overwritten objects, missing-object 403 versus 404, finite transfer/request windows, version retention/cost and unresolved DNS/thread cancellation limits. Neither routing digests nor acknowledgements are authentication or lifecycle proof. Workflow/profile handoff, real S3 validation, full operator bootstrap, service-specific activation and live denial/reconciliation/native handoff/removal remain open. [Contract](PUBLISHER_MAILBOX.md) and [local receipt](../evidence/service-deletions/writer-mailbox-check.json). Final owner captures remain deferred; final shared teardown remains unapproved.

Exact mailbox source `ce728fdfa8814ef2630e94f10c5e8da8366aa092` passes [hosted run #94](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40108794385): **3,083 Python / 49 Terraform mock / six container checks**. All check-job steps pass; publishing identity is skipped. Verify the original artifact digest, all Terraform/image input checksums against the 351-file source archive and the six local receipt source hashes. [Original report identities](../evidence/service-deletions/writer-mailbox-source-run.json). Hosted tests use a disposable catalog/image and simulated external services; no live capability, S3 request, holder installation, AWS permission change or teardown is made. Counts overlap. Subsequent evidence commits change no runtime.

## Assemble original writer components under one local lock

Add trusted-code composition for the canonical catalog and original selectors, existing publisher/runner controllers, concrete holder readers, barriers, acquisitions, verifier, remote/observation records and ECR probe journal. Derive one exact original action directory; require preallocated owner-only storage, hold one process lock and preserve the original child formats. Fresh initialization requires an empty reviewed directory. Reopening requires every original child/lock and never fills missing history or reconstructs credentials.

The first test setup omits action discovery before guarded reader construction: preserve its 29 setup errors and exact inputs. Correct the fixture and pass 29. A further regression exposes a genuine defect: following renamed history through a changed directory reference passes inode-only checks. Preserve that failing test/input archive; require both the canonical original path and inode on every guard. A test import error is also retained. The final 31 focused cases include a real competing-process lock, partial-save refusal, lost policy reply without duplicate dispatch and an authenticated simulated acquisition/observation that retains the actual object inside the holder and refuses replay after reopening.

[Startup contract](ORIGINAL_WRITER_STARTUP.md) and [local receipt](../evidence/service-deletions/writer-bootstrap-check.json). These are actual local file/process/crypto checks with simulated external services, not a live action or AWS permission result. Concrete authenticated client selection, live operator/workflow/private-profile delivery and installation remain open. Screenshots/video stay deferred; final shared teardown remains unapproved.

Full local unit verification passes **2,591**, with 523 integration cases excluded and lint/format passing 274 files. The 31 startup cases are a subset; counts overlap.

Exact assembly source `2e38fe9bd5f9a792f52571b429068fbe989ce079` passes [hosted run #95](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40111171566): **3,114 Python / 49 Terraform mock / six container checks**. All check-job steps pass; publishing identity is skipped. Verify the original archive digest, all 353 archived files against the Git tree, every Terraform/image input and all nine local source hashes. [Receipt](../evidence/service-deletions/writer-bootstrap-source-run.json). New startup tests simulate external services; disposable database/image checks remain separate from retained history and live cloud permission. Counts overlap.

Record the private profile handoff ordering constraint from official GitHub documentation: repository secrets are read when a workflow queues, while the final holder profile needs observed job/check-run identity. Prepare an unimplemented proposal with a pre-dispatch private GET capability and later job-bound payload, explicitly adding one bootstrap object beyond four transport objects. No secret, object, real capability or workflow is installed. Clarify the mailbox's calculated frame-traffic ceiling separately from its inner payload bound; no real bandwidth/cost measurement is claimed. [Proposal](PUBLISHER_PROFILE_HANDOFF.md). Final owner captures remain deferred and final shared teardown remains unapproved.

## Fetch a private profile in the original hosted holding job

Implement a bounded private GET grant/payload validator, a once-only publisher entry point and a dispatch-only workflow with the original hosted job/holding-step names. Pin the reviewed TLS leaf/CA in the grant before dispatch; validate the later profile against actual job/check-run metadata. Extract the original job metadata validator without relaxing its checks. Remove the private grant from child-process environment inheritance and expose no profile artifacts or raw failure values. SDK signing uses dummy credentials and remote responses remain simulated in tests.

Preserve an initial fixture-import collection error; the corrected subset passes 118. Real inner-TLS CLI handoff and logging refusal extend it to 120. A further regression reproduces an actual expiry gap: longer-lived signed mailbox URLs allow local transport startup after the profile deadline. Retain the failing input archive and narrow the local plan's absolute expiry without claiming URL revocation. An ensuing focused run fails in CLI TLS startup, while the full suite passes 2,648; a diagnostic completes the runtime but fails its output assertion because diagnostic stderr was intentionally added. Review identifies a fixture timestamp that could predate SDK grant creation across a second boundary; correct that fixture and add explicit refusal coverage for early publication. Do not recast that isolated failure as a confirmed production cause. Final focused verification passes 122, including 58 new cases; local/full groups overlap. [Contract](PUBLISHER_PROFILE_HANDOFF.md) and [local receipt](../evidence/service-deletions/writer-profile-check.json).

A separate read-only GitHub job-list observation confirms the existing completed verification jobs expose the expected check-run link and hosted label. It is not a holder run. Actual original operator grant preparation, one-shot publication, private secret delivery, reviewed activation and live connectivity remain open. No real grant, secret/object, issuer call, AWS policy change or teardown runs. Final owner captures remain deferred.

Final local unit verification passes **2,649**, with 523 integration cases excluded and lint/format passing 277 files. The 122 focused cases, including 58 new cases, overlap this suite.

Confirm the documented `return_run_details` option for future operator dispatch: require an exact returned run ID/URLs instead of guessing the latest run. This remains an unimplemented contract; no dispatch call is made. [Official API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event).

Exact fetcher source `190f76f49cb904cdcef87948af5a37d68cbeaffe` passes [hosted run #96](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40114235059): **3,172 Python / 49 Terraform mock / six container checks**, including 58 new cases and 523 disposable PostgreSQL cases. Aggregate job success and reports verify; publishing identity is skipped. GitHub provides no per-step entries for this run, so record that metadata limitation instead of an all-steps-success claim. Verify the original archive digest, all 357 Git-tree files, every Terraform/image input and nine local source hashes. [Receipt](../evidence/service-deletions/writer-profile-source-run.json). The manual holder workflow is registered with zero observed runs; no holder dispatch, real capability, secret/object installation, AWS permission write or teardown occurs. Counts overlap; final owner captures remain deferred.

## Retain original operator delivery before external writes

Implement internal grant preparation, private CLI-stdin secret installation, exact returned-run dispatch and conditional checksummed S3 profile publication. Derive a separate original delivery directory without changing the six writer journals. Require current original catalog/selector/account, repository identity/source, reviewed tool pins, safe frozen SDK transport and local lifetime/method locks. Persist intent before I/O and returned identifiers before later guard failure. There is no live CLI or resource installation.

An initial forced-retry fixture loops after the SDK refuses a second send; interrupt after seven passing cases and preserve diagnostics/inputs. Correct the fixture to request one retry, then pass eighteen. A further restart test exposes a genuine defect: returned-but-invalid dispatch metadata could permit publication after reopening. Preserve the failure and exact inputs; distinguish returned from checked and require checked prerequisites. Add late-guard secret, source/repository/client/file and fetcher-compatibility checks. Final local verification passes **2,676 unit cases**, including **27 new cases**, with 523 integration cases excluded; lint/format pass 279 files. [Contract](PUBLISHER_DELIVERY.md) and [receipt](../evidence/service-deletions/writer-delivery-check.json). External services and actual CLI encryption/authentication are simulated. No real grant, secret/object, holder dispatch, AWS write, catalog mutation or teardown runs. Owner captures remain deferred.

Exact delivery source `420ad914d7d8e0aeabeb63b8922041a4eaed329a` passes [hosted run #97](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40148108167): **3,199 Python / 49 Terraform mock / six container checks**, with all reported check-job steps successful and publishing identity skipped. Verify the original archive digest, all 359 source files against Git, every Terraform/image input and nine local source hashes. [Source receipt](../evidence/service-deletions/writer-delivery-source-run.json). Simulated delivery tests remain separate from actual retained observations and live cloud permissions; counts overlap.

The committed read-only operator command refreshes the original local catalog at that same source: expected exit two, generation two present, zero deletion executions/actions and runtime readiness false. Preserve private command output identities and publish only the bounded summary. No full-table digest comparison is repeated and no AWS health/credit check is claimed. [Actual prerequisite refresh](../evidence/service-deletions/writer-delivery-retained-check.json). Real activation and live client/tool/holder orchestration remain open; no action, delivery record, real grant/secret/object, AWS write or teardown is performed. Final owner captures stay deferred.


## Prepare the holder profile before opening the operator

Add an in-memory original-action Pod proposal, scheduled-Pending selection and immutable private Secret renderer. Review the complete admitted definition separately, preserve actual UIDs and node assignment, and retain the existing Running/process/token checks. The required Secret supplies the startup dependency; no placeholder profile, early credential collection, shell wrapper or new VPN is introduced. No installer or admission exception is applied.

Preserve the first CLI-import collection error and the next 3-failure/27-pass report. The latter exposes both an outdated fixture Pod route and the real dependency on a Running holder during acquisition-journal initialization. Separate trusted source/profile preparation from later operator opening instead of relaxing that requirement. The focused set first passes 30; add a regression for selection mutation during publisher readback and pass 31. Intermediate complete input snapshots were not captured; final inputs and original reports are retained.

[Startup order and admission review](HOLDER_POD_STARTUP.md). The generated runner admission policy would reject the different holder; installed policy readback, a narrowly scoped revision, actual registry publication, live source/installation wiring and reliability proof remain open. Owner captures remain deferred, and final shared teardown remains unapproved.

Final local units pass **2,793**, including all **31** new startup cases; 523 integration cases are excluded. Lint/format pass 290 files. The [local receipt](../evidence/service-deletions/holder-pod-check.json) retains original report hashes and the final 371-file input archive. Counts overlap; hosted verification remains a separate observation.

### Exact-source startup verification

[Hosted run #101](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40223612667) verifies source `520a4655058ff0f2f8341cf2901e3f391ba08afa`: **3,316 Python cases**, including all 31 new startup cases and 523 disposable PostgreSQL cases, plus **49 Terraform mocks, six application-container checks and 22 holder-image checks**. All reported check-job steps pass; publishing identity is skipped. The [source receipt](../evidence/service-deletions/holder-pod-source-run.json) verifies the original four-report artifact digest, all 371 archived Git blobs, all local final input hashes, all three report input maps and ten critical source hashes. Counts overlap the local suite.

The [actual original catalog check](../evidence/service-deletions/holder-pod-retained-check.json) still observes generation two present and zero deletion actions/executions. The new proposal refuses the missing original action before image selection or manifest rendering. It makes no catalog writes or cloud requests and does not recheck current workload health, credit balance or the earlier full-table digests. Later evidence/documentation-only publication changes no runtime inputs. The documented 60-second attachment ordering is an installation requirement; a live installer/deadline coordinator remains unimplemented.


## Review one holder admission path

Prepare an action-bound revision of the existing runner Pod policy, preserving the original expressions/messages, binding and Job policy. The reserved holder name takes the exact holder branch and cannot fall back to the ordinary runner branch. Pin a Kubernetes 1.36 field model, require all unselected structural fields absent and render honest access-review bodies without granting RBAC.

Actual local API probes expose the typed-object/map CEL mismatch; a field-based predicate compiles. Preserve the allOf schema extraction failures and the incorrect attach query, then correct those checks. Independent source review finds two test-tool gaps: binding targets were insufficiently constrained, and fixed-kind inventory plus Namespace deletion could miss foreign resources. Final source rejects foreign binding scope, discovers listable namespaced resources, refuses incomplete/foreign inventory, conditionally removes exact owned test admission/identity/RBAC objects and retains the Namespace without cascading deletion.

Final local units pass **2,831**, including **38 new cases**, with 523 integration cases excluded; lint/format pass 293 files. The [receipt](../evidence/service-deletions/holder-admission-check.json) preserves original results and the 375-file final input archive. Counts overlap. [Review and boundaries](HOLDER_ADMISSION.md). Final committed-source API/hosted verification remains separate; no production policy, IAM/RBAC grant, holder installation, catalog activation or shared teardown occurs.

### Committed-source local API result

At source `6acf924ff36af315639c7b75b9f118e3987deae8`, the [original local API report](../evidence/service-deletions/holder-admission-api-check.json) passes **38 conditions** against Kubernetes v1.36.1. The [independent review](../evidence/service-deletions/holder-admission-api-review.json) matches all six report inputs to Git, verifies all actor workload creates use server dry-run, and confirms ten individually pinned test objects removed from eleven created. The original Namespace UID/definition remains present; no Namespace DELETE is sent. Expected default public CA/ServiceAccount objects remain there. This single approximately eight-second interval is not a deployment benchmark.

The separate [actual original catalog read](../evidence/service-deletions/holder-admission-retained-check.json) still observes generation two present, zero deletion actions/executions and refusal before proposal rendering. No catalog writes or cloud requests occur. This refresh does not recheck current workload health, account credits or earlier full-table digests. Hosted source verification remains separate.

### Hosted admission source verification

[Run #102](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40258418374) verifies source `6acf924ff36af315639c7b75b9f118e3987deae8`: **3,354 Python cases**, including all 38 new admission cases and 523 disposable PostgreSQL cases, plus **49 Terraform mocks, six application-container checks and 22 holder-image checks**. All reported check-job steps pass; publishing identity is skipped. The [source receipt](../evidence/service-deletions/holder-admission-source-run.json) verifies the original four-report ZIP digest, all 375 archived Git blobs, the final local input map, ten critical source hashes and all report input maps. Counts overlap the local suite. This hosted check does not include the separate actual local API proof or any AWS policy installation. Later evidence/documentation changes no runtime input.


## Read the original installation before proposing a change

Add a selector bound to the canonical retained create/preparation records, exact named policy/binding reads and five fixed authorization queries through the original authenticated client. Preserve action-gated holder TokenReview and all persistent-write refusals. Compare against saved UID/definition pins, not a live object adopted as its own baseline.

Actual local file inspection exposes an unsupported assumption in the initial 54-case fixture: the preparation has no terraform ServiceAccount pin. Preserve that evidence boundary, report its current observation with null historical matches and require only the three genuinely recorded anchors. Distinguish identity from current Deny/matcher/type-check configuration. Saved original API responses expose default empty selectors and explicit scope; share a non-mutating normalizer that rejects nonempty selectors and nondefault scope.

Final local units pass **2,856**, including 23 new readback cases and 2 normalization regressions; 523 integration cases are excluded. The overlapping 100-case focused group and lint/format 296 files pass. The [receipt](../evidence/service-deletions/installation-readback-check.json) retains original results and 378 final source inputs. [Readback guide](WRITER_INSTALLATION.md). Actual committed-source audit/hosted verification remain separate. No original action, private history, production policy or shared teardown is created or changed.


### Match the native access-review wire form

Preserve the initial actual audit refusal: authentication succeeds, but Kubernetes omits the empty core-group field in an allowed review response. The first TLS fixture had echoed it. Add a failing native-response regression, then omit only that empty field in outgoing original/future-holder review bodies while preserving exact response comparison and every scope boundary. No role or grant is expanded. Final local units pass **2,858**, including 24 reader cases and 3 admission regressions; 523 integration cases are excluded. The overlapping 102-case focus and lint/format 296 files pass. [Corrected source receipt](../evidence/service-deletions/installation-wire-check.json); [actual initial refusal](../evidence/service-deletions/installation-live-refusal.json). Corrected committed-source live/hosted results remain separate.


### Observe the original installation

At source `304969c667374c054e183eeb668dcf7e9e2d1015`, the [actual read-only command](../evidence/service-deletions/installation-live-check.json) observes matching original Namespace/policy/binding pins, passing current configuration and six allowed access queries. Preserve the missing ServiceAccount history and generation-two present catalog with zero deletion actions/executions. The direct command exits `2` for incomplete prerequisites. Retain two earlier unclassified corrected-source refusals, the bounded diagnostic and traced results rather than treating every attempt as successful. No policy, grant, workload, original history or catalog is changed.


[Hosted run #104](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40435691350) verifies the corrected source with **3,381 Python cases / 49 Terraform mocks / six application-container / 22 holder-image checks**. The [source receipt](../evidence/service-deletions/installation-readback-source-run.json) verifies the artifact digest, all 378 source blobs, final local inputs, eleven critical hashes and every report input map. Counts overlap. All reported check-job steps pass; publishing identity is skipped. Evidence/documentation publication adds no runtime change after the verified source.


## Keep holder startup on one deadline

Add `HolderStartupBudget` bound to the original action and selected Pod pins. Start its fixed 60-second wall/monotonic window before future immutable Secret dispatch; keep the same instance through client reads, operator opening, attachment, marker delivery and runner TLS/purpose-token authentication. A local marker write cannot acknowledge remote receipt, so authenticated runner readiness completes the window. Protect terminal transitions against concurrent failure and delayed timer callbacks. Failure retains original history and reaps only owned local attachment resources.

Final local verification passes **2,942 unit cases**, including **84 new cases**, with 523 PostgreSQL cases excluded; lint/format pass 283 files. Preserve the initial local-server permission failure, marker-only checkpoint, stale signed fixture token and full-suite module-path collection failure. The [receipt](../evidence/service-deletions/holder-startup-window-check.json) records every report and the 382-file final snapshot. [Operating guide](HOLDER_STARTUP_WINDOW.md). These are cooperative continuation limits with simulated cloud responses, not a hard real-time bound or live EKS startup proof. Exact-source hosted verification is separate; no action, Pod, Secret, policy or shared teardown occurs.


### Original activation remains absent

At committed source `a578b4df517105368fb3b0c8b928a95bd3d23aca`, the [actual read-only catalog check](../evidence/service-deletions/holder-startup-window-retained-check.json) observes generation two present before and after. Pod preparation refuses the missing original action before an image or startup budget can be selected. There are no deletion actions, executions or reservations; no catalog write or cloud request occurs. The check does not reconstruct missing ServiceAccount history, recheck current AWS health/credits or compare earlier full-table digests. The shared timing component therefore remains tested implementation, with live installation still pending.


### Hosted startup-window verification

[Run #105](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40616871653) verifies source `a578b4df517105368fb3b0c8b928a95bd3d23aca`: **3,465 Python cases**, including all 84 new cases and 523 disposable PostgreSQL cases, plus **49 Terraform mocks, six application-container checks and 22 holder-image checks**. All reported check-job steps pass; publishing identity is skipped. The [source receipt](../evidence/service-deletions/holder-startup-window-source-run.json) verifies the original four-report ZIP digest, all 382 archived Git blobs, the final local input map, twelve critical hashes and every report input map. The holder package includes the new startup module: 33 modules, 34 runtime files and 44 checked inputs. Counts overlap the local suite; no actual EKS installation or writer-denial proof is implied. Later evidence/documentation publication changes no runtime input.


## Retain holder creates before sending requests

Add a separate original-action creation journal with private files, an exclusive lock, immutable body hashes, durable dispatch intent and one send claim. The authenticated client permits only the exact prepared Pod/Secret creates, proves each name absent and preserves lost replies without a resend or candidate adoption. Secret dispatch rechecks the reviewed never-started Pod and original namespace/ServiceAccount, then starts the shared budget. Known false TTY omission is handled without changing raw pins or permitting true/untyped values.

Final local units pass **2,982**, including **40 new cases**, with 523 PostgreSQL cases excluded. Lint/format pass 286 files. The [receipt](../evidence/service-deletions/holder-creation-check.json) retains the original reports and 385-file final input archive. Seven initial Secret cases expose a shared fixture executable; a later seven expose missing fixture resource versions. Correct fixtures pass without weakening production authentication or identity checks. [Operating guide](HOLDER_CREATION.md). No actual original action or cloud resource is changed by these tests; committed-source hosted verification remains separate.

A fresh [operating snapshot](../evidence/aws-foundations/current-operating-check.json) observes the original EKS 1.36 cluster, one running node, eleven Running Pods, no active Jobs/PVs/PVCs, one NAT and one application load balancer. Official regional price quotes are recorded with exclusions; this is metadata/list pricing, not a bill or endpoint-health proof. The original local Temporal/cloud/release containers are found stopped with their original identities retained. A compatible SQL-only worker is [built and checked](../evidence/service-deletions/worker-images/31dbd30c93bb.json) against its thirteen committed inputs; no live worker is started. Fresh private catalog/history backups and a local-only activation proposal are prepared for explicit review.


## Check the committed holder image

The actual local Linux build at `020809d74ca9c1fd0e958e826c80f10e439bec67` passes all 22 isolated offline checks. Its 44 checked inputs match the committed source, with 33 modules and 34 runtime files. [Original image report](../evidence/service-deletions/holder-creation-local-image.json). No registry upload, real holder or cloud change occurs. The approved local window later resumes the exact original server, then stops before intent or worker start because completed release history is missing. The original service stays generation two present, with no cloud change.


## Review retained completion after history retention

Source `020809d74ca9c1fd0e958e826c80f10e439bec67` passes [hosted run #106](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40698947061): **3,505 Python / 49 Terraform mock / six application-container / 22 holder-image checks**. The original archive, 385 Git blobs, eight critical hashes and report input maps verify. The actual local activation is a separate failed attempt: the original October 16 completion is older than the observed one-day retention. The unchanged exported history matches the published audit/current catalog and replays successfully offline. A [fresh local continuation](LOCAL_WORKFLOW_RECOVERY.md) passes read-only checks and awaits approval; no history import, proof, cloud change or removal occurs. Earlier diagnostic failures remain preserved.


## Reserve the original first writer gate

The fresh local continuation is explicitly approved and records generation-three intent, delivered workflow and the one SQL-only worker. Its controller omits the explicit operator reservation and times out; preserve that failed journal. A guarded completion verifies the same operation/run/plan and performs only the missing first reservation, with no new request, redispatch or restart. [Actual readback](../evidence/service-deletions/holder-activation-check.json) observes one reserved writers_fenced action, zero observations/proofs and zero cloud changes or resource deletions. The gate is ready for later proof; writer fencing itself remains unverified. Original histories/backups and both failed execution records stay intact.


## Prepare the holder artifact publication

Add a current-action publication command for one dedicated immutable ECR repository. The command verifies the existing checked image/source, records creation and push dispatch before external writes, isolates registry authorization in a temporary private Docker configuration and checks the returned manifest against the local configuration digest. A lost reply preserves the consumed attempt; no automatic cleanup or republish is available. Forty-one focused checks pass with simulated registry/catalog responses and actual local files/locks. Full local units pass **3,023**, excluding 523 PostgreSQL cases. [Local receipt](../evidence/service-deletions/holder-registry-check.json). Actual publication and hosted verification are recorded separately. [Operating guide](HOLDER_IMAGE_PUBLICATION.md).


## Verify Docker store identities before publication

The first actual artifact attempt creates its dedicated repository, then fails during Docker push with no acknowledged image. Preserve that journal and the missing original diagnostic detail. Actual export reveals that this Docker store returns an OCI manifest ID; configuration has a different digest. Correct the reader to verify both identities and all layer hashes, keep explicit Linux/amd64 push selection and add credential-redacted failure diagnostics. [Local correction receipt](../evidence/service-deletions/holder-registry-store-check.json): **3,031 units**, including **49 registry cases**, eight added; 523 PostgreSQL cases excluded. Hosted run #107 verifies the earlier source with 3,546 Python/49 Terraform/six application/22 holder checks; it does not cover the later store finding. [Recovery review](HOLDER_PUSH_RECOVERY.md). No additional push, policy, holder or proof occurs yet.


## Read back the published artifact and prepare admission

One explicitly approved additional push succeeds against the original repository/tag, using corrected Linux/amd64 manifest/configuration checks. [Independent readback](../evidence/service-deletions/holder-registry-published-check.json) matches both tag/digest and the original repository/failed-attempt hash. Corrected source `bc19bc74f3f4f1ce9eedcd78f130bca7ee98ada9` passes hosted run #108: **3,554 Python/49 Terraform/six application/22 holder checks**, with all 388 Git inputs verified.

The actual EKS [native review](HOLDER_NATIVE_INSTALLATION.md) passes creator lookup, ten authorization questions and policy schema dry-run, preserving the old policy and its denial of the proposed holder. A concrete one-policy/one-unstarted-Pod window is prepared, with approval pending. The initial guarded read refusal remains unclassified and preserved; the safely traced repeat succeeds. No policy, Pod, Secret, proof or deletion is performed by preparation.


## Match the observed EKS credential projection

The approved native window acknowledges the existing policy at generation two and observes clear type checking, then its exact-holder server dry-run is denied before any Pod creation. Preserve that failed window. Actual original runner fields show a canonical mount without a trailing slash and a requested token lifetime of 82,346 seconds. Correct only the operator admission/selection expectations, using a bounded 79,200–86,400 second credential projection and retaining the exact observed raw pin; the purpose token remains 600 seconds. The retained executable image inputs are unchanged. [Local receipt](../evidence/service-deletions/holder-projection-check.json): **3,054 units**, including 23 new cases and an overlapping 106-case focus; 523 PostgreSQL cases excluded. The independent captured-field regression initially fails and remains retained. [Review](EKS_IDENTITY_PROJECTION.md). No corrective cloud write or real Pod is performed by these tests.


## Verify the corrected projection before the live update

The real isolated Kubernetes API probe passes all 45 conditions with simulated provider injection, preserving ordinary runner controls and denial cases. All workload submissions are dry-run; only exact owned fixture objects are removed, with its empty Namespace retained. The independently verified hosted source passes 3,577 Python cases, 49 Terraform mocks, six application and 22 holder-image checks. Its original artifact digest, 389 Git inputs and report maps agree. [Source receipt](../evidence/service-deletions/holder-projection-source-run.json). The existing live policy remains at generation two; the [corrective review](EKS_IDENTITY_PROJECTION.md) is prepared separately and no holder Pod or Secret has been created.


## Keep provider labels and volume order in the model

The approved token-range correction updates the policy to generation three, then the exact holder dry-run still refuses before Pod creation. Preserve this second failed window. Read-only runner metadata and the maintained webhook expose two further differences: the provider's identity label and prepended credential volume. Correct admission, Pending selection and CREATE acknowledgement together, keeping the submitted Pod body unchanged. Scheduled topology labels remain a separate Node-checked observation. The 200-case focus passes after preserving the captured-field regression, initial loopback restriction and acknowledgement mismatch. The [new review](EKS_IDENTITY_PROJECTION.md#provider-mutation-correction-prepared-for-review) remains unapplied, with no Secret, permission grant, proof, deletion or teardown.


Full local verification of this correction passes **3,070 units**, including 16 new cases, with 523 integrations excluded. Ten critical source hashes and 389 final inputs remain retained in the [local receipt](../evidence/service-deletions/holder-mutation-check.json). The actual generation-three refusal and fresh EKS read-only review have separate receipts.


## Reach the approved unstarted holder boundary

[Hosted run #110](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40874616155) verifies the corrected source with 3,593 Python / 49 Terraform mock / six application / 22 holder-image checks; all 389 source inputs and original report digests agree. After fresh owner approval, the live existing-policy correction reaches generation four, both admission probes pass and one unchanged Pod request returns its acknowledged UID. [Independent readback](../evidence/service-deletions/holder-native-installed-check.json) verifies scheduled Pending, never started, matching main Node topology and missing required Secret. The Secret slot remains unprepared. Both failed windows remain intact. No permission grant, writer proof, resource deletion or shared teardown occurs; live runtime/source assembly remains open.


## Connect original resources and keep the holder visible

Add the frozen-identity transport for existing publisher/runner policy adapters, current versioned identity state and complete EKS association reads. Its check mode authenticates the real caller and validates the original resource incarnations in 33 logical CLI commands, creating no operator history or cloud write. Policy writes require the same open original operator and existing dispatched child records.

Wire exact-namespace Job/Pod collection GETs and keep the selected verification holder in raw inventory, distinguished by its original reader, UID and full definition. The first actual inventory read exposes omitted nested type fields; preserve that refusal and the independently captured response. Infer only missing fields from validated typed envelopes, reject explicit mismatches and leave raw evidence unchanged. The corrected actual collection sees one Job/two Pods, verifies the original holder pin and stops correctly because it is Pending.

[Local verification](../evidence/service-deletions/writer-resource-check.json) passes **3,118 units**, including 48 new cases and a 258-case focus, excluding 523 integrations. Twelve critical hashes and 393 final inputs are retained. [Resource observation](../evidence/service-deletions/writer-resource-live-check.json), [inventory observation](../evidence/service-deletions/writer-holder-inventory-live-check.json) and [guide](WRITER_RESOURCE_SOURCES.md) separate actual reads from simulated policy tests. All 44 retained holder-image inputs remain unchanged. No Secret, grant, workflow, holder startup, proof or resource deletion occurs.


## Verify the source and prepare the isolated image check

[Run #111](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40979640183) passes 3,641 Python / 49 Terraform mock / six application / 22 holder-image checks. The original artifact digest, all 393 Git inputs, twelve critical hashes, report maps and both actual-read implementation maps agree. [Source receipt](../evidence/service-deletions/writer-resource-source-run.json).

Refreshed read-only startup metadata keeps the original holder unstarted and its required Secret absent. No holding workflow, fetch grant or original operator history has been started. The image digest is not observed in the selected node's image list. Prepare [one isolated --help image check](HOLDER_IMAGE_CACHE.md) before the original startup clock begins, with restricted security settings and no writer session. The reviewed namespace/compatibility dry-runs create nothing; its one-namespace/one-Pod window remains unapplied and needs fresh scoped approval. No permission change, deletion or final shared teardown is included.


## Execute the isolated image check

After explicit scope approval and exact-source verification, one owned namespace and one `--help` Pod are created on the existing main node. The exact manifest executes and exits zero with no restart; the complete stored specification matches target-namespace admission. [Actual receipt](../evidence/service-deletions/holder-image-cache-check.json) retains the acknowledged UIDs, current definition pin and original private-record hashes. The observed controller window lasts 19.202308 seconds and is not a performance benchmark. Independent readback confirms both objects retained and the original holder still Pending/never-started, with its required Secret absent. No existing policy/grant, profile, writer proof, removal or shared teardown occurs.


## Carry publisher checks without moving credentials

Add fixed publisher commands over the existing authenticated holder channel, retaining actual sessions, genuine tar bytes and accepted manifests in the job. The original probe journal records both commands and individual requests before execution acknowledgement, filters results before persistence and preserves accepted IDs before later checks. Preparation/barrier order, exact scope, freshness and replay refusal stay enforced. Publisher capacity is 64 commands; runner capacity remains 16. The four-object mailbox has a bounded 512-block allowance without longer deadlines or new capabilities.

[Local verification](../evidence/service-deletions/publisher-probe-check.json) passes **3,150 units**, including 32 new cases and an overlapping 172-case wiring group. The complete mocked mailbox sequence checks 31 commands/42 requests and 16 denial results. Preserve the response-filter regression, earlier mailbox/fixture failures and one unclassified initial broad-run stop; the traced full run passes. The retained earlier runner-source compatibility case also passes locally. All 395 final source inputs are retained. [Guide](PUBLISHER_PROBE_HANDOFF.md). No workflow, Secret, image publication, holder startup, cloud permission change, proof or deletion occurs. Exact-source hosted verification is recorded separately below.


## Verify the publisher handoff from committed source

[Run #112](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41020517188) passes **3,673 Python / 49 Terraform mock / six application / 22 holder-image checks** at `a1ec1fffae6ea8687c24f26643494e6da614f868`. The [source receipt](../evidence/service-deletions/publisher-probe-source-run.json) verifies the original artifact digest, all 395 Git inputs, six local critical hashes and every report input map. The hosted complete mailbox matrix passes; the current offline holder closure has 36 modules/37 files and 47 inputs. No registry upload or live activation occurs. Earlier local failures remain preserved, including the unclassified first broad-suite stop.


## Check the runner's actual service-state key

Add the fixed current-object GET to the original authenticated runner channel, with an allowed pre-barrier baseline and old/later denial checks after all original barriers. Independent current-object observations bracket each command, preventing a missing or changed object from counting as successful denial. Results remain bounded authenticated reports; no state write, lock, credential export or SQL proof is introduced. The original observation file gains an optional guarded state-check map, with unresolved work blocking later observations.

[Final local verification](../evidence/service-deletions/runner-state-check.json) passes **3,183 units**, including 33 new cases and 191 overlapping wiring cases, excluding 523 integrations. Preserve early tuple/sorted-record fixture errors and both broad input snapshots. The [actual retained-operator read](../evidence/service-deletions/runner-state-live-control-check.json) validates the 2,577-byte current service object in the original account after fresh resource selection; it is not a runner permission result. [Guide](RUNNER_STATE_PROBES.md). All 398 final inputs and nine critical hashes remain retained. No holding workflow, Secret, image publication, Pod update, permission change, proof or deletion occurs. Hosted verification is separate and pending; the old image requires a reviewed executable/installation update before using the new command.


## Verify runner reads and inspect credential-cache readiness

[Hosted run #113](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41133721775) passes **3,706 Python / 49 Terraform mock / six application / 22 holder-image checks** at source `99c9afad5bf79b91bec4d683e39d99c6919fa6ad`. The [receipt](../evidence/service-deletions/runner-state-source-run.json) verifies all 398 Git inputs, original artifact/report hashes and the actual operator reader's seven implementation hashes. The current 38-module/39-file offline holder closure is checked without publication or installation.

A separate [installed-agent inspection](RUNNER_CREDENTIAL_CACHE.md) observes active addon `v1.3.10-eksbuild.3`, image tag `v0.1.37`, empty addon configuration and no cache override. Matching upstream defaults and AWS caching guidance leave fresh issuance within the 900-second holder window unverified. The first local metadata save fails on SDK datetime serialization; a timestamp-normalized read succeeds, preserving both attempts. No setting, agent Pod, role, association, original holder, Secret or acquisition history is changed. A cache-aware method and executable/installation update remain pre-start work.

## Review the retained holder image change

`HolderImageRevision` prepares a four-operation conditional patch for the original acknowledged Pod: test UID, resource version and old image, then replace only the image. It requires the same action repository, original selected identities and node, scheduled never-started status and observed absent Secret. Fresh pre-send and independent later-observation checks reject drift. Original creation bytes and selected plan stay unchanged. [Guide](HOLDER_IMAGE_REVISION.md).

The [local receipt](../evidence/service-deletions/holder-image-revision-check.json) records **3,232 passing units**, including 49 new cases, with all 400 final source inputs verified. A prior unchanged-source broad run stops one existing policy-source case on freshness; the isolated repeat and next full run pass. The original reports remain, and the initial cause is not established. Earlier fixture/collection errors remain explicit; 523 integrations are excluded locally. This helper sends no request, creates no update journal and enables no startup. Image publication, durable scoped delivery, effective-plan transition and cache-aware acquisition remain unfinished. No original approval is reused, and final captures remain deferred.

The separate [actual retained-object observation](../evidence/service-deletions/holder-image-revision-retained-check.json) confirms the original holder remains scheduled Pending/never-started with its Secret absent, and the earlier isolated help Pod remains Succeeded on the same Ready node. Observation time is `2026-10-31T00:23:36.370780+00:00`, October 30 locally. Eight logical Kubernetes reads and association collection change no cloud object. An initial final save fails on a mistyped implementation filename; its diagnostic remains beside the corrected read. No new image execution or startup is implied.

[Hosted run #114](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41149536537) passes **3,755 Python / 49 Terraform mock / six application / 22 holder-image checks** at `c81ca29535fd0e6eada53fd8335559024ea5f119`. Its [source receipt](../evidence/service-deletions/holder-image-revision-source-run.json) verifies the original artifact digest, all 400 archived Git inputs, all report input maps and the actual reader implementation hashes. Original Terraform/application/holder report bytes remain unchanged. No image publication, Pod update, Secret installation, session acquisition or proof occurs; durable delivery and cache-aware startup remain open.

## Record and verify one holder image delivery

`HolderImageUpdateJournal` reuses the original creation lock/mutex and preserves the old creation bytes. It saves the exact request and consumed intent/send before authentication or transport. The original Kubernetes client admits only the dedicated journaled image PATCH, surrounded by complete selected-identity/Pod/absent-Secret reads. Response metadata and hashes are saved before later catalog/deadline checks; incomplete bodies, conflicts, missing/wrong identity/version and started-Pod replies cannot verify delivery. A later matching Pod cannot replace a lost acknowledgement. Startup remains unauthorized. [Guide](HOLDER_IMAGE_REVISION.md#recorded-delivery).

[Local verification](../evidence/service-deletions/holder-image-update-check.json) passes **3,272 units**, including 40 new cases, with 402 final inputs retained. Focused groups pass 141 Pod/journal cases and 72 HTTPS cases; these overlap the full suite. Preserve the initial symlink exception-class mismatch and earlier 21/69-case reports without treating their intermediate sources as the final snapshot. The shared scheduled/never-started validator now checks both a returned Pod and the later independent observation.

[Hosted run #115](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41153059499) passes **3,795 Python / 49 Terraform mock / six application / 22 holder-image checks** at `e0c31db682a1d2d94ac102c031b7c20e9725ead6`. Its [receipt](../evidence/service-deletions/holder-image-update-source-run.json) verifies the original artifact, all 402 source inputs, nine critical hashes and every report input map. The 38-module offline holder closure remains unchanged. Actual update delivery, publication provenance, permission/admission review, configuration transition, cache-aware acquisition and lifecycle proof remain open. No live cloud mutation, shared teardown or new capture occurs.

## Carry the updated definition into timed configuration

`UpdatedHolderSelection` checks original creation history, verified update delivery and fresh Pending/absent-Secret observations, preserving the original plan and Pod slot. Adoption closes the old update driver/client scope. The new plan drives profile construction; optional selection evidence is atomically bound to the Secret body hash. Reopening validates historical review and immutable update evidence without refreshing observations or clearing one-shot state. The startup client requires the new-definition budget and fresh actual Pending/Secret checks. [Guide](HOLDER_IMAGE_REVISION.md#bind-configuration-to-the-updated-definition).

[Local checks](../evidence/service-deletions/holder-startup-selection-check.json) pass **3,303 units**, including 31 new cases, plus overlapping groups of 120 selection/journal cases and 77 HTTPS cases. Preserve the first missing-Secret-endpoint fixture failure and earlier 37/five-case results separately from the final 404-input snapshot. The 64-KiB combined-record limit refuses before replacing creation bytes. HTTPS configuration is synthetic and leaves its simulated Pod Pending/budget active; actual runner authentication is not exercised.

[Hosted run #116](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41158480311) passes **3,826 Python / 49 Terraform mock / six application / 22 holder-image checks** at `dd060821c578f7aba4f45f41ce53675bb8fe5f48`. The [receipt](../evidence/service-deletions/holder-startup-selection-source-run.json) verifies all 404 Git inputs, nine critical hashes, original artifact digest and every report input map. No actual image publication/update, Secret, process/session, permission change, proof, resource deletion or shared teardown occurs. Live controller/cache/authentication and full lifecycle proof remain unfinished; captures remain deferred.

## Prepare the minimal credential-cache window

Prioritize the remaining live path; defer optional UI work, extra benchmarks, expanded failure matrices and further standalone lessons. A fresh native read still observes the same active credential-agent version, empty configuration and one Ready agent. The [cache-only proposal](RUNNER_CREDENTIAL_CACHE.md#prepared-cache-only-window) adds only `--max-cache-size=0` temporarily and later restores defaults on the same version. Both SDK requests validate and the private controller passes syntax/native read-only preflight. The [review receipt](../evidence/service-deletions/runner-cache-window-review.json) binds scope/controller/specification hashes without publishing private account or billing data. No actual update or credential issuance occurs. The shared-agent rollouts are outside the prior one-Pod approvals and require this exact window's explicit approval.

## Publish the verified image and recover local capacity

The owner approves the exact cache-only window; retain the matching private approval and defer its two updates until live verification is ready. The existing runtime passes all 22 actual local offline container checks, with all 49 runtime inputs matching verified source `dd060821c578f7aba4f45f41ce53675bb8fe5f48`. Actual TLS 1.3 socket-pair authentication validates the local trust material without cloud changes. One additional immutable image is published to the existing dedicated repository and read back at manifest `sha256:df0aaf5c22d5f2275fd47247239f6d03141fe13438d151c4ec7d495e317ce3c1`; existing repository identity/tags match and no policy or repository is created. [Actual preparation result](../evidence/service-deletions/live-holder-preparation-check.json), [original local image report](../evidence/service-deletions/live-holder-image-check.json), [exact published manifest](../evidence/service-deletions/live-holder-manifest.json).

The native server dry-run accepts the exact conditional image-only patch for the original unstarted Pod. The apply invocation subsequently fails on the local PostgreSQL connection before opening a creation/update journal or making a Pod write. Docker's backend log confirms disk exhaustion. Reclaim only 12 matching downloadable provider binaries from non-original service work directories, retaining identical copies and verifying all 114 selected state/lock hashes unchanged. This recovers 8.84 GiB without selecting plans, backups, journals, database volumes or personal files for removal. A supported Docker Desktop restart times out; Computer Use is unavailable and a normal manual desktop restart is requested. Keep the original histories and failed diagnostics; do not resend the image or apply a reset. No holder, Secret, IAM change, proof or shared teardown occurs. No additional runtime feature, full regression run or lesson is added for this operational work.

## Install the verified image on the retained Pod

Docker and the original PostgreSQL endpoint respond again. A fresh guarded continuation delivers one conditional image-only update on the same Pod; the earlier catalog-connectivity failure never dispatched a write and stays retained. A separate native read validates the new definition, original namespace/ServiceAccount/Pod identity, scheduled Pending/never-started state and absent required Secret. The existing retained-selection component accepts the updated definition in memory, preserving original creation-journal bytes and leaving the startup budget prepared but unstarted. [Actual update receipt](../evidence/service-deletions/live-holder-image-installed-check.json). No image is republished, Secret prepared, cache setting changed, credential acquired, IAM policy changed, proof admitted or resource removed. Complete live profile/session orchestration remains the next required work; optional expansion stays deferred.

## Prepare one coordinated writer window

Connect the existing verified components in one [reviewable operational controller](../evidence/service-deletions/live-writer-window-controller.py). Its actual read-only preflight verifies the retained action/updated holder, current original roles/repository/state/association, active workflow, usable service-image manifest, current TLS material and unchanged runtime inputs. The first chain-to-DER parser incorrectly treats the certificate chain as one certificate and fails before any cloud write; retain that attempt and correct extraction to the pinned leaf. The later complete preflight passes. Thirty-six focused existing delivery/startup/publisher/runner checks pass in 17.63 seconds using isolated simulated cloud replies. [Scope receipt](../evidence/service-deletions/live-writer-window-review.json).

The [concrete window](LIVE_WRITER_WINDOW.md) joins the already approved temporary cache setting with one holding job, private profile/transport delivery, the original Pod's required Secret, four retained credential samples and three original-service deny policies. Run requires separate owner approval bound to the exact scope/controller, preserves partial failures without replay and restores only a verified cache application. No actual holder, workflow, secret, credential acquisition, policy installation, proof or removal occurs during preparation. Optional expansion and extra lessons remain deferred; screenshots/video remain for the end.

## Retain the failed holding job and restore agent defaults

Execute the owner's exact approved window once. Temporary cache apply succeeds; one private GitHub fetch secret and holding dispatch are acknowledged. The publisher step fails before live binding, and default cache restoration succeeds. A fresh native/resource read verifies the original Pod remains never started with its required Secret absent, original creation history unchanged and all three service deny policies absent. No payload publication, runner Secret, held writer credential, policy, proof or deletion is dispatched. [Actual receipt](../evidence/service-deletions/live-writer-window-execution.json).

The original job's generic catch-all output leaves its exact cause unclassified. A later actual GET of the original still-valid bootstrap URL returns `404 NoSuchKey` from the operator route; it is not a hosted-route diagnosis. Add fixed stage/reason reporting to the publisher entrypoint, allowing only known literal codes and never raw exception strings, grants or URLs. All 62 focused checks pass, including four new privacy/wrapped-failure cases. An initial test collection error is retained; an explicit per-test script import fixture fixes the ordering dependency. [Local receipt](../evidence/service-deletions/publisher-diagnostics-check.json). The consumed live/cache windows and partial delivery histories remain intact. No additional workflow or cleanup is attempted.

[Hosted run 41170147399](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41170147399) subsequently passes **3,830 Python / 49 Terraform mock / six application / 22 holder-image checks** at `59474ee72a0979523de334747eb01801869a0617`. The [source receipt](../evidence/service-deletions/publisher-diagnostics-source-run.json) validates the original artifact digest, all 405 archived Git inputs, the two changed-file hashes and all report input maps. Original report bytes remain retained. This verifies the diagnostic correction and regressions without another live window, registry publication, holder startup or cloud resource change.

## Isolate the bootstrap diagnostic from live execution

Add an explicit diagnostic-only mode to the existing manual holding workflow, defaulting off. It validates the already-expired stored grant only as historical structure, checks the real native environment and reads its own job metadata once through the unchanged strict validator. It never follows the storage URL or constructs a fetcher, mailbox, holder or writer session. Output contains bounded known status/conclusion values and fixed reason codes. Unexpected provider states remain rejected rather than becoming accepted readiness. All 69 focused cases pass, including seven new cases. [Local receipt](../evidence/service-deletions/publisher-bootstrap-diagnostic-check.json).

Prepare a [separate one-shot dispatcher](../evidence/service-deletions/publisher-bootstrap-diagnostic-controller.py) requiring verified source, existing expired-secret metadata, unchanged failed delivery history and a new owner approval. Its sole eventual write is one diagnostic-only workflow dispatch; no secret is renewed or replaced and no AWS operation is included. [Concrete scope](PUBLISHER_BOOTSTRAP_DIAGNOSTIC.md). No additional run occurs during this preparation; original failed/consumed records remain retained.

[Hosted run 41207458499](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41207458499) passes **3,837 Python / 49 Terraform mock / six application / 22 holder-image checks** at `5066ee9acc2e7212b3bd7b4cb6c3c78356a01220`. The [source receipt](../evidence/service-deletions/publisher-bootstrap-diagnostic-source-run.json) validates the artifact digest, all 405 archived Git inputs, all three changed-file hashes and every report input map. Finalize the operator-only dispatcher's exclusive, durable intent claim and immediate pre-send rechecks; its syntax/style checks and [actual read-only preflight](../evidence/service-deletions/publisher-bootstrap-diagnostic-review.json) pass. The preflight observes the original failed run, unchanged delivery, existing unmodified secret and expired retained grant. No job is dispatched and no AWS call occurs; the exact new-job approval remains pending.

## Match GitHub's unstarted cleanup state

Execute the separately approved diagnostic once. [Run 41215579681](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41215579681) validates the stored expired-grant structure and actual native environment, then reports the unchanged holding-job validator's `writer_context_later_step_started` rejection. Holding step 5 is running; cleanup steps 9/10 are `pending` with null outcomes and absent start/completion timestamps. The old condition allows only `queued`. [Actual receipt](../evidence/service-deletions/publisher-bootstrap-diagnostic-execution.json). The job uses no storage URL, writer issuer or holder and makes no AWS call. Original delivery bytes remain unchanged; this one-job approval is consumed.

Accept `queued` and `pending` only for genuinely unstarted future steps, additionally requiring absent start/completion timestamps. Keep earlier-step success, active holding-step and source/job identity checks. All 143 focused cases pass, including ten new cases for the observed number gaps, normal profile fetch and rejection of progress hidden behind a waiting label. [Local receipt](../evidence/service-deletions/publisher-pending-steps-check.json). The image import closure has 48 unchanged inputs; only `github_holding_job` changes in the remaining shared module, confirmed by AST comparison. Keep the original image/source provenance and do not publish a replacement automatically. Actual paired startup and consumed-delivery recovery remain unfinished; no additional diagnostic/live job, policy, proof, deletion or teardown is performed.

[Hosted run 41216375360](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41216375360) passes **3,847 Python / 49 Terraform mock / six application / 22 holder-image checks** at `a483d22fc8f7cf398611f2cfab75836b6e4301af`. The [source receipt](../evidence/service-deletions/publisher-pending-steps-source-run.json) validates all 405 archived Git inputs, all three changed-file hashes, original artifact digest and each report input map. Retain original report bytes. A local read-only watch times out before CI finishes; subsequent collection observes the same successful run without a rerun. No additional diagnostic/live job, registry publication or AWS operation occurs.

## Keep the failed delivery as a locked recovery parent

A fresh actual read verifies the original holder still never started with its required Secret absent and service fences absent. Prepare an explicit recovery delivery with its own canonical directory, parent hash and nonce, retaining the old file and lock. Require a failed acknowledged pre-profile run, expired original grant, untouched holder configuration and no operator/acquisition history; never adopt unknown dispatches or automatically retry the normal path. Reuse the existing one-shot delivery methods and preserve a replayed old run reply before rejecting it.

All 87 focused cases pass, including 13 recovery cases and profile publication for a distinct simulated job through the original operator. An initial simulated API lacks the selected holder paths; the corrected transport passes. [Local receipt](../evidence/service-deletions/publisher-delivery-recovery-check.json), [actual prerequisites](../evidence/service-deletions/publisher-recovery-readiness.json), [remaining controller/approval boundary](PUBLISHER_DELIVERY_RECOVERY.md). No real grant, secret, workflow, holder, policy or resource removal is performed.

[Hosted run 41220151302](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41220151302) passes **3,860 Python / 49 Terraform mock / six application / 22 holder-image checks** at `00b7b2346bcddac3355a35bcad41a1a5cfd7789f`. The [exact-source receipt](../evidence/service-deletions/publisher-delivery-recovery-source-run.json) verifies all 406 archived Git inputs, three changed-file hashes, original reports and artifact digest. The 13 recovery cases overlap the full count. This is offline verification; it creates no live recovery grant, job, holder, policy or deletion.

## Prepare a complete recovery continuation

Wire the explicit recovery delivery into a separate controller, preserving the failed parent, original Pod and empty operator directory. Fresh native/source/GitHub reads pass; the credential agent is Ready on restored defaults at generation three. Review the original image's 49 inputs separately from verified operator/publisher source: only the GitHub metadata helper differs. Keep the original image. Two preflight reads stop at public-report/private-reader and restricted-read interfaces; retain both and correct the operator reads without changing runtime source.

Fourteen isolated controller stop/restoration checks pass, including uncertain cache writes, consumed-window refusal and parent preservation without skipping restoration. The published test copy passes too; counts overlap. [Exact proposed window and evidence](PUBLISHER_DELIVERY_RECOVERY.md#coordinated-recovery-window-prepared-for-review). The complete new cache/secret/job/startup/service-deny window is prepared, awaiting one fresh owner approval. No recovery grant, workflow, holder startup, policy write, proof or removal occurs during preparation.

## Stop before configuration and correct the reader contract

Execute the approved recovery once. Temporary cache application and default restoration both verify, ending at managed generation five. A new private secret/holding job is acknowledged; actual job binding accepts the previously rejected unstarted pending cleanup steps. The controller then passes the integer repository constant to the strict decimal-string publication-reader API and stops before profile construction. The publisher subsequently reaches its fixed fetch deadline without a payload. Retain both failed delivery records, approvals, jobs and private logs. [Execution receipt](../evidence/service-deletions/publisher-recovery/execution.json).

Independent native/catalog/service-policy reads verify the original Pod remains scheduled Pending and never started, its Secret and all three service fences absent, the creation Secret slot untouched and the original parent unchanged. No writer credential, policy, proof or deletion is dispatched. The unsuccessful controller claim-to-cache-restoration interval is 116.008769 seconds; it is not a provisioning or service-recovery metric.

Move correct decimal-string reader construction into read-only preflight and reuse that reader in source assembly, leaving the underlying strict API unchanged. Seventeen isolated cases pass, including three new actual-constructor/ordering regressions. Actual corrected collection verifies two selected builds, twenty visible publication runs and twenty terminal attempts, without a new job or AWS change. [Correction evidence](../evidence/service-deletions/publisher-recovery/reader-wiring-check.json). The original approved controller bytes remain private and at their immutable Git source. A new successor preserving both failed records still needs preparation; do not clear or replay the consumed recovery.

## Continue from retained failed records

Add an explicit bounded parent chain to the existing delivery recovery. Keep the original paths and every record; verify each predecessor's lineage, expired grant, terminal failed attempt-one job, private file identity and original lock. Derive a fresh successor path from the immediate predecessor hash and retain reused replies before rejection. Add a read-only parent inspection using the same creation gates so preparation can stop before any new cloud window.

All 113 focused cases pass, including 26 new continuation cases; original bytes/locks, unknown or progressed history, busy/replaced locks and a further simulated successor are covered. Earlier overlapping reports and an initial corrected collection error remain retained. [Local receipt](../evidence/service-deletions/publisher-continuation-check.json). Full hosted checks and next-window native/source wiring remain pending. No new secret, job, holder, policy, proof or resource removal is performed.

[Hosted run 41225625475](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41225625475) verifies source `4d8259a9b56cc2460268685a9e2db16bd20eeba7`: **3,886 Python / 49 Terraform mock / six application / 22 holder-image checks**. Its [source receipt](../evidence/service-deletions/publisher-continuation-source-run.json) validates all 406 Git inputs, both changed-file hashes, every report input map and the original artifact digest. The 26 continuation cases overlap the full Python count. This automatic verification starts no live holding job or AWS resource.

## Prepare the next complete writer window

Wire the retained-parent chain into a separate controller with the corrected publication reader, full publication-history inspection before any cloud update, verified current source, the same original holder image/UID and a fresh cache scope at restored generation five. The actual parent inspection initially stops because verified image-update adoption is omitted; the corrected read reopens the unchanged update journal, verifies fresh native observations and adopts only in memory. The same creation gates then pass. Both failed records stay pinned and the successor directory is absent.

Eighteen isolated controller cases and the published copy pass; an initial copied CI-ID fixture failure remains retained. The complete actual native/source/GitHub/TLS preflight and fresh cache readiness pass. [Exact new scope](PUBLISHER_DELIVERY_RECOVERY.md#next-window-ready-for-review). Preparation creates no job, secret, credential, policy, proof or cloud change. One new complete-window approval is pending; every earlier one-use approval remains consumed. No physical removal or shared teardown is included.

## Exercise the entire controller call path

Execute the exact approved continuation once. Cache apply/restore verify at managed generations six/seven; one fetch secret/holding job is acknowledged. The controller renders configuration in memory but calls the journal's three-argument prepare_secret API with one rendered body. It stops before recording a Secret slot or sending configuration. The publisher later reaches its bounded fetch deadline. Preserve all three failed records and approvals. Independent reads confirm the original holder remains unstarted with its Secret and service fences absent. [Actual receipt](../evidence/service-deletions/publisher-continuation/execution.json).

Replace that call with the body returned by prepare_secret(sources, endpoint, ca). Add a complete simulated controller walk with spies enforcing actual production API signatures and ordered milestones, rather than only early stop/cache paths. Fixture import/native-metadata failures are retained; the corrected fixture reproduces the production missing-endpoint error before the one-line fix. All twenty cases now pass, including the full baseline/acquisition/sixteen-ECR-denial/two-state-denial/three-policy/finalization path and latest-ancestor preservation. [Correction evidence](../evidence/service-deletions/publisher-continuation/secret-call-check.json). IO is simulated; no live pass is claimed. Runtime source is unchanged from the already verified commit, avoiding an unrelated full CI rerun. No additional actual window or shared teardown is performed.

## Finish the corrected verification scope

Prepare a separate controller/child path binding all three expired failed attempts, the same original action/holder image, fixed journal Secret call and a fresh cache scope at restored generation seven. Twenty exact-byte controller cases pass, including the entire simulated signature/order walk and restoration despite the latest ancestor changing. The complete actual scope review verifies all original native/source/TLS/resource identities and absent Secret/fences. An initial EKS association GET timeout is retained; its read-only retry passes unchanged bounds. [Current exact scope](PUBLISHER_DELIVERY_RECOVERY.md#current-verification-window). No job, secret, credential, policy, proof or resource removal occurs during preparation. A new one-window owner approval is pending; all earlier approvals remain consumed.


## Recreate the foundation in the new account

November 1: verify the separately configured non-root `idp-new` account and current service/credit prerequisites. Keep the historical default profile, context, bootstrap state, catalogs, journals and ten pre-existing source changes intact. Create independent protected state storage; all six native security checks pass.

Refresh the full-demo price estimate and inspect existing gross-cost budget alerts without modifying recipients. Recheck the exact operator address through two agreeing services, then apply the reviewed 50-create foundation plan. The actual apply returns successfully in 740.217478 seconds; fifteen independent AWS/Kubernetes checks pass. Install the four existing reviewed system network policies after server dry-run and activate only CoreDNS/EBS, leaving the other fifty resources unchanged. Nine final checks pass: five exact addon versions active, six Ready system pods and one Ready private worker.

Publish sanitized source/plan references, actual results, limits and retained operator archives under [new-account evidence](../evidence/aws-rebuild/README.md). Do not treat foundation readiness as workload isolation, persistent-volume recovery, application delivery or completed writer/removal proof. No shared teardown or old-account mutation occurs.


## Verify workload networking and retained encrypted storage in the new account

Allow an explicitly verified immutable image in the existing probe manifest factories while retaining the legacy account reader by default. Six focused cases pass; exact-source hosted verification then passes 3,892 Python / 49 Terraform mock / six application-container / 22 holder-container checks. Original artifact digest, all 407 archived Git inputs and report input maps verify before live fixture creation.

Keep a zero-write image preflight failure caused by Docker's short repository alias. Correct only known Docker Hub aliases, retain exact descriptor/manifest checks and acknowledge one isolated ECR publication. The live fixture passes twelve checks, including a repeated positive HTTP control after denials and marker data under a new Pod UID using the original PVC. One sample measures encrypted-volume provisioning/mount at 16.218095459 seconds and Pod replacement/data read at 9.191884500 seconds; intervals include operator/API overhead and establish no speedup.

Verify only owned fixture cleanup: namespace/class, PV/physical volume and test image repository. A fresh read confirms the shared cluster/nodegroup Active, one Ready worker, five pinned addons, six Ready system pods and four system policies. Raw data remains private; [sanitized evidence](../evidence/aws-rebuild/runtime/README.md) preserves sources, original failures, actual limits and outcomes. No catalog maintenance, historical journal rebinding or shared teardown occurs.


## Restore delivery components in the recreated account

November 2, UTC: source `39f4958` passes 3,902 Python cases, 49 Terraform mocks, six application-container checks and 22 holder-container checks. Original artifact/source inputs verify. A separate actual run at `fef56c8` verifies signed GitHub execution identity without assuming AWS authority. The separate new PostgreSQL server initializes successfully and all twelve runtime roles connect. Verified create/release images and the Terraform runner are ready; one OIDC provider and six restricted routing-identity resources apply with native readback and preserved state/launch custody. Argo CD and routing have four Ready Pods. The application namespace remains empty. [Actual receipt](../evidence/aws-rebuild/delivery/README.md).

The first Docker network preflight stops on null IPAM configuration before creation. A release image then fails its non-root import because restrictive host staging modes make source unreadable; a separate corrected build passes eight offline checks. A readiness wrapper fails after the actual native report succeeds; reconciliation reads that report without repeating native checks. Original failed records remain private and are not converted to passed attempts.

Add an explicit initialized-catalog option to the service helper so service operators and deletion reservations can select the same database without initialization, upgrades or password changes. It verifies owner/revision and the original database OID, refuses destination mismatch, missing identity or conversion of historical fixtures. Fifty-two local cases pass, including sixteen new cases; final hosted verification is pending. Publishing secrets still describe the old deployment; the recoverable cutover and actual service endpoint remain next. No shared teardown or final captures occur.


## Verify the recreated service

November 2, UTC: source `b867223` passes 3,918 Python cases, 49 Terraform mocks, six application-container checks and 22 holder-container checks; all 409 source inputs and original artifacts verify. Preserve verified recoverable values for the three historical publisher bindings, match their original timestamps and confirm no active jobs before retiring them. One fresh create uses the already initialized canonical catalog and installs three new service-bound values. Old AWS resources and original journals remain unchanged.

Actual create passes five checks: original runner provisioning, hosted build admission/Git publication, public endpoint/digest agreement, original result/observation agreement and unchanged V1 workflow definitions. The 55-event history replays. Acceptance through result is 353.726348 seconds; publication through result is 268.740447 seconds. These are single guided intervals, not manual-effort or improvement measurements. An independent later read confirms exact ready/version HTTP 200 responses, succeeded catalog state and healthy observation. [Baseline](../evidence/aws-rebuild/service-create/README.md). Retain the service for release and ordered deletion; shared teardown remains unapproved.


## Release the recreated service and prepare its portal observer

November 2, UTC: verified source `05fc974` passes twelve actual generation-two release checks. Repository, publisher role, Application, Service, target binding, route and original create/runner records stay unchanged. The SQL worker exits 47 after committing its result; a same-image replacement recovers the original run and replays its 33-event history. A separate later read confirms exact generation-two ready/version HTTP 200 responses and healthy/succeeded catalog state. [Actual release and measurement boundaries](../evidence/aws-rebuild/service-release/README.md).

Prepare schema-two portal bindings for directly initialized catalogs using actual initialization/selection, context and successful create/release records. The separate AWS-only API never opens a primary local pool and rejects local routes and writes. The loopback-only proxy can route AWS reads separately while preserving local API/retry identities. Twenty-nine local backend cases and 281 portal cases, production build and formatting pass. Initial test-double and formatting failures are corrected; full hosted verification and actual connection remain pending. No catalog migration, new role permission or shared teardown occurs.


## Restore the portal connection without changing catalog data

November 2, UTC: source `1e75f3b` passes 3,939 Python cases, 49 Terraform mocks and 28 container checks, with all 411 source inputs verified. The separate portal run passes 281 cases, formatting and build. Prepare schema-two binding from actual initialization/context and generation-two records; native read-only verification projects 55/33 raw histories into 21/15 filtered events. Preserve the initial preparation quoting failure, which opens no database.

The first HTTP check finds no local API listener and stops before login. Restore that listener from verified code with its original settings/credentials and matching stored revision; no initializer, migration, password or grant change runs. Preserve a separate controller compilation failure before execution. The portal listener is also stopped; restore it at the original address and append only the server-side AWS observer target. Local API routing stays unchanged.

Forty-three actual PKCE/team/read-only checks pass directly and through the portal proxy; these overlapping counts are not summed. Both catalog identities/rows remain unchanged. Browser developer login, new-account create/release histories, disabled AWS controls and switching back to the original local pending request verify. No owner screenshots are taken. The historical five-report recovery bundle is not copied; a direct-success report adapter remains pending. [Actual connection](../evidence/aws-rebuild/portal-connection/README.md).


## Bind reports for a successful first create

Add an explicit schema-two direct-success report bundle using the actual new-account create and release reports. Preserve the original schema-one recovery chain and reject attempts to hide its failure/continuation markers. Verify both reports' success/counts, shared service/fixture/create identity, fixed repository paths, file/Git hashes and actual operation/result correspondence. The browser requires the matching layout and exact links; one successful create produces one create card without invented stops. Fifty-nine focused backend and 287 frontend cases, production build and formatting pass. Full hosted verification and actual bundle/observer activation remain pending; no database or cloud change occurs.


## Activate the direct report bundle

November 2, UTC: source `a62439f` passes 3,965 hosted Python cases, 49 Terraform mocks, 28 container checks and a separate 287-case portal/build/formatting run. Original artifact digests, all 412 backend source inputs and 59 frontend inputs verify. Native API-role reads match the actual create/release results to one report each, with five/twelve complete checks. Preserve a preparation compilation failure that stops before execution; a separately compiled correction uses the unchanged actual reports.

Start a separate report-enabled observer and change only the AWS proxy destination. Keep the earlier observer for rollback. The same 53 actual PKCE/access conditions pass directly and through the portal proxy; both catalogs and the original local pending request remain unchanged. No migration, grant, cloud action or service request occurs. Browser control is unavailable and its native app fallback is denied, so rendered-card inspection stays pending. No visual pass or owner screenshot is claimed. [Evidence](../evidence/aws-rebuild/report-cards/README.md). Writer denial, native lock handoff, ordered removal and final owner captures remain next; shared teardown remains unapproved.


## Prepare the recreated service's original writer gate

November 2, UTC: run the existing twenty-check native ownership inventory in the clean execution checkout at `a62439f`, with an explicit new-server backup adapter and fixed read-only AWS operation allowlist. All forty-seven AWS read calls stay within that allowance. Verify the new physical PostgreSQL server and shared catalog identity, twenty-five unchanged catalog row sets, five exact state backups, seventeen Kubernetes object pins and twenty-two closed publication runs. The service stays generation two/present, with no removal intent or cloud changes. Archive listing is not a restore test.

The SQL-only worker passes eight actual offline checks. Preserve the already running original workflow server; take a consistent live SQLite backup, check its integrity and verify the completed original release's thirty-three-event history. Prepare a separate initial-selection adapter and one-use local controller that explicitly reserves the first writer gate after workflow dispatch. Seven isolated controller cases and actual read-only preflight pass. Keep the original row-reader, import-path and module-shadowing failures, all before state changes, plus the first failed test-collection report. [Exact proposed window](RECREATED_WRITER_WINDOW.md). Its new-account approval remains pending; writer proof, resource removal, captures and final shared teardown are excluded.


## Execute the approved local first-gate window once

November 2, UTC: verify the exact approved scope/source and execute its exclusive one-use controller. Accept generation-three intent, activate the immutable plan, start the verified SQL-only worker, dispatch the original workflow and explicitly reserve the first `writers_fenced` action. Stop with one action and zero proofs. No server restart, AWS/IAM/Kubernetes change, writer credential or resource deletion occurs.

Independent readback verifies the original running server, workflow memo/run, delivered outbox, restricted worker and shared catalog identity. Twenty tables remain unchanged; the other five contain only expected selected-service changes, preserving prior create/release rows. The initial readback comparison incorrectly expects catalog health unchanged; accepting new intent resets it to unknown/null by the existing SQL contract. Preserve that stopped readback and pass a separate corrected read without repeating activation. The older generation-two endpoint still returns HTTP 200. [Actual result and bounded local timing](../evidence/aws-rebuild/removal-preparation/local-window-execution.json). The approval is consumed; later writer effects and final shared teardown are not authorized by it.


## Read the genuine initial writer selection

November 2, UTC: keep historical recovery defaults/scopes, add explicit initial-preparation selection and bind the maintained catalog factory to original shared-catalog address/owner/revision/OID around later guards. The installation reader pins that same pointer. Local checks pass 224 writer regressions plus the new initial-installation case; preserve the original restricted-loopback fixture errors. Hosted source `468c1a9` passes 3,994 Python cases/49 Terraform mocks/28 container checks. Native resource reads then match the same reserved action and publisher/runner/state/association through 33 CLI commands, preserving all twenty-five catalog table row sets.

Two native installation reads refuse the old kubeconfig contract. The first parser correction checks only its initial entry and misses the retained canonical ARN entry. Preserve both refusals/diagnostics and inspect the complete file. Require both entries to match independently observed server/CA, with one context/user and the original selected profile; keep all other fields exact and leave the original file intact. Final source `a05ee25` passes 4,021 Python cases/49 Terraform mocks/28 container checks, all 415 Git inputs and original artifact digests. Fifty-six new relevant cases are included.

The separate final native installation read authenticates the operator and performs eight object reads/five non-persistent access questions. All recorded pins, basic configuration and permissions match. Original service-account UID/definition coverage is absent; exit 2/runtime readiness false remain honest. Both native reads preserve all twenty-five table row sets. A fresh local amd64 image at verified source `b260349` passes twenty-two offline checks, with all forty-nine inputs identical to the final source. Retained containers/selectors stay unchanged; only its owned disposable probes are removed. No image upload, holder, writer credential, permission change, proof, resource removal or shared teardown occurs. [Evidence and remaining scope](../evidence/aws-rebuild/writer-selection/README.md).


## Prepare the recreated holder's exact publication window

November 2, UTC: bind publisher prepare/publish to explicit initial selection and the maintained shared-catalog factory. Pin mode and selection scope in its immutable private plan. Eighty-three focused cases pass, including ten new mode/scope/incarnation/expiry cases. Hosted source `7b1f710` passes 4,031 Python cases, 49 Terraform mocks and 28 container checks; all 415 Git inputs and original artifacts verify.

The actual read-only proposal verifies the same reserved action/operator and absent dedicated repository. Exported image checks distinguish the OCI manifest/engine ID from its different configuration digest and verify eleven layers, all forty-nine original source inputs and supported single-platform push. All twenty-five catalog table row sets remain unchanged. Keep the earlier proposal immutable; create the short-lived canonical plan only inside a separately approved window, compare every field and publish immediately under the unchanged thirty-minute limit. Eleven isolated window cases and actual native read-only preflight pass. No canonical attempt, registry authorization, repository, upload, holder, permission change or deletion occurs. [Exact pending scope](NEW_ACCOUNT_HOLDER_PUBLICATION.md). Earlier local-only approval remains consumed; final shared teardown remains unapproved.

## Publish the approved recreated-account holder image

November 2, UTC: record the owner's explicit approval of frozen proposal `c088053`, verify the checked controller/source and execute its one-use window once. Fresh checks match the unchanged proposal; the maintained publisher creates a fresh canonical plan within its thirty-minute limit, creates one private action-owned repository and invokes one successful Linux/amd64 push. Temporary registry authentication stays private; no permanent credential or GitHub secret change occurs. Preserve the original proposal, claim and canonical plan/attempt/result; approval is consumed.

Separate native readback verifies repository incarnation/ownership, immutable tags/AES256, no repository policy, one exact image/tag and the approved manifest/configuration content chain. All eleven remote layers are available with matching sizes; their bytes are not independently re-downloaded. One recorded Docker invocation does not guarantee one wire request. All twenty-five catalog row sets remain unchanged from proposal through readback, with the same reserved action and zero proofs. No holder, IAM/admission/writer-policy change, resource deletion or shared teardown occurs. [Actual receipt](../evidence/aws-rebuild/holder-publication/publication-verification.json). Next is concrete holder/admission and fresh service-account coverage review; missing historical coverage remains explicit.

## Review the next holder installation without storing changes

November 2, UTC: recheck the same original action/catalog and published image through verified runtime source `7b1f710`. Read original namespace/policy/binding and the current ServiceAccount twice; keep the latter as a new baseline, never historical evidence. Ten actual operator-access questions allow the reviewed operations. The revised policy passes server schema dry-run, while the unchanged original policy denies the exact holder dry-run. Preserve a missing-import stop before API calls and a second stopped assertion expecting Forbidden/403 for the actual exact-policy Invalid/422 denial. Twenty-three isolated route and denial-attribution cases pass after correction.

The successful fixed-route adapter performs 24 requests beyond the maintained installation reader's own requests. All twenty-five catalog row sets remain unchanged, both Pod/Secret names stay absent and no creation journal is initialized. Revised current-generation type checking and actual positive/negative admission remain future checks. Freeze the exact policy spec, Pod manifest, fresh identity baseline and one-update/one-Pod scope privately. [Proposal](NEW_ACCOUNT_HOLDER_INSTALLATION.md) and [receipt](../evidence/aws-rebuild/holder-publication/installation-review.json). No stored cluster update, holder, configuration Secret, proof, deletion or teardown occurs; fresh approval is pending because the completed upload scope excluded cluster changes.

## Install the approved holder and stop before startup

November 2, UTC: record the owner's explicit approval of the frozen `e4b29db` policy/Pod scope, then check the one-use installer with twenty isolated scope/consumed-send cases and actual fresh read-only preflight. All 415 verified runtime inputs match. Execute the approved window once: conditionally update the existing policy to generation two, observe clear current-generation type checking, pass exact positive and changed-argument negative admission, then create and acknowledge one Pod through its original journal. Reach scheduled Pending with no process start and required Secret absent. The Secret slot stays unprepared.

A separate read-only process independently verifies the same policy/Pod identities, complete scheduled definition, existing Ready main Node/topology and absent Secret. Original namespace/binding and fresh ServiceAccount pin remain unchanged; missing historical ServiceAccount coverage stays explicit. All twenty-five catalog row sets and canonical attempt/selection bytes remain unchanged, with one action and zero proofs. Record the bounded 22.740606-second wall-clock interval as one update/probe/selection sample, excluding preflight/readback and claiming no provisioning/recovery/manual-effort result. [Actual receipt](../evidence/aws-rebuild/holder-publication/installation-verification.json). The one-use approval is consumed; private configuration, actual holder execution/authentication and writer denial remain next. No Secret, grant, writer-deny policy, deletion or shared teardown occurs.

## Prepare private delivery against the actual installed Pod

November 2, UTC: preserve the original named-profile kubeconfig and create a separately pinned attachment input from the authenticated cluster address/CA and exact existing AWS executable. The maintained attachment constructor accepts it without a child or startup. Keep two stopped URL-equality checks and the read-only diagnostic showing identical endpoint components with serialized hostname-case differences; use exact validated components and the authenticated client's server spelling. Keep a separate SDK datetime-serialization stop after native reads pass. Corrected separate preparation verifies 33 operator resource reads, both selected builds and all 22 visible publication runs/attempts closed, preserving all twenty-five catalog row sets.

Generate only private local TLS material; its actual owned socket-pair handshake verifies TLS 1.3, expected ALPN, strict hostname validation and exact leaf fingerprint without a listener or remote purpose token. Reuse maintained initial PublisherDelivery and the current startup/Secret APIs instead of old recovery paths. All 415 runtime inputs and 49 existing holder-image inputs match; no core/image change is needed. Fifteen isolated operational cases pass, including real method signatures across the complete simulated sequence, consumed-write refusal and conditional cache restoration. Retain JUnit for the same fifteen cases without adding duplicate counts.

Both actual cache/window read-only preflights pass and freeze the combined service-only live scope. An independent final read verifies all twenty-five catalog row sets, original creation journal and both configuration-file hashes remain unchanged; no live/cache claim, grant, job, Secret, writer session, policy or deletion is created. [Evidence](../evidence/aws-rebuild/writer-startup/README.md) and [exact unapproved scope](NEW_ACCOUNT_LIVE_WRITER_WINDOW.md). The completed installation approval remains consumed; actual live authentication/denial and later native handoff/removal remain open. Final captures and shared teardown remain deferred.

## Preserve the first new-account live startup failure

November 2, UTC: execute the owner's exact frozen combined window once. The managed agent disables caching and later restores defaults successfully. One private fetch secret/holding job and the original Pod's immutable configuration Secret are acknowledged. The operator's sixty-second startup clock expires while waiting for Running, before runner authentication, publisher profile delivery, all writer acquisitions and service deny policies. The same container starts 125 seconds after Secret creation; image pulling spans about two seconds. It then waits sixty seconds for a marker and exits with code one and zero restarts. The holding job completes with failure.

Independent native readback verifies the same resource identities, Failed Pod/retained Secret, absent three service fences, restored/Ready default agent generation three and all twenty-five catalog row sets unchanged. Preserve the first generic readback's missing job metadata; a separate exact checked-dispatch response reader verifies the actual acknowledged job and Pod event timeline. Its first local assertion incorrectly expects the state name acknowledged; the corrected distinct read uses the actual checked-state contract. No write is repeated. [Actual receipt](../evidence/aws-rebuild/writer-startup/live-window-execution.json). The mismatch is between Kubernetes release latency and a shared pre-Secret sixty-second clock. Secret retry behavior supports that interpretation; exact node backoff configuration is not established. Approval is consumed, with no credential, proof or resource deletion. Prepare bounded release/authentication separation and successor history before another live scope; do not replay or renew the failed attempt.

## Separate Kubernetes release waiting from authentication

November 3, UTC: add an explicit 240-second bounded release gate without renewing the original sixty-second authentication budget. An authenticated exact-Pod process timestamp charges elapsed running time; future/stale time, changed identity, restarted processes and clock changes refuse. Keep legacy behavior for callers that omit the option. A local replacement review holds the acknowledged failed parent lock/bytes and gives a successor independent slots in one canonical child location per predecessor. Changed review hashes cannot mint alternate retry paths. Final review adds repeated refusal if writer history progresses after review.

The [local receipt](../evidence/aws-rebuild/writer-startup/recovery-local-check.json) records 323 initial regression cases and forty final journal cases, with overlapping counts and preserved failed/restricted probes. Full clean hosted verification is pending. The [retained-image analysis](../evidence/aws-rebuild/writer-startup/recovery-image-compatibility.json) verifies 48 identical image inputs and an opt-in startup change whose legacy AST matches the original after removing that branch; no rebuild or registry upload occurs. All ten pre-existing working files and three old private-state files remain byte-identical. No runtime source update, live child journal, job, Secret, policy, proof or deletion occurs. [Implementation and next boundary](HOLDER_STARTUP_RECOVERY.md).

The first clean-source run at `1cf4b29` passes 4,086 Python cases and fails one exact floating-point equality in the timestamp-rounding test. Preserve the failed run and correct the test with five fixed microsecond inputs and a strict absolute numeric tolerance. Thirty-one release-gate cases pass locally; production timing code is unchanged. [Correction evidence](../evidence/aws-rebuild/writer-startup/recovery-rounding-check.json). The corrected full hosted run remains pending.

Corrected-source hosted run `41560672163` at `ec6fd58` passes **4,091 Python / 49 Terraform mock / 28 container checks**. Verify original report/archive digests, all 418 Git inputs, eight critical hashes and the 328 targeted cases included in the total. Keep the original failed report/JUnit separately. The source-checked candidate journal module then passes actual native predecessor review in an isolated read-only process, using the original runtime and canonical journal. Restore only the historical selected definition from the original installation archive; require the current native Pod Failed and exact immutable Secret acknowledged. All twenty-five catalog row sets and predecessor bytes remain unchanged; no child directory/journal or cloud write occurs. [Source evidence](../evidence/aws-rebuild/writer-startup/recovery-source-verification.json) and [native review](../evidence/aws-rebuild/writer-startup/successor-readiness.json). Controller integration and fresh live scope remain next.

## Keep creation fencing separate from retained reads

November 3, UTC: advance only canonical operator sources to verified `ec6fd58`, preserving eleven runtime evidence files, both writer histories and all 418 source inputs. Keep a preceding no-fetch stop caused by comparing intentionally dirty owner workspace files to committed inputs; the corrected attempt uses only verified Git bytes. No process restarts, dependency/catalog changes or cloud effects occur.

Further integration review catches the empty-history guard also blocking legitimate identity reads after the writer starts. Keep original custody checks on every read, but move unprogressed-history checks to new review/child creation, byte preparation, dispatch and send-claim boundaries. Forty-three local journal cases pass, including late progress, unconsumed blocked sends, retained reads and fresh-review refusal. [Receipt](../evidence/aws-rebuild/writer-startup/creation-boundary-check.json). Full hosted verification of this correction remains pending; no live recovery is attempted.

## Prepare the exact failed-helper replacement without executing it

November 3, UTC: creation-boundary source `5a3b232` passes 4,094 Python / 49 Terraform mock / 28 container checks. Verify all 418 archived inputs, original artifact digest and 331 overlapping targeted cases, then adopt only those source bytes in the canonical checkout. Preserve eleven runtime evidence files and both writer histories; restart no worker and migrate no catalog.

Prepare a separate one-use helper procedure: exact UID/version deletion of the owned configuration first and terminal Pod second, then one same-image successor in the canonical child journal, stopping unstarted with no Secret. The initial draft passes 37 isolated cases; native preparation stops at an empty core-group serialization mismatch before any stored cloud change. A separate one-review diagnosis verifies the omitted empty field and unchanged remaining attributes. Correct the request form without broadening scope, preserve an intermediate stale-expectation test failure, and retain 43 final passing cases.

Corrected actual preflight and a separate independent refresh match the frozen scope, exact existing three permissions and Ready existing Node/policy generation two. All twenty-five catalog row sets and original journal bytes remain unchanged. Both exact DeleteOptions also pass mandatory server-side dryRun=All with HTTP 200; fresh native reads verify unchanged original UIDs, versions and definitions with no deletion timestamp. Archive private originals, proposal and original reports. [Concrete scope](HOLDER_REPLACEMENT.md). Approval and execution remain absent; no helper, grant, writer credential, proof or shared resource is replaced.

## Replace the approved failed helper and verify the unstarted stop

November 3: record the owner's exact helper-only approval of scope commit `d94769f` and invoke the frozen controller once. Fresh native scope checks pass; exact UID/resource-version deletion removes only the owned configuration first and Failed Pod second, with both absence gates verified. Create and acknowledge one same-image successor in the canonical child journal, leaving its required Secret absent and its Secret slot unprepared. Stop scheduled Pending with no process start.

A separate read-only process verifies all 418 source inputs, the new acknowledged UID/complete selected definition, same Ready main Node and unchanged surrounding policy/namespace/ServiceAccount/binding identities. Reconstruct predecessor custody only from verified historical native archives; current native reads validate the replacement. Preserve both original writer histories and the original parent journal hash. All twenty-five catalog row sets stay unchanged, with the same one reserved action and zero proofs. [Actual result](../evidence/aws-rebuild/writer-startup/replacement-execution.json).

Record the single 27.987826-second claim-to-verified-stop/catalog-comparison sample, excluding preflight and independent readback; broader impact measures remain unmeasured. Consume this approval. No configuration Secret creation, holder authentication, writer collection, GitHub job, cache/policy/IAM change, application removal or shared teardown occurs. The next live bootstrap/denial scope still needs preparation and separate approval.

## Prepare writer verification against the retained successor

November 3: adapt the initial operational controller to the acknowledged child, holding its predecessor creation and failed delivery under their original locks/hashes. Use the maintained recovered delivery with a new nonce/job/profile, preserving the old run. Connect the 240-second release gate to the same original sixty-second process-age-charged authentication budget; finish runner authentication before publisher delivery. Bind the cache child process to the frozen approved driver hash, rather than trusting a mutable private review. Twenty-four isolated cases pass, including full real-signature sequencing, history refusals, expiry and unknown reply/restoration handling.

Actual read-only cache preparation/check verifies the unchanged default Ready generation-three agent and two fresh unexecuted request tokens. First live review stops on a compatibility receipt absent from the sparse operator checkout; load only its verified committed Git bytes, preserving the earlier stop. Corrected live review and independent refresh match the same source, successor, failed publisher parent and target resources. Keep a separate independent-report counter-format stop and corrected report. All five retained histories and twenty-five catalog row sets remain unchanged. [Exact unapproved scope](SUCCESSOR_WRITER_WINDOW.md). No startup, Secret/job, sample, policy or rollout occurs. Clarify that state probes are read-only and repository-step denials run under combined publisher barriers; protected state is not written and individual repository-policy causality is not claimed.


## Refresh observations at their point of use

November 3: execute the separately approved successor window. An initial STS transport failure occurs before any execution claim; preserve it and continue only the same unclaimed approval once. The actual window verifies cache application, acknowledges one private fetch secret/job, then stops on `delete_guard_stale_observation` before Secret retention/creation. Conditional default restoration verifies. Independent native readback finds the same Pending/unstarted Pod, no Secret or service deny policies, a failed unprofiled job and twenty-five unchanged catalog row sets. The approval is consumed. [Actual result](../evidence/aws-rebuild/writer-startup/successor-window-result.json).

Move Git/deployment work before resource selection. Collect genuinely new resource evidence after Running, requiring unchanged identities/state/deployment and charging that collection against the existing sixty-second process-age budget. Keep the executed controller unchanged and use a separate proposed controller/cache directory. Retain both failed delivery ancestors through the maintained continuation API. Thirty-eight operational cases and 421 focused cases pass with overlapping counts; final formatting/lint and the 38-case recheck pass. A missing test-path invocation runs no tests; the corrected focused invocation supplies the result.

Actual cache preparation verifies the matching generation-five default Ready agent and validates two unused request tokens. Independent final read-only review matches the new frozen scope, both expired failed jobs/grants, unchanged eight history files and twenty-five catalog row sets. One actual resource-selection sample takes 19.561750 seconds; it is not a future guarantee. Preserve the earlier unapproved pre-format review and prove identical non-import AST and identical imports before final native review. No additional job, Secret, credential, policy, rollout, proof or deletion occurs. [Separate proposed scope](FRESH_WRITER_OBSERVATIONS.md).


## Account for the whole startup path

November 3: record explicit approval for the frozen fresh-observation window at `97b84c7`. An initial read-only catalog guard exceeds its freshness limit before any execution/cache claim or new delivery. Preserve the stop; three independent original-action reads then pass in 6–16ms, with eight unchanged histories and twenty-five unchanged table sets. Continue only that same still-unclaimed approval once. The actual window claims once, verifies cache application, acknowledges one fetch secret/job, collects fresh pre-configuration evidence, creates the existing Pod's Secret, observes startup and collects another genuine resource selection.

Concrete operator assembly stops on `holder_startup_deadline` inside the acquisition coordinator's runner current-check, before attachment/authentication, samples, profile publication or deny-policy installation. The native container runs for exactly sixty seconds and exits one with zero restarts. Default cache restoration verifies; independent readback confirms Active/Ready generation seven, the retained Failed Pod/Secret, all three denies absent and unchanged twenty-five catalog row sets. Preserve all failed delivery histories and the seven older history hashes. [Actual result](../evidence/aws-rebuild/writer-startup/fresh-source-window-result.json).

Record the four actual partial files: both locks and both prepared fence journals. No acquisition, remote-acquisition, holder-observation or probe journal completes. Do not clear/reconstruct files or call this a resumable coordinator. Real-assembly latency reproduction reveals three snapshot pairs across acquisition/probe construction; the earlier fast mocks missed their cumulative cost. Ten new cases and thirty-one existing bootstrap cases pass. Initial drafts expose a missing signing fixture, a legacy holder-context mismatch and the overlooked third pair, corrected before the final local reproduction. [Receipt](../evidence/aws-rebuild/writer-startup/assembly-startup-budget-check.json). No deadline is widened and no production latency fix or new recovery window is claimed. Next work is bounded transport performance and an explicit reviewed reconciliation design; no additional cloud mutation, deletion or teardown is authorized.


## Reuse original-account connections for fresh reads

November 3: add an optional read pool with explicit original identity/catalog ownership, fixed SDK endpoints, verified TLS, disabled proxies and one attempt per read. Keep resource allowlists, native role/authority/state/association checks and immutable selections; cache no response. Preserve original guarded CLI policy dispatch. Bound and close private state streams, sanitize read failures, reject foreign scopes and close the caller-owned pool. The read-only resource preview opts in with `--connection-reuse`, reporting SDK reads separately from CLI processes.

Actual read-only comparison selects identical native targets: 20.176 seconds/33 CLI commands versus pooled 6.659 and 6.296 seconds/33 fresh reads each. Three later snapshot pairs take 18.460 seconds/96 reads. Exclude attachment/context/authentication overhead from those samples; do not promise a future sixty-second completion. Twenty-five catalog row sets and the four original bootstrap files stay unchanged. [Comparison](../evidence/aws-rebuild/writer-startup/pooled-resource-native-check.json).

Forty-nine new cases exercise actual signed IAM parsing, private streaming, unchanged CLI dispatch, pooled concrete selection/assembly and real local TLS authentication under one charged startup budget. Slow reads refuse. The broader local run has 140 passes and three stale fixture-observation failures; do not report a full pass. Hosted verification remains separate. Initial drafts expose timestamp-format fixture ownership, a missing strict Pod context and local socket permission; none is a native retry. New operator modules are outside the existing 39-file holder runtime closure; no image rebuild/upload occurs. [Local receipt](../evidence/aws-rebuild/writer-startup/pooled-resource-local-check.json).

Add a read-only four-file preparation review under both original locks. Use the maintained action-bound publisher and runner fence readers to validate exact journal schemas and fresh native identities, authority, state versions and associations. Actual review passes with all files/catalog rows unchanged, no new journal and no recovery capability. [Receipt](../evidence/aws-rebuild/writer-startup/incomplete-preparation-read-check.json). Incomplete preparation continuation, another holder/job/window and shared teardown remain unapproved/unimplemented; no consumed controller is changed or replayed.


The exact optimization source `6ac2e8f` now passes [hosted run 41756157533](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41756157533): 4,143 Python / 49 Terraform mock / six application-container / twenty-two holder-container checks. Verify original artifact/archive digests, all 421 Git blobs and four critical local/native module/test/script hashes. All 49 new cases and 331 existing targeted cases are included; counts overlap. The original three local fixture failures remain recorded. Publishing identity is skipped for this push event, with no AWS assumption, registry upload, source adoption or runtime cutover. [Receipt](../evidence/aws-rebuild/writer-startup/pooled-resource-source-verification.json).


## Keep one continuation without reconstructing the failed attempt

Implement a concrete continuation over both original locks, pinned four-file hashes and the same catalog action. Derive exactly one child and one sibling exclusive claim from the original binding. Save the claim before child journals, then retain a strict preparation receipt. An uncertain write remains consumed, even if child files disappear; no alternate review/nonce path or missing-history fallback exists.

Keep normal bootstrap refusal unchanged. Couple holder-replacement and publisher-delivery creation gates to the same capability while allowing ongoing observations after legitimate progress. Existing-only historical review and complete-child reopen grant no new creation or recovered session. Canonical comparisons preserve nested policy facts and reject boolean/integer schema substitution.

The final focused run passes **222 cases**, including thirty new continuation cases and fifty-one pooled-resource cases. Actual local TLS exercises normal/continuation assembly under one charged deadline with simulated external replies. Slow paths refuse. Earlier local development failures are not native attempts. [Local receipt](../evidence/aws-rebuild/writer-startup/preparation-continuation-local-check.json). Hosted source verification remains separate. No native child, claim, helper, job, policy, proof, application removal or shared teardown is executed.


The separate committed-candidate native review passes thirty-three fresh reads under the original locks with the four partial files and twenty-five catalog table sets unchanged. The same canonical child and sibling claim remain absent. A helper review reconstructs historical custody through existing-only views, confirms the current Failed unrestarted Pod/immutable Secret, and validates existing policy generation two plus three access questions. Mandatory `dryRun=All` requests for the exact conditional Secret/Pod deletions both pass; independent reads preserve their UID/version/definition. Default credential caching is Active/Ready at generation seven and the TLS lifetime check passes. All 423 clean candidate inputs, 418 active runtime inputs and thirteen preserved unrelated/private inputs match. This is readiness, not replacement/startup or approval. [Native continuation](../evidence/aws-rebuild/writer-startup/preparation-continuation-native-check.json) and [helper checks](../evidence/aws-rebuild/writer-startup/preparation-continuation-helper-check.json).


Prepare a separate unapproved cache proposal using the actual matching default generation-seven agent. Generate two fresh request tokens and validate both SDK request shapes; the frozen driver passes its native check-only mode. Only its proposal-folder constant changes from the retained driver. No apply/restore request, approval or execution claim exists. [Cache preparation](../evidence/aws-rebuild/writer-startup/preparation-continuation-cache-check.json). The combined executable controller and fresh final scope review remain next.


The exact continuation source `cb1ff500de599f551095fcb5d7efc511a675ceba` passes [hosted run 41784338444](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41784338444): **4,175 Python / 49 Terraform mock / six application-container / twenty-two holder-container checks**, with zero Python failures/errors/skips. Original artifact/archive digests, all 423 Git blobs, seven critical implementation/test hashes and all report input maps verify. The 412 targeted cases include thirty continuation cases and fifty-one resource cases; counts overlap other receipts. Publishing identity is skipped for this push. No AWS assumption, registry publication, active source adoption or live recovery runs. A status watcher loses its connection; independent existing-run metadata and original downloaded reports subsequently establish success without dispatching another run. [Source receipt](../evidence/aws-rebuild/writer-startup/preparation-continuation-source-verification.json).

## Combine the retained-preparation recovery

Implement a separate controller for one exact failed-helper replacement, canonical operator child and live writer check, with conditional default-cache restoration. Use a separate verified code copy and explicit runtime data paths; keep the original runtime and image intact. Add an existing-only ancestry reader that validates all failed grants/jobs without requiring an unstarted replacement or opening a delivery child.

Thirty-six focused cases and 201 overlapping regression cases pass for durable window claims, stage failures, changed approval, uncertain synchronization, conditional restoration and retained ancestry. Two initial missing-fixture drafts remain private; no native attempt runs. Full regression/source verification and a fresh exact native scope remain pending. [Proposed order, bounds and exclusions](CONTINUATION_RECOVERY_WINDOW.md).

Static review catches a shared-agent read routed through the intentionally narrower service HTTP client. Correct it to the existing fixed metadata route, preserving the service client allowlist. Six new cases verify the route and refuse changed agent UID, generation, specification, readiness or proposal checksum. All 36 focused cases pass; no native attempt runs under either draft.


The corrected combined controller source `05f6d2d` passes [hosted run 41876502442](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41876502442): **4,211 Python / 49 Terraform / six application-container / twenty-two holder-container checks**, with zero Python failures/errors/skips. Original artifact/archive digests, all 427 Git blobs (including the three supporting evidence scripts), three critical file hashes and all report input maps verify. All 448 selected cases are included; counts overlap local receipts. Publishing identity is skipped, with no AWS assumption or registry upload. The status reader initially reports an in-progress workflow after its successful steps; original reports are collected only after successful finalization. [Source verification](../evidence/aws-rebuild/writer-startup/continuation-window-source-verification.json).

The actual review-only controller then prepares scope `fccf895f1cd23bb246f6cf34905f3096d685f2050b8250fc4ee7680aed56d804`. Both exact conditional helper deletions pass mandatory server dry-runs with their original UID/version/definition unchanged. A separate native reconstruction matches the same scope, all three failed publishing ancestors, fifteen original history hashes, twenty-five catalog table sets, default Active/Ready cache generation seven and absent prospective child/claim/delivery paths. The old runtime and image remain unchanged. No new approval, execution, helper, job, configuration, policy, proof or application removal occurs. [Prepared scope](../evidence/aws-rebuild/writer-startup/continuation-window-prepared-scope.json), [independent review](../evidence/aws-rebuild/writer-startup/continuation-window-native-review.json) and [exact approval boundaries](CONTINUATION_RECOVERY_WINDOW.md#prepared-for-review).


## Record the consumed combined-window result

Record the owner's exact one-use approval of `839780d` and run unchanged verified source `05f6d2d` after fresh scope checks. The window claims once, removes only the exact failed helper Secret/Pod, creates one same-image successor and verifies it scheduled/unstarted with no Secret. Prepare canonical local children, verify cache application at generation eight, acknowledge one new fetch secret/job and configuration, start the helper and collect actual fresh pooled targets.

Coordinator construction completes with nine retained files and its sibling claim. The latest assembly journal is written at approximately 49.658 seconds of native process age. The first pre-attachment holder observation stops with the sanitized Kubernetes request-unavailable error; no attachment authentication, writer sample, profile publication or deny policy is reached. The native process exits one at exactly sixty seconds with zero restarts. Do not infer the raw transport/deadline cause from a wrapper that intentionally hides it.

Conditional cache restoration verifies; independent native readback confirms default Active/Ready generation nine, the same Failed successor/immutable Secret, all three denies absent and a failed unprofiled job. Local acquisition slots and remote requests are empty. All fifteen older histories, four original partial files, twenty-five catalog table sets and 418 active runtime inputs remain unchanged. Three later control-plane reads succeed in 0.481–0.543 seconds each; those observations do not recreate the earlier failure. Preserve the new complete coordinator/claim and all failed history. The approval is consumed; no retry, new helper/job, SQL proof, application removal or shared teardown is authorized. [Actual receipt](../evidence/aws-rebuild/writer-startup/combined-window-execution-result.json).


Add local, bounded Kubernetes request diagnostics after the consumed window. Fixed stage labels and elapsed times distinguish validation, token generation, HTTP and final-budget work without formatting exception text or retaining request/response contents. Later refused requests preserve the first failure. The existing sanitized error, allowlists, deadlines and poisoned-client behavior stay enforced. All **201 Kubernetes-client, attachment and startup cases pass**, including six new privacy/failure-preservation cases; formatting and lint pass. Tests use an isolated committed-source copy with simulated cloud responses. [Local receipt](../evidence/aws-rebuild/writer-startup/request-diagnostics-local-check.json). This is prospective diagnosis only: no runtime update, hosted full-source verification, live retry, historic-cause determination or startup-performance fix. Operator-journal integration and end-to-end startup timing remain next.


Connect bounded request diagnostics to the combined controller and add nine ordered in-memory startup milestones. Save one private trace after verification ends, including failures and interruptions; label verification-entry timing separately from native process age. Reject unexpected diagnostic fields and invalid numbers. A failed diagnostic write still reaches cache restoration and consumes the original window. All **52 focused cases pass**, including sixteen new integration cases; lint and formatting pass. [Receipt](../evidence/aws-rebuild/writer-startup/startup-trace-local-check.json). No cloud execution, active runtime update, historical reconstruction or startup optimization is claimed.


Remove per-request AWS CLI process startup in the prepared controller via explicit local signing. Keep the default CLI mode and all original guards; sign a fresh fixed-scope token for every request without discovery, caching or fallback. Five dummy-key comparisons match the installed CLI's complete signed query. Offline generation falls from 0.352–0.549 seconds to 0.000775–0.001377 seconds per call, including test-patch overhead. 212 regression, 52 controller and twelve overlapping focused checks pass. [Evidence and exact test scope](../evidence/aws-rebuild/writer-startup/local-token-signing-check.json). No real AWS credentials, live EKS verification, active-runtime update or new execution authority is included.


Independently verify signing source `74acf7d`: 4,245 Python, 49 Terraform and 28 container checks pass; all 429 archived inputs and artifact/report digests match. Retained image-input comparison preserves the existing startup compatibility exception and confirms operator signing is outside the old holder closure. Add a separate read-only unused-child review: hold both existing locks, pin all nine files plus the separate claim, reject local progress and detect changes during custody. Ninety-six local cases pass, including fourteen new cases. This helper grants no retry, remote-credential-absence proof or successor initialization; actual failed-child application and full hosted verification remain pending. No live state changes.


Run the read-only unused-child review against actual retained records: all nine files and the canonical separate claim match prior audit custody; fifteen older histories, 418 runtime inputs and twenty-five catalog tables remain unchanged. Verify local signing against real EKS with verified source `74acf7d`: identity review plus three GETs succeed, at 0.149–0.190 seconds per GET. The first diagnostic stops before authentication on a local cleanup-wrapper error; preserve it and correct the read-only wrapper. No holder startup, writer samples, policy changes or resource deletion. Publish both actual receipts and the explicit remaining successor-design constraints. The read-only report grants no creation or retry authority.


Implement the one-use `UnusedPreparationSuccessor` capability locally. Retain root and old child custody; bind their exact manifest/claim; use one fixed binding-derived successor path and a separate synchronized exclusive claim. Fresh caller and unowned-fence checks precede creation entry. Reuse guarded bootstrap semantics without clearing or retargeting the original coordinator. All 105 continuation/controller cases pass, including nine new cases for full initialize/reopen, scope mutation, partial initialization, synchronization uncertainty and old-child custody. [Receipt](../evidence/aws-rebuild/writer-startup/unused-successor-local-check.json). Native services are simulated; no actual successor, live controller integration, new approval or cloud mutation is included.


Verify capability source `75fb388` independently: 4,268 Python, 49 Terraform and 28 container checks pass; all 431 archived inputs and report/artifact digests match. Add a separate successor controller using pinned prior unused-child custody, existing-only helper ancestry, the consumed combined delivery as a fourth required failed parent, and distinct execution/cache/source locations. Leave the consumed controller unchanged. Both controller versions now exercise the same refusal/restoration/diagnostic cases. All 153 local cases pass. Native helper reconstruction, private cache proposal, full hosted verification and independent preflight remain pending; no new approval or native mutation occurs.


Prepare the successor window's cache proposal with fresh read-only observations: default Active/Ready generation nine matches the previous restoration; two new unexecuted request tokens validate. Independently reconstruct all three existing helper creation records and both historical replacement reviews, preserving the original preparation scope and bytes, using retained observations without cloud calls. Publish both read-only receipts. Collector and review-only launchers are ready but not invoked while exact-source hosted verification remains in integration tests. No new review scope, approval or live mutation exists.


Verify controller `895da8f` independently: 4,316 Python, 49 Terraform and 28 container checks pass, with all 432 source inputs and artifact/report digests matched. Its read-only native preflight stops at historical delivery validation: the consumed combined delivery has the original preparation-scope field, which the older schema rejects. Confirm the value against the retained claim. Preserve that stopped review; no scope or live action is created. Correct local validation to admit only a concrete current or retained-ancestor scope. All 225 local delivery/continuation/controller cases pass, including five new scope cases. Corrected-source hosted verification and fresh review remain pending.


Regenerate expired one-day reports by rerunning only the same-commit verification job; publishing identity and live jobs are excluded. Attempt two passes 4,321 Python, 49 Terraform and 28 container checks. Artifact/archive digests, 432 inputs and 558 selected cases verify independently. Archive the complete previous proof bundle byte-for-byte before maintaining the current proof slot. The corrected read-only preflight stops on retained directory-device identity. The path, inode, nine file hashes and canonical claim bytes match; only the filesystem device number differs. Owner confirms Mac restart and unchanged folder. Record current APFS volume identity privately without modifying the old claim. All twenty-five catalog table snapshots match. No new scope or live action occurs. A narrow append-only remount reconciliation remains to be implemented and reviewed.


Implement separate reviewed mount custody after the confirmed restart. Keep the original claim immutable; require exact path/inode, binding, nine hashes and claim digest plus reviewed current APFS UUID/device identity and pinned tools. Only existing-only parent reopening accepts it; historical scope stays unchanged while successor scope binds reconciliation provenance. Default mismatch refusal remains strict. 244 broader cases pass before a final tool-object pin; all 28 final mount/protocol cases pass afterward. Actual proposal-only filesystem validation passes without reopening the parent. No native preflight or live action occurs. Full hosted verification remains next.


Mount-aware source `098de4f` passes full verification: 4,349 Python, 49 Terraform and 28 container checks; immediate artifact/source verification matches all 434 inputs and 586 selected cases. The read-only preflight and independent reconstruction both pass. Conditional helper-deletion dry runs are non-persistent. All 29 histories and 25 table sets remain unchanged; four failed delivery ancestors, original helper/policy/access, default cache generation nine and the explicit mount-custody digest match. Publish the exact single-window scope and bounds for owner review. No approval or execution exists; no holder, job or Secret is created and no native resource is changed.


Execute the owner's exact approved successor window once. Fresh scope checks pass and the exclusive claim is consumed. Helper replacement/configuration, separate local claim, private holding job and cache apply succeed. The helper is Running, but operator assembly reaches the sixty-second deadline during ECR probe journal initialization before authentication. Retain the eight-file partial successor and separate claim; no publisher-probe journal is created. Both acquisition/request journals remain empty. The last Kubernetes request completed, so the evidence identifies a total startup-deadline failure rather than a raw request failure. Cache restore verifies; independent native readback confirms default Active/Ready generation eleven, a Failed unrestarted helper, failed unprofiled holding job and no service denies. Twenty-nine older histories, twenty-five catalog snapshots and 418 active runtime inputs stay unchanged. No retry, SQL proof admission, application removal or shared teardown. Publish outcome and safe startup diagnostics.


Reduce redundant ECR probe-journal initialization during new empty bootstrap. Explicit unacquired mode checks local custody, empty acquisition state, unchanged targets and fresh catalog/startup guards; default construction and real credential/probe dispatch retain native policy/context freshness. All 254 local acquisition/probe/bootstrap/resource/TLS checks pass. Role-read rounds reduce from four to three; 0.5-second SDK latency now fits the model while a 1-second case still expires the unchanged budget. Publish one-sample derived request phase timing without attributing all delay to one function. Retained image compatibility, full native latency coverage and recovery from the untouched partial successor remain unresolved. No cloud or retained-runtime changes.


Complete a read-only retained-image compatibility analysis for operator `0686444`. All 49 original inputs match their source blobs; 46 remain byte-identical, the earlier startup exception is unchanged and both acquisition/probe modules match their original default-path module AST after narrowly specified expansion. Six malicious/default/dispatch/import mutations refuse. Publish the reproducible analysis script and digest-bound result. No rebuild, upload or native change. The production compatibility guard has not been extended; full-path timing and a preserved-partial-state recovery design remain pending before another scope.


Confirm full hosted verification of bootstrap source `0686444`: 4,364 Python, 49 Terraform and 28 container checks; all 434 source inputs and 789 selected cases match. Bind the exact retained-image compatibility report and script into the controller's refusal guard, with twelve acceptance/refusal regressions. Expand pooled assembly/TLS timing across both bootstrap modes: mixed simulated I/O/guard costs fit, slower repeated guards and late authentication refuse under the original deadline. All 170 local cases pass. Publish exact receipts and limitations; new controller hosted verification remains pending. No live preflight, image update, native changes or retained-partial-state edits.


Retain hosted run 42569160180: 4,381 passes and one new timing-test failure; infrastructure/image checks are skipped after failure. Correct the test's independent-clock assumption by advancing simulated monotonic time beyond its full budget. Separate the exercise helper from the pytest wrapper to remove return-value warnings. All 170 local cases pass without warnings. Production deadline logic and all native/retained state remain unchanged; corrected-source full verification is required.


Verify corrected source `22c3d48`: hosted run 42694293536 passes 4,382 Python, 49 Terraform and 28 container checks. Immediately retain and verify artifact/archive digests, all 436 inputs and 807 selected cases, including exact compatibility report/script bytes. Publish the successful receipt alongside the retained failure and a controlled-clock counterexample. The retained-image guard and timing regressions are source-verified; native startup, transport calibration and preserved-partial recovery remain open. No active-runtime cutover, live preflight or native changes.


Add a read-only review for the exact eight-file successor stop, preserving missing probe history and normal reopen refusal. Hold all existing ancestor/partial locks and validate exact claims, directory/file identity, scope, empty progress and fence intent. 105 broader cases pass before the final mount test; all 27 final partial-review cases pass, with overlapping counts. Actual local review preserves eight files/claim, 29 older histories and 25 table snapshots. Retain two preliminary wrapper stops; the final wrapper uses exact catalog queries, verified lock-only function and forced rollback with AWS APIs blocked. Profiled local review takes 1.700 seconds; 36 guard calls take 1.185 seconds inclusive. This is local timing, not a native startup forecast. Hosted verification and preserved-partial recovery design remain next; no retry or native changes.


Retain incomplete hosted run 42730011738: all 4,409 Python cases pass, but the twenty-minute job cap cancels Terraform before image checks. Verify and preserve its original Python artifact; do not mark full verification successful. Raise only the verification job allowance to thirty minutes after an exact parsed-workflow comparison. Keep all checks and the native sixty-second startup deadline unchanged. Also publish the three-request GitHub timing sample and concrete history-preserving coordinator constraints. A new full-source run remains required.


Verify source `88ee5a0` fully: hosted run 42732955054 passes 4,409 Python, 49 Terraform and 28 container checks. Original artifact/archive digests, 437 inputs and 834 selected cases match. Retain the earlier canceled run and a dropped monitoring connection; direct successful collection completes without an extra rerun. Publish the full receipt. The read-only eight-file boundary and measurements are verified evidence, not a creation/retry capability or successful native startup. No runtime/cloud changes occur.


Implement a fixed-location startup successor with a separate exclusive claim, all six ancestor locks and exact root/complete/partial custody. Keep historical scopes read-only; pin both parent objects and extend delivery scope validation only for the concrete new ancestry. 122 broader checks pass before the final additions; all 29 final focused cases pass, with overlap. Explicitly load isolated source and retain the initial stale-fixture stop. All 49 retained-image input paths stay unchanged. No real runtime claim or native resource is created. Document the required one-use Secret-release handoff before attempting pre-release assembly; the startup fix and hosted verification remain pending.


Verify coordinator source `8200b68` fully: hosted run 42749592363 passes 4,433 Python, 49 Terraform and 28 container checks. Artifact/archive digests, all 438 inputs, four critical hashes and 858 selected cases match. Publish the receipt without initializing any real coordinator or changing the active runtime. The next startup work is a concrete one-use Secret-release handoff and gated pre-release assembly; native startup success and a new approved live scope remain outstanding.


Reserve the original Secret send before the fresh coordinator claims its directory, then assemble an empty operator before releasing holder configuration. Bind the one-use capability to original in-memory components and exact private configuration; preserve the default creation gate and unknown-response no-resend behavior. Prepared-state effects refuse, and post-release dispatch retains fresh policy/holder checks. All 378 local regressions pass, including twenty-six new cases, real local HTTPS/TLS and a retained-ancestry composition check. All 49 retained holder-image inputs remain unchanged. Record exact inputs and test evidence; hosted verification and new controller integration remain required. No real runtime claim, native change, sample, proof admission or teardown occurs.


Integrate a separate startup-recovery controller without editing consumed controllers. Bind the retained partial attempt and fifth failed delivery parent, reserve configuration before assembly, then bind the original cloud write adapter only after Running, preserving its active-process guard. All 220 local controller/HTTPS cases pass, adding seventy-two cases; six orchestration ASTs and all 49 holder-image inputs remain unchanged. Renew local TLS separately, preserve seventeen old connection files and confirm the restored native cache is still Active/Ready/default at generation eleven using reads only. No listener or live window runs. Full hosted verification and independent native scope review remain required before seeking a new one-use approval.


Verify integrated source `6bedb8b`: 4,531 Python, 49 Terraform and 28 container checks pass; original artifact/archive digests, 440 inputs, eight critical hashes and 956 selected cases match. Preserve the superseded intermediate canceled run. Actual read-only review stops before cluster access because the retained image's provenance map also tracks the previously changed CI time allowance. Preserve the stop and all forty-two history pins. Add a byte-exact twenty-to-thirty-minute workflow exception that delegates to the complete unchanged runtime guard; actual retained-map comparison and all 232 local controller/HTTPS cases pass, including twelve new cases. Corrected-source full verification remains pending. Strict local renewal TLS also passes without a listener or token. No native startup, proof admission, resource change or teardown occurs.


Verify corrected source `de6726c`: hosted run 42932171568 passes 4,543 Python, 49 Terraform and 28 container checks. Exact artifact/archive collection matches 440 inputs, eight critical hashes and 968 selected regressions. Actual read-only review and fresh-process scope reconstruction pass with all six preparation locks, four historical creation locks, five failed deliveries, forty-two unchanged files and twenty-five unchanged catalog table snapshots. Conditional deletion dry-runs preserve both originals; cache remains default Active/Ready generation eleven. Publish the exact bounded single-window scope for owner review. No approval, coordinator claim, new holder/Secret/job, cache rollout, policy write, proof admission, application removal or teardown occurs.

Execute the owner's approved scope once. Fresh checks match; helper replacement, private holding job, send reservation and cache apply complete. Pre-release assembly stops at the original thirty-second runner-selection freshness check before authentication. Retain the three-file partial coordinator, claim and reserved unacknowledged send. Independent native readback verifies Pending/never-started, exact Secret absence, no service denies, failed unprofiled job and default Active/Ready cache restored at generation thirteen. The application reports Healthy/Synced. Forty-two older files, twenty-five catalog snapshots and 418 freshly rehashed runtime inputs match. Preserve two preliminary audit-wrapper stops. Publish the actual result and next freshness/recovery requirements; do not replay, admit SQL proof, remove the application or tear down shared resources.

Refresh actual role, state-version and association observations at runner-journal initialization in explicit pre-release mode. Require unchanged target identity and fresh observations after the guard; preserve frozen configuration sources, default initialization and both timing limits. The broader 77-case run and final seven refresh cases pass with overlap. Hosted verification remains pending. Pin fifty retained files for recovery intake and document a preferred same-Pod recovery with a separate sender/coordinator; that recovery capability remains unimplemented and unapproved. No runtime changes occur.

Verify freshness source `98ea9b3`: 4,550 Python, 49 Terraform and 28 container checks pass; exact reports/archive, 440 inputs and 975 selected cases match. Implement the recovery foundations locally: exact three-file custody under seven existing locks, separate canonical coordinator/claim, authenticated original-Pod custody and one-use reservation metadata that cannot send. The broader 189-case run and fourteen final new cases pass with overlap. Old records are preserved; uncertain synchronization consumes the new reservation directory. Native successor handoff/transport and controller integration remain unfinished, with no live scope or approval. No actual runtime claim, retry or teardown occurs.


Verify the unstarted foundation source: 4,564 Python tests, 49 Terraform checks and 28 container checks pass with 443 exact archived inputs. Complete the separate sender and controller integration: one concrete in-memory handoff, durable dispatch/send claims and a separate acknowledgment preserve the old reserved Secret slot. Add a distinct unstarted publishing-delivery gate and exact three-ancestor scope checks. The new same-Pod controller issues no helper deletion or replacement. All 160 final targeted local cases pass, including the real local HTTPS entry point, uncertain response/synchronization, full retained preparation/creation composition, native custody refusals and execution/restoration ordering. Fifty pinned histories and the consumed controller remain unchanged; the changed operator files are outside the retained holder dependency set. Integrated hosted verification and fresh native scope review remain pending. No live retry, runtime claim, proof admission, application removal or teardown occurs.


Verify integrated source `e3c11dc`: hosted run 43021583797 passes 4,596 Python, 49 Terraform and 28 container checks; 446 archived inputs, thirteen critical hashes and 1,021 selected cases match. Actual read-only review and separate fresh-process reconstruction pass for the same acknowledged, Pending/never-started helper with exact Secret absence. All seven preparation locks, five historical creation locks and six failed deliveries remain checked. Fifty historical files and twenty-five catalog table sets match. Cache stays default Active/Ready generation thirteen; TLS lifetime and tool hashes pass. Publish the separate proposal `559d4def6a0e8b4a9c63fb10adadee2ff258cacb2d68f00ddd7a5aee20226fee` with zero helper replacement/deletion and fresh explicit approval required. No job, Secret, coordinator claim, cache rollout, policy write, proof admission, application removal or teardown occurs.


Execute the owner's approved same-helper scope once after fresh matching checks. Preserve the old send; the separate reservation and acknowledged Secret succeed, and all nine empty coordinator files assemble before release. Running observation, resource binding and attachment construction complete. Runtime opening stops with `holder_runtime_open_unresolved_no_retry` before authentication; its hidden underlying cause remains unknown. Independent readback verifies the same helper now Failed with zero restarts and a fifty-second container life, the retained acknowledged configuration, empty credential/probe journals, no published profile or service-only denies and a failed holding job. Cache apply/restoration are verified, with native default Active/Ready generation fifteen. The application remains Healthy/Synced. All fifty previous files, twenty-five catalog snapshots and 418 runtime inputs match. Record the actual outcome and timing without guessing a TLS/timeout cause. No replay, helper removal, SQL proof, application removal or shared teardown occurs.


Investigate the retained open failure offline. The old wrapper discarded the underlying exception, so preserve the unknown historical cause. Reproduce a real ordering defect with actual pipes, TLS and signed tokens: eager marker release plus thirty-one seconds of preflight fails before readiness, while deferred release passes under the unchanged thirty/sixty-second deadlines. Add a separate prepared attachment/stream and startup connection with fixed stage/category diagnostics that exclude raw errors and tokens. Retain both native identity reads, file pins, child constraints, timers and no-retry behavior. All 143 targeted checks pass. The forty-nine holder inputs, consumed controller, fifty old files, latest nine operator files and 418 runtime inputs remain unchanged. Full source verification is pending. No native retry, policy change, replacement or teardown occurs.


Verify ordering source `07e22f0`: run 43036428964 passes 4,611 Python tests, 49 Terraform checks and 28 container checks; all 449 archived inputs and seventeen critical hashes match. Finish the offline original-attachment composition: require the concrete live local objects, same runner/budget/socket/stream and available owned child, then claim one connection without releasing its marker. A second connection is refused. All 148 targeted cases pass, including an actual local child, pinned TLS and signed purpose-token authentication, plus input substitution/configuration/expiry refusals and cleanup. Fifty historical files, the latest nine operator files and 418 active-runtime inputs match. Follow-up hosted verification remains pending. No native recovery, retry, policy update or teardown occurs.


Prepare read-only review for the actual Failed-helper state. Validate the separate acknowledged configuration journal against the original unresolved send, canonical custody scope, body digest and provided Pod/Secret snapshots without reconstructing a sender or changing either record. Check the complete nine-file unused coordinator under nine existing preparation locks; progress, drift, busy locks and changed claims refuse. All twenty-five targeted cases pass. Local intake verifies the original fifty records and pins fourteen more, preserving sixty-four files. The intake uses historical snapshots and performs no native or catalog request. A new coordinator/replacement controller and fresh native scope remain future work. No claim, retry, replacement, policy change or teardown occurs.


Verify original-attachment composition source `072239e`: run 43061769480 passes 4,616 Python tests, 49 Terraform checks and 28 container checks. Exact reports/archive, 450 inputs, eighteen critical hashes and 148 selected regressions match. No native preflight, retry, image publication or teardown occurs.


Implement a separate prepared recovery controller offline. Add a canonical successor coordinator retaining nine-lock completed history, an acknowledgment-based replacement review that preserves the unresolved original slot and requires the exact preparation lineage, and delivery validation for the current/four retained scopes. Preserve five holder histories and seven failed deliveries. Prepare static attachment/TLS inputs before release and use the original prepared connection factory afterward; retain bounded open diagnostics and conditional cache restoration. Pin the sixty-four-file history manifest in source. The broader 262-case run and final nineteen controller cases pass with thirteen overlaps (268 distinct cases). GitHub annotations confirm the prior cancelled run exceeded its thirty-minute CI limit; increase only CI allowance to forty-five minutes and verify the exact retained-image workflow exception. All sixty-four histories and 418 runtime inputs match, both consumed controllers are unchanged and actual new recovery locations are absent. New full verification remains pending. No native preflight, claim, retry, replacement, policy write or teardown occurs.


Verify separate controller source `6e238c3`: run 43076824157 passes 4,671 Python tests, 49 Terraform checks and 28 container checks. Exact archive/artifacts, 456 inputs, twenty-five critical hashes and 268 selected regressions match. Actual read-only preflight and independent fresh-process reconstruction pass for the same Failed Pod and immutable Secret, preserving the unresolved original send and validating the separate acknowledgment. Confirm all nine preparation locks and five creation locks are held, seven failed deliveries remain checked, all sixty-four file pins match and twenty-five catalog table sets are unchanged. Server deletion dry-runs preserve both originals. Cache stays default Active/Ready generation fifteen; tool/TLS checks pass. Publish the exact bounded recovery proposal for fresh owner approval. No new helper, configuration, job, coordinator claim, cache rollout, policy write, proof admission, application removal or teardown occurs.


Consume the owner's one approved `4aa7f04` prepared recovery window after a matching fresh scope check. Conditional helper replacement, private dispatch, separate nine-file coordinator and configuration acknowledgment succeed. A Running response is accepted, but additional runner collection stops at response-body processing with bounded guard_rejected, before attachment/authentication. Underlying guard cause is unproven. Native helper life is 61 seconds, zero restarts, exit one. Acquisition/observation/probe journals remain empty; no profile or service-only denies are installed. Cache apply and restore verify; independent readback confirms defaults Active/Ready generation seventeen, application Healthy/Synced, sixty-four history pins, twenty-five catalog tables and 418 runtime inputs unchanged. Correct a creation-versus-scheduled pin comparison in a separate read-only audit, preserving the first audit. Publish actual outcome/timing; no SQL proof admission, application removal, shared teardown or automatic retry.


Correct startup overhead offline: keep complete request-boundary validation but check only clocks, original bounds and size per transport fragment. Add monotonic/wall reversal tracking between fragments. Let a prepared attachment own its pinned Running observation, eliminating the redundant complete collection while retaining both full checks around the child. All 373 targeted tests pass, including local child/TLS and rejection cases; required lint/format checks pass for 364 files. Source-pinned archive isolates owner changes. Sixty-four histories, 418 runtime inputs and all three consumed controllers remain unchanged. Publish the exact library adoption boundary; no new live controller, retry, native preflight, policy/cache change or teardown. Full hosted verification remains pending.


Collect exact-source `cb150ea` hosted proof: 4,689 Python tests, 49 Terraform and 28 container checks pass with 456 inputs. Integrate a separate direct-observation recovery controller offline. Preserve the latest complete nine-file coordinator as history under eleven preparation locks and claim only a new canonical successor in test fixtures. Retain six exact delivery preparation scopes, eight failed deliveries and an eighty-four-file manifest. Bind resources and prepare attachment/TLS before configuration release; enter the attachment directly afterward, with no extra controller collection. All 386 final targeted regressions pass, including concrete controller/local child/TLS authentication and forced binding failure before release. Required lint/format checks pass for 367 files. Eighty-four histories, 418 runtime inputs and three consumed controllers match; actual new window/cache/coordinator/claim locations stay absent. Full verification of the new composition remains pending. No native preflight, approval, retry, policy/cache write, SQL proof or teardown.


Collect exact-source hosted proof for separate controller `99fc31a`: run 43106110844 passes 4,724 Python tests, 49 Terraform checks and 28 container checks. Match all 460 archived inputs, seven critical hashes and the 386 targeted cases. Identity publishing is skipped; no AWS resources or registry upload are created. Source verification grants no live retry. Fresh native scope and read-only timing review remain pending; no teardown.


Run actual read-only cache baseline: defaults Active/Ready generation seventeen, fresh unexecuted SDK requests only. Exact-source controller preflight then stops at an earlier historical replacement equality, before scope/dry-runs or execution. Diagnose two wrapped references still selecting the new successor; correct both to the retained prepared view. Add a regression covering all four historical mappings separately from the fresh-child mapping. All 39 focused controller/TLS cases and required source checks pass. Preserve the failed native review and earlier 4,724-case hosted proof; fresh full verification of the correction remains pending. Eighty-four histories and 418 runtime inputs match. Native timing is not yet reviewed. No live retry, helper/configuration/job, approval, policy/cache mutation, SQL proof, deletion or teardown.


Check correction run 43111437133: full CI fails one of 4,725 tests, so no corrected native preflight or timing review runs. The retained-history claim case fails at 30.012 seconds versus its prior 21.283-second pass. Find an advancing catalog clock with fixed fake SQL timestamps; reproduce stale rejection and the subsequent missing-binding guard using a controlled 31-second-old response. Date simulated database/guard reads at read time like actual clock_timestamp() queries. All 16 final scoped history/sender tests pass, including stale and changed-intent refusal. Change test fixtures only; production guards/time limits remain intact. Eighty-four retained files and 418 runtime inputs match. Fresh full CI is pending; no native retry, resource mutation or teardown.


Collect successful corrected-source proof for `bdd30c7`, run 43118448741: 4,726 Python tests, 49 Terraform checks and 28 container checks pass, with all 460 archived inputs, seven critical hashes and 212 selected regression cases matched. No registry upload or AWS resource creation. The earlier failed source run remains failed history. Proceed only to fresh read-only native preflight and timing review; no live retry or teardown approval exists.


Run the corrected read-only native preflight after successful `bdd30c7` proof. It passes lineage reconstruction, then stops on a duplicated seven-parent check although eight exact failed deliveries are selected. Replace that count with exact parent/recovery digest equality plus creation_authorized is False. All 46 focused controller/TLS tests pass. Preserve the failed review. A first read-only timing diagnostic stops on SDK transport read failure before measurements; one fresh read-only attempt completes while returning the eight-parent report unchanged and preserving the original assertion stop. Median retained selection cost is 1.734 seconds; fresh catalog guard 0.013 seconds; existing-helper GETs 8.256–8.526 seconds. Modeled two authentication contexts cost 100.695 seconds before TLS/TokenReview versus the unchanged thirty-second handshake bound. No live-ready proposal: further offline history-validation optimization is required. Eighty-four file pins, twenty-five catalog table sets and 418 runtime inputs match. No native scope, approval, helper/job start, mutation, SQL proof or teardown. Inventory-correction full verification remains pending.

## Remove duplicate completed-history validation

Exact inventory source a6f62ed passes hosted verification (4,733/49/28). Two history wrappers now let their inventory callback perform the full ancestry check once, retaining all file/lock checks and fresh validation on every call. Six isolated custody/traversal cases and 113 local transport cases pass. The single profiled comparison improves from 44.23 to 29.84 seconds, but does not establish live startup timing. Earlier fixture/import-order/local-socket failures are retained in the local receipt. Full verification of this correction and fresh read-only timing remain pending. No live retry or teardown.

## Verify duplicate-walk correction and diagnose connection stop

Exact source f9f397e passes 4,734/49/28 with 460 inputs matched. The prepared metadata-only timing attempt stops before measurement. A separate one-shot operator diagnostic records an HTTP-header timeout and no response; AWS reports Active, TCP connects, but an independent cluster-CA TLS connection times out. Await network clarification without changing access rules. Preserve all attempt records and the 84 historical file hashes. No live retry, new execution scope or teardown.

## Complete read-only timing after route recovery

TLS reaches the existing EKS endpoint after a VPN connection change. Preserve the first restored-network diagnostic's wrapper type error, then complete a separately corrected metadata-only measurement on verified f9f397e. All three GETs return 200; eight delivery ancestors verify; 84 history files and 25 table snapshots remain unchanged. The authentication model improves from 100.70 to 78.18 seconds but exceeds the fixed 30-second limit. Continue optimizing offline. No execution scope, helper/job, access-rule or policy/cache change, proof or teardown.

## Validate the shared root through retained custody

Make parent validation an explicit continuation hook. Successors validate the existing ancestor chain and shared root once through custody before checking their own claim; root object substitution refuses. Remove the adjacent duplicate check before receipt construction. Every separate call remains fresh, with both oldest-inventory root brackets intact. All 176 history cases, 113 Kubernetes/TLS cases and source checks pass in a clean archive candidate. The fixture-only validation comparison improves from 19.03 ms to 6.57–6.62 ms; native timing remains unproven. All 84 historical files and 418 runtime inputs match. Full hosted verification follows. No live retry or teardown.

## Verify shared-root correction and measure remaining cost

Source fea4119 passes full hosted verification: 4,736/49/28 with 460 archived inputs matched. Read-only timing completes and stops before scope preparation. Selection validation is 0.838 seconds; all metadata GETs return 200 at 4.31–4.42 seconds each. The authentication model improves from 78.18 to 52.24 seconds, still above the fixed thirty-second limit before additional costs. Preserve all 84 history files and 25 catalog snapshots; 418 runtime inputs match. Continue optimizing offline; no live retry or teardown is ready or approved.

## Group pure local read preparation inside request brackets

Profile a six-generation creation fixture with simulated external services. Retain its earlier fixture setup stops. Keep full checks before preparation, before send and after response for GET plus local signing; preserve five checks for CLI and non-GET paths. All 128 distinct transport cases pass, including final seven-case pre-send drift rejection, repeated request freshness and POST guard counts. Required source checks pass; hosted verification follows. No new native timing, live retry or teardown. Leave the existing unrelated historical-controller edit untouched.

## Verify request brackets and measure remaining validation cost

Exact source 78816c5 passes full hosted verification: 4,751 Python, 49 Terraform and 28 container checks, matching 460 inputs and 22 request-bracket regression cases. Read-only timing completes with all metadata responses 200. The twelve-GET model improves from 52.24 to 33.07 seconds, still above the fixed thirty-second limit before other overhead. All 84 historical files and 25 table snapshots remain unchanged; 418 runtime inputs match. Continue creation/selection optimization offline. No new execution scope, live retry or teardown.

## Delegate parent validation to acknowledgment custody

Use an actual read-only profile to find 16 creation reads per selection validation; rule out selector-file parsing as a major cost. Delegate acknowledged replacement's parent hook to acknowledgment validation and return its fresh creation/plan pair from one read. Preserve normal replacement behavior, existing image-update checks, digest/lock/claim checks and original creation gates. All 293 focused cases, an isolated local cost comparison and source checks pass. Retained 84 files and 418 runtime inputs match; changed modules are outside the retained holder image. Hosted verification follows. No new sender, live retry or teardown.

## Verify acknowledgment delegation and cross the metadata timing gate

Exact source 5405b20 passes full hosted verification: 4,757 Python tests, 49 Terraform checks and 28 container checks, matching 460 inputs and eight acknowledgment cases. Read-only timing reduces the twelve-GET authentication model from 33.07 to 13.12 seconds against the unchanged thirty-second limit. A separate profile confirms creation reads fall from sixteen to six; ordinary selection median is 0.311 seconds. All metadata GETs return 200, 84 history files and 25 table snapshots match, and 418 runtime inputs remain unchanged. This model excludes remaining handshake/future-child overhead and is not whole-startup proof. Next integrate verified-source selection and complete the full read-only preflight before a concrete live proposal. No live retry or teardown.

## Select verified source explicitly and batch Git validation

Replace the unconsumed controller's fixed old proof directory with commit-keyed immutable receipt selection. Bind receipt/manifest bytes and verify both selected implementation and current HEAD through literal Git archives. Preserve existing code/import/runtime/image checks and execution gates. All 69 controller/Git/local-TLS cases and source checks pass. Local validation of 460 inputs improves from 6.083 seconds to 0.036 seconds per source; this is setup work, not a new handshake measurement. Historical receipts, 84 history files and 418 runtime inputs remain unchanged. Full source verification and native preflight follow; no live retry or teardown.

## Refuse optimized Python before controller configuration

Final review finds that `assert sys.flags.optimize == 0` disappears under the very mode it should reject. Add an unconditional early runtime rejection and two subprocess refusal tests. All 71 controller/Git/local-TLS cases pass. Supersede the earlier source-selection verification run if still active; only the final source may be adopted. Historical controllers, private records and runtime remain untouched. No native preflight, live retry or teardown.

## Verify canonical source selection and complete read-only preflight

Final source 36cd1df passes 4,782/49/28 with 460 inputs and 25 source-selection/runtime cases matched. Actual review uses the canonical commit receipt without redirects; both non-persisting deletion admission checks return 200 and preserve originals. A fresh process reconstructs the same unapproved scope, verifies eleven preparation/six creation locks, eight failed histories, default cache generation seventeen, 84 file hashes and 25 catalog snapshots. Runtime 418 inputs match. Repeated existing-parent authentication model is 12.338 seconds against thirty; full startup remains unproven. Prepare the exact bounded proposal and require new explicit approval. No live execution, policy/cache change, proof or teardown occurs.


## Preserve the cache-update timeout and prepare default restoration

Run the exact owner-approved `e74e8793` scope once using verified source `36cd1df`. Fresh checks pass; reviewed failed helper replacement succeeds and the new same-image helper remains scheduled/unstarted with its configuration Secret absent. Preparation directories are created, with no coordinator inventory or configuration-send claim. The cache-disable SDK call times out awaiting the response. Preserve its consumed send without inventing a returned acknowledgment. The original controller stops at cache application and refuses conditional restoration from that unknown result.

Independent native reads verify the add-on Active, agent Ready generation eighteen with caching disabled, application Healthy/Synced, service denies absent, eighty-four historical files and twenty-five catalog table snapshots unchanged. A separate corrected read-only lookup identifies the matching successful update by request time and exact configuration; retain the earlier local lookup error. No workflow, transport object, credential sample, probe, deny, SQL proof, application removal or teardown is reached.

Prepare a separate one-call default-restoration proposal using the original never-sent restoration request. Pin native generation/spec, successful prior update and unchanged uncertain journals; use an exclusive separate claim and one SDK attempt, then verify default Ready state. Native preparation, source compilation and optimized-mode refusal checks pass. Do not change the original journals or resume writer work. [Actual result](../evidence/aws-rebuild/writer-startup/observed-window-cache-timeout-result.json), [restoration-only scope](CACHE_DEFAULT_RESTORATION.md).


## Restore defaults without resuming the failed writer window

Receive explicit restoration-only approval for published `b710070` and bind its exact source/scope before execution. Fresh native guards pass; create a separate exclusive claim and send the original never-used default-restoration request once. The SDK returns an update ID; read-only polling and native checks verify successful restoration to the original spec and Ready generation nineteen.

A fresh process independently confirms default Active/Ready cache, application Healthy/Synced, the same Pending/unstarted helper with its Secret absent and all three service denies absent. Original uncertain cache and stopped-window journals remain byte-identical. All eighty-four historical files, twenty-five catalog table snapshots and 418 active runtime inputs match. Record restoration separately instead of rewriting the failed writer attempt. No writer retry, job, transport, credential sample, grant, proof, application removal or shared teardown occurs. Both approvals are consumed. [Independent result](../evidence/aws-rebuild/writer-startup/cache-default-restoration-result.json).


## Prepare a pending-helper continuation without another live attempt

Keep both consumed approvals and the restored default cache state unchanged. Local intake verifies the existing helper creation has no Secret preparation, the coordinator is empty/unclaimed, and the delivery is initialized with an absent grant and no steps. Pin ninety-seven files and private directory inventories; preserve eighty-four historical files and all 418 runtime inputs. The original helper acknowledgment and admitted selection have different definition hashes; compare the exact admitted selection separately, cross-check acknowledgment identity and pin the original request body instead of conflating the two definitions.

Add a dedicated thirty-second EKS cache-update reply wait while retaining one attempt and ordinary five-second reads. Save an exclusive extra request receipt before sending, refuse transport/configuration drift and retain unknown responses without raw errors or resend. Integrate this path into a new cache driver; leave consumed drivers untouched. Add a distinct unused-delivery branch that locks the old no-grant/no-step journal without inventing a failed workflow, reusing a nonce or modifying original bytes.

The first local run has two test-fixture context-manager errors; explicit SDK client closing fixes them. Final local evidence covers 132 distinct passing cases across a broader run and overlapping final guard run. The first offline intake refuses a definition-hash conflation before writing; the corrected identity/request/admitted-selection comparisons pass. Source checks pass; new code is outside all forty-nine retained holder-image inputs. Full hosted source verification and controller/native integration remain pending. No AWS calls, live catalog queries, holding job, cache/policy change, proof, application removal or shared teardown occurs. [Details](PENDING_HELPER_CONTINUATION.md).


## Integrate the pending-helper controller and retain full component verification

Verify successful normal run 43517626389 for exact source `7cfb9d2`: 4,814 Python cases, 49 Terraform checks and 28 container checks. Validate artifact/archive hashes, all 464 source inputs, 132 cache/delivery/connection cases and preserved source-selection/startup regressions. Store a new canonical receipt without replacing earlier proofs.

Integrate a separate pending-helper controller from the previously verified frozen controller, preserving every consumed source. Reconstruct historical custody explicitly and require a separate fresh native pending selection in future review. Reject helper replacements/deletions, require typed zero effect bounds, bind the ninety-seven-file intake, reuse the empty unclaimed coordinator, and select the distinct unused-delivery branch. New cache subprocesses import selected code and read retained data with explicit window selection and a bounded 720-second process allowance; holder deadlines stay unchanged.

All 66 focused cases pass, including actual local child/attachment/TLS composition with simulated external services. Scoped source checks and the controller's actual file-only ninety-seven-pin intake pass. No AWS clients are constructed by that intake. This new integration needs its own hosted verification and actual native constructor/preflight; do not treat component verification as coverage of newer bytes. No live retry, AWS change, live catalog query, proof admission, application removal or shared teardown occurs. [Details](PENDING_HELPER_CONTINUATION.md#pending-helper-controller-integrated-offline).


## Verify the integrated source and prepare its exact native scope

Verify successful normal run 43523543984 for `31699a7`: 4,838 Python cases, 49 Terraform checks, 28 container checks and all 466 source inputs. Preserve the canonical source receipt and all earlier proofs. Prepare fresh cache request drafts using actual read-only observation of default Active/Ready generation nineteen; no update is sent. Run the verified controller in review mode only. Its native historical reconstruction and current pending-helper checks succeed without deletion dry-runs or resource changes.

A fresh process reconstructs the identical scope and independently tests eleven held preparation locks and seven held creation locks, current helper identity/configuration absence, eight failed deliveries, the separate unused journal, ninety-seven intake files and twenty-five catalog snapshots. All eighty-four older histories and 418 runtime inputs remain unchanged. Three authenticated metadata GETs on the actual selected helper model two authentication contexts at 15.061 seconds versus thirty; full startup remains unproven. Preserve the local script-generation error before the corrected independent review; it made no native requests.

Publish the exact one-window proposal with zero helper creates/deletes, fresh bounded cache requests, one configuration/holding delivery, four credential samples and service-only probes/denies. No approval is reused or execution started. No cache/policy mutation, proof, application removal or teardown occurs. [Scope and tradeoffs](PENDING_HELPER_LIVE_VERIFICATION.md).


## Preserve the local delivery-preparation stop and fix parent creation

Run the exact `4b3c9ea` approval once after fresh scope checks. Helper reuse succeeds without mutation, then local creation of the distinct delivery leaf fails because its new namespace/binding parents are absent. This is a missed setup prerequisite; the earlier orchestration mocks and precreated fixture tree did not cover it. Stop without replay. No cache update, workflow/configuration, coordinator claim, transport, sample, service deny, proof, application removal or teardown is reached.

Independent actual readback verifies Pending/unstarted helper/Secret absence, default Active/Ready cache nineteen, application Healthy/Synced, all denies absent, ninety-seven unchanged intake files, eighty-four earlier histories and twenty-five unchanged catalog snapshots. Preserve the consumed source/records. The new repository version explicitly creates the two canonical ancestors at 0700, checks their canonical owner/mode, and keeps leaf creation exclusive. It targets separate next-window/cache records and binds the consumed scope/execution hash.

Three new regressions invoke the real delivery component through the controller with missing parents, an insecure namespace and an existing leaf. Correct the first test-fixture import order; all 143 final focused cases and scoped source checks pass. File-only stopped-window binding and all ninety-seven pins pass without native clients. Full hosted verification and fresh native scope remain required. No live retry or cleanup is performed. [Actual result](../evidence/aws-rebuild/writer-startup/pending-helper-window-execution-result.json), [local correction](../evidence/aws-rebuild/writer-startup/pending-delivery-parent-local.json).


## Verify the directory correction and prepare a fresh reviewed scope

Verify successful run 43537679095 for `6f03573`: 4,841 Python cases, 49 Terraform checks, 28 container checks and 466 matched source inputs. Preserve every earlier receipt and frozen implementation. Create separate cache/window-2 review records and fresh cache request drafts from actual read-only default Ready generation nineteen. The corrected controller's native review succeeds; a separate process reconstructs the same scope while binding the prior stopped scope/execution hash.

Explicit checks verify eleven preparation locks, seven creation locks, eight failed deliveries, the separate unused journal, ninety-seven intake files, eighty-four older histories and twenty-five catalog snapshots. All 418 runtime inputs match. Selected-helper metadata GETs model two authentication contexts at 14.990 seconds against thirty; actual startup remains unproven. Prepare only the two canonical local delivery ancestors at 0700 and verify ownership; leave the leaf/journal and coordinator claim absent. No native write, job, configuration, cache update, deny, proof or teardown occurs. Publish the exact new proposal for fresh approval, preserving the consumed one. [Reviewable scope](PENDING_DELIVERY_LIVE_VERIFICATION.md).


## Preserve a preclaim transport stop without replay

Record the owner's exact `cb98a58` approval and invoke the verified controller once. Native preparation stops in the publisher-role IAM lookup with the sanitized `sdk_transport_read_failed` wrapper before the exclusive execution claim. No cloud writes or authoritative coordinator/delivery records are created. Preserve the initial intent, unsuccessful return and private error output.

A separate actual read-only audit succeeds: publisher/runner resource snapshots complete in 2.621 seconds; helper remains unstarted with no configuration, cache defaults Ready nineteen, application Healthy/Synced and service denies absent. All ninety-seven intake files, eighty-four original histories and twenty-five catalog snapshots match. The original transport root cause is not reconstructed from later success. Prepare one explicit preclaim continuation using the same verified controller, original scope and approval, sealed original logs, separate output/approval and a still-absent execution claim. No re-entry runs; no second set of effects, source change, SDK retry, proof or teardown is authorized. [Reviewable continuation](PENDING_PREFLIGHT_CONTINUATION.md).


## Record the claimed window and ready-binding guard stop

Receive exact `f3f86fd` continuation approval, preserve the initial failed launcher and invoke the unchanged verified controller once. It claims original scope 00870, reuses the helper, prepares the corrected local branch and verifies cache application at generation twenty. One fetch secret/holding job and source/deployment selections are acknowledged. The coordinator reaches its complete nine-file inventory and separate claim; its original configuration send is reserved.

Resource binding then calls the ordinary effect guard in the ready-but-not-released phase and stops with `secret_release_effects_not_started`. Verified code identifies the integration mismatch: constructor completion sets ready, but the binder uses a guard that requires released effects. Keep that guard restrictive and reproduce the concrete binder/release combination offline. Prior binder stubs did not cover it.

Conditional cache restoration verifies; independent native reads confirm default Active/Ready generation twenty-one, the same unstarted helper with Secret absent, application Healthy/Synced, denies absent and empty credential/acquisition/observation/probe records. The one holding job completes with failure. All eighty-four earlier histories, twenty-five catalog snapshots and 418 runtime inputs match; ninety-six intake files match while the current creation record contains its authorized reservation. Preserve original preflight logs, complete coordinator/claim, distinct delivery and reserved send. No replay, reset, proof admission, application removal or shared teardown is authorized. [Actual evidence and offline work](PRE_RELEASE_RESOURCE_BINDING.md).


## Bind prepared resources before release

Source `1265d72` fixes the actual ready-state binding rejection without changing the ordinary effect guards or startup/release deadlines. The new regression first reproduces the old rejection with the concrete connected resource binder. A preparation-only attachment check then allows the exact empty operator to bind, while all three policy-write routes and credential acquisition still refuse before release. The pending-helper controller test now uses the real binder, local journals and one local HTTPS configuration send, with native responses and attachment/TLS setup simulated.

All **479 related regressions** pass from a clean source snapshot, including eleven new cases. Repository-wide lint and formatting pass for 371 files; all fifteen retained execution-file hashes match. [Evidence](../evidence/aws-rebuild/writer-startup/pre-release-resource-binding-local.json). [Normal CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43552712723) is still running. The complete claimed coordinator, reserved original send and failed delivery remain preserved. Separate recovery integration is still required; no live retry, cloud mutation, SQL proof, resource removal or teardown occurs.


## Verify binding and preserve the complete stopped coordinator

Hosted source `1265d72` passes 4,852 Python tests, 49 Terraform checks and 28 container checks, matching all 466 source inputs and all eleven binding regressions. The artifact digest, report/source checksums and literal source archive are retained in a separate immutable receipt. The publishing-identity job is skipped; no AWS resource or registry upload occurs. [Exact-source evidence](../evidence/aws-rebuild/writer-startup/pre-release-resource-binding-source-verification.json).

New preparation source `3b9d86d` adds a read-only review of the complete observed coordinator under thirteen original preparation locks and a separate local successor tied to the old claim. It does not reset the reserved send or old claim. All 28 related clean-snapshot regressions pass, including fourteen new cases; lint/formatting pass for 373 files and all fifteen retained execution-file hashes match. [Local evidence](../evidence/aws-rebuild/writer-startup/binding-successor-local.json). Its [own CI run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43555031536) remains in progress.

The pending-helper controller, distinct failed-delivery branch and separately reserved configuration send still need explicit integration. No new successor or reservation is initialized in retained runtime state, and no live retry, SQL proof, deletion or teardown occurs. [Scope and remaining work](BINDING_RECOVERY_PREPARATION.md).


## Connect the separate send and failed delivery branch

Preparation source `3b9d86d` now passes 4,866 Python tests, 49 Terraform checks and 28 container checks, matching 468 inputs and all fourteen new preparation regressions. The GitHub artifact, run/job metadata, input hashes and exact source archive are retained in a separate immutable receipt. Publishing identity is skipped and no registry upload or AWS resource is created. [Hosted evidence](../evidence/aws-rebuild/writer-startup/binding-successor-source-verification.json).

New integrated source `3eff3ee` adds the explicit concrete preparation/creation match, a separately reserved release composition and a delivery path that preserves both the unused journal and its failed fork. It binds resources before release, leaves the original reserved send untouched, rejects nonfailed/repeated jobs and preserves an old run reply as returned-but-unchecked without resending. Ordinary effect guards, startup/release budgets and the Kubernetes sender are unchanged.

Twenty-eight distinct relevant cases have passing results: seventeen new cases and eleven existing release cases. The clean run passes twenty-seven; its reused-reply test expected the wrong sanitized error and durable state. The corrected one-case rerun passes with unchanged production code and unchanged other tests/fixtures. The prior failed reports remain retained. Lint/formatting pass for 375 files and all fifteen retained execution-file hashes match. [Local evidence](../evidence/aws-rebuild/writer-startup/binding-integration-local.json). [New source CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43557652753) is still running.

This adds trusted composition without an execution CLI. A new current read-only intake and bounded driver still need preparation after source verification; old launchers/claims are not replayed. No actual new reservation or successor is initialized in retained runtime state, and no live retry, SQL proof, deletion or teardown occurs. [Scope and remaining work](BINDING_RECOVERY_INTEGRATION.md).


## Review the retained helper and prepare a separate driver

Date: November 14, 2026, UTC.

Integrated source `3eff3ee` completes hosted verification: 4,883 Python tests, 49 Terraform checks and 28 container checks, with 470 exact source inputs. New actual read-only intake preserves 116 current file pins, 84 historical files and 25 catalog snapshots. A locked review holds 13 preparation locks and matches fresh resource targets. The same helper is Pending/unstarted without configuration; default cache generation 21 and Healthy/Synced application are unchanged.

The separate driver preserves the complete coordinator, reserved send and both delivery forks. It requires its own explicit approval before execution. The first locked review revealed that a forced READ ONLY transaction prevented the existing catalog guard's required row locks. The failed report is retained. The correction allows those short locking reads while ordinary snapshots remain READ ONLY; actual guard and empty locking-read checks preserve all 25 table snapshots. All 112 offline regressions pass. Corrected source `285bb0c` is undergoing its own hosted verification, including the real PostgreSQL regression, before final native driver review.

No actual successor, send reservation, job, cache/policy update, SQL proof, deletion or teardown occurs. [Scope and evidence](BINDING_HELPER_REVIEW.md).


## Preserve historical creation mode during final review

Date: November 14, 2026, UTC.

Driver `285bb0c` completes hosted verification: 4,919 Python tests, 49 Terraform checks and 28 container checks, matching 472 source inputs and all 36 driver cases. Its actual exact-source review stops at `writer_continuation_existing_only` while reopening a retained creation ancestor in default new-creation mode. The rejection and failed diagnostics are preserved; no final scope or execution authority is created.

A separate native audit passes: same unstarted helper without configuration, default ready cache generation 21, Healthy/Synced application and absent service-only denies. All 116 file pins, 84 histories and 25 catalog snapshots are unchanged. Correction `53ca1b7` uses the existing history-only review contract. Its actual-journal regression preserves scope and parent bytes while refusing new creation; the corrected test and 112 existing offline checks pass. The regression's initial fixture lookup failure is retained. Corrected-source hosted verification is running before another final review. No live retry, policy/cache update, proof, removal or teardown occurs. [Stop, correction and audit evidence](BINDING_HELPER_REVIEW.md#actual-final-review-stop).


## Pass the corrected driver's final read-only review

Date: November 15, 2026, UTC.

Corrected source `53ca1b7` completes hosted verification: 4,920 Python tests, 49 Terraform checks and 28 container checks, matching all 472 inputs, 36 driver cases and the real historical-reopening regression. Its artifact digest, reports and literal source archive are retained independently. Publishing identity is skipped, with no registry upload or cloud resource creation.

The final exact-source review passes and prepares unapproved scope `9154da39c03c3a49a29cc396fcd581279a6bb63c90cf327b18169a9cbc07e378`. The prior failed review and frozen code remain retained. Independent native audit confirms the original Pending/unstarted helper, absent configuration, default ready cache generation 21, Healthy/Synced application and absent service denies. All 116 metadata/hash pins, 84 histories, 25 catalog snapshots and 418 runtime inputs match. Candidate successor/send/delivery paths and approval/execution claims are absent.

The exact bounded scope, effects and restoration limits are published for a separate explicit owner decision. No live retry, job, persistent cloud change, SQL proof, removal or teardown occurs. [Passed review and prepared scope](BINDING_HELPER_REVIEW.md#passed-final-read-only-review), [actual evidence](../evidence/aws-rebuild/writer-startup/binding-helper-final-read-only-review.json).


## Stop before stale configuration release and verify restoration

Date: November 15, 2026, UTC.

The owner approves one bounded execution of scope `9154da39…07e378` from `9d34225`. Fresh exact-source native preflight passes. The attempt claims the window once, prepares separate records, verifies cache disablement at generation 22 and creates one private fetch secret/holding job. Source preparation completes, then `PreparedSecretRelease.__init__` rejects the runner observation as stale under the unchanged 30-second guard while rendering configuration again. The exact rejected age was not persisted. Existing HTTP diagnostics report a completed last request, not a network failure.

The separate send record is reserved but neither dispatched nor send-claimed; native sending remains unauthorized. The new operator directory stays empty without its claim. The existing helper never starts and no configuration Secret, credential samples, ECR baseline/denial tests, service denies, SQL proof, application removal or teardown occurs. The holding job ends with failure.

The approved controller verifies default-cache restoration at generation 23. Independent native readback confirms the same Pending/unstarted helper, no configuration, default ready cache, Healthy/Synced application and absent denies. All 116 metadata/hash pins, 84 historical files, 25 catalog snapshots and 418 runtime inputs match. Eighteen new partial-state files are pinned separately; the one-use approval is consumed. Next work is offline timing/freshness preparation, preserving the new reservation and failed delivery history. [Actual result and evidence](BINDING_HELPER_REVIEW.md#actual-approved-attempt).


## Refresh configuration validation after slow preparation

Date: November 15, 2026, UTC.

A regression reproduces the observed pre-release stale-observation rejection. Source `15d0ba3` takes real new role/policy, identity-state and association reads at configuration validation for the concrete binding successor. It requires unchanged authority and fresh ordered observations, builds a temporary validation view and compares the ordinarily rendered body with the exact frozen original. Original sources, timestamps and one-use send state are preserved; ordinary release behavior and all time bounds are unchanged.

A clean committed snapshot with only three reviewed source/test edits passes 286 related regressions, including 23 freshness cases and sixteen added cases. Full composition passes with 31- and 90-second-old source snapshots; changed authority, stale rereads, late guard delay, wrong phase, lost replies and resend attempts remain rejected. Lint/formatting pass for 376 files. Initial control, instrumentation and restricted-loopback setup reports remain retained; final checks pass. Hosted source verification is running. All 116 original and eighteen partial-attempt metadata/hash pins and 418 runtime inputs match. No live retry, cloud mutation, proof, deletion or teardown occurs. [Evidence and remaining recovery](BINDING_RELEASE_FRESHNESS.md).


## Preserve the unsent attempt and plan separate successors

Date: November 15, 2026, UTC.

Freshness CI completed 4,936 Python tests but ended cancelled during Terraform at the configured 45-minute boundary. Both container checks were skipped. The partial artifact and terminal cancellation message are retained without creating a full verification receipt. CI's allowance increases to 60 minutes; live runtime limits are unchanged.

New source `f6522c5` adds read-only custody of the consumed window, unsent reservation, empty operator directory and failed binding-delivery branch. It validates full schemas, exact original identities and digests, restored-cache records, expired grant/TLS scope and first-attempt failed job metadata. Canonical successor reservation/delivery/window paths derive from parent digests and remain absent. Actual file-only review holds 136 files and three directory locks, preserving all 116 original and eighteen partial records plus both manifests. All 418 runtime inputs match.

Three clean-snapshot regressions pass, including thirteen rehashed protocol faults and explicit locking, closed-review, existing-candidate, directory-progress and symlink checks. Lint/formatting pass for 377 files. New-source CI is running. The output is not execution-ready: separate reservation, delivery and controller integration plus fresh native checks still precede any new live scope/approval. No live retry, native write, proof, removal or teardown occurs. [Scope and evidence](UNSENT_BINDING_RECOVERY.md).


## Connect the separate reservation and failed delivery

Date: November 15, 2026, UTC.

Confirm source `f6522c5` passes full hosted verification: 4,939 Python tests, 49 Terraform mock checks and 28 container checks, matching 473 exact-source inputs. Retain the artifact digest, source archive and [verification receipt](../evidence/aws-rebuild/writer-startup/unsent-binding-recovery-source-verification.json). The earlier cancelled run remains cancelled.

Source `70c7d49` adds the concrete recovery adapter, separate one-use configuration reservation and latest-failed-delivery successor to the controller. Sending requires an open original delivery lease, checked dispatch, matching new publisher context and a valid new grant. The first initialization of the retained empty operator directory requires its original preparation and handoff; old parents and consumed approval cannot be replayed. The pinned workflow check accepts only the reviewed CI allowance changes, preserving runtime limits.

All 219 related clean-snapshot regressions pass, including four new integration cases and four exact compatibility cases. Lint/formatting pass for 378 files and the auxiliary driver source passes its check. Seven committed input hashes match the tested snapshot. Initial expectation and reader-fixture failures remain preserved; correcting the shared reader fixture leaves production identity checks strict. Unknown replies remain consumed without resend. A new file-only review confirms 116 original and eighteen partial-attempt pins under 136 file handles and three directory locks; all planned successors remain absent.

[Integration CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43743861961); a full receipt is still pending. Next work is the bounded new driver and fresh read-only intake against verified code, followed by a concrete scope for explicit approval. No live retry, cloud mutation, proof admission, application removal or teardown occurs. [Controller flow](UNSENT_BINDING_INTEGRATION.md), [local evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-integration-local.json).


## Prepare the bounded successor driver and fresh intake

Date: November 15, 2026, UTC.

Integration CI passes for `70c7d49`: 4,947 Python tests, 49 Terraform mock checks and 28 container checks, matching 474 source inputs. Retain the exact-source archive, complete reports and artifact digest in the [verification receipt](../evidence/aws-rebuild/writer-startup/unsent-binding-integration-source-verification.json).

Source `fb007b7` adds `unsent-binding-window.py` and an explicit recovery mode in the existing native adapter. Review evidence is separate from the canonical execution directory; missing, foreign or consumed approval stops before native execution preparation. The original empty operator directory stays intact. A separately derived delivery journal remains open through the original controller's one-use reservation/release path. Existing limits, service-only probes/denies and owned cache-restoration rules are unchanged; there is no automatic retry.

All 137 related clean-source tests pass, including nineteen new driver cases and one concrete controller-release case. Lint/formatting pass for 379 files; both auxiliary drivers pass separate checks. Four committed input hashes match the tested snapshot. Initial fixture-directory and restricted-network reports remain retained; the final suite excludes database integration tests, which normal CI runs against its disposable catalog.

Fresh read-only intake from the fully verified integration archive confirms the original Pending/unstarted helper with no configuration, the failed historical job, retained unsent reservation and empty operator directory with no claim. Default cache generation 23 is Active/Ready, service denies are absent and the application is Healthy/Synced. All 116 original pins, 84 histories and 25 catalog table snapshots match. A separate file-only review holds 136 files and three directories, verifies eighteen partial pins and all 418 retained runtime inputs, and confirms all successor paths remain absent. Two fresh cache request tokens and an unapproved private proposal are prepared locally without sending either request.

[Driver CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43769276151). Its full source receipt, refreshed source-matched intake and native driver review remain before a concrete owner approval request. No new holding job, cache update, helper startup, service policy, SQL proof, application removal or teardown occurs. [Driver and remaining work](UNSENT_BINDING_WINDOW.md), [local test proof](../evidence/aws-rebuild/writer-startup/unsent-binding-window-local.json), [sanitized native evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-window-native-intake.json).


## Verify the driver and finish the read-only scope review

Date: November 15, 2026, America/New_York.

Driver CI passes for `fb007b7`: 4,967 Python tests, 49 Terraform mock checks and 28 container checks, matching 476 exact-source inputs. Retain complete reports, artifact digest and source archive in the [hosted receipt](../evidence/aws-rebuild/writer-startup/unsent-window-source-verification.json). A second fresh read-only intake uses that exact archive and again confirms Pending/unstarted with no configuration, default ready cache generation 23, no service denies and application Healthy/Synced.

The verified driver's `review` entry passes its full source, native resource, helper custody, delivery ancestry, cache, fixture and catalog checks. Scope `0fb6f228…97dbe1` is recorded outside the canonical execution directory with approval false and execution claim absent. A subsequent file-only custody check again verifies 136 files, three directories, 116 original and eighteen partial pins, all 418 runtime inputs, an unchanged empty/unclaimed operator and all three absent successor paths. Cache approval/execution records remain absent.

Publish the [exact bounded scope](UNSENT_BINDING_WINDOW.md#prepared-scope-for-owner-review) for a separate owner decision. No approval or execution record, new holding job, helper startup, cache update, service policy, SQL proof, deletion or teardown is created. Preparation is complete; any live attempt still requires a new explicit approval and fresh matching checks. [Final read-only evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-window-read-only-review.json).


## Stop the approved attempt after configuration and restore caching

Date: November 15, 2026, America/New_York.

The owner approves exactly one `0fb6f228…97dbe1` attempt, with no automatic retry or teardown. One launcher entry repeats fresh checks and claims the canonical execution once. The existing helper is reused; a separate delivery journal, nine-file coordinator/claim and configuration reservation are created. Cache apply generation 24 verifies. One private fetch secret/holding job is acknowledged, then configuration delivery succeeds and its acknowledgment is retained.

`startup_checkpoint(secret_created)` asserts because the reporting sequence expects `operator_assembled` and `resources_bound_before_release`, which the delegated controller path never emits. The successful controller/release call has returned, but `open_prepared_runner` has not run. No runner authentication is attempted; all acquisition/remote/observation/probe journals are empty. No credential sample, ECR baseline/denial probe, service deny, SQL proof, removal or teardown occurs. The last native request completed successfully, and the original three-event timing trace remains unchanged.

Owned restoration verifies default caching at generation 25. Independent native readback confirms the original helper Running with configuration, Active/Ready default caching, application Healthy/Synced and all service denies absent. The holding job is terminal failure. All 116 original and eighteen earlier partial pins, 418 runtime inputs and 25 table snapshots match. Twenty-eight new files are pinned separately. Initial read-only audit failures are preserved; the completed audit validates its retained native responses and final catalog/job reads without another live attempt.

The one-use approval is consumed. Next work is an offline regression using the real instrumentation sequence, its correction and a distinct recovery review for the complete coordinator/acknowledged Secret/started helper. Do not fabricate checkpoints, reopen a sender or reuse the old empty/unsent assumptions. No automatic retry or teardown is authorized. [Actual result](UNSENT_BINDING_WINDOW.md#actual-approved-attempt), [outcome proof](../evidence/aws-rebuild/writer-startup/unsent-binding-window-live-outcome.json), [retained timing](../evidence/aws-rebuild/writer-startup/unsent-binding-window-live-timing.json).


## Record preparation at its real boundaries and plan acknowledged-state recovery

Date: November 15, 2026, America/New_York.

Enable the actual diagnostic trace in the concrete controller-release regression; it reproduces the same `secret_created` sequence assertion. Source `6a0024b` adds optional controller checkpoints after operator assembly and after resource binding, before release. The driver delegates its existing validator to those exact boundaries. The corrected real-trace test passes with six ordered events; callback failures stop before configuration delivery and refuse replay. Historical timestamps, body checks, freshness and startup/session limits stay unchanged.

All 142 related clean-source regressions pass, including two new callback-failure and three new recovery cases. Eleven rehashed protocol faults, locking, closed review, existing candidates and directory progress are covered. Lint/formatting pass for 380 files and the auxiliary driver. Five committed input hashes match the tested snapshot. The reproduced failure and intermediate tightened-fixture failure remain preserved; final verification passes without weakening production checks.

The separate read-only acknowledged-state review holds 169 files and three directory locks. It validates the complete coordinator and claim, empty local acquisition/probe histories, acknowledged reservation, original creation, consumed attempt, failed delivery/job and restored-cache/native history. All 116 original, eighteen earlier and twenty-eight latest partial pins and 418 runtime inputs match. Deterministic review paths remain absent. No capability, sender, deadline, new journal, helper action or remote credential-absence proof is restored. The saved Running observation remains historical; this work makes no new native calls.

[Normal CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43801629541). Full source verification, concrete successor integration and fresh native configuration/process checks remain before any new live scope/approval. No live retry, policy/cache change, proof admission, removal or teardown occurs. [Correction and recovery plan](STARTUP_REPORTING_RECOVERY.md), [local verification proof](../evidence/aws-rebuild/writer-startup/startup-reporting-recovery-local.json).


## Connect concrete acknowledged-helper and coordinator review

Date: November 17, 2026, America/New_York.

Confirm `6a0024b` CI completed successfully: its retained job log reports 4,972 passing Python tests, and all Terraform/container steps succeeded. The report artifact is no longer listed; upload logs record configured one-day retention. Preserve run/job metadata, the log and upload record, without creating a full four-report receipt from an unavailable archive. The next exact-source collector uses the last complete retained receipt and all intervening changed inputs. [Hosted status](../evidence/aws-rebuild/writer-startup/startup-reporting-hosted-status.json).

Source `04f426a` binds acknowledged-state custody to the original concrete completed preparation and creation journal. Existing protocol owners keep their ancestor/creation locks; the review holds child/delivery locks and leaves original owners open on close. The successor acknowledgment uses its locked actual reservation path and validates against the original creation. Supplied full helper/configuration snapshots pass the existing identity/body/nonzero-terminal/unrestarted checks. The new type is accepted only for existing-only replacement review; creation, consumed initialization and sender restoration stay refused.

All 168 related clean-source regressions pass, including the concrete integration and legacy acknowledgment/replacement checks. Changed helper state, restart, Secret UID/body, old path, foreign protocol, creation-gate use and closed-context use are refused. Child locks are held/released correctly while the original owners remain valid. Lint/formatting pass for 381 files and the auxiliary driver; all five committed input hashes match the tested snapshot.

The actual file-only plan remains unchanged under 169 file handles/three directory locks. All 116 original, eighteen earlier and twenty-eight latest pins plus 418 runtime inputs match; candidate paths remain absent. The four changed implementation modules are outside the retained holder image's inputs. No new native AWS observation, image upload, helper action, cloud mutation, proof admission or teardown occurs. [Integration CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44205429159); fresh authenticated observations and a reviewed successor execution scope remain before any new explicit live approval. [Concrete integration](CONCRETE_BINDING_RECOVERY.md), [local proof](../evidence/aws-rebuild/writer-startup/concrete-binding-recovery-local.json).


## Observe retained helper and configuration without retrying

Date: November 18, 2026, America/New_York. Native evidence timestamp: 2026-11-18 00:28 UTC.

Normal CI for `04f426a` ends cancelled at its 60-minute job boundary, around 95% through Python tests. Source checks pass; Terraform/container steps are skipped, and no report artifact is produced. Preserve final run/jobs/artifact-list metadata and the job log. Do not issue a complete source receipt or turn the earlier 168 related local passes into a full-suite claim.

Fresh authenticated GET-only observations use the last complete verified read-only source `fb007b7`. The original helper is Failed, exit 1 with zero restarts and valid terminal times; its Pod/namespace/service-account identities match. The immutable Secret still exists, and both its acknowledged identity and complete original body digest match. Secret values are checked in memory and never persisted. The default credential cache is Active/Ready at generation 25, the application is Healthy/Synced, all three service-only denies are absent and the original holding job remains completed/failed.

A separate committed-source `04f426a` file review matches 478 source inputs and holds 169 files/three directories. The plan is unchanged and candidate paths remain absent. All 116 original, eighteen earlier and twenty-eight latest partial pins, 418 runtime inputs and 25 catalog table snapshots match. The full coordinator/claim is preserved; all four acquisition/observation/probe journals remain empty. Preserve the old Running observation and custody manifests, adding a separate receipt for the new observations. Empty local journals do not prove remote credential absence.

No concrete protocol reconstitution against the native snapshots, sender/deadline restoration, new holding job, helper action, cloud mutation, SQL proof admission, live retry or teardown occurs. Diagnose CI runtime offline, then complete source verification and the concrete recovery review before preparing another owner decision. [Observation evidence](../evidence/aws-rebuild/writer-startup/retained-helper-fresh-observations.json), [current recovery gates](CONCRETE_BINDING_RECOVERY.md#next-gate).


## Separate independent CI work and reopen retained recovery read-only

Date: November 18, 2026, America/New_York. Concrete native readback timestamp: 2026-11-19 04:03 UTC.

Source `6d9cd0c` runs unit tests on two workers, database tests serially, and validates their merged complete report under the existing 60-minute budget. Locked development packages are accepted by a narrow retained-image compatibility check; runtime package resolution remains identical. Pass 184 clean-source related regressions in 271.14 seconds and a seven-case real-process group/merge smoke check. Lint/formatting pass for 383 files and the auxiliary driver. Preserve the local loopback restriction/formatting diagnostics and successful corrected verification separately.

The first full parallel CI fails during collection because six unit parameter groups have generated UUID/time values in their IDs. Keep that run/log. Source `bbf02de` adds explicit labels to those and two database groups. Two independent collections with different hash seeds match all 4,989 unique cases: 4,461 unit and 528 integration. AST comparison confirms unchanged inputs/assertions; 189 affected unit cases pass. All 480 committed source inputs match. [Corrected normal CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44456329723); no complete hosted receipt is claimed yet.

A separate read-only recovery review reopens the original complete coordinator and six creation predecessors, then validates fresh authenticated Pod/full Secret snapshots through the concrete context. The Failed/nonzero/unrestarted original helper and immutable acknowledged body match. All 116 original, eighteen earlier and twenty-eight latest pins, 418 runtime inputs and 25 catalog table snapshots remain unchanged. Retain the first reader's ancestry-iteration error; its corrected existing-only review passes. No sender, deadline, journal, credential-absence proof, new live attempt, cloud mutation or teardown is created. [Runtime and recovery details](CI_RUNTIME.md).


## Read new fixture observations after retained-history setup

Date: November 19, 2026, America/New_York.

The complete `bbf02de` unit run takes 1,934.83 seconds, with 4,426 passing cases and 27 errors. Preserve that failure, final metadata and log; integration/Terraform/container checks are skipped and no complete report archive exists. The local harness had supplied a scripts import path absent in CI. The other 26 errors occur because the fixture copies runner selections made before more than thirty seconds of history setup.

Source `547cf57` changes only two test files: import the report helper through `scripts`, and use a new original resource collector with fresh simulated SDK reads for fixture configurations. A thirty-one-second stale-copy regression fails before the correction and passes afterward; old observations remain unchanged and production freshness enforcement is untouched. Replay all 26 failed fixture cases, nine report cases and the new regression: 36 pass in 397.46 seconds. Full collections match all 4,990 unique cases in independent processes without the extra scripts path: 4,462 unit, 528 integration. Lint/formatting pass for 383 files and all 480 committed inputs match.

[New normal CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44560211223). Do not claim a full hosted pass until its complete reports are checked. The earlier six-predecessor concrete recovery review remains passed; this correction makes no native call, cloud write, writer retry, proof admission, deletion or teardown. [Local correction proof](../evidence/aws-rebuild/writer-startup/ci-fixture-freshness-local.json).


## Verify the complete CI result and exact-source retained recovery

Date: November 19, 2026, America/New_York. Final recovery observation: 2026-11-20 04:08 UTC.

Full normal CI for `547cf57` passes 4,990 Python tests (4,462 parallel-unit / 528 serial-database), 49 Terraform mock checks and 28 container checks. Verify the original four-report artifact digest, complete zero-error/zero-skip counts and all 480 source inputs, retaining an immutable source archive and receipt. The complete workflow takes 2,439 seconds under the unchanged hour limit. Publishing identity is skipped; no AWS resources or registry uploads are created. Preserve all preceding failed/uncertain runs. [Exact-source receipt](../evidence/aws-rebuild/writer-startup/ci-fixture-source-verification.json), [timing](../evidence/aws-rebuild/writer-startup/ci-runtime-completion.json).

Extract that verified archive independently of owner working edits. The fresh existing-only concrete recovery review passes: original coordinator and six creation predecessors reopen, actual authenticated Pod/Secret observations match the Failed/unrestarted helper and full immutable acknowledged body, and original owner handles remain valid after review close. All 116 original, eighteen earlier and twenty-eight latest partial pins, 418 runtime inputs and 25 catalog table snapshots remain unchanged. Store no Secret values and restore no sender/deadline or remote credential-absence proof. [Fresh verified-source review](../evidence/aws-rebuild/writer-startup/verified-source-retained-review.json).

The owner requests continued project completion while preserving working resources. Full acceptance remains pending required live lifecycle evidence and explicit approval. Cleanup is allowed only for resources proven unused with no live/recovery/evidence dependency. This does not authorize replaying consumed writer attempts, service-removal tests or shared teardown. Audit cleanup candidates read-only and keep the roadmap sequence. [Remaining acceptance](COMPLETION.md).

## Check unused resources before removing anything

Date: November 19, 2026, America/New_York. Inventory observation: November 20 UTC.

Read the current account inventory, retained state references and historical account's five main infrastructure families in us-east-1. The current account has no unattached volume, unassociated address, unrouted NAT gateway or standalone project instance. Both target groups belong to the selected service; the unbound group remains part of its retained lifecycle scope. Keep repositories until their live and recovery dependencies are disproved. The checked historical account families contain no running infrastructure in this region; this is not an all-region account-empty claim.

No safe cost-saving deletion candidate is established. Remove nothing, preserve the working project and claim no savings. Keep raw identifiers and billing details private; publish only counts and dependency decisions. Cleanup permission does not authorize a new writer attempt or shared teardown. [Retention evidence and boundaries](RESOURCE_RETENTION.md).

## Compose a separate attempt after the acknowledged start

Date: November 20, 2026, America/New_York.

Keep the complete consumed coordinator, acknowledged configuration, failed helper/job and original owners. Add a fixed separate successor claim, a delivery journal derived from the old delivery digest, and a controller that binds original resource adapters before the new creation journal's single configuration send. Require expired old fetch authority, freshly failed historical jobs, distinct nonces/run IDs and the exact new publisher context. Lost replies retain partial state and cannot trigger a resend. No live execution adapter or owner approval is created by these capabilities.

The initial probes expose a fixture tuple/error-expectation mistake and later a stale observation during repeated ancestry validation. Preserve those failures. Check the exact static helper selection once per successor guard while still validating original context custody every call; avoid a second traversal of the identical acknowledgment. Carry the original fresh matching runner-read correction into the new creation-slot configuration path. No timestamp or time limit is renewed. The localhost HTTPS regressions require a separate permitted test-server run; preserve the restricted-run errors too.

The final clean source passes **35 related cases**, including four new cases and both existing delayed-configuration cases, with zero failures/errors/skips. A ninety-second stale-bundle regression first reproduces failure without the correction, then passes with the original bundle/body unchanged. Lint/formatting pass and all six changed input hashes match; the full collection has **4,994 unique cases / 483 inputs**. Offline reads match **162 retained pins / 418 runtime inputs** without native calls or live database queries. Full hosted verification, bounded execution integration and real timing remain pending; no live retry, cloud write, proof admission, deletion or teardown occurs. [Design, evidence and remaining boundaries](ACKNOWLEDGED_BINDING_SUCCESSOR.md).


## Retain the complete successor-composition reports

Date: November 20, 2026, America/New_York.

Source `944eda6` passes the full normal workflow: 4,994 Python tests, 49 Terraform mock checks and 28 container checks. Validate the original four-report artifact digest, zero failures/errors/skips, 4,466 unit / 528 database cases and all 483 archived inputs. Retain the immutable source archive, reports and receipt. Publishing identity is skipped, with no AWS creation or registry upload. This closes the composition source gate; the newer bounded adapter has independent verification requirements. No live retry, new native observation, proof admission, removal or teardown occurs. [Complete source evidence](../evidence/aws-rebuild/writer-startup/acknowledged-successor-source-verification.json).

## Separate launcher entry from the bounded execution claim

Date: November 20, 2026, America/New_York.

Add the acknowledged-state execution adapter with private review, explicit scope/code approval, complete source checks and an exclusive launcher entry before native preflight. Derive the canonical execution path from the actual locked claim/reservation/delivery pins. A new review needs separate approval and retains the same execution location; a recomputed foreign digest cannot create another one. Stop on the first failed hook and retain stage/entry/claim state. Call only independently owned cache restoration after cache application is entered. A completed record establishes orchestration return, not native effect counts or physical writer proof.

The final clean source passes **53 cases**: 52 adapter control cases and a concrete bridge through the original coordinator, creation/delivery journals and one-send release controller. Retain the separate earlier passes; the final run includes the corrected parent-pin guards. Source checks pass, all three changed hashes match, and collection has **5,046 unique cases / 485 inputs**. Re-read all **162 retained file pins / 418 runtime inputs** unchanged without native or live database calls. No working-account hook factory, live review/approval/entry, retry, resource deletion or teardown is installed or executed. New-source hosted verification, native wiring and fresh timing/intake remain gates. [Boundaries and local evidence](ACKNOWLEDGED_EXECUTION_ADAPTER.md).

## Wire original native controllers behind the adapter

Date: November 20, 2026, America/New_York.

Confirm adapter source `16b6d96` passes the full workflow: 5,046 Python tests, 49 Terraform mocks and 28 container checks. Validate all four original reports, artifact digest and 485 source inputs, retaining the immutable archive and receipt. This verifies that source independently of the newer hook wiring.

Add the working-account hook factory without a live entry point. Bind its original account/catalog/owners, verified code archive, helper observations, tools, TLS, resource targets and private cache review. Require an in-memory active-stage/owning-thread authorization for every native hook. Delegate to the maintained conditional Secret-first/Pod-second replacement controller, separate acknowledged delivery, original configuration-release/writer flow and owned cache apply/restoration. Keep one-use sends, original limits, all histories and zero proof admission/application removal/shared teardown. Original resource collection now reads either scope layout; code review found the legacy lookup before publication and both forms have regression cases.

The final isolated source passes **86 focused + 65 existing offline cases**, with zero failures/errors/skips. Collection contains **5,080 unique cases / 487 inputs**; lint/formatting pass and all five changed hashes match. All **162 retained pins / 418 runtime inputs** remain unchanged. Preserve initial test-fixture/input-pin failures and the credential-free database setup error; explicitly deselect that integration case in the offline rerun and leave full database verification to hosted CI. No working-account native call, live database query, journal initialization, approval, retry, resource deletion or teardown occurs. New-source hosted verification, actual frame assembly and fresh native timing/review remain gates. [Design and local proof](WORKING_ACCOUNT_HOOKS.md).


## Preserve the hook-source failure and assemble local account inputs

Date: November 20, 2026, America/New_York.

Hook source f63fe26 completes with 4,551 unit passes and one stale-observation failure during the acknowledged lost-response path. Preserve run/job metadata and the original job log. Database/Terraform/container checks are not run; no complete artifact or successful source receipt exists. The unit failure prevents combined report production, and report upload also fails.

Reproduce the concrete context checking the same full retained review twice. Delegate that check to the exact BindingSecretAcknowledgment, which checks the original view before creation/response custody. The corrected regression requires one traversal per call, revalidation on the next call and immediate changed-custody refusal. Keep all clocks, freshness limits, original records and fail-closed send behavior. The final clean source passes three concrete recovery/release cases plus 151 related offline cases, zero failures/errors/skips, with lint/formatting and 5,080 unique collected cases / 487 inputs. All seven changed hashes since complete source16b6d96 match. No inference about hosted CPU behavior or live startup timing is made.

Separately assemble local account-context/foundation/profile, tools, kubeconfig, attachment, consumed manifest and recovery paths using complete verified inventory code. Match 162 original pins, 169 held review files / three locks and 418 runtime inputs. Renew expired local TLS/attachment material separately, preserving nine original files and starting no listener. No AWS credentials, database query, native account request, live journal, approval, execution claim, retry, resource deletion or teardown occurs. Corrected complete hosted verification remains before actual account frame/fresh authenticated review. [Diagnosis, evidence and boundaries](ACCOUNT_INPUT_REVIEW.md).


## Verify corrected source and bind the account frame read-only

Date: November 20, 2026, America/New_York.

Corrected source f9a1f92 passes complete hosted verification: 5,080 Python / 49 Terraform / 28 container checks. Verify all four original reports, artifact digest and 487 source inputs, retaining the 4,552 unit / 528 database split. Publishing identity is skipped; no AWS creation or upload occurs. The failed prior source remains separate.

Use that verified archive to reopen the original coordinator and six creation predecessors, compare fresh authenticated Failed/unrestarted helper and full immutable configuration, inspect admission/binding/Ready node and default cache generation 25, and verify eleven historical first-attempt failed jobs. Fresh account/resource targets and ECR fixture digest match. The account frame and original adapter bind in memory, while every execution hook remains uncalled and all prospective writer/creation paths stay absent. A private cache proposal prepares shapes only. All 25 catalog snapshots, 162 retained pins and 418 runtime inputs remain unchanged. Save no Secret values; after review close, the Python owners cannot be restored from JSON.

Preserve the initial local static guard stop and first read-only client-method mismatch. OriginalAwsReads exposes _call, not call; the same latent mismatch exists in the new hook. Correct it offline and change the fixture to use the real reader type with mocked responses. The old hook reproduces a consumed preflight stop before execution; 86 focused cases, lint/formatting and 5,080 unique collected cases pass after correction. That newer two-input source change needs its own complete hosted verification. No live retry, holder operation, policy/cache change, proof admission, resource deletion or teardown occurs. [Actual read-only frame and remaining gates](ACCOUNT_INPUT_REVIEW.md).


## Freeze the final read-only timing and scope review

Date: November 20, 2026, America/New_York.

Reader-fix source d546ec2 passes complete verification: 5,080 Python, 49 Terraform and 28 container checks, all four original reports, artifact digest and 487 inputs matched. Reopen the original owners from that exact archive. Fresh read-only checks validate the Failed/unrestarted helper and complete immutable configuration, admission/binding/Ready node, default cache generation 25, eleven old failed holding jobs, current targets and fixture digest. Non-persistent access reviews confirm replacement and TokenReview permissions; no holder credential is requested. Argo CD reports Healthy/Synced; no independent public endpoint probe is claimed.

Two original scoped-client setups take 4.491/5.086 seconds. Six measured GETs range from 1.307 to 1.964 seconds; an illustrative twelve-GET model is 19.163 seconds against the unchanged 30-second handshake bound. Both local budgets stay prepared. The six-deep retained ancestry excludes the proposed seventh incarnation, live TLS/token exchange, scheduling, full operator/mailbox/probe work, grant lifetime and variance. This is not real startup proof or a changed deadline.

Write only a private scope review, not approval/entry/execution. All 25 catalog snapshots, 162 retained pins and 418 runtime inputs remain unchanged; prospective writer/creation paths remain absent. Keep main pinned to d546ec2 because holding-job dispatch requires that exact source; publish this documentation/evidence-only review separately. Preserve every failed history. A reviewed execution entry, current matching checks and explicit owner approval remain. No live retry, credentials, policy/cache update, proof admission, resource deletion or teardown occurs. [Exact scope and evidence](FINAL_WRITER_REVIEW.md).


## Correct the test that stopped main's checks

Date: December 24, 2026, America/New_York.

The [hosted run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/46185660973) of `7a764a4` failed one of 4,730 unit tests with `delete_guard_stale_observation`. The retained-holder test stamped a simulated read with the real time while the check used a clock frozen during setup. Setup takes about four seconds and the guard refuses an observation more than five seconds ahead, so a slower machine failed. The simulated read now uses the frozen clock. The freshness limits in the platform are unchanged. With three copies of each version running together, the earlier test failed three times and the corrected one passed three times.

Bring over the reusable part of `d397e12`. `WriterOperatorCatalog.inspect()` cleared its binding before reading the database, so a guard that arrived during the read stopped with `writer_operator_original_binding_required`. The binding now changes only after the new one validates, a failed inspection still clears it, and a lock covers each inspection and guard. A new test reproduces that error on the earlier source. The last live writer attempt ended with the same code, but its records do not show whether this race was the cause.

Ten catalog maintenance cases need PostgreSQL but had no integration label, so the unit run failed on a machine without a server. They now run with the database tests. The package metadata now declares Apache 2.0, matching LICENSE and the README. The status, acceptance and architecture pages describe the November 29 teardown, the built portal and the missing AWS side of service removal.

All 4,722 unit cases pass offline at `7b30829` in 14 minutes 56 seconds with five workers. Lint and formatting pass. Terraform, portal, deployment and migration files are unchanged. All 538 database cases pass at the same source against four disposable PostgreSQL 16 servers. Four of them first failed because their server was published on `::1`, and catalog selection accepts only `127.0.0.1`. They pass at that address. The restore case runs `docker compose exec` with the project name from `deploy/local/compose.yaml`, so set a separate `COMPOSE_PROJECT_NAME` when a retained local catalog shares the machine. The 28 container checks have not run for this source, so it still needs a complete hosted run. No AWS request, provisioning or live writer attempt occurs.


## Keep a second environment away from the first

Date: December 24, 2026, America/New_York.

A rebuild in another account shares one Mac with the earlier local catalog. Several defaults could still reach the first environment. The AWS commands used whatever credentials the shell offered, the Compose project was always `idp-local`, Temporal and Keycloak had fixed ports, and state backups went to a folder that macOS empties.

The private `.env` file now names the AWS profile, the Docker project and each port. Cloud commands refuse an unnamed profile and any AWS keys left in the shell. The local commands refuse a Docker project whose containers came from another checkout, and running that check here refuses the retained `idp-local` containers. Bootstrap refuses state from another bucket, and foundation planning refuses prerequisites read from another account. [Settings and reasons](ACCOUNT_MIGRATION.md#settings-that-keep-environments-apart).

The 331 related unit cases pass offline, including one refusal case for each bad input. No AWS request is made and no container is started or changed.


## Let each writer test its own block

Date: December 25, 2026, America/New_York.

Earlier attempts at the live writer check started a helper Pod, carried credentials to it and never reached a denied request. The new check needs no helper. The runner Job and a GitHub run each hold one session across the change, show that a harmless write is allowed, and record when AWS starts to refuse it. A second session must then be refused from the start. [Order, requests and stopping reasons](WRITER_CHECK.md).

Reading the final state one call at a time would have made about sixty AWS requests, longer than the thirty seconds in which an observation counts as fresh. Independent reads now run at the same time. The freshness limit is unchanged. Runner admission rules are now updated in place when the next Job is selected.

A simulated run uses the real lock, policy and inventory code. It is stopped at each of its 46 outside calls, before the call and after a lost reply, and continues without repeating a write. The other cases cover a block that never works, one refusal while a change still spreads, an expired session, another role, an unknown image or Job, and a lost lock. All 4,656 unit cases outside the slow continuation file pass offline. No AWS request, workflow dispatch or cluster change occurs.


## Hand the held Terraform lock to one removal run

Date: December 25, 2026, America/New_York.

The writer check holds the service's Terraform lock, and destroying the service needs the same lock. A removal run now claims the held lock in the catalog under its own id. The claim is refused until both writers are proven blocked, and only one run can ever hold it. After that the catalog accepts Terraform launches for the service only with that id and only for the step that is due. The lock object is deleted right before the service's own state is destroyed, and only if it is exactly the reserved one. [Order, refusals and recovery](STATE_LOCK_HANDOFF.md).

An interrupted operator used to leave its launch blocked for good. Terraform now inherits a file lock that the kernel drops when its last process ends. The same removal can then close the interrupted launch and plan again from the real state. Ordinary launches keep the earlier rule and stay blocked for review.

The catalog revision is now `catalog_state_handoffs`. It adds one function and replaces another, and no table or saved row changes. 38 cases against a real PostgreSQL server cover two competing claims, lost replies, every step with every Terraform root, and real child processes that outlive their observer. The S3 lock is simulated. No AWS request occurs.


## Connect the removal steps to AWS

Date: December 25, 2026, America/New_York.

The catalog has known the seven steps of a removal for a while, but only simulated results could complete them. One operator command now does the real work: it starts the reviewed plan, blocks the writers, deletes the resources step by step and looks for leftovers. [Commands, order and recovery](SERVICE_REMOVAL.md).

Each step reads before it deletes and again afterwards. Objects are deleted by UID and version, so a repeated request cannot hit a replacement. The delivery branch is replaced by an archive tag in one push. Terraform may now plan what is left of a half-destroyed root, but only for the removal that owns the lock, and an ordinary run still needs the complete list.

The order of the last step came from a simulation. Deleting the access policy and our block together could leave a role allowed for a few seconds, because IAM changes do not arrive everywhere at once. The access policy now goes first and the block 15 seconds later.

The final check does not reuse the removal's lookups. It lists everything in the account and the cluster and searches for the service, and it compares every earlier catalog row with the copy saved before the request.

A simulated removal makes 99 outside calls. It is stopped before and after each of them and finishes when it is started again, while a second service in the same account never changes. The operator command also runs from the first plan to the finished workflow against a real PostgreSQL catalog. All 4,932 unit cases outside the slow continuation file pass offline. No AWS request occurs.


## List the AWS steps in order

Date: December 25, 2026, America/New_York.

The commands for a new account were spread over several pages, mixed with the history of earlier runs. [One guide](AWS_INSTALL.md) now lists them from the empty account to the second release, with cost, time and what to do when a step stops. The order comes from the November 1 and 2 deployment and from the checks that each command makes before it starts.

Writing it down showed two things that would have stopped a new installation. The create step refuses to overwrite publishing secrets that an earlier environment left in the repository, so the guide names them. And a new login server knew only the command line client, so nobody could sign in to the portal without manual work. `make identity-up` now adds the portal's client to a new realm. An existing realm is not changed.

The new realm was imported into a separate Keycloak 26.6.4. The portal's client gets a login page with PKCE, and is refused without PKCE or with another return address. No AWS request occurs.


## Check every change on GitHub and rehearse the local setup

Date: December 25, 2026, America/New_York.

Each change passed its own complete hosted run before it reached `main`. Every run also passed 49 Terraform and 28 container checks, and took 37 to 64 minutes.

| Change | Source | Python checks | Run |
| --- | --- | ---: | --- |
| Correct the timing-sensitive test | `09c30c3` | 5,260 | [51732469897](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51732469897) |
| Keep environments apart | `7cf7cbc` | 5,287 | [51732474210](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51732474210) |
| Writers test their own block | `804a874` | 5,427 | [51732477558](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51732477558) |
| Hand over the Terraform lock | `da37c0d` | 5,475 | [51734792477](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51734792477) |
| Connect the removal to AWS | `51beff8` | 5,746 | [51738308572](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51738308572) |
| Install guide and portal client | `42d3169` | 5,747 | [51739240600](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51739240600) |

The local part of [the install guide](AWS_INSTALL.md) was then followed in a new folder with its own project name and ports. The catalog was ready after 8 seconds and the login server after 15. Signing in through the portal's client listed the right team and an empty catalog, and the create command accepted that catalog. The three worker images and the Terraform runner image build from this source, also without Docker's cache, and the runner's offline Terraform check passes.

Five gaps showed up and are fixed in the guide. The private folder for the cloud settings did not exist, the portal still pointed at the old login address, and the example profile had the name of the retired account's profile. Two more came from reading the later steps and asking which command writes each file they read. The runtime check needs its test image first. The first service reads `context.json`, which no command writes, and it would have stopped after its image was already published.

The simulated answers for the removal were written by hand, so they were compared with the definitions that ship with the AWS CLI. All 25 fields exist there with the right type, and every AWS command in the source uses options that this CLI version knows.

The operator of the new account signs in with `aws login` and is not the root user. The read-only preflight passes there, and the first plan lists six new storage resources.


## Rebuild the platform in a new AWS account

Date: December 25, 2026, America/New_York.

The owner approved the rebuild, and steps 2 to 6 of the [install guide](AWS_INSTALL.md) ran in their order. It took 26 minutes from an empty account to a cluster with Argo CD and routing. The cluster and its network took 17 of them. The other parts came up within about a minute each. [Reports and times](../evidence/aws-install/README.md).

All five Terraform plans only added resources. No step failed or had to be repeated. The guide's order was right, and a login session without an access key was enough for every step. The rule that lets the cluster load Argo CD's public images was already part of the first plan. In October it had to be added later.

The optional check passed. Allowed traffic goes through, blocked traffic and the metadata address time out, and data on the encrypted disk is still there after its Pod was replaced. Its own test objects are removed.

Three publishing secrets of the retired environment were still in the GitHub repository. They pointed at the environment that was torn down in November. The create step refuses to overwrite them, so they were deleted first. The next step is the first service. It needs a verified commit on `main`.


## Redesign the portal around the request journey

Date: December 25, 2026, America/New_York.

The first portal worked, but its most important part, the way of a request, was a small flat diagram between many boxes. It now fills the first screen. Six 3D instruments stand for the six steps, and [their material shows the recorded state](PORTAL_DESIGN.md): polished when recorded, lit and moving while in progress, dark while waiting, and only an outline when the catalog does not know.

The request logic, the API contracts and the sign-in did not change. The tests for linked views were adapted to the new markup and still protect the same behavior. New cases check the sentence under the service name and that the scene shows exactly the steps and states of the page.

Two problems only showed up in the running page. On a phone, the button for a new service had lost its name for screen readers together with its text. And on a high-resolution display the scene ran at 39 frames per second, because it drew four times the pixels. It now has a fixed pixel budget and runs at 60 there.


## Create the first service in the new account

Date: December 25, 2026, America/New_York.

The complete checks passed on `main` at `6045290` in [65 minutes](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51746973481), and the first service was created from exactly that commit. All five checks passed on the first attempt. [Report](../evidence/aws-install/aws-create-check.json)

It took 7 minutes and 30 seconds from the accepted request to the verified result. The restricted runner created the repository and identities, [GitHub Actions built the image](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51758368804), Git received the digest, Argo CD started the Pod, and a new load balancer made it public. The address answered with the expected version and image. In November the same boundaries took 5 minutes and 54 seconds. Two runs say nothing about a trend.

The portal showed the request while it was running and the recorded result afterwards, signed in through its normal client.


## Ship the second release in the new account

Date: December 25, 2026, America/New_York.

`main` passed its complete checks a second time, at `043addd` in [53 minutes](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51759388406). That commit became generation 2 of the running service. All twelve checks passed on the first attempt. [Report](../evidence/aws-install/aws-release-check.json)

The accepted request had its verified result after 70 seconds. The release provisioned nothing: repository, roles, service and public route have the same identities as after the create, and the record of the create did not change. The check stops the worker right after it saved the result. A new worker finished the original request 16 seconds later without doing the work again.

The same path took 68.7 seconds in October and 70.4 in November, in two other accounts.

One thing was not the platform's doing. The laptop that runs the commands fell asleep between the steps. No running step was interrupted, so only waiting time was lost. A permanent installation needs a machine that stays awake.

The inventory for a later removal was taken right after the release. It only reads, and all twenty checks passed: every resource still belongs to this service, and the Terraform states, the catalog and the Git history are backed up. No removal was requested. [Inventory](../evidence/aws-install/removal-inventory.json)


## Make the portal simple again

Date: December 25, 2026, America/New_York.

The owner tried the 3D portal with the real service and asked for something simple that is still beautiful. The scene, the tilted cards and the tilted map are gone. [One line through six flat shapes](PORTAL_DESIGN.md) now shows the journey, and the shapes themselves are the buttons, so the second control below the picture was no longer needed.

What the 3D version had taught stayed: the page opens on the current step, a step that nobody recorded looks unrecorded, and long names and phones are part of the checks. The script of the portal went from 266 to 113 kB, because the 3D library is not needed any more. All request logic, contracts and sign-in are unchanged.


## Create any kind of service from a reviewed folder

Date: December 25, 2026, America/New_York.

The owner asked how to get something like an EC2 machine from the portal, and then for a portal that can create any service. Until now the only choice was the Python web service, and its name was fixed in the database, the API and the portal. A second kind would have meant changes in all three.

A kind of service is now [a folder with a form, a Terraform file and a list of what it may create](SERVICE_TEMPLATES.md). The API, the portal, the command line and the operator command read that folder. Machine, database, bucket and queue are the first four. To test the promise, a fifth one, an SNS topic, was added in a throwaway copy with only those files. Every check found it, and no line of the platform had to change.

Two rules make "any" safe. Developers choose from folders that somebody reviewed, and a plan is refused unless it creates exactly what the folder lists. The result does not come from the apply either: Terraform plans once more and has to find nothing left to do. That check is the same for every kind, so a new one does not need its own verifier.

The complete way was tried in the browser with the real sign-in, API and catalog, and with simulated answers from Terraform and AWS: a machine was requested, approved, recorded with its address and removed again, and a queue was refused with a reason that the developer sees. During that run the operator command stopped once, correctly. The simulation had answered with another machine size than the one requested.

Older checks found two things that the new tests had not. The backup and upgrade checks of the catalog knew exactly which tables and functions may change, and now name the reviewed ones. And the read-only view of a retained catalog tried to load the templates, although it accepts no requests. A third thing only showed up on the running page: the architecture map drew a build and Argo CD for a machine that has neither.

A second look at the operator command, with the question "what would happen on real AWS?", found two mistakes that the simulation had hidden. Terraform was started without the AWS profile of this installation. And after a stopped apply the catalog would have refused every further launch for that service, on purpose, so the promised second plan was impossible. The tests now run the real launcher and the real admission rules, with a small program only in the place of Terraform. A failed or interrupted launch may be followed by another one, once the old process has ended and a new plan was approved.

Then the four templates went through the real Terraform and the real AWS provider, against a local imitation of AWS. For each of them the plan was accepted, everything was created, the second plan was empty, the promised names came back, and after the removal nothing was left in the state or in the tag list. The imitation needed four small corrections first, because it ignored the tags of a new bucket, reformatted the queue's settings and described a machine's network differently from AWS. So this is a strong hint and not a proof.

The owner tried the form in the demo and saw a request that never went further than "Awaiting operator". That was correct and useless, since a demo has no operator. A request sent there now takes its steps by itself and ends with made-up results. The examples also begin ten minutes before the page is opened, so they do not look forgotten.

Nothing was created on AWS for this.


## Show the current health and status of every service

Date: December 25, 2026, America/New_York.

The portal still said "Last seen healthy, 5:33 AM" five hours later. That was the last thing a finished request had recorded, and nothing asked the service again. The API now [asks every web service every 30 seconds](HEALTH_CHECK.md), and the portal shows the answer with its time.

The answers stay in the memory of the API. Writing them into the catalog would have mixed them with the recorded results, needed a new permission and changed rows of a service whose removal is already prepared.

A second gap was larger. The owner had requested a service in the portal, and its card only said "Select to inspect". Opened, it said "Work has not started yet", without saying that nothing would start it. Now the list carries the state of each current request, and a waiting one says since when.

What it does not solve: a web service requested in the portal still needs an operator, and the command that created the first service makes its own request. Carrying out a request from the portal is the next step.


## Carry out requests from the portal

Date: December 25, 2026, America/New_York.

The owner requested a web service in the portal and nothing happened. The command that had created the first service made its own request, kept one journal for the whole installation and stored the role of that one service in GitHub. A second service was not possible.

[A program on the operator's machine](SERVICE_REQUESTS.md) now takes the oldest request and carries it out with the steps that were proven with the first service. Each service has its own journal, and the publishing role follows from the service instead of a secret. The owner wanted it to be automatic, so nobody reads the plan any more. The exact list of allowed resources, the scoped roles and the final check stay, and a limit keeps the number of load balancers small.

While reading the old steps, a trap showed up. A dispatcher takes the oldest delivery without an owner, so the waiting request would have been started by the next release or removal of another service. Requests are now reserved before any dispatcher runs, and a test shows both cases.


## Let the removal know more than one service

Date: December 25, 2026, America/New_York.

With a second service, two assumptions of the removal were wrong. Its preparation knew only the journal of the first service and insisted on a second release, so a service from the portal could have been created but not removed. And it deleted the three publishing secrets on GitHub together with the first service. All web services use the same secrets, so the others could not have published any more.

Both commands now take the ID of a service, and the secrets go with the last one. The writer check takes the publisher role from the service, like the publication. This was found by reading the steps before the second service existed, not by a failure.


## Check every commit once, on several machines

Date: December 25, 2026, America/New_York.

Every merge waited for the complete check twice, about an hour each time. A request from the portal needs a checked `main`, so each merge also stopped new services for an hour. And the repository is private, which means that the minutes on GitHub are limited.

[The tests now run on five machines](CI_RUNTIME.md), and a last job proves that none was lost. The result belongs to the tested files. When `main` gets exactly these files with the same commit, it takes the result over. The first merge with it needed 12 seconds on `main`.

One detail would have broken it silently. GitHub skips a job when any job before it in the chain was skipped, even two steps earlier. The proof at the end has its condition written out for that reason. Otherwise a pull request would have been green without it.


## The first service from the portal

Date: December 25, 2026, America/New_York.

`test-service`, the request that had started this work, was created on AWS in about seven minutes. The program took it as soon as `main` was checked. The portal showed each state on the way and the address at the end. [Times and checks](SERVICE_REQUESTS.md#the-first-one)

Two things came out of the preparation. A commit that only changes documentation would have left `main` unchecked, and the program would have refused new requests until somebody started a complete check by hand. The result now belongs to a key over the tested files, which documentation does not change. And the program would have ended when the database was not ready yet after the laptop woke up. It now waits and says so.


## Delete a service from the portal

Date: December 25, 2026, America/New_York.

The owner could create a service in the portal but looked in vain for a way to delete one. The request existed, at the very bottom of a page, and nothing ever carried it out. Every service now has a delete button, and [the program that creates services](SERVICE_REQUESTS.md#delete-a-service) deletes them too. It uses the five commands of the removal, so the backups, the blocked writers, the order and the separate check at the end are the same.

The typed name in the dialog is the approval. Before, a person confirmed the checksum of a plan. That plan only listed what the preparation had found, and the preparation already refuses anything that does not belong to the service.

On the same day the creation of a third service stopped, and the reason was not in the platform. A merge moved `main` while the infrastructure was prepared, so GitHub built a newer commit than the catalog expected. Nothing wrong was deployed, because the difference was noticed. The program now looks at `main` again right before the build, and it goes on with other requests when one has stopped.

**Found before the first deletion.** The inventory of both running services was compared with the cluster once more, only by reading. One object had changed although nobody had touched it. The load balancer controller renews two notes on its own object, a checkpoint and its time, and the comparison took them for a change. The deletion would have stopped there, right after the delivery branch was archived. The notes are ignored now. The first service also gets a fresh inventory before it is deleted, instead of the one from the morning. The request and the start of both deletions were tried on a restored copy of the catalog.


## Delete the first service on AWS

Date: December 25, 2026, America/New_York.

The owner confirmed the deletion of `test-service` in the portal, and the platform [removed its first live service](SERVICE_REMOVAL.md#the-first-live-removal). It was also the first time that the writer check and the lock handoff ran against AWS. Both writers could write, then AWS refused them, first in their running sessions and then in new ones. That had been the open question since October.

It took five attempts. Three stopped by themselves before anything was deleted, each for a reason that the tests had missed:

1. The inventory expected a healthy service. The catalog forgets the health with every new request, and the test had imitated the request instead of making it. Now the test asks the real catalog. The same mistake had a second victim: the last search would have taken the deletion's own request for lost history, after everything was gone.
2. Fetching the Git history took longer than its minute, because the line was slow that evening.
3. The last observation has to be read within 30 seconds. It asked about each service one after another, and with three services this took too long. Independent questions now go out together.

**Rehearsed first.** After the first stop, every part that only reads was tried against the running service, with a restored copy of the catalog: the inventory with the request in place, the four Terraform plans without applying them, the readers of the writer check, and the final search. This found one more: AWS lists the link between a cluster account and its role under the tag of the service, and Terraform keeps its address in a field with another name.

**Killed on purpose.** In the fourth attempt the program was killed three seconds after it began to delete the application. The fifth attempt was the same command again. It found the half-finished state, repeated no step, and the separate search found nothing left. The two other services kept running.


## Test everything once more, like a user

Date: December 25, 2026, America/New_York.

After the home page and the other kinds of services had been merged, the whole way was tested again: a real browser, the real sign-in, clicks and typing, and nothing behind the page. [A web service](../evidence/aws-install/end-to-end-check.json) was created and deleted, and then the first [message queue](../evidence/aws-install/queue-check.json).

The creation needed no help. The deletion blocked both writers and then stopped, because GitHub had given the creation of one publication two times that were a second apart. Before a deletion, every publication is read. So this one run would have stopped every deletion from then on, of any service. The update time had shown the same behavior in October. Now both times are compared only within the endpoint that gave them, and everything that identifies a run still has to match exactly.

Then [the same again](../evidence/aws-install/end-to-end-repeat-check.json), with nobody touching anything: created in 6 minutes and 13 seconds, deleted in 8 minutes and 14 seconds. Afterwards the account and the cluster were compared with the state from before the tests, and they were the same.

The queue was the first of the other kinds on AWS. An operator read the plan, two queues and nothing else, and applied it. A message went in and came out again. After the deletion AWS knew nothing of it any more. The dialog in the portal had promised that a deletion always starts by itself. For these kinds it now says that it may wait for an operator.

## Release a service from the portal

Date: December 25, 2026, America/New_York.

Creating and deleting worked from the portal, releasing did not. The form wanted a full commit, and then the request waited for commands that only the first service had. Now a developer presses one button, and [the program does the rest](SERVICE_REQUESTS.md#release-a-new-version).

**Which version?** A request can wait while `main` moves, so a commit in the request could name a version that GitHub no longer builds. The request now says "the newest", and the program fixes the commit when it starts.

**What if it fails?** One step decides, the write to Git. Before it, nothing has changed, so the release is closed and the running version simply stays. After it, the release can only be continued. The first plan had missed that the catalog accepts nothing after an unfinished request. One failed build would have blocked the service for good, even for its deletion.

**What stays behind?** The removal compares every image and every build before it deletes anything. A closed release can leave an image that never went online. It is recognized by the build in its tag. Anything unknown is still refused.

**On AWS** a test service went the whole way: created, released in 97 seconds, one more release closed after its build was cancelled on purpose, deleted. A probe asked the address twice a second during the release and was always answered. [Report](../evidence/aws-install/portal-release-check.json)

The same evening the owner deleted `test-new` in the portal. Everything was gone when the last search stopped, because AWS answered one of ten simultaneous questions with "too many requests". Such a question is now repeated after a pause. A change is still sent only once.

## Run a developer's own app

Date: December 26, 2026, America/New_York.

Until now a web service was always the example that comes with the platform. Now a developer names a repository with a Dockerfile, and [their code goes online](OWN_APPS.md).

**Where is foreign code built?** A Dockerfile can run anything, so the job that builds it has no secret and may not ask for an identity. A second job publishes the image and never starts it. The catalog accepts only the image that answered in the first job.

**When is it built?** Before anything exists on AWS. A broken Dockerfile is the most common mistake, and a half created service the most expensive one, so the first must not lead to the second.

**How is it proven to be online?** The example answers with its own version. A foreign app cannot do that. So the images of its Pods are compared, and its address has to answer.

**On AWS** the last check then refused an app that was online, because it asked Argo CD for something that Argo CD does not know in this cluster. In the tests the field had been filled by hand. The check now reads the Pods, and a creation that stopped after the deployment can be continued. The first release lost one request, because a good app ends at once when it is asked to, and the load balancer needs five seconds longer. It is now asked 15 seconds later. [What happened, step by step](OWN_APPS.md#the-first-app-on-aws) · [Report](../evidence/aws-install/own-app-check.json)

## Release every push, and go back when a version is not healthy

Date: December 26, 2026, America/New_York.

Every new version still needed a click, and one that passed its test run but failed in the cluster waited for a person. Now [a push is enough](OWN_APPS.md#release-every-push), and a bad version is taken back.

**How is a push noticed?** The program does not wait for a message from GitHub. It compares the branch with the last commit that it built, once a minute. It has no public address, and a message that comes while the laptop sleeps would be lost. Two facts that are compared cannot be lost.

**What is a new push?** Not a difference between the branch and the running version. After going back they differ for good, and the bad commit would be released again and again. Each commit gets one try.

**How does it go back?** With a release of its own, not with an undo. The image is the one from before, and the commit in Git and the proof are new. So the history has no hole, and the next release or a deletion needs no special case. The failed release is closed in the transaction that asks for the way back.

**When does it go back?** Only if the cluster started the version and it did not become healthy. A cluster that does not answer says nothing about the version, and then a person decides, as before.

**A mistake that a test found.** Two services of one team can follow the same branch. The key of the second request was the same as the first one, so it was never released, without any error. The service is part of the key now.

**On AWS** an app was created without help, two pushes went online by themselves, and a version that answers 500 only inside a cluster was taken back. Its reason stood in the portal, and nobody was ever sent to it. [What happened, with the times](OWN_APPS.md#the-first-pushes-on-aws) · [Report](../evidence/aws-install/push-check.json)

## Try a machine, a database and a bucket on AWS

Date: December 26, 2026, America/New_York.

These three had only run against a simulated AWS. Each of them was now requested in the portal, created, tried out and deleted. All plans were what the templates promise, and the second plan found no difference. Two mistakes showed up only because somebody used the things.

**The bucket.** The form promises that a bucket with files is not removed. That was true for the files and not for the rules around them. Terraform removes what depends on the bucket first and the bucket last, so it found the files when their protection was gone. The question is now asked before the first step. The order inside Terraform cannot be turned around, since a rule without its bucket makes no sense.

**The database.** Its own rule was right, and still nobody could connect. A connection needs two permissions, one to come in and one to go out, and the second one belongs to somebody else. Neither the cluster nor a virtual machine had it. A machine has it now. An app needs more than that: a way through the network of the cluster, the address and the password. That is a feature of its own.

**What the tests had shown.** Everything that a description can show: private, encrypted, tagged, exactly the listed parts. A simulated AWS accepts a database that nobody can reach. [What was tried, with the times](SERVICE_TEMPLATES.md#the-first-run-of-each-kind) · [Report](../evidence/aws-install/other-kinds-check.json)

## Give the demo and the sign-in separate doors

Date: December 26, 2026, America/New_York.

The owner wants to be able to put the site online, and found its entrance confusing. One button called "Dashboard" opened a portal that was a demo until somebody found the switch in a dialog. Whoever chose the other side without a connection stood in an empty portal.

**What leads where?** The address decides. `/demo/` is always the demo, `/login/` is the sign-in, and `/app/` shows the sign-in page until somebody is signed in. [Both ways in](PORTAL_DEMO.md) are on the first screen and say what happens behind them. Links from before still lead to the right side.

**What should a demo show?** The old one had five examples that never moved, and a request that took a step every two and a half seconds. Now the visitor gets the whole platform with both roles: a log with the words of the real program, the infrastructure that appears and disappears part by part, plans to approve, a version that can be broken, and a program that can be stopped halfway. Everything takes the seconds of the recorded runs, and a test compares them with the reports.

**How does it stay consistent?** Only what somebody did is stored. How far a request is, what exists and who answers is worked out from that and from one clock. The old demo moved its state forward with a timer, and a reload lost everything that the visitor had done.

**What was found on the way?** The numbers of the demo and of the home page now come from [one file](../portal/src/facts.ts). A site without HTTPS has no `crypto.randomUUID`, so the old demo would have failed there with its first request. The name of the owner was meant to go into `pyproject.toml` as well. Three worker images are built from that file, and each of them would have counted as outdated, so it is in the [notice](../NOTICE) instead.

The sign-in was tested with a stand-in for the identity server and the API, not with the real Keycloak. Nothing was created on AWS for this.

## Play the automatic releases in the demo

Date: December 26, 2026, America/New_York.

The demo knew every step of the platform except the newest one. The switch for every push could be used, but nobody pushed. Now the visitor does: an example app follows its branch, and [a push is a step of the guide](PORTAL_DEMO.md#what-somebody-can-do-there).

**What is a push in the demo?** A commit that is made up. The visitor only says how it ends: it works, it fails its test run, or it fails only in the cluster. The seconds are those of the [recorded pushes](../evidence/aws-install/push-check.json), and a test compares them.

**Who asks for the release?** The platform, with the rules of the real program. It looks once a minute and only when nothing else is to do, takes the newest commit and gives each one try. After a version that is not healthy it goes back, and a person who went back by hand is not overruled. All of this is worked out from the pushes and the clock, so no timer has to run for it.

**What was found on the way?** Visitors who push, release, stop and switch in random order were played against the demo, 300 of them with 70 actions each. After every action, nothing that had been shown before was allowed to change. This found an old mistake: with three services waiting, the log of the last one named the service directly before it, not the one that was at work. A small version of this check now runs with the other tests. And an address without a hyphen did not fit on a phone.

## Open the repository to everybody

Date: December 26, 2026, America/New_York.

The platform was built for others to use, but only its owner could read it. Now everybody can.

**What could go wrong?** A public repository shows everything that was ever in it: deleted files, old branches, comments, and the logs and saved results of every run. A clean folder says nothing about that. So all of it was searched before: 5,605 versions of files in 753 commits, 55 issues and pull requests, 152 pictures, the logs of 470 runs, and 165 saved results with the archives inside them. A known scanner and patterns of our own looked for secrets, and everything was compared with the real private values of this installation. No secret was found.

**Can a stranger reach AWS through it?** Outside of a release, no role in the account accepts GitHub. The one that a release opens [accepts only runs on `main`](../infra/publisher-identity/main.tf) of this repository. A copy or a pull request has another identity. Checks of pull requests from outside start only after the maintainer has agreed, and the repository holds no secrets that they could read.

**What watches over it now?** GitHub stops a push that contains a known kind of key, and warns about packages with known vulnerabilities. The history of `main` can neither be overwritten nor deleted. [Security problems can be reported privately](../SECURITY.md).

**What else changes?** The site links to the code again, the demo has its page with the guides, and the closed sign-in no longer calls the repository private. GitHub's standard machines are free for public repositories, so a complete check does not have to wait for the next month.

## Connect an app with a database on AWS

Date: December 27, 2026, America/New_York.

The parts were built and tested a day earlier, with a real PostgreSQL and a simulated cluster. Now they met AWS: one database, one app and one virtual machine, all requested in the portal and all deleted afterwards.

**What was tried?** Somebody chose the database in the portal, and 52 seconds later the app had a guestbook. Its lines survived a new version, a version that was taken back, and a while without the database. A second user could not read them. While the app used the database, nobody could delete it. The virtual machine reached it too, encrypted. [Numbers](OWN_APPS.md#the-first-app-with-a-database-on-aws) · [Report](../evidence/aws-install/app-database-check.json)

**What went wrong?** Three things that no test had looked at.

- **An app did not wait for its turn.** It was requested while an operator created the database by hand. Both need the same lock, and the app gave up after three seconds. No command could start it again, although nothing of it existed. An operation now waits for the one before it, and says so. And a request that stopped before its first plan can begin again, because without a plan nothing can have been created.
- **The portal kept the reason to itself.** The API said that `guest-check` uses this database. The portal showed only that the request conflicts with the current state. Now it shows the sentence of the API.
- **The deletion of the app could not end.** The last look compares every older record in the catalog with what is there now. That was right as long as a deletion changed none of them. An app with a database is different: its user is locked, and its record says when. The test with a real catalog even had a comment that its service never used a database.

**How is a "no" tested?** Twice. After the use had ended, the app could not find the name of the database any more. That alone says nothing about the door, so it tried the address as well. And the same question had been answered with a yes before.

## See what every service costs

Date: December 27, 2026, America/New_York.

The portal named a price before a request, and nothing after it. Whoever forgot a test service learned about it from the bill.

**Why not ask AWS?** Its numbers are about a day old, every question costs a cent, and a single service only shows up after a tag was switched on in the billing settings. The price of each kind is already in its template, and the catalog knows the times. Both together answer at once. It is an estimate, and the page says what is missing in it.

**When does a service begin to cost something?** Not with its request. One of ours waited two hours, because the program that takes requests was still being written. The catalog also keeps the moment in which the work on AWS began, for every kind of service, and that one counts. The end is the proof of the removal and not the click on *Delete*, because the load balancer is paid for until it is gone.

**Whose clock?** The API sends its own time with every answer, and the page counts on from there. The clock of a laptop can be wrong by hours, and here that would be dollars.

**What is a zero?** A bucket has no price of its own, it is paid by use. A zero next to it would be a claim, so there are words instead of a number. A request that only ran in local development is not in the list at all, because nothing of it was ever on AWS. The API could not see that, so it may now read one more column.

**What did a copy of the real catalog say?** The fifteen services from the tests on AWS have cost about $1.50 together. That is less than the platform itself costs in five hours.

## Keep the lists short without erasing anything

Date: December 27, 2026, America/New_York.

After three days of tests, seventeen deleted services stood in every list, and the overview opened on the oldest of them.

**Why not clear the history?** The record of a deleted service is the proof that nothing of it is left on AWS, and its costs belong to the month in which it ran. So it goes into an archive. Everything is still on record there, and one click brings it back.

**Who leaves it out?** The API, not the page. The list comes in parts of fifty. If the page hid the old ones by itself, a new service could end up on a second page, behind fifty that nobody can see.

**What may go there?** Only what is deleted, or what was cancelled before anything was made. The catalog looks at the last request of each service and moves all of the chosen ones or none. A service that still runs has to stay in sight, because it costs money.

**What did the real data show?** Two mistakes that the demo with its seven services had hidden. Next to the account button, the first word of the menu broke into two lines. And when everything was put away, the archive stood where people look for the way to a new service.

## Give coding agents a door of their own

Date: December 27, 2026, America/New_York.

A coding agent can write an app in minutes. To put it online, it would have needed the rights of its person, and with them the right to delete everything.

**What may an agent do?** Ask. It proposes a change, and nothing starts. A person reads in the portal what exactly would happen and what it costs. Their yes carries the checksum of what they have read, and the catalog saves the decision and the request together, or neither. There is no tool that confirms and none that deletes. [The guide](CODING_AGENTS.md)

**Why not the command line, which is already there?** An agent in an editor can use it, as its person. So the command line cannot confirm anything either. The agent has a sign-in of its own, and its token is made for one address. A test takes it to every other address of the API, and each one refuses it.

**What if the agent is misled?** Then it asks for nonsense. The dialog says in the words of the platform what would be done, and the sentence of the agent stands apart, under the name that it gave itself. An agent that calls itself *Administrator* and writes *The administrator agrees* changes nothing about the lines above the button.

**When may it say that something is online?** When `proven` is true, and that comes from the same separate check as for everybody else. Until then every answer says that it was only asked for.

**How does somebody see that in a minute?** A list with four sentences did not show it. Now the home page has a drawing in which the rules are walls and doors. The agent has one door, to a counter, and whatever it cannot do ends at a wall that everybody can see. A test follows each of these ways and fails if one of them gets into another room.

**What did the real sign-in server show?** Three things that no simulated one had. The official client asks to stay signed in, and the server refused the whole sign-in because of that. After this was allowed, the users of the first setup still lacked the right to it. And the page on which people take access away again does not work in this realm, so we do not claim it. There is a switch in the portal instead: it stops every agent of a person at once, also one that is waiting.

**What did we find on the way?** The portal refuses a proof that it does not know, on purpose. Since apps can use a database, the API sent one more line for these releases, and the portal had never heard of it. So it showed neither their proof nor the address of the app. Nobody had noticed, because the tests of the two sides never met. Now one test compares what the API sends with what the portal knows. The styles of the new drawing also had two names in common with older drawings, and changed their lettering. A comparison with the published site, part by part, showed it.

## Say why something waits

Date: December 27, 2026, America/New_York.

The first request from an agent on a real installation was for a small machine. The agent proposed it, its person said yes 35 seconds later, and then nothing happened. After five minutes the person asked why it was stuck.

**What was wrong?** Nothing was stuck. The program that carries out requests starts only the kinds that it was allowed to, and machines were not among them. But the portal had answered the yes with *starts by itself, like a request of your own*. That was true for the web services, for which the sentence was written, and wrong for the other four kinds. The agent said the same. And on the page stood *An operator has to start the work*, to somebody who did not know that they were the operator.

**Who knows better?** Only the program. The portal had its own idea of what starts by itself, written into six sentences, and every one of them could become wrong by an option on a command line. Now the program writes down what it takes by itself, and one reason for each request that waits. The portal and the answers for agents read it there. A test gives the dialogs each of the three answers, and also the case that nobody knows: then it has to say nothing.

**What if the program is not running?** Then its last word would stay forever, and *starts by itself* would be wrong again. So each word has an end. If the next look should have come and did not, the portal says that nobody is looking, and since when.

**What did the same page show?** *1 healthy, asked just now*, for a machine that nobody can ask. The last check of its creation had been right. The words next to the number are now *At the last check*.
