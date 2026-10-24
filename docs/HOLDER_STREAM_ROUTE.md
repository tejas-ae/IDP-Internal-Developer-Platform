# Holder TLS over dedicated streams

October 23: a local binary-pipe adapter and explicit holder `--stdio` mode are implemented. Real pipe/socket/TLS tests retain the original holder objects and reject a wrong certificate before purpose-token or credential collection. Issuer, catalog and cloud responses are simulated. No Kubernetes attachment, runner registration, access grant, cloud installation or live permission probe has run.

The subsequent [selected-holder attachment component](HOLDER_ATTACHMENT.md) adds stricter Pod/process/projection readback and one bounded owned `kubectl` child. Actual child/pipe tests use a simulated attachment executable and Kubernetes responses; no live EKS attachment has run. This extends the integration seam without completing original operator bootstrap or publisher connectivity.

This prepares an EKS connection without another network provider or an inbound Mac port. It does not complete publisher connectivity, live bootstrap or ECR command handoff. The earlier Tailscale proposal remains optional history.

## Connection shape

```mermaid
flowchart LR
    O[Original operator TLS server] <-->|Local socket pair| A[Operator stream adapter]
    A <-->|Child process pipes| K[kubectl attach]
    K <-->|Existing Kubernetes API connection| P[Selected holder container stdin/stdout]
    P <-->|Binary pipes| B[Holder stream adapter]
    B <-->|Local socket pair| H[Existing holder TLS client]
```

TLS terminates only at the original operator and holder. The adapter neither decrypts messages nor supplies identity. TLS 1.3, the original CA, hostname, leaf fingerprint, protocol, fresh purpose tokens, original action admission and retained session checks remain in the existing runtime. Stream framing or Kubernetes attachment alone grants no AWS authority.

`StdioSocket` starts no process and installs no route. Trusted operator code must first construct the original controllers and select the exact original holder. It may then supply the exclusive stdout/stdin pipes of a separately reviewed attachment process to `StdioSocket(..., side="operator")`, passing its `connection` to `OperatorHolderConnection`. This is an internal integration seam, not a new operator CLI or a substitute for its catalog guard and journals.

The holder entry point supports:

```text
.venv/bin/python scripts/writer_holder.py --profile <private-original-profile.json> --ca <reviewed-ca.pem> --stdio --check
```

`--check` validates without reading streams, obtaining tokens or connecting. Without `--check`, `--stdio` consumes dedicated binary stdin/stdout and requires the profile endpoint address to be exactly `127.0.0.1`, with no userspace proxy. The endpoint hostname and certificate pin still identify the original operator; its address/port do not select a remote socket in this mode. Direct TCP and the historical explicit proxy path retain their existing behavior.

All result JSON goes to stderr in `--stdio` mode, including check results. Stdout is reserved for TLS bytes. No shell prompt, TTY, status output or mixed logs can share that channel.

## Bounds and stop behavior

- One startup marker is sent by the operator; the holder waits for its complete exact bytes before beginning TLS. This prevents losing ClientHello bytes before attachment. The marker is framing, not authentication.
- Startup wait is at most 120 seconds, default 60. Total stream lifetime is at most 30 minutes, default 15. The existing runtime retains its shorter connection/action deadlines and credential reserve.
- Each direction has a 64 KiB queue and a 16 MiB total limit. Partial reads/writes and backpressure are handled without an unbounded buffer.
- Only dedicated non-terminal FIFO descriptors are accepted. Their identities are checked again after duplication. Replaced descriptors, regular files and socket descriptors refuse before framing writes. Caller blocking flags are restored and caller descriptors remain open.
- EOF, size/lifetime limits or I/O uncertainty stop the stream. No reconnect, retry, takeover or credential reconstruction is provided. A normal close must drain pending output; inability to drain refuses success.

The caller owns the external process and original pipe ends. On failure it must preserve original results, close its owned streams and stop only its selected child process. Duplicating/closing a descriptor alone does not close every writer to a pipe; an open external writer can defer EOF until the runtime deadline. A timeout cannot cancel external work already accepted.

## EKS installation review still required

The [Kubernetes attachment interface](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_attach/) provides stdin/stdout access to a running container. A proposed invocation must select the exact kubeconfig/context, namespace, Pod and container, with stdin and quiet output and without a TTY. Preserve the existing endpoint/certificate validation; use no impersonation or insecure TLS flags.

Before live use, review the actual Pod UID/SA UID, digest-pinned image, single restricted container, main-process command, `stdin: true`, `stdinOnce: true`, `tty: false`, restart policy and original purpose-token projection. Ordinary attachment chooses a name rather than a UID precondition; independent context readback and the existing exact Pod-bound token verification remain necessary. `PodStdioHoldingReader` now extends the original reader with those attach-specific checks; it is post-admission readback, not an installed admission policy. Prepare the actual image/profile/access diff before installation.

Inspect current named Pod/attach permissions before proposing a grant. Review the exact transport method required by the installed client; do not add wildcard exec/attach or cluster-wide access. A test of local pipes is not a test of effective Kubernetes permission or remote reachability.

Keep the original catalog, child journals and CA private key on the Mac. No database exposure, journal copy, public listener, host networking, privileged container or new load balancer is required by this design. Binary TLS output may be retained by container logging; preserve its bounded encrypted classification and do not treat it as application evidence. This work changes no logging configuration or retention.

## Publisher path remains separate

A self-hosted runner under the operator's Mac account could expose its private journals to job code. No such runner is registered. GitHub recommends [ephemeral self-hosted runners](https://docs.github.com/en/actions/reference/runners/self-hosted-runners#ephemeral-runners-for-autoscaling) and documents [workflow trust boundaries](https://docs.github.com/en/actions/reference/security/secure-use).

An isolated runner requires its own immutable image, exact main-source workflow, job/check-run identity, credential scope and access review. Attaching a runner Pod's main process does not automatically reach a shell step whose stdout is captured by the Actions runner. A dedicated local socket relay for that case is not implemented here. A passing publisher fixture over a pipe proves runtime compatibility, not GitHub-hosted or self-hosted network connectivity.

Next: construct the actual original operator bootstrap using the stricter reader/attachment and separately complete the publisher connection, then prepare exact profiles and access changes for installation review. Fixed ECR commands, accepted-work reconciliation, continuous native handoff and real ordered removal/absence remain open. Earlier one-time approvals are consumed; this source addition performs no installation or teardown.

Final owner screenshots/video remain deferred, with a fresh explicit capture reminder when ready. Final shared teardown still requires explicit approval.

## Verification

For the focused local checks, run `.venv/bin/python -m pytest -q tests/test_writer_stdio.py tests/test_writer_runtime.py tests/test_writer_holder.py tests/test_writer_route.py`. The 117-case subset includes 28 new stream cases. The full local unit suite passes 2,427, with 518 PostgreSQL integration cases excluded.

[Hosted run 40057792771](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40057792771) checks source `b6e59fb1b304913707912cea7d67f3cee5acb9c6` and passes 2,945 Python cases, 49 Terraform mock cases and six application-container checks. [Original receipt and report digests](../evidence/service-deletions/writer-stdio-source-run.json) distinguish these checks from actual holder installation and cloud permission proof. These groups overlap and cannot be added as independent executions.

## Hosted publisher transport follow-up

The [S3 mailbox proposal](PUBLISHER_MAILBOX.md) now supplies a separate byte adapter for the original hosted job. It carries unchanged inner TLS through four mutable private objects using narrowly presigned GET/PUT URLs; it does not use a self-hosted runner or runner-main-process attachment. Local sockets/TLS and dummy SDK signing pass against simulated S3 responses. Real capabilities, workflow/private-profile handoff, effective S3 access and actual connectivity remain unverified; the earlier publisher-connection statements above describe the previous checkpoint.
