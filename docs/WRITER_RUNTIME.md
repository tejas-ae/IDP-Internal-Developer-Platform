# Run the original writer holders

The holder command and bounded operator listener are implemented and tested with real local TLS. They are not installed in GitHub Actions or EKS. External identity, issuer, catalog and cloud responses in these tests are simulated. Actual operator bootstrap, private connectivity, reviewed profiles and live denial checks remain required.

The [dedicated stream transport](HOLDER_STREAM_ROUTE.md) now carries the unchanged pinned TLS runtime through actual binary pipes and local socket pairs. Explicit `--stdio` mode prepares an operator-initiated Kubernetes attachment path; no remote attachment, operator bootstrap installation or publisher step relay has run. The original direct transport remains available. This is transport preparation, not current connectivity or effective permission proof.

The canonical catalog and original journals remain on the operator's Mac. Both the dedicated GitHub job and selected EKS Pod need an approved connection to the original operator. A reviewed stream path can be initiated from the Mac through the existing Kubernetes API; direct transport still requires a reachable private endpoint. Do not expose the database, copy original histories to a replacement operator or substitute a public listener. Select and review the concrete transport before distributing profiles or creating credentials.

## Connection and command flow

1. Trusted operator code constructs the original policy controllers, canonical catalog guard, current holding readers, token verifier, remote acquisition coordinator and observation journal. Uploaded JSON cannot construct or replace these authorities.
2. `OperatorHolderListener` binds one explicit private/loopback IP and unprivileged port. It accepts each selected kind once, with a bounded accept wait. It supplies no wildcard/DNS/public/link-local/multicast address, reconnect loop or firewall configuration.
3. The holder runs `scripts/writer_holder.py` with the reviewed private canonical profile and CA PEM. TLS 1.3, hostname, leaf fingerprint and the separate `idp-holder-runtime/1` protocol must match before requesting a purpose token. Earlier one-shot clients remain separate.
4. The operator authenticates readiness and each explicit command. Acquisition still requires authenticated durable begin acknowledgement before issuer I/O and authenticated result admission. Observations still use the existing authenticated original journal.
5. Actual old/later credential objects stay in the holder across commands. Existing maintained collectors issue them. The trusted operator selects barriers and commands in the established order; the connection never installs a policy.
6. After original paired persistence/readback, the operator sends the matching completion. The holder checks its actual intent/session and acknowledges the exact completion bytes and sequence. The operator rechecks current scope afterwards. Lost acknowledgement stops continuation while preserving original historical results.
7. An explicit finish handshake closes the connection. Finish only after the intended bounded work. Process exit loses held credentials; restarting cannot reconstruct them from fingerprints.

The default connection lifetime is fifteen minutes, with a thirty-minute maximum. Idle time supplies no authority. Every operation uses the shorter of the remaining connection lifetime and the existing decreasing thirty-second wall/monotonic budget, with bounded frames and the credential-lifetime reserve. Fresh purpose tokens do not refresh AWS credentials. No automatic reconnect/retry, metadata adoption, arbitrary remote program or credential export is accepted. Socket timeouts cannot cancel already accepted external work.

The trusted caller selects the expected kind before accepting a socket; the listener does not autodetect or reroute arriving identities. Use separate reviewed ports for publisher and runner, or explicitly sequence their connections. An unexpected identity fails closed. Bind both selections to the same original coordinator and journal, keeping both holders alive through the required comparisons.

## Holder inputs

Use `--check` for validation without connections, tokens or AWS calls:

```text
.venv/bin/python scripts/writer_holder.py --profile <private-original-profile.json> --ca <reviewed-ca.pem> --check
```

Remove `--check` only after reviewing the original current action, approved route, issuer scope and concrete job/Pod selections. No real profile or credential is committed.

| Profile field | Required selection |
| --- | --- |
| `schema` | Integer `1` |
| `binding` | Exact original AWS `writers_fenced` action, generation, plan and workflow/run identifiers |
| `holder_selection_sha256` | Original combined publisher/runner selection from the verifier |
| `kind` | `publisher` or `runner` |
| `account`, `role` | Original account and exact service role name/ARN/RoleId |
| `context` | Publisher source/run/attempt, or runner issuer/namespace/SA UID/Pod name/Pod UID |
| `check_run_id` | Publisher's actual check-run ID; `null` for runner; job ID is different |
| `endpoint` | Explicit IP, port, certificate hostname and exact leaf SHA-256 |
| `lifetime_seconds` | Integer from 1 through 1800 |
| Optional `userspace_proxy` | Explicit local SOCKS5 address/port for the reviewed private overlay route; absent/`null` keeps direct transport |

Reject extra fields, noncanonical/duplicate-key JSON, unsafe files and oversized input. The profile must be a regular single-link file owned by the current user/root, mode 0400/0440/0600, stable while read. Symlinks/hard links refuse. A regular read-only mount is possible; do not point this command at a projected symlink. The separate purpose-token provider still supports kubelet rotation through its own directory.

Distribute the CA together with the reviewed hostname and leaf pin. Keep the private key on the operator. Structural validation is not authentication, cloud readback or deletion permission.

## Remaining installation review

The owner chooses to continue without Tailscale. Keep the [earlier private-route proposal](PRIVATE_HOLDER_ROUTE.md) optional and historical; account/client setup is no longer a prerequisite. No replacement VPN, access policy or cloud holder is installed. Continue with the [fixed publisher request seam](ECR_WRITE_PROBES.md); live command handoff and reachability remain open.

Review one manual main-source holding workflow, its immutable source, exact run/job/check-run and running holding step. Review one restricted digest-pinned Pod, original namespace/SA identity, current admission, Pod Identity association and separate ten-minute purpose-token projection. Required TokenReview/named read access must be least privilege. Do not substitute the normal image-publishing workflow.

Actual operator construction must use the canonical catalog and original child journals. Do not fabricate a current deletion action, recreate existing histories, promote a synthetic binding or treat metadata as a controller/session. Earlier diagnostic/maintenance approvals are consumed. Prepare the concrete endpoint, profiles, access diff and rollback record before necessary installation approval.

After installation: collect old holders, run valid-request probes across ordered barriers, reconcile accepted remote work, then complete continuous native handoff and ordered service removal/recovery/independent absence. These commands currently support acquisition and identity observation only. They do not implement or prove those later checks. Historical transport, independent-observation, denial and after-barrier issuance-proof flags stay false. Completion acknowledgement is not a lease or independent storage/cloud proof.

Screenshots and the actual video remain deferred until implementation is ready; give a fresh explicit capture reminder then. VoiceOver stays pending by owner choice. Final shared teardown requires separate explicit approval and remains unapproved.

## Publisher mailbox adapter

The [publisher mailbox contract](PUBLISHER_MAILBOX.md) adds `--mailbox <private-file>` as an alternative to `--stdio`, preserving inner TLS and the original hosted job checks. Four exact mutable S3 objects carry ordered encrypted bytes/acknowledgements through short-lived bearer URLs. Dummy SDK signing and real local TLS pass with simulated S3/issuer/catalog responses; real URL issuance, workflow delivery, effective permissions and connectivity have not run. Check mode performs no network or credential collection. The original operator bootstrap and live command integration remain unfinished.

The [original operator assembly](ORIGINAL_WRITER_STARTUP.md) now constructs the controller/context/verifier/journal graph under one original local lock. It does not start this listener or a transport. Trusted orchestration must supply the reviewed live clients/selections and finish owned transports before releasing the assembly lock. Reopening retains original dispatches and reconstructs no credentials; real operator invocation remains unfinished.

The [private publisher fetcher/manual workflow](PUBLISHER_PROFILE_HANDOFF.md#implemented-fetcher-and-manual-workflow) now checks a pre-dispatch grant, observed job/check run, TLS anchors and bounded payload before this holder starts. It shares the original job metadata validator and narrows the local mailbox deadline to profile expiry. The manual workflow source is published without dispatch; original operator grant/publication/secret delivery and actual hosted connectivity remain unfinished.


## Publisher write-command extension

The [fixed publisher handoff](PUBLISHER_PROBE_HANDOFF.md) adds four deliberate commands over the existing authenticated connection. It retains actual sessions and large request bodies in the job, with original command/request records on the operator. Publisher capacity is 64 commands; runner capacity remains 16. The four-object mailbox permits 512 bounded blocks per direction without changing its deadline, request ceiling or capabilities. Simulated-service checks and the earlier runner-source compatibility check do not establish live startup or permission denial.
