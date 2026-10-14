# Durable Requests and Recovery

An accepted request now advances through a persisted Temporal workflow. The local worker prepares a receipt, waits for an operator-registered deployment target, and verifies the endpoint's service identity and generation. The verification harness supplies an HTTP fixture; this implementation does not provision Kubernetes or AWS resources.

## Start locally

Complete [local setup](LOCAL_SETUP.md) and [login setup](CATALOG_API.md). From the repository root:

    make setup
    make catalog-init
    make identity-up

Run each foreground process in its own terminal:

    make temporal
    make worker
    make dispatcher
    make api

Temporal listens on `127.0.0.1:7233`; its web UI is at `http://127.0.0.1:8233`. History persists in the ignored `.local/temporal/history.sqlite`. The namespace is `idp-local`, the task queue is `idp-requests-v1`, and the workflow type is `ServiceRequestWorkflowV1`. The development server uses loopback access without production authentication. Remote connections are rejected by the current profile. This SQLite server is for development; production hosting and backup restoration require separate work.

Sign in and create a uniquely named service using the [CLI commands](CATALOG_API.md). Inspect its operation or use `idp follow OPERATION_UUID`. The normal progression is `accepted` → `preparing` → `waiting_deployment` → `verifying_endpoint` → `complete`. The operation becomes `running` during execution and `succeeded` after endpoint verification. Preparation alone leaves observed health `unknown`.

## Verify a local target

An operator may register an existing local endpoint for a current, running operation:

    uv run --locked python scripts/deployment_local.py OPERATION_UUID http://127.0.0.1:PORT/health/ready

Replace both placeholders with the actual operation ID and explicit endpoint port. This helper uses schema-owner credentials and commits the target before signalling the recorded workflow run. Repeating it after a lost signal is safe while the operation remains active. Developers cannot register targets through the API, and workers cannot write arbitrary targets.

The endpoint must return HTTP 200 with this JSON, matching the requested service and generation:

```json
{"service_id": "SERVICE_UUID", "generation": 1, "status": "ready"}
```

The verifier accepts only HTTP on literal `127.0.0.1`, an explicit port, and `/health/ready`. Credentials, redirects, query strings, and fragments are rejected. A signal requests verification; it cannot provide an endpoint or declare success. This narrow profile will need an explicit replacement when real application delivery is introduced.

## Execution boundaries

| Boundary | Rule |
| --- | --- |
| Database handoff | Acceptance and outbox insertion commit together |
| Dispatcher claim | A short lease permits another dispatcher to retry abandoned delivery; no database transaction stays open during a Temporal request |
| Workflow identity | Service ID and generation determine a stable ID; duplicate starts attach only after type and ownership metadata match |
| Routing | Namespace and queue are pinned at the first delivery claim; a configuration change cannot silently move pending work |
| Run authority | Worker updates require the recorded workflow ID, run ID, namespace, and operation generation |
| Repeated preparation | A stored receipt is recovered rather than inserted again |
| Completion | Verified identity is recorded transactionally; terminal outcomes are immutable |
| Present health | A newer health observation stays separate from a completed operation's result |

The dispatcher may execute only constrained delivery functions. The worker may execute only the constrained operation function. Neither role has direct table-write authority. Those functions use a fixed search path, validate transitions, and fence stale identities and generations. Only the owner manages schema, memberships, and deployment targets.

Activities have a ten-second attempt timeout, a forty-second total scheduling budget, and at most four attempts with bounded backoff. Endpoint verification heartbeats every polling interval with a two-second heartbeat timeout. Identity mismatches and invalid targets fail permanently. Transient failures may retry. A worker that loses its completion response recovers the committed result without rechecking an old endpoint or replacing a newer health observation.

A CLI observation timeout stops the observer. It does not cancel execution or release operation ownership. External Job adoption, apply cancellation, and release/delete serialization still require their own implementations.

## Recovery and compatibility

Restart a stopped dispatcher or worker using the commands above. Inspect `delivery_status`, `delivery_attempts`, `delivery_error`, `execution_step`, and the recorded workflow run through the operation API. Structured logs correlate operation, workflow, run, and activity attempt; raw logs stay private.

Quarantined deliveries need operator investigation. Compare the catalog binding with Temporal type and ownership metadata before deciding a repair. Do not delete execution history or invent a replacement run to clear a conflict. Recover missing persistence from a reviewed backup when available; backup restoration is not yet implemented.

Workflow orchestration contains no direct database or network calls. Preserve the command sequence of `ServiceRequestWorkflowV1` for existing histories. Replay representative saved histories before changing workflow code; introduce a separately named version or Temporal-compatible patch when command order must change. The current experiment proves replay and replacement with the same version, not an arbitrary upgrade or a restored control plane.

## Verification

    make check
    make workflow-check

The check runs the test suite, performs real CLI login and acceptance, interrupts dispatcher and worker processes at commit boundaries, restarts persisted Temporal history, rejects mismatched endpoint identity and foreign execution ownership, and replays a completed history. It removes its isolated database, sessions, and processes. Reviewed results are in [workflow evidence](../evidence/workflows/README.md). Follow [the capture checklist](EVIDENCE.md) for screenshots before stopping a manual demonstration.

## References

- [Temporal activity errors and idempotency](https://docs.temporal.io/develop/python/best-practices/error-handling)
- [Temporal workflow versioning](https://docs.temporal.io/develop/python/workflows/versioning)
- [PostgreSQL security-definer function rules](https://www.postgresql.org/docs/16/sql-createfunction.html)
