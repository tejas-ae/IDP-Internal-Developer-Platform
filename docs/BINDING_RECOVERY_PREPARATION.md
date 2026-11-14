# Separate preparation after the binding stop

The retained attempt has a complete nine-file coordinator, an existing claim and a reserved configuration send with no acknowledgment. Its credential/probe records are empty, but that does not restore an operator session or sender. The failed private delivery also remains part of the history. No old launcher, preparation directory, claim, send slot or intake manifest is reset.

## Offline implementation

[Source `3b9d86d`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/3b9d86d45554de37fbc369b547881d294818b152) adds two local components:

- `review_completed_observed_preparation()` checks the exact completed coordinator and its existing ancestry under thirteen original preparation locks. It pins the claim, file bytes and file identities, validates complete empty acquisition/remote/observation/probe records and rejects publisher or runner progress. The public result contains observations; it exposes no operator, sender or execution capability. It proves no current remote credential absence.
- `BindingPreparationSuccessor` selects a separate canonical directory and exclusive claim tied to the retained observed claim. Entering validates the old history; explicit local initialization claims only the separate child. Existing-child mode requires its complete records and cannot reopen creation gates. Policy/native authority must still be checked independently; this class grants no live execution approval.

Tests use real private files, locks and operator construction with simulated external services. They cover unchanged retained bytes, busy locks, changed claims, unexpected files, rehashed progress records, replacement of a file with identical bytes, drift during review, one-time child creation, existing-only mode and changed scope inputs. **28 related cases pass from a clean source snapshot**, including fourteen new cases. Lint and formatting pass for 373 files. All fifteen retained execution-file hashes remain unchanged. [Local evidence](../evidence/aws-rebuild/writer-startup/binding-successor-local.json).

## Integration still required

The offline [controller, separate-send and failed-branch integration](BINDING_RECOVERY_INTEGRATION.md) is now implemented and locally tested in source `3eff3ee`. It adds only the exact concrete preparation type and predecessor relationship to the strict gates. The consumed pending-helper driver is not replayed or switched in place. A new reviewed live-window driver and current read-only scope remain to be prepared after exact-source verification; the old send cannot be reconstructed from saved flags.

After integration and verification, a read-only scope must reconcile the original helper, absent Secret, default cache and service authority. Any live proposal must state the exact new effects and require fresh approval. No actual successor directory, claim, Secret reservation, workflow or cloud resource is created by this offline work. No retry, proof admission, removal or teardown is authorized.

## Separate verification results

The earlier binding correction `1265d72` is fully verified: **4,852 Python tests, 49 Terraform checks and 28 container checks**, matching 466 inputs. [Exact-source evidence](../evidence/aws-rebuild/writer-startup/pre-release-resource-binding-source-verification.json).

Preparation source `3b9d86d` now passes its own [normal CI run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43555031536): **4,866 Python tests, 49 Terraform checks and 28 container checks**, matching 468 inputs and all fourteen new regressions. [Exact-source evidence](../evidence/aws-rebuild/writer-startup/binding-successor-source-verification.json). This result does not verify the newer integrated source or authorize live execution.
