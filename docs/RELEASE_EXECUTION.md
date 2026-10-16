# Release execution

A later release changes the application on an existing service. It must retain the service identity, repository, Application UID, branch and endpoint while moving to the exact requested source and a new generation. Provisioning belongs to the original create operation.

## Request and activation

1. The authenticated release request checks writer membership, expected generation and retry identity. It commits new intent and a held outbox row atomically.
2. An operator reviews the previous verified result and calls `catalog.activate_release(operation_id)` as the catalog owner. No runtime role can activate it. The function locks service, operation and outbox in that order.
3. Activation requires a successful previous generation with recorded build, Git, applied Application and endpoint evidence, plus the original provisioned runner selection. It pins those ownership identities, the new source and a service-specific release queue in an immutable record, then releases delivery in the same transaction.
4. The dispatcher starts `AwsServiceReleaseWorkflowV1` with an explicit release protocol. Existing create workflow definitions remain unchanged. Unknown protocols are refused.
5. Operator-selected build, Git and Application handoffs must satisfy the pinned source, publisher identity, branch and UID. `catalog.select_release_endpoint(operation_id, application_write_id)` fixes the existing AWS endpoint after an applied write. Runtime callers cannot substitute a route or turn this into a local HTTP profile.
6. The separate release worker waits for admitted current-generation proof. A signal wakes it; the database still checks fresh evidence, current intent and the bound run before success. The worker has only its constrained catalog identity, with no Terraform Job, AWS or Kubernetes credentials.

Activation validates recorded ownership. It does not independently inspect physical AWS resources or make the entire publication pipeline unattended. Existing build, Git, Application and endpoint verifiers still perform those external boundaries. A later actual AWS experiment must verify all of them together.

## Recovery

The workflow returns to waiting after retryable verification failure. A new observation can wake the same run. If SQL success commits but the activity reply is lost, retry returns the immutable recorded result without requiring a fresh HTTP request. Concurrent completion retries serialize behind the service/operation locks. Terminal history is preserved even when service intent later advances.

Notification acknowledgement is separate from signal acceptance. On recovery, a closed completed run can acknowledge its original pending notification without another signal. Preserve the original database, Temporal server/store, run and failed evidence until reconciliation; never reset or rebind a request to hide an uncertain result.

## Local verification and evidence

Use the project virtual environment. Run the complete test suite sequentially: test initialization changes shared PostgreSQL roles. Do not run independent integration suites or catalog migrations concurrently.

After committing all execution inputs, `make release-worker-image` builds an allowlisted image and records eight offline import, credential and profile checks. It retains earlier image reports and does not upload to a registry. Back up and verify the retained catalog before moving to `catalog_release_execution`; compare every original-column row set afterward. Archive listing is not a restore test. Rebuild older API/worker images before restarting against this revision.

`make release-execution-check` creates an isolated catalog, Temporal server and actual release-worker container. Prior create and all external deployment evidence are deliberately synthetic. The check sends a bare signal, admits generation-two proof, interrupts notification acknowledgement, and exits the worker with code 47 after SQL success. A replacement using the same image must recover the same original run; its exported history must replay. Owned local fixture cleanup occurs only after reconciliation. An incomplete journal/report blocks replacement experiments.

The report records request-method latency, acceptance through catalog result, and replacement launch through original result. Setup, intentional faults and waiting affect these samples. They do not measure actual AWS deployment speed. Manual effort, baseline and actual charges remain unknown.

For a manual capture after a successful audited run, maximize Terminal, clear it with Command-K, run `make release-execution-review`, and capture the complete summary including its synthetic classification, IDs, counts, intervals and limitations. Save the original as `evidence/service-releases/screenshots/execution-checks.png`. Do not edit or crop it; review original pixels and report/source bindings before publication.

## Remaining work

Actual subsequent AWS release and developer deletion remain pending. Delete requests stay held. Continuously isolated hosting/rotation, writer field admission, TLS, restore, billing evidence, video and independent learner reproduction remain open. Shared local/AWS resources are retained; final shared teardown requires explicit approval.
