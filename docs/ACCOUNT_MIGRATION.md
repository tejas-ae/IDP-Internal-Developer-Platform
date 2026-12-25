# Rebuilding the deployment in another account

> This page records the move to a second account in November 2026. That environment was torn down on November 29. For a new account, follow the [install guide](AWS_INSTALL.md). The section [Settings that keep environments apart](#settings-that-keep-environments-apart) applies to every environment.

The owner has moved AWS execution to a new account. The agreed architecture, implementation sequence and learning/evidence requirements remain. This is a new deployment of the existing implementation; historical service actions and resource observations keep their original account identity.

## Account selection and state

Use the dedicated non-root `idp-new` profile and `us-east-1`. The historical default profile and `.local/cloud` context remain unchanged. Existing old-context helpers must not be pointed at the new credentials without account/context integration.

The new deployment keeps private context, bootstrap state, backend inputs, plans, logs and receipts under `.local/accounts/idp-new`. It uses a newly created state bucket and independent Terraform initialization data. Do not copy old-account state into that backend or rewrite old writer journals. Plans are bound to the new account, input/source hashes and exact operation scope.

A native read verifies all six bootstrap controls: region, versioning, encryption, blocked public access, enforced bucket ownership and required TLS. The current initial foundation operation is recorded separately. Its completion must be established by the actual apply result and independent native observations; a successful plan alone is insufficient.

## Settings that keep environments apart

Give each environment its own checkout. Its private `.env` file names everything that must differ:

| Setting | Why it must differ |
| --- | --- |
| `AWS_PROFILE` | The cloud commands use only this named profile. They refuse to run when it is empty or `default`, when the shell names another profile, or when AWS keys are already set in the shell. AWS tools prefer such keys over a profile, so leftovers from another account would be used without any warning. |
| `COMPOSE_PROJECT_NAME` | Docker Compose finds a project by name only. The same name in a second checkout would replace the first one's containers and open its database volume. The local commands refuse a project whose containers were created from another folder. |
| `CATALOG_PORT`, `CATALOG_DB`, `KEYCLOAK_PORT`, `OIDC_ISSUER`, `TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE` | Each service gets its own address. Keep the port in `OIDC_ISSUER` equal to `KEYCLOAK_PORT`. |

The account itself is selected once, in `.local/cloud/bootstrap.tfvars.json`. Every cloud command compares it with the signed-in identity and refuses the root user. Two more checks catch leftovers. Bootstrap refuses a local state file that names another state bucket, and foundation planning refuses prerequisites that were read from another account.

State backups are written to `~/.idp-platform/state-backups`. They used to go to `/private/tmp`, which macOS empties.

Reports keep their fixed paths, so run a new environment from its own checkout and copy only reviewed reports into this repository. That leaves the earlier evidence unchanged.

## Foundation and remaining work

The initial foundation uses Kubernetes 1.36, one private `m7i.large` worker, two physical zones, one NAT gateway and the existing network/identity constraints. Compatible earlier addon pins are retained. The node AMI release is freshly resolved and pinned through AWS's current recommendation. CoreDNS and EBS activation follow installation of the reviewed system network policies.

The public cluster endpoint stays restricted to one freshly observed operator IPv4 `/32`, independently checked through two services. Control-plane log exports remain disabled as previously agreed; this leaves an audit/diagnostic collection gap. Existing log retention is seven days. This learning topology is not highly available.

Application delivery, GitHub publisher bindings, actual endpoint health, runtime network/storage checks and the unfinished writer/removal lifecycle remain separate work. Recreated resources need new identities and evidence; old successful releases do not describe their health.

## Runtime verification

The new-account [runtime receipt](../evidence/aws-rebuild/runtime/verification.json) now passes twelve actual checks in a disposable namespace, including both allowed and blocked traffic, encrypted gp3 data retained across a Pod replacement, and independently verified fixture cleanup. Six post-cleanup checks confirm shared foundation health. This proves the selected fixture behavior, not backup/zone recovery or the unfinished service IAM/writer lifecycle.

An initial image preflight stops on Docker's short repository alias before any AWS mutation. The original result stays intact. The correction accepts only known Docker Hub aliases and retains exact descriptor and registry-digest checks. The [source receipt](../evidence/aws-rebuild/runtime/source-verification.json) verifies the actual commit and hosted artifacts before live workload creation.

## Separate local execution and delivery restoration

Published source runs in a separate execution checkout with new private inputs, fresh database passwords, its own PostgreSQL server/volume/loopback port and owned Docker network. It shares Git history, not the original working files or runtime directories. Historical evidence remains in the original checkout and Git; it is not materialized as fresh reports in the execution checkout. The original `.local/cloud` context, catalogs and unfinished source files remain unchanged.

The [delivery restoration receipt](../evidence/aws-rebuild/delivery/README.md) verifies all twelve new runtime database logins, worker offline checks, a trusted Terraform runner upload, fresh GitHub OIDC trust and the restricted routing identity. Argo CD's three workloads and the routing controller are Ready. No sample service is deployed by these installations. The first network preflight, source-permission build failure and summary-wrapper error remain preserved.

The service helper now supports an explicitly selected initialized catalog through `--catalog-db`. Its host, port, database, owner and required revision must match operator admission; the journal pins the original database OID. Continued execution refuses a different incarnation or conversion of an old fixture. This path runs no catalog initializer, upgrade, role-password update or database creation. Select the same catalog for service operators and deletion reservations. The historical default fixture path remains separate.

The bounded publishing cutover is complete. Verified original state/configuration and matching GitHub timestamps establish recoverable historical values before three binding removals. No original publishing job is active; the new service installs its own three values. The old journal and AWS resources remain untouched. The [actual create baseline](../evidence/aws-rebuild/service-create/README.md) passes all five checks and an independent current endpoint/catalog observation. Generation-two release and the read-only portal connection now pass their separate [release](../evidence/aws-rebuild/service-release/README.md) and [connection](../evidence/aws-rebuild/portal-connection/README.md) checks. Fresh report-card binding and unfinished writer/removal proof remain pending; old writer approvals are not reassigned.

## Cost and retention

A fresh AWS Price List Query read estimates the complete one-node demo at $7.8312 per day before credits, including a later ALB, one continuously used LCU, three public IPv4 addresses, 90 GiB gp3 using a 30-day conversion and a small variable-use allowance. This is a planning estimate, not a cap or final bill.

Existing monthly budgets have alert subscribers and exclude credits/refunds. Recipient activation and actual delivery remain unverified. No recipient or notification was added by migration tooling. Credit eligibility and expiry were checked privately; account identifiers, grant details and balances are excluded from public evidence.

Retain the environment. Final shared teardown requires explicit owner approval, with an exact inventory and data-retention review. No automatic destruction is configured.

## Evidence

See [the rebuild receipt](../evidence/aws-rebuild/verification.json) for the actual observed outcome, source references, limitations and remaining work. Raw native responses, account-specific values, kubeconfig and state stay private. Preserve every failed or uncertain attempt and use the recorded original state for reconciliation.

Portal screenshots and the actual demonstration video remain deferred until the required implementation is ready. Written capture instructions and a video outline do not establish that recordings exist.
