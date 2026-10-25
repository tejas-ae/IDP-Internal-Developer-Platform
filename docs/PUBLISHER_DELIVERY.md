# Guarded original publisher delivery

The later [read-only connection factory and command](WRITER_CONNECTIONS.md) now select the retained static operator profile, construct real SDK clients and inspect existing AWS/GitHub prerequisites. They perform no delivery or activation. Authenticated Kubernetes access, complete orchestration and concrete installation review remain open.

October 24: `PublisherDelivery` implements trusted operator grant preparation, private repository-secret installation, exact workflow dispatch and conditional profile publication. These are internal methods, not a live command or activation approval. Local verification passes **2,676 unit cases**, including 27 new delivery cases, with 523 PostgreSQL integration cases excluded. Tests use actual private files, a fixture CLI subprocess and maintained SDK request serialization/signing; GitHub, S3, issuer and catalog responses are simulated. No real grant, secret/object, workflow dispatch or AWS write is performed.

## Retained identity and files

Trusted code supplies the existing `RetainedWriterSelection`, canonical `WriterOperatorCatalog`, reviewed source/TLS material, frozen original S3 client and a `PrivateGithubDelivery` configured with an independently reviewed absolute CLI path/SHA-256. The original current AWS writer action must be discovered before delivery file creation. Repository ID, owner ID and main-source commit are freshly checked through the fixed repository API paths. No uploaded journal, synthetic action, new catalog or alternate original selector is accepted.

The original six writer journals remain unchanged. Delivery uses a separate preallocated operator-owned `0700` directory:

```text
<original-project-root>/.local/cloud/writer-delivery/<original-binding-sha256>/
```

Only `delivery.lock` and `delivery.json` may exist there. They must be private regular single-link operator-owned `0600` files. A lifetime advisory lock serializes cooperating contexts; a nonblocking mutex serializes methods sharing one instance. The canonical path, directory inode and named/open lock identity are checked again. No parent or directory is created by the component.

Explicit initialization requires an empty reviewed directory. Reopening reads the same original record and scope; missing/foreign/unsafe/unknown history refuses. Partial initialization preserves the file that was saved. A saved grant is reused only while current and unexpired; there is no automatic fresh nonce, capability renewal, reset, copy, migration or deletion. Expired/terminal contexts refuse active use; their private files remain available for reviewed historical inspection.

`delivery.json` contains private bearer URLs and, once dispatched, the private profile payload. Keep it off GitHub, artifacts, screenshots and logs. It is a transport-publication record, not an authority source or replacement for original writer/controller journals.

## Deliberate operation order

1. `prepare_grant` signs the exact bootstrap GET with the maintained SDK and saves its original nonce, owner/bucket, expiry and reviewed TLS leaf/CA anchors privately. Signing is local but real credentials would create a real capability; this work signs only dummy fixtures. Current catalog/account/source checks bracket preparation. No signer credentials or CA private key enter the grant.
2. `install_secret` checks a complete bounded secret-name inventory and refuses an existing derived name. It saves intent before invoking the reviewed CLI. The grant is passed through stdin, never command arguments. The maintained CLI handles encryption. CLI success is an acknowledgement, not independent value readback; secret metadata cannot reveal its value. Inventory and set are not an atomic create-if-absent operation, so serialized administration and a fresh unpredictable nonce remain necessary.
3. `dispatch` requires a checked secret acknowledgement, saves intent and requests `return_run_details: true` for the fixed main-source holding workflow. Exact repository/run URLs and the returned positive run ID are validated; there is no latest-run guessing. [GitHub's dispatch response contract](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event). Source reads are not a branch lease; actual job/source identity must still be verified independently before publication.
4. `publish` requires the same open original operator, catalog, selection and binding, plus a checked dispatch. Original concrete readers/purpose verifier observe the running job/check run. The payload is constructed from that original controller/holder graph and matched mailbox scope. The existing fetcher validates the delivered structure later; the local tests run the emitted payload through that validator.
5. The SDK issues one exact owner-bound S3 `PutObject`, with JSON type, no-store caching, `AES256`, content length, SHA-256 checksum and `If-None-Match: *`. This condition checks current object existence; it is not permanent immutability or protection from another authorized writer/deleter. [S3 conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html). A per-call before-send hook verifies the exact regional object URL and prevents a second network PUT, even when a retry handler requests another attempt. It is removed afterward.

## Returned is different from checked

Each external operation first saves `dispatched` intent. Returned public identifiers/acknowledgements are then saved as `returned` **before** later freshness checks can fail. Only a valid reply and successful fresh guard permit `checked`. Following effects require checked prerequisites.

A regression exposed the need for that distinction: a malformed dispatch reply retained its run ID, and reopening could previously publish using that ID alone. Preserve the failed test and exact inputs. The corrected implementation blocks later publication from the returned-but-unchecked record, even after restart. A corresponding late-guard secret test blocks workflow dispatch while preserving the original acknowledgement.

Any existing operation slot refuses resend, regardless of state. Lost replies, checksum/URL mismatches, SDK refusal or late guard failure preserve original uncertainty. There is no automatic reconciliation, rollback, secret removal, object deletion, cancellation, credential reconstruction or accepted-work retry.

## Client and process boundaries

The S3 client must be original/frozen, regional SigV4 with virtual addressing, explicit empty proxies, verified TLS without key logging, connect/read timeouts no greater than five seconds and a single-attempt retry policy. These are checked before work and before each network send. SDK signatures/serialization are exercised locally with a fake HTTP session, not real S3 TLS or authorization. The caller must review actual principal identity, credential lifetime, bucket ownership/permissions/versioning, installed SDK hooks and exclusive client use before live activation.

The CLI path/content/file identity is checked before and after calls. Only existing home/GitHub-auth configuration/token selection is inherited; AWS/Terraform settings, HTTP tracing and ambient proxy/endpoint overrides are omitted. Output is captured and never emitted raw, with sixty-second process timeout and output-size checks after capture. Those are post-capture checks, not streaming memory limits. The local CLI fixture verifies stdin/argument/environment handling; it does not test actual GitHub encryption, authentication, redirects or internal HTTP retry behavior. Review the selected real CLI/configuration before live use. This component performs no application-level resend and does not claim global exactly-once delivery.

Local locks do not exclude another administrator or malicious same-user code, and metadata snapshots do not lease remote resources. DNS, providers and already accepted external work can outlive observed deadlines. Stopping the local context releases only its own lock and preserves every original file.

## Verification and remaining integration

The initial test run is interrupted after seven passes because its forced-retry fixture keeps requesting retries even after a refusal. Preserve that interrupted report/input archive; correct the fixture to request one retry, which the before-send guard blocks. Eighteen cases then pass. A new restart regression exposes the returned-versus-checked defect; preserve its failing report/archive and correct state admission. Final focused checks pass 27, including simulated secret/dispatch/S3 uncertainty, source/repository drift, unsafe clients/files, actual CLI stdin, lost-save preservation and compatibility with the existing profile fetcher. [Local receipt](../evidence/service-deletions/writer-delivery-check.json). Counts overlap the full unit suite.

Runnable live orchestration, real client/tool/account selection, EKS holder packaging/attachment, current service-specific activation and concrete capability/secret/object scope review remain unfinished. Real hosted/S3 connectivity, permission denial, accepted-work reconciliation, native handoff and ordered removal/recovery are unverified. Previous one-time approvals are consumed. Final owner screenshots/video remain deferred, with an explicit reminder when ready; final shared teardown requires fresh explicit owner approval.

The [actual retained catalog refresh](../evidence/service-deletions/writer-delivery-retained-check.json), at committed delivery source `420ad914d7d8e0aeabeb63b8922041a4eaed329a`, returns expected exit two: generation two remains present, with zero deletion executions/actions and `deletion_request_required`. The original inspection runs read-only; no delivery record, real grant or action is created. This refresh does not repeat the earlier 26-table digest comparison or observe current AWS health/credits.

## Exact-source hosted verification

[Run #97](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40148108167) checks source `420ad914d7d8e0aeabeb63b8922041a4eaed329a`: **3,199 Python cases**, including 27 new delivery cases and 523 disposable PostgreSQL cases, plus **49 Terraform mock cases and six application-container checks**. All reported check-job steps succeed; publishing identity is skipped. The original artifact digest, all 359 archived files against the source Git tree, every Terraform/image input and nine local source hashes verify in the [source/report receipt](../evidence/service-deletions/writer-delivery-source-run.json). The actual retained prerequisite refresh is linked separately and its command/module hashes match this source. Local/hosted counts overlap. Actual GitHub encryption/authentication, live S3 access and runnable orchestration remain unverified; later evidence-only commits change no runtime.
