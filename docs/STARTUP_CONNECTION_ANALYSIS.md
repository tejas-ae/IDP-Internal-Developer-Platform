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

The fix is an opt-in operator path, not a live deployment or a change to the consumed controller. Full source verification remains pending. The current helper is Failed and the previous approval is consumed; its never-started contract cannot be reused. Any future controller must separately handle that actual state and receive a fresh reviewed live approval. No live retry, helper replacement, policy change or teardown is included here.
