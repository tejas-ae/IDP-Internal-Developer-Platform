# Local Workflow Verification

Verified October 14, 2026, 07:56:05–07:56:48 UTC, against [3193b71](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/3193b71c2104f86a4e15655bfe46bbde9774db04). The [report](verification.json) records 47 matching committed input checksums, 71 passing tests without skips, and 12 successful experiment checks.

The real CLI authenticated against local Keycloak and accepted a request through the HTTP API. The harness used an isolated PostgreSQL catalog, persisted local Temporal server, production dispatcher/worker code, and test-only interruption drivers. A loopback HTTP fixture supplied deployment identity. This verifies orchestration recovery; it does not establish Kubernetes or AWS provisioning.

## Observed behavior

- A dispatcher killed after workflow startup but before acknowledgment reattached the original run and delivered its outbox row.
- A worker killed after preparation commit recovered one receipt. Correlated logs show the activity's second attempt.
- A caller observation timeout left the operation running with unknown health.
- Restarting Temporal with the same SQLite persistence preserved the waiting run and history.
- The operator helper registered a trusted target before signalling verification. The worker checked endpoint identity before saving success.
- A worker killed after success commit recovered the original result on attempt two, even after the fixture became unavailable. A newer unhealthy service observation remained intact.
- The completed history replayed with `ServiceRequestWorkflowV1`, and closed workflow-ID reuse was rejected.
- A mismatched endpoint failed permanently. An unrelated workflow using the reserved identity was quarantined and its fixture execution terminated during cleanup.

Database tests also cover concurrent claims, expired leases, pinned routing, stale generation/run writes, immutable terminal results, and seven cross-role permission denials. CLI tests cover progress changes while the operation remains running.

## Recovery measurements

| Fault and restored behavior | Seconds |
| --- | --- |
| Dispatcher death to original-run acknowledgment | 2.124 |
| Worker death after preparation to waiting state | 11.028 |
| Temporal shutdown to restored running-run description | 1.297 |
| Worker death after completion to recovered workflow result | 13.993 |

These are single local samples. Dispatcher verification uses a two-second lease; normal delivery uses ten seconds. Worker recovery includes configured activity timeout and retry waits. Read [measurement definitions](../../docs/MEASUREMENTS.md) for interval boundaries. Provisioning, deployment speed, and active human effort remain unmeasured.

## Reviewed screenshots

The persisted verification server was reopened on loopback port 8234 after the experiment. These unmodified browser-content captures show that saved history; the HTTP fixture and temporary catalog had already been removed. Displayed event times are EDT; capture times below are UTC. All images refer to source commit `3193b71c2104f86a4e15655bfe46bbde9774db04` and the original execution above. No redactions were needed.

| File and capture time | Page and observed proof |
| --- | --- |
| [recovered-workflow.jpg](screenshots/recovered-workflow.jpg), 07:58:29 UTC | Original run overview: expected completed status, recorded type, identity, SDK, start and end times are present |
| [activity-retries.jpg](screenshots/activity-retries.jpg), 07:58:53 UTC | Same run timeline: expected two attempts for preparation and endpoint verification are present, with the saved verified result visible above |

Workflow: `service-5b782ca4-4f6a-43c1-8f37-e8dc69d0299f-generation-1`.
Run: `01a13969-77e1-7acd-97bd-9d5cb9fe7983`.
Operation: `15a1ef9d-5424-4259-a33f-e0c68921b52a`.
Page: `/namespaces/idp-check-28a6190e02d2437a8a1b24b11960207e/workflows/<workflow>/<run>/timeline`.

Manual CLI acceptance, waiting-state, and current-health screenshots remain pending. [Capture instructions](../../docs/EVIDENCE.md) give the exact checkpoint and destination; do not treat these history images as those missing captures.

## Cleanup and limits

The experiment removed its temporary database and token file and stopped its processes. The screenshot viewing server was stopped afterward. Raw logs and SQLite history remain in ignored private local storage for investigation. The regular catalog and Keycloak containers remain available; no cloud resources were created.

External resource adoption, release/delete commands, live status reconciliation, upgraded workflow versions, and backup restoration need separate implementations and evidence. A persisted development file is not a production backup.
