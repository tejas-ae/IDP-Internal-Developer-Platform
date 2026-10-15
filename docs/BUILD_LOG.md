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
