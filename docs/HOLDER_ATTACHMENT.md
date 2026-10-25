# Attach the selected Kubernetes holder

The later [startup preparation](HOLDER_POD_STARTUP.md) orders the actual Pod identity and private configuration before operator opening. It preserves this reader's Running requirement; no admission exception or Pod installation is performed.

`writer_attach.py` connects trusted operator code to one owned `kubectl attach` process and the existing binary stream adapter. Actual local subprocess/pipe tests pass with simulated catalog/Kubernetes responses. No EKS holder, tool installation, permission or cloud request is performed by those tests. Operator bootstrap and publisher connectivity remain unfinished.

## Before a process can start

Use `PodStdioHoldingReader` in the original `WriterHoldingContexts` when constructing the coordinator/verifier. It extends the existing reader; it does not replace its original action, ownership, namespace/SA/Pod UID, definition digest, restricted container, immutable image and zero-restart checks. Its additional contract requires:

- A single container named `holder`, with command `/opt/idp/.venv/bin/python /opt/idp/scripts/writer_holder.py` and exactly the profile/CA/stdio arguments in source. No shell, lifecycle hook, imported environment or environment field reference is accepted.
- Explicit `stdin: true`, `stdinOnce: true`, `tty: false`; the inherited `restartPolicy: Never` remains required.
- A read-only `holder-purpose` projection at `/var/run/secrets/idp-writer-holder`, token path `token`, 600-second requested expiry, mode `0440` and audience `urn:idp:writer-holder:<original-binding-sha256>`.
- Two separate read-only `holder-config` file mounts: `/var/run/secrets/idp-writer-config/profile.json` with `subPath: profile.json`, and the adjacent `ca.pem` with `subPath: ca.pem`. Mounts cannot shadow these files or the purpose token; host-path volumes refuse. The definition pin still requires review of every other volume/environment/resource field, including the separate EKS Pod Identity projection.

This is a post-admission readback contract. It does not install an admission policy, validate the private profile contents through the API or prove that the selected process stays alive. The holder CLI separately validates its private profile, TLS endpoint and current purpose identity. Actual Secret/projection packaging, image build and installation still need a concrete review.

The profile reader rejects symlinks. A whole Secret directory projection is therefore incompatible with that reader; use the explicit file binds and verify the opened files are regular, single-link, owner/root-owned and mode `0400`/`0440`/`0600`, with deliberate non-root read access. Configuration stays fixed for this original holder; [Secret `subPath` mounts do not receive automatic updates](https://kubernetes.io/docs/concepts/configuration/secret/#using-secrets-as-files-from-a-pod). Keep the purpose token on its directory projection so it can rotate. Local tests verify the requested mount contract and private-file reader separately; they do not prove actual kubelet mount behavior. A local regression preserves the earlier directory-mount incompatibility before this correction.

## Reviewed operator files

`KubectlHolderAttachment` requires the concrete reader, absolute resolved paths and independently reviewed SHA-256 values for `kubectl`, `aws` and a dedicated JSON kubeconfig. It checks ownership, permissions, link count, file identity and content before launch, after Pod re-read and at normal completion. No digest is learned from an uploaded profile. The config must be owner-only `0600`; executables must be owned by root/current operator, executable and unwritable by group/others.

The JSON config contains exactly one `idp-development` cluster, one `idp-aws` context and one `idp-operator` user. Its HTTPS server must match the trusted reader's client origin, with embedded parseable CA data. The only exec plugin is the pinned absolute AWS path, these exact arguments, `interactiveMode: Never`, `provideClusterInfo: false` and API version `client.authentication.k8s.io/v1beta1`:

```text
--region us-east-1 eks get-token --cluster-name idp-development --output json
```

No alternate context, proxy, TLS-skip setting, plugin environment, role switch or additional arguments are accepted. This does not convert or overwrite the retained kubeconfig. Bootstrap must prepare the separate JSON file privately from freshly reviewed cluster CA/endpoint and original operator credentials. Hashing a launcher does not verify all installed libraries or credential-provider configuration; review the original tool installation and existing AWS credential chain too. These checks assume the operator account itself is trusted, and do not provide an atomic executable-open guarantee against a malicious same-user process.

## Owned lifetime and TLS handoff

The fixed invocation selects the original namespace/Pod and `holder` container, uses quiet binary stdin without a TTY, one-second wait for a running Pod, and a request timeout bounded by the selected lifetime. [Kubernetes 1.36 documents these attachment flags](https://v1-36.docs.kubernetes.io/docs/reference/kubectl/generated/kubectl_attach/). No shell, exec command, selector, arbitrary flag or default context is used.

Only the original AWS authentication environment is inherited: home, profile/config/credentials-file selection or existing access/session variables. A fixed PATH, single AWS attempt, disabled pager/prompt and disabled kubectl preferences are supplied. Ambient proxies, AWS endpoint/CA/role overrides, Kubernetes settings, TLS key logging and unrelated environment values are omitted. Credential bytes and child stderr are never returned or retained by the adapter.

1. Validate the original action, reviewed files and complete selected Pod context.
2. Start exactly one child with exclusive binary pipes and closed inherited descriptors. No start retry is provided.
3. Re-read the original Pod/context and file pins before sending the startup marker. Name-based attach has no UID precondition; this readback reduces the race but does not make attachment atomic.
4. Enter `StdioSocket` and give its local `connection` to `OperatorHolderConnection(remote, journal, "runner", connection, original_server_context, seconds=...)`. The trusted caller must use the same reader object in `remote.verifier.contexts.runner` and retain the canonical controllers/journals. The adapter does not construct or restore those objects.
5. Open the unchanged pinned TLS runtime, explicitly acquire/observe selected slots and call `finish()`. Purpose verification still checks the exact original Pod/SA UID before any credential-collection command. A substituted Pod cannot gain authority from a successful attachment.
6. On normal close, drain the stream, close owned stdin and require a zero child exit plus unchanged original action/file pins. A completed holder may have exited; do not require its Pod to remain Running after `finish()`.

A watchdog and stream deadline bound the selected lifetime to at most 30 minutes. Stderr is drained and discarded, with a 64 KiB ceiling; only its byte count remains in memory. Failure, overflow, expiry, changed readback or uncertain exit cannot be reported as success. Cleanup closes only the adapter's pipes and stops/waits for its own child, escalating to killing that child after a bounded wait. It does not delete a Pod, cancel already accepted AWS work, stop unrelated processes, retry attachment or reconstruct credentials. Preserve original durable dispatches for reconciliation.

## Installation remains separate

Inspect effective permission for the exact named Pod and attach subresource before proposing a change. [Kubernetes documents resource/subresource and named-resource RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/#referring-to-resources); inspect the actual installed client's transport verbs before selecting the minimum grant. Local tests do not establish effective authorization or reachability.

No public listener, VPN, self-hosted runner, IAM/RBAC grant or shared resource change is installed here. The current publisher reader deliberately still accepts only the selected `ubuntu-24.04` hosted job. An isolated self-hosted publisher would need an explicit workflow/identity contract review and a step relay; attachment to a runner's main process does not supply that relay. Do not silently broaden the accepted labels.

Next: construct the actual original operator/bootstrap and prepare exact image/profile/access changes, resolve the publisher connection, then review installation and live command scope. Fixed ECR handoff, effective denial, accepted-work reconciliation, native handoff and ordered service removal remain separate work. Final screenshots/video stay deferred; final shared teardown requires fresh explicit owner approval.

The [operator prerequisite check](WRITER_OPERATOR.md) now discovers the canonical catalog boundary. The retained original service still has no deletion execution/reserved action; the check refuses to invent one. It supplies no installed holder or complete controller/journal bootstrap.

## Verification

Local checks pass 2,482 unit cases, including 55 attachment cases, with 518 PostgreSQL integration cases excluded. The original failures and corrections are retained in the [attachment receipt](../evidence/service-deletions/holder-attach-check.json) and [profile-mount correction](../evidence/service-deletions/holder-attach-mount-check.json).

[Hosted run 40060134220](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40060134220) checks corrected source `7ac2263b42d9665680b10ba3110aa4277aa1c454`: 3,000 Python cases including disposable PostgreSQL integration, 49 Terraform mock cases and six application-container checks. Original artifact/report digests and the complete 344-input archive are [verified](../evidence/service-deletions/holder-attach-source-run.json). Earlier source run 40059886599 was superseded/cancelled, with no full-pass claim. Counts overlap; actual EKS/kubelet/permission behavior remains unverified.

A subsequent [publisher mailbox component](PUBLISHER_MAILBOX.md) preserves the GitHub-hosted identity contract using outbound S3 HTTPS instead of a runner attachment or another VPN. Its local checks use dummy signing and simulated S3; no live route, capability or installation is created. Original bootstrap and concrete workflow/profile delivery still remain open.
