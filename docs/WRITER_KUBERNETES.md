# Authenticate the original Kubernetes client

`OriginalKubernetesClient` is a real HTTPX client for the existing Pod/deployment readers and holder TokenReview verifier. The separate check command authenticates the operator and asks whether that identity may create TokenReviews. It installs no workload, permission, endpoint, role or holder. A successful access review is a dated authorization observation, not proof that a holder token is valid.

## Original identity and trust

`OriginalAwsReads` shares the existing fixed regional AWS reads without requiring GitHub. Startup checks the actual STS caller against the retained static IAM-user profile and describes the original `idp-development` cluster. The reviewed private kubeconfig must exactly match that cluster's endpoint/CA, original context, local user alias and known exec configuration. Duplicate YAML keys and alternative proxy/impersonation/insecure configuration refuse. The kubeconfig is read, never executed or rewritten.

The TLS context trusts only that CA data, verifies the hostname and requires TLS 1.2 or later. Its CA set, pool/context identity, zero-retry policy and verification settings are checked again. Environment proxies, TLS key logging, tracing extensions, custom HTTP hooks and authentication overrides are excluded or refused. These checks use private details of the locked HTTPX/HTTPcore versions; upgrades and installed tool dependencies require review.

The explicitly pinned AWS CLI receives the same frozen credentials through its private child environment. Shared config/credential discovery, metadata fallback, ambient tokens, proxy/debug settings and role-assumption arguments are omitted. It runs only the fixed regional `eks get-token` command. A new operator authentication token is obtained for each HTTP request; it is not a refresh or replacement of the AWS credentials retained in writer holders.

The returned ExecCredential must use the selected API version, a bounded fresh expiry and the expected native token shape. Its embedded signed URL must select regional STS GetCallerIdentity, the original access key, region/service, cluster-bound signed header and expected signing time/parameters. Local checks filter mistakes; Kubernetes still authenticates it. [AWS CLI token implementation](https://github.com/aws/aws-cli/blob/v2/awscli/customizations/eks/get_token.py).

Tokens stay in memory. HTTP request/response objects can retain private authorization headers and holder-token bodies; never dump them into logs, screenshots or artifacts. The ten-second CLI timeout and output-size checks apply after subprocess capture, not as streaming memory limits. Binary hashes identify selected files, not independent provenance of every runtime dependency or isolation from privileged same-user processes.

## Allowed operations

| Operation | Scope |
| --- | --- |
| SelfSubjectReview | Authenticate once on entering the client; returned username must match the observed IAM-user ARN and authenticated group |
| SelfSubjectAccessReview | Ask only about `create` on cluster-scoped `authentication.k8s.io/tokenreviews` |
| GET | Original service runner namespace, its `terraform` ServiceAccount, a named Pod in that namespace, or its exact Argo Application |
| TokenReview | Original current AWS `writers_fenced` action, same canonical catalog/selection, fresh guard and exact action audience |

There is no generic write route. PUT/PATCH/DELETE, foreign origins/namespaces, queries/watch/list routes, cookies, impersonation and overridden Host/authentication reject before collecting another operator token. Responses remain actual HTTPX responses with the original method/URL for existing reader checks. Response bodies are uncompressed and bounded to one MiB.

Entering the client verifies its operator through [SelfSubjectReview](https://kubernetes.io/docs/reference/access-authn-authz/authentication/#http-access-to-authentication-information). The [access review](https://kubernetes.io/docs/reference/kubernetes-api/definitions/self-subject-access-review-v1-authorization/) asks the authorization server about an action; it does not perform that action or grant permission. These reviews do not install persistent workloads. An explicit access denial returns false without changing IAM/RBAC. Malformed responses and transport, scope, file, clock or late-guard failures poison that client and require reviewed reconstruction; no automatic resend occurs.

Actual holder-token review additionally requires the same `WriterOperatorCatalog` with its discovered current binding, matching service, AWS mode and writer step. The original guard brackets requests. Missing actions refuse; the check command never creates one. The existing `HolderTokenVerifier` still checks holder claims, audience, current Pod/SA identities and the fresh server response. An access-review result cannot replace it.

The client lifetime is at most fifteen minutes, checked with wall and monotonic clocks. Each request has a decreasing fifteen-second local budget and bounded socket/process timeouts. A late reply is rejected; local deadlines cannot undo already accepted remote work or guarantee cancellation at an exact instant. A nonblocking mutex refuses overlapping requests. Closing the client closes its own HTTP transport and leaves original histories and shared resources in place.

## Check without installing

```text
.venv/bin/python scripts/writer_kubernetes.py --check \
  --aws-executable <reviewed-resolved-absolute-path> \
  --aws-sha256 <reviewed-installed-binary-sha256> \
  --kubeconfig-sha256 <reviewed-original-private-file-sha256>
```

The command performs two AWS preflight reads, operator authentication and the exact TokenReview access review, then independently inspects the original local catalog read-only. It sends no holder token. Exit one means the check is unavailable; exit two means access is denied or the original action is missing. Exit zero still leaves runtime readiness false. Output contains sanitized observations and source hashes; raw credentials/HTTP diagnostics are omitted.

`pyyaml` moves from the development group into locked runtime dependencies because the operator client now reads its existing YAML kubeconfig. No package version changes.

## Verification and remaining work

Tests use a fixture CLI subprocess and actual loopback HTTPS, generated certificate chains, original reader-compatible HTTPX responses and actual SDK request serialization. AWS, Kubernetes and catalog responses are simulated. The first run exposes an origin-normalization mismatch: the empty URL path and `/` must have the same canonical origin. It refuses before CLI token collection or HTTPS requests. Preserve that report and input archive. The correction keeps a separately sealed base URL and canonical origin.

See the [verification receipt](../evidence/service-deletions/writer-kube-client-check.json) for exact counts, source hashes and preserved failures. Actual environment observations and hosted source verification remain separate evidence.

Final local verification passes **2,746 unit cases**, including **36 new client cases and one simulated signing-clock regression**, with 523 PostgreSQL integration cases excluded. Lint/format pass 285 files; counts overlap. The expanded tests preserve two initial fixture failures and a later wrapped failure in the older delivery fixture. That failure's inner cause was not captured; a controlled regression separately demonstrates its real-time versus frozen-clock mismatch. Only simulated SDK signing time is pinned to the fixture catalog clock. Production validation remains unchanged.

## Actual original client check

At source `026299c7f9798b6b4c35b1fe364b3f3d572698de`, the [actual committed command](../evidence/service-deletions/writer-kube-client-live-check.json) authenticates through this HTTPX client and receives `allowed: true` for the exact TokenReview access query. Its approximately 1.97-second interval includes two Python AWS preflight sends, two operator-authentication CLI invocations, the two logical Kubernetes reviews and the original read-only catalog inspection. CLI-internal HTTP counts are not observed. No actual holder token is sent.

The catalog still shows generation two present, zero deletion executions/actions and `deletion_request_required`. Exit two is expected despite the successful access check. No IAM/RBAC permission, holder, workload, endpoint restriction or shared resource changes. This establishes dated operator access, not real holder authentication, independent denial, continuous native handoff or removal readiness. Source hashes match the committed command; hosted checks are recorded separately.

Complete live reader/holder packaging and original operator orchestration, review concrete installation/access scope, then verify real holder tokens, valid-request denial, accepted-work reconciliation, continuous native handoff and ordered removal/recovery. Do not create an action to make readiness green. Owner screenshots/video stay deferred until implementation is ready, with an explicit reminder then. VoiceOver remains pending by owner choice. Final shared teardown requires fresh explicit approval.

## Holder packaging review

[Hosted run #99](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40196408855) verifies source `026299c7f9798b6b4c35b1fe364b3f3d572698de`: **3,269 Python cases**, including 36 new client cases, one signing-clock regression and 523 PostgreSQL cases, plus **49 Terraform mocks and six application-container checks**. All reported check-job steps pass; publishing identity is skipped. The [source receipt](../evidence/service-deletions/writer-kube-client-source-run.json) verifies the artifact digest, all 365 archived files against the Git tree, every Terraform/image input and ten local hashes. These tests use simulated service responses; the actual operator/access observation above remains separate. Local/hosted counts overlap, and later evidence-only commits change no runtime.

This client removes the operator-authentication gap; it does not make an existing image a holder. The current `deploy/runner/Dockerfile` packages Terraform at `/opt/runner` and starts `entry.py`. The delete worker packages `/app` and starts its worker module. Neither supplies the exact main-process path checked by `PodStdioHoldingReader`. Do not change the reader to accept a worker in place of the intended holder.

The subsequent [dedicated image builder](WRITER_HOLDER_IMAGE.md) implements the source/context and offline-check path. Its actual image reports must be reviewed separately; this does not install a Pod or complete profile/startup ordering.

| Remaining artifact | Required review |
| --- | --- |
| Dedicated holder image | Locked runtime dependencies, original source, `/opt/idp/.venv/bin/python` and `/opt/idp/scripts/writer_holder.py`, non-root execution and tested immutable image digest |
| Holder Pod | Original runner namespace/ServiceAccount, digest-pinned image, exact main-process command/arguments, binary stdin enabled once, no TTY/restart/sidecar substitution |
| Public CA and private profile mount | Existing strict regular-file/subPath contract; operator TLS private key stays on the Mac |
| Purpose projection | Separate bounded action-audience token; preserve the EKS Pod Identity credential projection and its existing service role |
| Original selections | Actual Pod UID, ServiceAccount UID, hosted run/job/check-run and original action; no guessed or fabricated identities |
| Access/admission diff | Compare the proposed Pod against existing namespace admission, attachment and read/review permissions; existing TokenReview access alone proves none of these |
| Trusted startup wiring | Same canonical catalog, original child journals, selected clients/readers and current action guard; no uploaded authority bundle or replacement history |

The final private profile depends on actual identities obtained during startup, so manifest/profile ordering must be designed and tested before installation. A missing profile or current action is not permission to use a placeholder binding, acquire credentials early or relax admission. This is a source review and remaining-work list, not an applied manifest, completed image, capability grant or installation approval. No new holder artifact is deployed here.
