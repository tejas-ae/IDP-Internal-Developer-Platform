# Offline driver for the retained helper recovery

The approved `913bfb9` attempt stopped with a Pending helper and a claimed configuration send that received no acknowledgment. The publisher job failed and the previous controller restored default caching. The original claim stays consumed. The timing fix and its offline evidence are tracked separately. [Stopped attempt](FROZEN_ENTRY_OBSERVED_RESULT.md) · [Timing fix](RETAINED_STARTUP_PREPARATION.md).

Run the driver from the fix worktree with the private manifest and its independently recorded digest:

```sh
PYTHONPATH=src python -m platform_core.writer_recovery_driver \
  --manifest /absolute/path/to/manifest.json \
  --manifest-sha256 REVIEWED_SHA256
```

The driver takes the custody locks, verifies the retained history and derives the same three prospective recovery locations from the original records. It reads the original helper definition and its required configuration volume, the failed job and workflow identity, and the restored cache generation. The receipt contains only digests and review status. A second custody check catches drift during preparation. All three prospective paths must remain absent.

The optional `--rehearsal /absolute/path/to/fixture.json` reads a private local fixture. The tests model the original namespace, service account and scheduled Pending Pod, a Kubernetes 404 Status for the exact configuration name and namespace, the original failed job on the pinned workflow/source, and the expected ready cache at default settings. A nearby name, an authorization failure, a successful or rerun job, or cache drift refuses the rehearsal. File fixtures can exercise these comparisons without establishing current account facts.

The review command remains read-only. The separate execution module wires the stage order against trusted adapters. The scope binds the retained helper, the parent record digests, the three successor paths and the reviewed source. Explicit approval must match that scope. An exclusive entry at a location derived from the parent records prevents a second entry, including after a stopped preflight.

1. Read the pinned objects, the exact configuration absence, the original failed run and the restored cache.
2. Prepare the separate coordinator and delivery records. The delivery receipt must point to a new first-attempt run on the scoped source.
3. Bind the new configuration reservation to the retained helper, original creation record and both new journal digests.
4. Repeat the account observations and recheck the journal digests. Record entry into the send stage before invoking it once. Require a distinct acknowledgment record for the exact same target.

The tests exercise these stages with simulated adapters and temporary journals. A lost send response leaves the entry consumed and the partial records available for review. The execution module finishes at configuration acknowledgment and records writer verification as incomplete. The working-account adapters and their source attestation, fresh authenticated observations and a new owner approval are required before a live entry.

The real retained manifest passed the read-only driver check. The focused local suite passed **140 tests**, including the execution wiring, prior custody checks and startup budgets. The hosted run for the earlier timing fix failed after 4,606 unit tests passed. Its failure was in the acknowledged-controller integration fixture, before the downstream verification jobs ran. [Timing-fix CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44947081049).
