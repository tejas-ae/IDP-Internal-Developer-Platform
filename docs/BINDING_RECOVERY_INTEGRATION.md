# Controller and delivery integration after the binding stop

[Source `3eff3ee`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/3eff3ee636c3c1a239f744c66389e1ab3f981038) connects the separately claimed preparation, a new configuration-send reservation and the retained failed delivery branch. This is trusted composition code with no execution CLI or automatic retry. It has not been applied to the retained runtime. A separate reviewed driver is now implemented; its exact-source verification and final native review are tracked in [the retained-helper review](BINDING_HELPER_REVIEW.md).

## Separate holder release

`prepare_binding_holder()` requires the concrete successor and original custody, client, source bundle and unbound resource adapters. It checks the retained creation against the exact locked predecessor, prepares the static attachment and checks the reviewed reservation path before consuming a new local send slot. It then assembles the empty coordinator, calls the real resource binder in the ready state and sends one configuration through the separate in-memory handoff.

The original configuration slot stays reserved and unacknowledged. The existing strict release path adds only the concrete `BindingPreparationSuccessor` type with exact predecessor identity; it does not accept arbitrary continuations or restore a sender from saved flags. The ordinary effect guards, startup/release deadlines and Kubernetes send implementation are unchanged. Attachment startup, credential samples, policy probes and proof admission remain separate work.

## Distinct failed-branch delivery

`BindingPublisherDelivery` keeps the ordinary failed-job ancestry, the unused journal and its failed distinct branch locked and byte-pinned. Canonical paths derive from the binding and selected digests. The unused journal must still have no grant or steps. The failed branch must have an expired bound grant, checked secret/dispatch records, no profile publication and an independently observed first-attempt failed job with matching source and workflow metadata.

The new delivery uses a different canonical directory, nonce, grant and job. Both fork digests and the failed run ID appear in inspection reports; the unused journal is never represented as a phantom failed job. The historical preparation check accepts only the seven exact locked scopes of the concrete successor. A reply naming an old branch job remains returned-but-unchecked, consumes its durable dispatch slot and cannot be resent.

## Verification and limits

Twenty-eight distinct relevant cases have passing results: seventeen new integration cases and eleven existing release cases. The clean run passed twenty-seven; its remaining test expected the wrong rejection text and dispatch state. The corrected one-case rerun passes. Production code and all other fixture/test code are identical between those runs. The original failed reports remain retained. [Detailed evidence](../evidence/aws-rebuild/writer-startup/binding-integration-local.json).

Tests use real private journals, locks, the concrete resource binder and release state machine, with native observations and Kubernetes POST simulated. They cover a separate acknowledgment with unchanged original records, lost-response preservation, refusal to resend, static failure before reservation, locked branch ancestry, seven exact preparation scopes, invalid rehashed records, nonfailed/repeated jobs and an old workflow reply. Lint and formatting pass for 375 files; all fifteen retained execution-file hashes match.

The preceding preparation source `3b9d86d` separately passes **4,866 Python tests, 49 Terraform checks and 28 container checks**, matching 468 inputs. [Hosted evidence](../evidence/aws-rebuild/writer-startup/binding-successor-source-verification.json). The integrated source now passes **4,883 Python tests, 49 Terraform checks and 28 container checks**, matching 470 inputs and all seventeen new integration cases. [Hosted proof](../evidence/aws-rebuild/writer-startup/binding-integration-source-verification.json).

A new actual read-only intake passes for the retained coordinator, reserved original send, failed fork, original helper and default cache baseline. The separate driver is implemented, and corrected source `53ca1b7` now passes 4,920 hosted Python tests, 49 Terraform checks and 28 container checks. Its final exact-source read-only review and independent native audit pass with no execution authority. [Passed review and bounded scope](BINDING_HELPER_REVIEW.md#passed-final-read-only-review). Preserve the consumed claims and old intake; do not repin them to replay the old controller. A live window still requires a concrete reviewed scope and fresh explicit approval. No live retry, successor/reservation initialization against retained state, AWS mutation, proof admission, resource deletion or teardown occurs in this offline work.
