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
