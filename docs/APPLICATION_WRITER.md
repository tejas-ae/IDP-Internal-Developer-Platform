# Conditional Application delivery

The Git publisher records a selected release before updating desired configuration. The Application publisher adds the next durable boundary: record one conditional Kubernetes write before sending it. A process can die after Kubernetes accepts the update and before PostgreSQL records the answer.

## Ownership and request flow

The operator creates a service's Application anchor, finalizer, dedicated ServiceAccount and named Role/RoleBinding. The publisher receives only `get` and `patch` on that Application. It cannot create an Application, recreate a deleted one, delete it, read Secrets or change RBAC through that role.

1. An operator selects the existing anchor's UID and a manifest built from the admitted digest and published Git result. The source revision is the full published commit ID, preventing an independently advancing branch from changing the selected release.
2. The publisher reads the named Application with normal GET consistency. PostgreSQL locks current service intent again, rejects stale/terminal requests and commits a write ID plus the exact observed resource version.
3. JSON Patch tests the UID and resource version before replacing the spec and recording the write ID and release annotations. Both conditions must hold for the complete patch to apply.
4. Readback of the selected UID, changed version, exact spec, release annotations and write ID resolves the record as `applied`. This means the Application write was observed; it does not mean a healthy workload.
5. An unchanged version remains `writing`: a request might still arrive. A changed version without the intended result, a different UID or confirmed absence resolves as `conflicted`, because the old conditional PATCH can no longer succeed. The publisher can reserve a fresh version on a later retry, after rechecking current intent.

While any Application write is unresolved, database triggers block a newer generation, absent intent and terminal operation transitions. A timeout, an empty observation, a failed authorization request or a worker lease expiry cannot release this gate. Only an authenticated 404 becomes a missing-object observation; connection, authorization, redirect and server failures remain errors.

An accepted write with a lost reply is adopted from its original marker. Repeating an already applied operation returns its historical result without sending another mutation. It does not provide a current health inventory. Resource versions are opaque strings: compare equality only. Argo status updates can invalidate a pending version; conflict/retry is expected and must stay bounded by the caller.

## Prepare and run

Run `make configure` to create the additional private database credential, then apply the forward catalog migration with a verified private backup and retained-row comparison. Existing local and AWS V1 workflow definitions are unchanged. Restart retained processes only after their catalog revision and image are compatible; the older cloud-worker image needs rebuilding before use.

The operator must provide a private JSON connection profile with exactly `server`, `ca_file` and `token_file`. Use an HTTPS Kubernetes API, an absolute CA path and a private token file. The profile and token must have no group/other permissions. Give the token the generated named Role, bound to its selected ServiceAccount; never use an operator credential for the publisher. TLS validation, disabled environment proxies and disabled redirects are mandatory in the maintained client. This file is private and must not be committed or captured.

After creating and reading the exact anchor, select the manifest:

```sh
.venv/bin/python scripts/select_application.py OPERATION_ID --profile PRIVATE_PROFILE --registry-context PRIVATE_REGISTRY_CONTEXT
```

The registry context supplies the operator-selected account privately. Selection requires the owner database role; the publishing process has a separate constrained role. Reconcile the selected write:

```sh
.venv/bin/python scripts/publish_application.py OPERATION_ID --profile PRIVATE_PROFILE
```

An applied result exits successfully. A conflict exits with code 2; retry with a fresh read and current-intent check. Transport failures keep the existing writer unresolved. Do not delete its database row, mint a replacement anchor or remove a finalizer to bypass uncertainty. Restore API access and reconcile the original write first.

The operator owns anchor creation and finalizers; this update changes only annotations and spec. The role constrains resource names and verbs, not individual spec fields. A compromised token can change other fields of that one Application. Reviewed admission restrictions and the scoped Argo project remain necessary before treating this as an isolated continuously hosted publisher. No Kubernetes permission grants AWS administration or Terraform access, but the local launcher still shares its host with operator tools; it is not a hardened deployment.

## Verification and evidence

PostgreSQL integration tests cover current-intent races, lost accepted replies, unresolved gates, competing versions, deleted/replaced anchors, concurrent recovery and role isolation. HTTP contract tests distinguish failed reads from missing objects and require the exact named JSON Patch endpoint.

`make application-writer-check` runs a disposable local experiment after its inputs are committed. It uses synthetic admitted-build/Git rows, real PostgreSQL and the retained local Kubernetes API. The Application carries `argocd.argoproj.io/skip-reconcile: "true"`; no workload, image publication or AWS endpoint is claimed. A short-lived named token receives actual create/delete/other-Application/Secret denials. The experiment changes an anchor version, rejects a delayed old patch, terminates a child after an accepted update, adopts its original write in another process, tests name replacement and removes only its owned fixture.

The original result is preserved, including failure. An incomplete private fixture journal blocks a second fixture until the first is reconciled. `make application-writer-review` reopens its saved summary without new writes. After a successful result, clear Terminal with Command–K, run that review command, maximize the window and use Shift–Command–4. Save the untouched original to `evidence/continuous-delivery/screenshots/application-writer-checks.png` for pixel/privacy review before publication. Include source, fixture/service/operation/write IDs, original UTC bounds, all results, recovery boundary and all limitations. Existing captures need no repeat.

Automatic Temporal orchestration, endpoint identity/readiness completion, subsequent developer release/deletion, unattended credential rotation, broader restoration, actual bills and the final video remain separate work. Shared local/AWS resources remain deployed. Final shared teardown requires explicit owner approval after a concrete inventory and retention/cost review.

References: [Kubernetes conditional updates and JSON Patch](https://kubernetes.io/docs/reference/using-api/api-concepts/), [named RBAC permissions](https://kubernetes.io/docs/reference/access-authn-authz/rbac/). Checked October 16, 2026.

## Observed result

Source `bb58f2447b5bb7f8f28612c4629de714db6e0568`, fixture `519efe2879de`, service `227ae3d2-c655-4e1b-ba5a-cff495e684c0`, operation `a9600024-f0be-42a5-879c-9140d73f393a`: 21/21 actual local conditions pass. Independent cleanup/retention readback passes 11/11. Four real API authorization denials, conditional-version conflict, accepted-update process exit/adoption without repatching, delayed-write rejection after absence/name replacement and retained unknown catalog health are distinct checks. Argo stays paused throughout; the selected Git value is synthetic, not a hosted source receipt.

The accepted-update/readback-to-resolution interval is 0.039508s and the entire fixture 1.741602s, each one local sample. The local suite passes 578 tests, including 41 new PostgreSQL/recovery and 14 HTTP/profile contracts. The retained migration preserves all 13 earlier table row sets, adds two initially empty tables and retains a verified 89,987-byte private archive. An archive listing is not restoration. [Evidence](../evidence/continuous-delivery/README.md) binds the source, named intervals and exact backup hash. The [original summary capture](../evidence/continuous-delivery/screenshots/application-writer-checks.png) is visually reviewed against this exact source/report, fixture/service/operation/write IDs, original UTC bounds, synthetic selected revision, recovery interval/boundary, 21/21, success and all four limitations. It is published unchanged, with original hash/dimensions/file metadata, report and renderer binding in [capture metadata](../evidence/continuous-delivery/captures.json). Wrapped limitations are complete. File time is not independently verified capture time. This is reopened paused local history, with no new deployment, timing sample, live inventory or workflow completion. All seven image/report pairs verify; the earlier six remain unchanged. No repeat is needed.

Exact-source [GitHub run 38851809525](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38851809525) also passes 578 Python tests, 49 Terraform mock cases and six image checks. Original run/job/source and artifact archive digests match. The manual identity job is correctly skipped on this push; no AWS role was assumed or image published by verification.
