# Resolve credential caching before live startup

The owner-approved cache-only window has now executed once during the approved live writer attempt. Its temporary apply and subsequent default restoration both pass provider/native readback. The holding job fails before runner startup; [actual execution](../evidence/service-deletions/live-writer-window-execution.json) records two verified agent updates and zero writer credential acquisitions. Default configuration is restored. This consumed window must not be reapplied; the preparation details below remain historical.

The later runner sample must represent newly issued credentials, not a newly constructed Python object around the old response. The collector already rejects the old fingerprint. The current holder connection lasts 900 seconds, so credential refresh behavior must be reviewed before consuming its one-shot acquisition records.

## Observed installation

The [actual read-only inspection](../evidence/service-deletions/runner-cache-readiness-check.json) observes active addon `v1.3.10-eksbuild.3`, image tag `v0.1.37`, no configured addon values and no cache override in the stored DaemonSet arguments. The installed configuration schema supports an `agent.additionalArgs` object. No cache entries or actual role sessions are read.

The [matching upstream command source](https://raw.githubusercontent.com/aws/eks-pod-identity-agent/v0.1.37/cmd/server.go) supplies a default cache capacity of 2,000 and a three-hour maximum renewal-retention setting; it documents zero as disabling the cache. These are source defaults, not a runtime measurement or an independently verified image digest. AWS separately documents six-hour cached credentials when an association has no target role. [Provider caching guidance](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-assign-target-role.html#caching-considerations).

From these settings and references, fresh later credentials **cannot be assumed within the 15-minute holder window**. That is a startup gate, not a passing issuance result.

## Required next boundary

Prepare and validate an explicit cache-aware issuance method together with the runner executable/installation and TLS/profile orchestration. This affects a shared component and was not covered by the earlier image-cache or unstarted-Pod approval. The exact cache-only proposal below was separately approved and subsequently executed/restored as recorded above. It establishes no actual fresh credential issuance.

Keep the original role, trust, association, holder identity and acquisition histories. Do not call a cached response a new session, extend deadlines to manufacture readiness, recreate an identity, or consume a fresh action to hide a failed acquisition. Actual old/later fingerprints and session lifetimes must still be observed through the original authenticated path.

This inspection issues no Pod Identity credential, changes no setting, restarts no Pod and performs no shared teardown. Final screenshots/video stay deferred while implementation continues.

## Prepared cache-only window

The [targeted operational review](../evidence/service-deletions/runner-cache-window-review.json) rechecks the actual installed agent: version `v1.3.10-eksbuild.3`, empty advanced configuration, unchanged DaemonSet and one Ready instance. Both proposed SDK requests pass parameter validation; the controller passes syntax checking and its read-only native preflight. No runtime feature, extra lesson or repeated full regression run is added for this operational preparation.

One proposed window permits exactly two updates of the same add-on/version in `idp-development`, `us-east-1`:

| Update | Configuration | Conflict handling |
| --- | --- | --- |
| Temporary verification setting | `{"agent":{"additionalArgs":{"--max-cache-size":"0"}}}` | `PRESERVE` |
| Restore the original default settings after verification | `{}` | `OVERWRITE`, gated on the applied configuration, generation and full specification still matching |

AWS documents `agent.additionalArgs` and managed-agent rollout for argument changes. Each proposed update replaces the agent Pods through that managed rollout and can briefly interrupt new credential requests. [AWS agent configuration](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-agent-config-ipv6.html). Matching agent source supports disabling its cache with a zero capacity; this enables the experiment but does not establish that later credentials are fresh. The original collector must still observe a different actual fingerprint. [Agent source](https://raw.githubusercontent.com/aws/eks-pod-identity-agent/v0.1.37/cmd/server.go).

Restoration removes the sole temporary advanced setting, returning to the original default configuration. AWS supports resetting advanced settings with an empty configuration. Any unrelated change or uncertain update stops rather than being overwritten or retried. [AWS advanced-configuration reset](https://aws.amazon.com/blogs/containers/amazon-eks-add-ons-advanced-configuration/).

The reviewed controller records each consumed send before the SDK call, uses no automatic SDK retry, retains the returned update ID before polling, and verifies the original DaemonSet identity/version/specification and Ready status. Restoration requires the first update to be verified and the applied generation/specification to remain unchanged. Original roles, associations, permissions, holder Pod, required Secret and all retained histories stay outside this window. No direct deletion or final shared teardown is authorized.

The previous one-Pod approvals excluded this shared-agent change. The owner has separately approved this exact window, and its matching private approval record is retained. The controller still rejects source/configuration drift and will not execute without that record. Failure can leave the temporary setting in place for reviewed reconciliation. Local Docker recovery currently blocks live startup, so the temporary cache setting remains unapplied.
