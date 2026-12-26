# Kinds of services

Every folder here is one kind of service that a developer can request.

| Folder | What it creates |
| --- | --- |
| `python-http` | A Python web service in a container, built and deployed by the platform |
| `own-app` | [An app from a developer's own repository](../docs/OWN_APPS.md), built, tested and deployed by the platform |
| `virtual-machine` | A private Linux machine on EC2 |
| `postgres-database` | A private PostgreSQL database on RDS |
| `storage-bucket` | A private, encrypted S3 bucket |
| `message-queue` | An SQS queue and a second one for messages that keep failing |

[How to add another kind, and what is checked](../docs/SERVICE_TEMPLATES.md)

## The web service

`python-http` uses a digest-pinned Python runtime, standard-library HTTP handling, health checks, and a baked version endpoint. Its container runs as an unprivileged user. Local deployment enforces a read-only filesystem, dropped capabilities, no service-account token, resource limits, and readiness/liveness probes.

The local HTTP tests and [real delivery check](../docs/LOCAL_DELIVERY.md) verify its identity contract and rollout behavior. The compact server is a demonstration service, not a production application framework.
