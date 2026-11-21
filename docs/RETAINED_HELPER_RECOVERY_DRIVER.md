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

The driver produces no approval, claim, configuration, delivery job or execution lease. It has no live mode. An executable recovery path would need fresh authenticated observations and its own reviewed scope. That path would keep the current helper and use separately bound coordinator, delivery and configuration reservation records, with the original reservation preserved. Any live entry still requires the owner's explicit approval.

The real retained manifest passed the driver's offline check. The focused suite passed **72 tests**, including refusal on changed original files and occupied recovery paths. The separate hosted workflow verifies the earlier timing-fix commit only. [Timing-fix CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44947081049).
