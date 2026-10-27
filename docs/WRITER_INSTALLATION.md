# Read the original holder installation

`scripts/writer_installation.py --check` reads the retained original installation and asks fixed authorization questions for the authenticated operator. It can inspect the generation-two service before a deletion action exists. It creates no action to make the check pass, and `runtime_ready` remains `false` for every result.

This readback precedes the separately reviewed [holder admission proposal](HOLDER_ADMISSION.md) and [holder startup](HOLDER_POD_STARTUP.md). It installs no admission revision, RBAC grant, Pod or Secret and changes no AWS policy, IAM object, catalog row or holder journal.

## Keep the original source of identity

`RetainedHolderInstallation` consumes `RetainedWriterSelection`, the original preparation pointer and its selected private `selection.json`. The preparation already records the original Namespace, Pod policy and binding UIDs and definition hashes. Current API objects never become replacement historical baselines.

The binding source is the original create operation's canonical file:

```text
.local/cloud/requests/<original-create-operation-id>/runner-admission-objects.json
```

That artifact is a Kubernetes `v1` `List` containing exactly one `ValidatingAdmissionPolicyBinding`. It is not a standalone binding object or a complete policy manifest. The selector reconstructs its exact name and fixture label from the original create operation and its namespace from the original service. It requires the exact policy reference, `Deny` action and two-label controlled-namespace selector. An arbitrary retained JSON object is not authority to choose a different installation.

The actual retained preparation has **no original `terraform` ServiceAccount pin**. The check still reads that current ServiceAccount twice and checks its basic configuration. It reports `original_pin_recorded: false` and `null` for its historical UID and definition comparisons. It does not invent an earlier pin from today's response. Consequently `original_pin_coverage_complete` and `all_original_objects_match` remain false even if every recorded Namespace, policy and binding pin matches. `all_recorded_objects_match` reports that narrower historical comparison separately.

## Read identity, configuration and permission separately

Four observations answer different questions:

| Observation | What it establishes | What remains separate |
| --- | --- | --- |
| Original UID and definition hash | Whether a currently observed object matches its recorded original incarnation and definition | Whether that recorded definition was correct |
| Current basic configuration | Whether the selected objects meet the checks described below | Complete CEL correctness and actual admission behavior |
| `SelfSubjectAccessReview` | The authenticated operator's dated authorization answer for one exact question | A grant, submitted workload or successful installation |
| Actual enforcement | Requires separately observed server decisions for valid and changed requests | Cannot be inferred from readback or an allowed review |

The Namespace must be Active and carry the two controlled-namespace labels. The current `terraform` ServiceAccount must disable automatic API-token mounting. The policy must use `failurePolicy: Fail`, match core/v1 Pod CREATE requests, contain nonempty validations and have no parameter kind or match conditions. Its current generation must have an observed, warning-free type-check result. The supported `matchPolicy: Equivalent` API default is normalized for comparison.

The binding must independently retain the canonical `Deny` action, exact policy reference, namespace selector and fixture labels. A pinned binding configured with `Warn` can match its historical hash while failing this configuration check. Likewise, a policy's definition can match while its current type-check status contains warnings. Even passing both checks does not prove the expressions enforce the intended rules.

## Limit every request

The increment adds two named GET routes: the original Pod policy and its binding. Existing original Namespace and `terraform` ServiceAccount routes are reused. The inspection reads all four objects, sends its access reviews, then reads the four again in reverse order. Changed compared observations or a review exceeding its sixty-second wall/monotonic budget refuse the snapshot. A valid named 404 is reported as absence; no replacement is created.

The five added `SelfSubjectAccessReview` bodies are fixed:

| Key | Exact authorization question |
| --- | --- |
| `create_pods` | Create Pods in the original controlled namespace |
| `create_secrets` | Create Secrets in that namespace |
| `read_policy` | GET the named original `ValidatingAdmissionPolicy` |
| `update_policy` | UPDATE that named policy |
| `read_binding` | GET the named original `ValidatingAdmissionPolicyBinding` |

Top-level CREATE questions have no object name: Kubernetes RBAC does not make them name-scoped. An allowed update review does not send an update. The CLI also asks the existing TokenReview-create access question. It performs **zero holder TokenReviews**; actually reviewing a holder token still requires the guarded original current action and its exact audience. Supplying an installation selection does not unlock that route.

The HTTPS client authenticates the original operator and retains the pinned endpoint/CA, executable, kubeconfig and private input identities. File identities and hashes are checked before and after every HTTPS request, including after response consumption. Replacing a file with identical bytes still refuses. Added routes allow no sibling object, collection/list route, query string or resource write. Review POSTs query authentication/authorization and grant no authority. Existing client restrictions on redirects, impersonation, response size and request deadlines remain in force.

## Run and interpret the check

Use the reviewed absolute AWS executable path and independently reviewed executable/kubeconfig SHA-256 values:

```text
PYTHONPATH=src .venv/bin/python scripts/writer_installation.py --check \
  --aws-executable <reviewed-absolute-path> \
  --aws-sha256 <reviewed-sha256> \
  --kubeconfig-sha256 <reviewed-sha256>
```

The command uses the original loopback catalog and selected static AWS identity, reads the existing caller/cluster metadata and checks the catalog before and after. It reports sanitized observations and input/source hashes. It does not open a holder, refresh held writer credentials or create a journal.

Exit `2` means the read completed but at least one required historical comparison, configuration check, access answer or current-action observation is missing or false. This is the expected category for an otherwise successful generation-two audit with no deletion action and incomplete original ServiceAccount pin coverage. Exit `1` reports unavailable/refused inspection without raw diagnostics. Exit `0` requires all those checks, but still does not establish runtime readiness or enforcement.

Final source identities, verification counts, hosted results and any separately performed actual readback belong in the [evidence index](../evidence/service-deletions/README.md). Local tests use real private files and loopback HTTPS with simulated cloud/catalog responses. They do not establish installed EKS behavior. Actual authenticated readback, any conditional installation and the live holder path require their own evidence. Owner screenshots/video remain deferred; final shared teardown remains separately unapproved.

## Preserve the native authorization wire form

The first live audit authenticates successfully but stops when comparing a core-resource authorization response. The server allows the request and omits its empty `group` field; the initial test server had echoed that empty field. A focused regression reproduces the same refusal. Outgoing core-group review bodies now omit the empty field, including the later holder access-review builder. Non-core groups remain explicit, and exact response/spec checks remain intact. This changes no permission or request scope. [The Kubernetes API type](https://github.com/kubernetes/api/blob/master/authorization/v1/types.go) marks `group` with `omitempty`.

The initial failed command, sanitized diagnostic and response-shape summary are retained separately. A local pass does not establish that the corrected live audit passed; record that later result against its exact source.

## Observed original installation

The [actual source-bound readback](../evidence/service-deletions/installation-live-check.json) completes at `304969c667374c054e183eeb668dcf7e9e2d1015`. All three recorded objects retain their original UIDs and definition hashes. The current basic checks pass, as do the five installation access questions and the separate TokenReview-create access question. Eight named GETs, six authorization queries and one operator authentication query use fifteen CLI authentications; the Python AWS client sends two identity/cluster metadata requests. No holder token is reviewed.

The command exits `2`: the ServiceAccount's unrecorded history remains unknown, and the original generation-two catalog has no deletion action. Readiness stays false. Two earlier corrected-source subprocess launches refuse without a diagnosed cause; a bounded diagnostic, traced commands and the final plain direct command complete. All attempts are retained, and no guard or permission is changed to bypass the refusal. This is dated readback evidence, not installed holder enforcement or continuing workload-health proof.

The separate [hosted run #104](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40435691350) passes 3,381 Python cases (including 523 disposable PostgreSQL cases), 49 Terraform mocks, six application-container checks and 22 holder-image checks. The [source receipt](../evidence/service-deletions/installation-readback-source-run.json) verifies the original reports and complete 378-file input tree. The local suite passes 2,858 units and an overlapping 102-case focus. None of those simulated/isolated checks replaces the actual observation above.
