# Publisher TLS through a private S3 mailbox

October 24: the byte transport, offline AWS SDK signer and holder `--mailbox` entry point are implemented. Local checks pass **2,560 unit cases**, with 523 PostgreSQL cases excluded. A focused 104-case subset includes 42 new mailbox cases. Actual sockets and inner TLS run against simulated S3, identity, catalog and issuer responses; signing uses dummy credentials. No real presigned URLs, S3 requests, access changes or holder installation have been made.

## Why this route

The original publisher contract requires the selected `ubuntu-24.04` **GitHub-hosted** job. Preserve that restriction. The catalog and original child journals stay on the Mac, and the owner chooses to continue without Tailscale. Attaching a runner container's main process does not connect an Actions step's captured output.

This proposal uses outbound HTTPS from both endpoints to four exact objects in the existing reviewed state bucket. There is no new bucket, public Mac listener, VPN or self-hosted runner. Existing effective permissions still need inspection; this implementation grants none.

```mermaid
flowchart LR
    O[Original operator and journals on Mac] <-->|Unchanged pinned TLS| A[Local mailbox socket]
    A <-->|Presigned HTTPS GET and PUT| S[Four private S3 objects]
    S <-->|Presigned HTTPS GET and PUT| B[Hosted job mailbox socket]
    B <-->|Unchanged pinned TLS| H[Original publisher holder]
```

The arrows describe an encrypted byte path, not TLS termination at S3. Only the original operator and holder terminate the inner TLS session. The adapter itself can forward arbitrary bytes: trusted bootstrap must attach it exclusively to the unchanged pinned runtime.

## What is signed

Trusted original bootstrap calls `prepare_mailboxes` with a current original AWS `writers_fenced` binding, canonical guard, reviewed account/bucket and already frozen original operator S3 client. It rechecks the guard around SDK signing. The client must use the explicit regional endpoint, SigV4 and virtual bucket addressing; refreshable credential objects refuse. The caller must independently establish original identity, credential expiry and effective bucket scope. A frozen object does not prove those facts.

A fresh stream UUID and original binding hash select this prefix:

```text
holder-mailbox/<original-binding-sha256>/<stream-uuid>/publisher/
```

There are four keys: `operator-data`, `operator-ack`, `holder-data`, `holder-ack`. The SDK prepares GET and PUT capabilities for each, eight total. Each side receives only its own two PUT URLs and the peer's two GET URLs. All require the exact bucket owner; PUT also signs fixed content length/type, no-store caching and `AES256` encryption. Region is fixed to `us-east-1`. Profiles are canonical JSON, at most 32 KiB, private regular single-link files owned by root/current user with mode `0400` or `0600`.

These URLs are **reusable bearer capabilities until expiry**, not one-time tokens. PUT overwrites the selected key. They are neither append-only records nor the original journals. Anyone obtaining a URL may use that capability within its effective window. Keep manifests out of commits, screenshots, workflow outputs, artifacts and logs. The code rejects enabled sensitive HTTP/signing diagnostic loggers and returns redacted failures; the trusted process must also protect its files, memory, event hooks and surrounding logs. [AWS explains presigned URL authority and expiry](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html).

The profile binds the original action and fresh stream before dispatch identity is known. It does **not** predeclare a valid job selection: unchanged inner TLS, purpose verification and original controller admission must still bind the exact selected job/check run and holder set. There is no CLI that issues real URLs, no workflow dispatch/profile-secret handoff and no completed operator bootstrap in this increment.

## Byte ordering and bounds

Each direction uses stop-and-wait delivery. A fixed-size frame carries sequence, route hash, kind, payload length and digest. The receiver delivers a complete data block to its local socket before acknowledging that exact frame. Only its matching acknowledgement permits the sender to overwrite its data object. Identical immediately previous frames may be observed again; changed, skipped or unrelated frames refuse. EOF is acknowledged separately. These routing hashes and checksums provide framing, **not authentication or lifecycle evidence**.

| Bound | Current implementation |
| --- | --- |
| Capability window | 30–900 seconds, no refresh |
| Selected socket lifetime | 1–900 seconds, shortened by URL expiry |
| Payload block | At most 64 KiB; bounded one pending block each way |
| Per-direction transfer | At most 127 data blocks plus EOF, under 8 MiB |
| HTTP requests | At most 20,000 per endpoint, including polling |
| Poll interval | 200 ms when idle; 10 ms after progress |
| HTTP handling | No proxies, redirects or automatic failed-request retries; strict response size/type/encryption |

Outer HTTPS validates the S3 endpoint using bundled CA roots. Inner TLS retains the original CA, hostname, leaf fingerprint, TLS 1.3 and protocol checks. Tests reject a wrong inner pin before purpose-token or credential collection and preserve the actual retained session object across acquisition/observation. Local proxy/key-log settings do not become transport configuration.

Ordinary missing-object 404 responses mean poll again. Access denied, delete markers, truncated/oversized bodies, wrong acknowledgement, expired URLs, clock rollback, uncertain PUT response or resource limit stop the route. A missing object can return **403 instead of 404** without applicable `s3:ListBucket` permission; do not broaden permissions automatically or misread that refusal as an empty queue. [GetObject behavior](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html).

Normal close drains both directions and requires acknowledged EOF. Failure preserves original dispatched work for reconciliation, without reconnecting, reconstructing credentials or retrying an uncertain write. Time checks and HTTP timeouts are bounded observations, not a guarantee of hard cancellation: OS DNS or a blocking trusted callback can outlive them. An unresolved relay thread refuses completion; stopping transport cannot cancel AWS work already accepted.

## Cost, retention and live review

The mock tests establish no actual S3 authorization, signature acceptance, network reachability, response behavior, performance or cost. Before any live use, inspect current bucket ownership, region, public-access controls, encryption, versioning/retention and exact existing operator permissions. Confirm the current original action, credential lifetime and private manifest delivery to the selected workflow. Temporary AWS credentials can invalidate a URL earlier than its requested lifetime. Review a concrete workflow, image/profile and operator diff before activation.

S3 requests and stored versions may consume credits. Both endpoints together allow up to 40,000 requests per window; polling is not free. Polling can reread an entire fixed frame, so the under-8-MiB payload bound is not a wire-bandwidth bound. At the combined request ceiling, 40,000 frame bodies of 65,625 bytes would be about 2.6 GB before HTTP/TLS overhead; this is a calculated ceiling, not measured usage. Review request, version-storage and network-transfer costs before live use. In a versioned bucket, overwrites can retain older ciphertext and acknowledgement versions: at the full frame ceiling, up to about 33.6 MB of object-body versions per window, plus metadata. This code performs no object/version deletion or lifecycle-policy change. It changes no CloudWatch setting. A later retention/cleanup proposal needs explicit scope; do not delete the state prefix or original journals.

## Entry point and remaining work

```text
.venv/bin/python scripts/writer_holder.py --profile <private-original-profile.json> --ca <reviewed-ca.pem> --mailbox <private-mailbox.json> --check
```

`--check` parses and validates privately without sockets, HTTP, tokens, credential collection or AWS calls. `--mailbox` and `--stdio` are mutually exclusive. Mailbox mode is publisher-only, uses a loopback profile address, permits no userspace proxy and retains the original hostname/certificate pin. A real run consumes the already prepared capability file and outputs only the existing bounded result JSON.

The original service still lacks a deletion execution/action; [operator readiness](WRITER_OPERATOR.md) refuses to invent one. Next work is original controller/journal bootstrap, exact workflow/private-profile delivery and service-specific activation review. Then verify the actual EKS attachment and publisher route, fixed ECR command handoff, valid-request denial, accepted-work reconciliation and continuous native handoff before ordered service removal/recovery. This transport is not permission or removal proof.

[Local verification receipt](../evidence/service-deletions/writer-mailbox-check.json) preserves the earlier failures: unrealistic HTTP fixtures, a blocked large-send fixture and a genuine temporary-backpressure bug. Corrected send/receive handling preserves pending bytes and closes owned sockets if thread startup fails. Original diagnostic/input digests remain recorded. Local and focused counts overlap.

Final owner screenshots/video remain deferred; provide a fresh explicit capture reminder when the implementation is ready. Final shared teardown still requires explicit owner approval.

## Exact-source hosted verification

[Run #94](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40108794385) checks source `ce728fdfa8814ef2630e94f10c5e8da8366aa092`: **3,083 Python cases**, including the 42 mailbox cases and 523 disposable PostgreSQL cases, plus **49 Terraform mock cases and six application-container checks**. All check-job steps pass; the publishing-identity job is skipped. The original report archive matches GitHub's published digest, all Terraform/image inputs match the complete 351-file source archive, and all six local-receipt source hashes agree. [Receipt and report identities](../evidence/service-deletions/writer-mailbox-source-run.json). Counts overlap local tests. This verifies the component with simulated S3/external services and dummy signing; it does not establish real capabilities, workflow delivery, S3 access or live publisher connectivity. Later evidence-only commits change no runtime.
