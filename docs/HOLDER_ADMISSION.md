# Review holder admission and access

`holder_admission.py` prepares a revision of the existing runner Pod policy for one original writer action. It returns an in-memory proposal. It installs no policy, grants no RBAC, authenticates no creator and creates no catalog action. The existing [startup order](HOLDER_POD_STARTUP.md) and Running/process/token checks still apply.

The later [original installation readback](WRITER_INSTALLATION.md) adds live comparison and shares normalization of documented API defaults: Equivalent match policy, empty selectors and explicit all-scopes rules. Nonempty selectors and changed scope remain differences; original pin hashes are never normalized.

## Preserve the original policy

The generator requires the current guarded `RunnerHolderPod`, independently reviewed pins for the original policy and binding, and the proposed creator's literal IAM username. It reconstructs the original rules through `admission_objects` and refuses a changed baseline, different binding, weakened failure behavior or unobserved/warned type-check result. The supported `matchPolicy: Equivalent` API default is preserved.

Only the existing Pod policy receives a proposed revision. Its binding, namespace selector and separate Job policy remain unchanged. Each validation chooses between two branches:

```text
reserved holder name ? exact holder checks : original runner expression
```

The original expressions and messages remain in the ordinary runner branch. A Terraform-shaped Pod under the reserved holder name cannot fall back to that branch. The holder branch checks the action-specific name, exact namespace, proposed creator, labels/annotations, entrypoint, immutable image reference, ServiceAccount, security settings, resources, environment, mounts and token projections. A supplied username is a filter proposal; actual operator authentication must be verified separately before installation.

## Check fields using the reviewed API model

CEL gives a Pod spec a structured type. Comparing that object directly with a JSON map produces a type warning. The generator instead compares selected fields individually and requires known unselected structural fields to be absent. Array sizes and indexed elements are constrained. The Pod API's omitted false `tty` value is handled explicitly.

The field model is pinned by checksum in `deploy/writer-holder/pod-fields-v1.36.json`, derived from the Kubernetes v1.36.1 core API schema. It records the supported nested types and rejects unsupported selected structures. Schema references wrapped in `allOf` must be resolved when preparing that model; an earlier extraction missed them and refused generation. A checksum match establishes which reviewed model is used, not compatibility with an arbitrary server. Server version/type checking and actual admission tests remain required. See [Kubernetes validation policy documentation](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/).

Expected API defaults and the EKS credential projection are explicit inputs to the generated predicate. Local tests supply the EKS projection synthetically. They do not observe the EKS webhook or establish actual credential-agent behavior.

## Review access without inventing a narrow grant

`holder_access_reviews` prepares ten `SelfSubjectAccessReview` bodies: reads of the original namespace, ServiceAccount, selected Pod and Secret; Pod and Secret creation; attachment to the selected Pod; and reads/update of the exact admission objects. It sends none of those reviews and creates no role or binding.

Top-level Pod/Secret creation is a namespace-scoped RBAC permission. Kubernetes cannot restrict those CREATE permissions with `resourceNames`, so the review bodies deliberately contain no invented object name. Admission can constrain the submitted Pod, while private Secret creation still needs its own exact-body, access and durable-write review. The Pod policy does not validate Secret contents. [RBAC documentation](https://kubernetes.io/docs/reference/access-authn-authz/rbac/#referring-to-resources).

Attachment is a named subresource. Use `resource: pods`, `subresource: attach` and the selected Pod name in its review. With the CLI, `kubectl auth can-i create pods --subresource=attach` asks the intended question; `pods/attach` is parsed as a named Pod. A successful access review is dated authorization metadata, not a grant or completed attachment. No new Kubernetes API authority is assigned to the Terraform ServiceAccount by this component.

## Exercise the actual local API

`scripts/holder_admission_check.py` consumes the synthetic fixture exported by the focused unit test. Its fixed `kind-idp-local` context must use the loopback endpoint and local certificate configuration. Configuration changes refuse subsequent requests.

The probe creates only new owned namespace, admission and RBAC objects. Every test binding must reference a policy already owned by this probe, retain the exact test namespace selector and enforce `Deny`. A fixture cannot bind an unrelated existing policy or widen its namespace scope. A test-only namespace match condition adds another isolation boundary to the probe policies.

The probe checks the original policy denying the holder while accepting its approved runner, then checks the revised holder, changed requests, reserved-name fallback and ordinary runner regressions. All workload submissions use server dry-run; no Pod or Job runs and no AWS credential is obtained. Simulated IAM usernames are carried in actual local impersonation requests; this is not AWS identity authentication.

Cleanup discovers all namespaced listable API resources rather than relying on a fixed list of built-in kinds. Unknown objects or an incomplete inventory stop automatic cleanup; custom resources and Ingresses cannot be silently missed. Only exact owned test admission, identity and RBAC objects are eligible for automatic removal, with ownership, definition and UID/resource-version checks and subsequent absence verification.

The Namespace is explicitly retained. The checker never automatically sends its DELETE request: even a complete inventory cannot stop another child from appearing between the read and a cascading parent deletion. Retaining the parent avoids that race and leaves any later namespace removal for separate review. Shared environments are not torn down.

## Verification and remaining installation work

The [evidence index](../evidence/service-deletions/README.md) records final source identities, counts and report hashes. Earlier evidence retains the whole-object/map type warning, the `allOf` extraction refusal and the incorrect attach permission query. The earlier successful local check predates the stricter binding validation, discovered-resource inventory and explicit Namespace retention; it does not verify those final safeguards. Final API/source verification is recorded separately. None of these checks establishes live AWS permission or deployment.

Actual installed policy/binding readback, authenticated creator selection, access results, reviewed conditional policy installation, private Secret delivery, kubelet mounts, purpose-token authentication and the live holder path remain separate work. Do not activate a catalog action merely to make the proposal available. Owner screenshots/video stay deferred until the final flow is ready, with an explicit capture reminder then. VoiceOver remains pending by owner choice. Final shared teardown requires fresh explicit approval.

## Committed-source local API result

At source `6acf924ff36af315639c7b75b9f118e3987deae8`, the [original local API report](../evidence/service-deletions/holder-admission-api-check.json) passes **38 conditions** against Kubernetes v1.36.1. The [independent review](../evidence/service-deletions/holder-admission-api-review.json) matches all six report inputs to Git, verifies all actor workload creates use server dry-run, and confirms ten individually pinned test objects removed from eleven created. The original Namespace UID/definition remains present; no Namespace DELETE is sent. Expected default public CA/ServiceAccount objects remain there. This single approximately eight-second interval is not a deployment benchmark.

The separate [actual original catalog read](../evidence/service-deletions/holder-admission-retained-check.json) still observes generation two present, zero deletion actions/executions and refusal before proposal rendering. No catalog writes or cloud requests occur. This refresh does not recheck current workload health, account credits or earlier full-table digests. Hosted source verification remains separate.

## Hosted source verification

[Run #102](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40258418374) verifies source `6acf924ff36af315639c7b75b9f118e3987deae8`: **3,354 Python cases**, including all 38 new admission cases and 523 disposable PostgreSQL cases, plus **49 Terraform mocks, six application-container checks and 22 holder-image checks**. All reported check-job steps pass; publishing identity is skipped. The [source receipt](../evidence/service-deletions/holder-admission-source-run.json) verifies the original four-report ZIP digest, all 375 archived Git blobs, the final local input map, ten critical source hashes and all report input maps. Counts overlap the local suite. This hosted check does not include the separate actual local API proof or any AWS policy installation. Later evidence/documentation changes no runtime input.

## Actual preparation against the retained EKS installation

After the artifact is published, the [native review](HOLDER_NATIVE_INSTALLATION.md) prepares the real original-action policy branch. Authenticated creator lookup and all ten access questions pass. Server policy dry-run succeeds, and the unchanged old policy still denies the holder dry-run. This is schema/authorization preparation; future stored-generation type checking and actual Pod admission remain unverified. The proposed current ServiceAccount pin does not fill the missing historical preparation pin. Approval for the one-policy/one-unstarted-Pod window is pending.
