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
