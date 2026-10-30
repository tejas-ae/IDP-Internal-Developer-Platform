# Valid requests for publisher permission checks

The owner chose to continue without Tailscale. No account, client enrollment or network-provider setup is a prerequisite. The [earlier route proposal](PRIVATE_HOLDER_ROUTE.md) stays optional historical preparation; no replacement VPN is selected automatically. Actual remote reachability and holder installation remain unverified.

`platform_core.ecr_write_probes.PublisherWriteProbes` prepares fixed requests using the original action coordinator and actual frozen `WriterSession` objects. `EcrProbeJournal` retains one-shot intent/results beside the original acquisition journal. This is a trusted in-process seam. The later [publisher handoff](PUBLISHER_PROBE_HANDOFF.md) now carries these fixed commands over the same authenticated connection, with real credentials and fixture bytes retained in the job. Its local simulated-service checks do not establish actual AWS denial.

## Validate the operation before testing permission

A malformed request can fail while permission is allowed. A missing upload, wrong byte range, expired key or conflicting tag cannot count as denied access.

| Operation | Prepared request | Failure that cannot count as permission denial |
| --- | --- | --- |
| `InitiateLayerUpload` | Exact original account and repository | Missing repository, KMS failure or timeout |
| `UploadLayerPart` | Server-issued upload UUID, unique 5 MiB tar bytes and exact inclusive byte range | Fabricated/consumed upload, invalid range or bytes |
| `CompleteLayerUpload` | Separate unconsumed upload with its part accepted and matching SHA-256 | Empty upload, wrong digest, undersized part or completed upload |
| `PutImage` | Digest-verified manifest accepted in this repository, valid descriptors and a checked unused tag | Missing blobs, malformed manifest or conflicting immutable tag |

The layer is a genuine uncompressed USTAR archive with one unique filename. `prepare_layer(name)` keeps an open upload for the part check. Set `stage_part=True` for completion; also set `complete=True` only for a separate allowed baseline. A completed upload is never reused for completion denial. `prepare_manifest(name, approved_digest)` fetches one accepted image and checks a random `idp-probe-…` tag is absent. `publish_baseline_manifest(name)` consumes a separate prepared tag to demonstrate allowed publication. Unexpected tag existence stops instead of silently choosing another tag.

Prepare separate fixtures for each old/later sample and policy barrier, using the original old publisher session before any barrier. After the durably observed identity barrier, `deny(operation, name, session=actual_session, sample="old" or "later")` sends the selected request. The actual session must match its original observed acquisition. Keep identity-barrier and repository-barrier observations distinct; this module installs neither. Memory allows twelve layer fixtures and eight manifest fixtures; the original journal allows forty-eight requests. Capacity refuses instead of resetting history.

## Preserve accepted and uncertain work

1. Lock the original private directory; freshly check canonical action, original roles/repository, holding context, acquisitions, policy state and actual session.
2. Save, sync and read back unique intent plus action/session/context/request hashes before I/O. Recheck the same scope after persistence.
3. Issue one request with the same frozen credentials.
4. Save outcome, bounded AWS error code, whitelisted identifiers and raw-response digest before later scope/lifetime checks. Accepted upload IDs remain available if a later guard fails.
5. Recheck original scope and the thirty-second wall/elapsed-time budget, then save checked state. Only `AccessDenied` or `AccessDeniedException` matches denial.

A timeout, malformed response, lost save acknowledgement or changed scope stops continuation. Unexpected success is saved as allowed and then refuses the denial expectation. Unresolved/unexpected original rows block later requests, including after reopening. There is no retry, reset, automatic reconciliation, takeover or cleanup method. Reopening cannot reconstruct lost credentials or fixture bytes.

`publisher-probes.json` stays a regular single-link mode-0600 file in the original owner-controlled mode-0700 directory. Only bounded hashes, times, explicit error codes and validated public identifiers enter it. Credentials, tokens, payloads, manifests and raw responses stay out. Locking coordinates cooperating processes using this directory; it is not a distributed lease or protection against an administrator replacing storage.

## Regional CLI boundary

`EcrCli` uses a fixed operation list and verified regional HTTPS endpoint. Frozen credentials travel in the private child environment; JSON travels through standard input with explicit base64 blob handling. Credentials never enter command arguments or request files. The frozen-session environment removes inherited AWS provider/configuration overrides and TLS key-log settings, disables metadata/provider refresh and sets one total SDK attempt. The adapter additionally removes proxy variables. This protects both its ECR calls and the session's STS identity subprocess from inherited TLS key logging. The child shares the decreasing action deadline, checks captured response sizes and retains no raw error body. Trusted custom callbacks must bound their own I/O. A timeout cannot cancel an accepted cloud request.

No test calls the adapter against AWS. Live use still requires holder-local execution, authenticated command/result handoff and original durable operator records. An operator role cannot substitute for the publisher role.

## Verification boundary

Tests use actual private files, synchronization, locks, session objects and tar bytes. All issuer, STS, catalog-action and ECR responses are simulated. Cases cover all four allowed/denied request forms, invalid/expired requests, unexpected success, lost replies/acknowledgements, scope/session changes, deadlines, malformed manifests, consumed fixtures and changed journal files.

Keep `permission_denial_verified` false. This does not prove live effective denial, independent blob/tag absence, cached-token denial, post-barrier issuance or accepted-request closure. Connect the fixed holder commands and independently authorized observations before reconciling original uncertain requests. Runner state-read denial, continuous native lock handoff, ordered removal/recovery and independent absence remain open. Final shared teardown requires fresh explicit owner approval. Screenshots/video stay deferred until implementation is ready, with a fresh explicit reminder then.

AWS contracts: [initiation](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_InitiateLayerUpload.html), [part upload](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_UploadLayerPart.html), [completion](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_CompleteLayerUpload.html), [publication](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_PutImage.html), [CLI binary handling](https://docs.aws.amazon.com/cli/latest/reference/ecr/upload-layer-part.html#global-options).
