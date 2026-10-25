# Inspect original operator connections

The later [authenticated operator HTTP client](WRITER_KUBERNETES.md) uses these original AWS reads without a GitHub dependency. It adds scoped service reads and non-persistent identity/access reviews, while actual holder-token review still requires a current original action. Earlier observations below retain their original scope and dates.

October 24: the connection factory and `scripts/writer_connections.py --check` now construct actual SDK clients from the retained operator identity and read existing AWS/GitHub resources. The command has no live action mode. A successful connection preview always reports runtime readiness false; it cannot reserve a deletion, create a holder, issue a grant, install a secret or perform a cloud write.

## Select credentials deliberately

`RetainedAwsIdentity` first validates the original release/preparation selectors and reads the existing private `context.json` and `bootstrap.tfvars.json`. Account, region, IAM-user ARN and state bucket must match their retained scope. The named profile comes only from the standard existing `~/.aws/credentials` file. An alternative credential-file override refuses.

This operator profile supports exactly a static access key and secret. Temporary sessions, credential processes, default inheritance and alternate providers refuse. Credential bytes, profile values and their private digest never enter the public result. Regular-file ownership, private permissions, single-link identity, inode/content and both original configurations are rechecked around reads. Replacing a credential file with identical bytes also refuses that open identity; this is not automatic credential rotation.

The SDK receives the frozen credentials directly. Its shared configuration files are disabled per session and ambient profile selection is explicitly overridden, without changing process environment. Explicit regional endpoints, verified TLS, hostname checking, empty proxies, three/five-second connect/read timeouts and one configured attempt apply. An ambient `AWS_DATA_PATH` model override or `SSLKEYLOGFILE` setting refuses before client construction. This uses private pool details of the locked SDK version, covered by request-serialization tests; the installed SDK, its model search paths/hooks and any upgrade require review before live orchestration.

## Fixed read sequence

1. STS checks that the actual caller account and full ARN equal the retained non-root IAM user.
2. Five owner-bound S3 reads check the existing bucket's region, enabled versioning, default `AES256`, all four public-access blocks and bucket-owner enforcement.
3. EKS describes the existing `idp-development` cluster and checks its account/region/name, active status and endpoint/CA metadata presence.
4. The explicitly selected GitHub CLI reads the fixed repository and main ref. Repository/owner IDs and the expected source commit must match.
5. An independent read-only transaction inspects the original catalog using its retained database selector.

The seven AWS operations are allowlisted with exact parameters. A before-send hook checks credentials, client/TLS/endpoint settings and refuses a second HTTP send for an operation, including forced retries or redirects. This is an application boundary, not a global claim about every SDK hook or transport behavior. The pinned SDK uses a regional path-style URL for `GetBucketLocation`; the other selected bucket reads use virtual addressing. No policy is repaired automatically when a check fails.

The CLI path and SHA-256 must be supplied explicitly. Checking current binary bytes against a supplied hash establishes file identity; calculating that hash is not independent provenance review. Existing GitHub authentication is used through the earlier private CLI adapter. Actual secret encryption, CLI-internal retries/redirects and write authorization remain outside this read-only observation.

```text
.venv/bin/python scripts/writer_connections.py --check \
  --source <expected-main-commit> \
  --gh-executable <reviewed-resolved-absolute-path> \
  --gh-sha256 <reviewed-installed-binary-sha256>
```

Exit one means client construction, a connection check or catalog inspection failed. Exit two means these reads succeeded but no current original writer action exists. Exit zero means the reads found an original current action; runtime readiness still remains false. Failures expose only their stage and completed check flags, never raw SDK/CLI diagnostics or credentials. Preserve private diagnostics and original histories when reconciling.

## What remains before activation

These sequential observations are dated, not one atomic snapshot, an access lease, holder connectivity or permission-denial proof. Bucket checks do not exhaustively evaluate its policy, every authorized principal, lifecycle rules or actual object PUT/GET access. EKS metadata does not establish Kubernetes API authentication, TokenReview/RBAC access, workload health or holder attachment. No account balance is read.

Finish the authenticated Kubernetes client, concrete operator/holder packaging, TLS anchors, exact workflow/image/Pod selection and the bounded capability/access proposal before live installation. The original current catalog action must exist for its own authorized purpose; the preview never manufactures one. Earlier one-time approvals are consumed. Native handoff, valid-request denial checks, ordered removal/recovery and independent absence remain open. Owner screenshots/video stay deferred until implementation is ready; final shared teardown requires fresh explicit approval.

See the [local verification receipt](../evidence/service-deletions/writer-connections-check.json) for test boundaries and retained failures. Actual observations and hosted source verification are recorded separately.

## Actual read-only preview

At source `35f181eeee3c659322caaae77f39c34c7152b4f9`, the [actual preview receipt](../evidence/service-deletions/writer-connections-live-preview.json) records seven successful AWS HTTP reads and two logical GitHub CLI reads. The saved IAM-user identity, existing bucket settings, active cluster metadata and expected main source match. GitHub's internal HTTP request count is not observed. The separate catalog transaction still finds generation two present, zero deletion executions/actions and `deletion_request_required`, so the command correctly returns exit two. Runtime readiness and Kubernetes authentication remain false. No grant, secret/object, holder workflow or write is performed. This does not repeat the earlier full-table digest comparison or read account credits.

## Exact-source hosted verification

[Run #98](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40153242671) verifies that same source: **3,232 Python cases**, including 33 new connection cases and 523 disposable PostgreSQL cases, plus **49 Terraform mock cases and six application-container checks**. All reported check-job steps pass; publishing identity is skipped. The [source/report receipt](../evidence/service-deletions/writer-connections-source-run.json) verifies the original artifact digest, all 362 archived files against the Git tree, every Terraform/image input and nine local source hashes. Local/hosted counts overlap. The actual AWS/GitHub/catalog observation above remains separate from these simulated-service tests; later evidence-only commits change no runtime.

## Actual Kubernetes operator identity

The later [manual operator diagnostic](../evidence/service-deletions/writer-kubernetes-operator-check.json) authenticates successfully through the existing Kubernetes API. Pinned AWS/kubectl tools use the same frozen operator credentials in a restricted private child environment. The unchanged original kubeconfig's endpoint and CA match fresh EKS metadata; its exact exec command, original context and local `idp-operator` alias are checked. The returned username equals the independently checked IAM-user ARN and includes the authenticated group. The successful diagnostic takes approximately 1.73 seconds, including two Python AWS preflight reads and one logical identity-review CLI invocation. Tool-internal HTTP counts/retries are unobserved.

`kubectl auth whoami` uses a [SelfSubjectReview](https://kubernetes.io/docs/reference/access-authn-authz/authentication/#http-access-to-authentication-information), which Kubernetes discards after its POST rather than persisting a named resource. AWS `get-token` prepares operator authentication material; this is separate from holder credentials and mailbox grants. Raw identity output stays private. No kubeconfig, IAM/RBAC, endpoint restriction or stored cluster resource is changed.

The first helper refuses without producing kubectl output. Its raw failure cause is not captured; local review finds it incorrectly assumed the user alias was the cluster ARN. Only that helper expectation is corrected, and the original helper/output remain retained. A subsequent catalog receipt attempt also preserves its outputs after a reserved shell variable prevents exit-code capture; the final separate read captures expected exit two. It again observes generation two present and zero deletion actions/executions.

This is a dated manual diagnostic, not a committed authenticated HTTP-client implementation or holder session. Runtime/test inputs remain identical to the hosted source above; the private helper itself was not part of that hosted run. Original input/tool checks bracket the diagnostic, but binary hashes do not independently verify the distributions or every runtime dependency. Earlier preview flags describe that command's untested authentication scope, not an observed rejection. TokenReview authorization, holder/Pod/job access, actual permission denial, continuous native handoff and ordered removal/recovery remain unverified. Screenshots/video stay deferred; final shared teardown remains unapproved.
