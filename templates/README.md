# Supported Service Templates

The maintained `python-http` template uses a digest-pinned Python runtime, standard-library HTTP handling, health checks, and a baked version endpoint. Its container runs as an unprivileged user. Local deployment enforces a read-only filesystem, dropped capabilities, no service-account token, resource limits, and readiness/liveness probes. Additional runtimes stay outside the initial scope.

The local HTTP tests and [real delivery check](../docs/LOCAL_DELIVERY.md) verify its identity contract and rollout behavior. The compact server is a demonstration service, not a production application framework.
