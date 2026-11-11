# Startup connection analysis

The approved live attempt completed the separate send and pre-start assembly, then stopped before authentication with `holder_runtime_open_unresolved_no_retry`. Its old wrapper discarded the underlying exception. The [retained timing](../evidence/aws-rebuild/writer-startup/unstarted-helper-window-timing.json) cannot establish whether that particular failure was TLS, token verification, transport closure or deadline expiry. No live connection was repeated during this investigation.

## Reproduced failure

The normal attachment sends the framing marker before its final validation. That marker releases the holder's unchanged thirty-second TLS/token operation. The operator still has preparation to finish before responding. A delayed preflight can therefore consume the peer's budget even while the sixty-second native startup window has time remaining.

An offline test uses actual binary pipes, socket pairs, TLS and signed purpose-token authentication with controlled clocks. With eager release and a simulated thirty-one-second operator preflight, authentication fails before readiness. With the prepared-stream path and the same delay, authentication succeeds. Native startup remains bounded to sixty seconds and the holder operation remains thirty seconds. This demonstrates a real ordering defect; it does not recover the historical exception or prove that defect caused the recorded live failure.

## Separate prepared path

`PreparedHolderAttachment` keeps the same pinned executables/configuration, fixed child command/environment, both native Pod observations, identity checks, stderr limits, cleanup and timers. It prepares the pipes/socket without sending the framing marker. The normal attachment stays unchanged.

`StartupHolderConnection` checks the original components and native deadline first, then releases its exact `PreparedOperatorStream` immediately before TLS. Stream release is one-use, rejects prior socket use, and preserves the original ready/lifetime deadlines. Expiry sends no marker and grants no fresh window. TLS version, certificate behavior, purpose-token verification and ready acknowledgment are unchanged.

For a future separately reviewed controller, construct the static attachment inputs before process release when possible; enter the prepared attachment only after the actual Running observation. Build `StartupHolderConnection` with that attachment's exact socket, stream and original startup budget. Calling `open()` performs the explicit release. Preparation is not authentication and cannot mark startup complete.

The new connection retains bounded stage timings and fixed error categories: preflight, stream release, TLS handshake/protocol, token receive/verification, post-authentication checks and ready send. It exposes no raw exception text, token, endpoint, certificate, response body or subprocess stderr. A small allowlist permits fixed deadline/protocol refusal codes. Callers receive a copy of the diagnostic; a failed connection remains consumed and cannot reopen.

## Verification and current boundary

[All 143 targeted checks pass](../evidence/aws-rebuild/writer-startup/startup-order-local-check.json), including real TLS under delayed preflight, changed-Pod/configuration refusal after child creation, deadline expiry, early socket use, one-use release, token-review expiry and exception redaction. All forty-nine retained holder inputs and the previously consumed controller stay unchanged. Fifty historical files, the latest nine operator files and 418 active-runtime inputs match their retained evidence.

The fix is an opt-in operator path, not a live deployment or a change to the consumed controller. [Full source verification of the ordering fix passes 4,611 Python / 49 Terraform / 28 container checks](../evidence/aws-rebuild/writer-startup/startup-order-source-verification.json), with 449 archived inputs matched. The original-attachment composition added afterward also passes [full verification: 4,616 Python / 49 Terraform / 28 container checks](../evidence/aws-rebuild/writer-startup/prepared-runner-composition-source-verification.json), with 450 source inputs matched and 148 targeted cases included. The current helper is Failed and the previous approval is consumed; its never-started contract cannot be reused. Any future controller must separately handle that actual state and receive a fresh reviewed live approval. No live retry, helper replacement, policy change or teardown is included here.

## Original attachment composition

`prepared_runner_connection` accepts the concrete prepared attachment only while its owned child is available and its original reader, client startup budget, socket and stream match the retained remote verifier/journals. It reruns the attachment's current-input checks before assigning a one-use connection claim. Constructing the connection sends no marker and authenticates nothing; only its explicit `open()` releases the stream. A second connection for the same attachment is refused even before the first open.

[The 148-case offline run](../evidence/aws-rebuild/writer-startup/prepared-runner-composition-local.json) includes an actual owned subprocess across the fixed binary attachment, pinned TLS and purpose-token verification, finishing with zero credential acquisitions. Substituted metadata/readers, an expired child and changed configuration refuse before marker release and clean up the owned child. This completes the local composition boundary; it does not supply a recovery plan or permission for the current Failed native helper. The consumed live controllers stay unchanged.
