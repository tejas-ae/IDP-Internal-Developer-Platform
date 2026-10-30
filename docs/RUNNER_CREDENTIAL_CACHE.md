# Resolve credential caching before live startup

The later runner sample must represent newly issued credentials, not a newly constructed Python object around the old response. The collector already rejects the old fingerprint. The current holder connection lasts 900 seconds, so credential refresh behavior must be reviewed before consuming its one-shot acquisition records.

## Observed installation

The [actual read-only inspection](../evidence/service-deletions/runner-cache-readiness-check.json) observes active addon `v1.3.10-eksbuild.3`, image tag `v0.1.37`, no configured addon values and no cache override in the stored DaemonSet arguments. The installed configuration schema supports an `agent.additionalArgs` object. No cache entries or actual role sessions are read.

The [matching upstream command source](https://raw.githubusercontent.com/aws/eks-pod-identity-agent/v0.1.37/cmd/server.go) supplies a default cache capacity of 2,000 and a three-hour maximum renewal-retention setting; it documents zero as disabling the cache. These are source defaults, not a runtime measurement or an independently verified image digest. AWS separately documents six-hour cached credentials when an association has no target role. [Provider caching guidance](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-assign-target-role.html#caching-considerations).

From these settings and references, fresh later credentials **cannot be assumed within the 15-minute holder window**. That is a startup gate, not a passing issuance result.

## Required next boundary

Prepare and validate an explicit cache-aware issuance method together with the pending runner executable/installation update and TLS/profile orchestration. If changing the managed agent configuration is proposed, review the exact addon version, original values, rollout impact, complete observed arguments and preservation/restoration behavior first. This would affect a shared component and is not covered by the earlier image-cache or unstarted-Pod approval. No such update is prepared for execution here.

Keep the original role, trust, association, holder identity and acquisition histories. Do not call a cached response a new session, extend deadlines to manufacture readiness, recreate an identity, or consume a fresh action to hide a failed acquisition. Actual old/later fingerprints and session lifetimes must still be observed through the original authenticated path.

This inspection issues no Pod Identity credential, changes no setting, restarts no Pod and performs no shared teardown. Final screenshots/video stay deferred while implementation continues.
