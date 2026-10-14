# Roadmap

The first complete AWS service lifecycle is the main milestone. Optional features follow after creation, release, and deletion work together. Build the permission and recovery controls alongside the features they protect.

| Capability | Outcome | Completion check |
| --- | --- | --- |
| Local development | Reproducible environment | Package installation and database persistence survive restart and replacement |
| API and catalog | Authenticated requests and developer commands | Durable requests, duplicate handling, and team isolation |
| Durable coordination | Restart-safe workflows | Dispatcher and worker interruptions recover without duplicate external actions |
| Git-based delivery | Local application deployment | Version changes, invalid deployment recovery, and local deletion |
| AWS foundations | Shared cloud infrastructure | Cost estimate, state locking, connectivity, permissions, and persistent dependencies |
| Controlled provisioning | Restricted Terraform execution | Exact plan approval, existing-Job recovery, bounded authority, and partial-apply recovery |
| AWS service lifecycle | Database-free service deployment | Create, call the endpoint, release again, reconcile status, and verify deletion |
| Application database | Optional PostgreSQL | Application identity, rotation, migrations, failure handling, and retention |
| Operational visibility | Useful diagnostics and current status | Explain slow and failed requests using metrics, logs, traces, and reconciliation |
| Recovery and cleanup | Broader reliability verification | Fault experiments, restoration, cancellation, stale release rejection, and resource inventories |
| Developer portal | Web interface using the existing API | Lifecycle behavior and authorization work through the interface |
| Demonstration and teardown | Recorded result and cleanup | Narrated video, transcript, reviewed evidence, actual costs, and final cloud inventory |

## Rules throughout the build

Measure provisioning, manual effort, deployment speed, and recovery outcomes from the first applicable operation. Record actual results and a comparable manual baseline when available.

Introduce failure experiments with every component, then broaden the accumulated experiments as the lifecycle comes together.

Implement the security, logging, reconciliation, and recovery needed for the database-free AWS lifecycle before expanding scope. Additional database options, runtimes, environments, and portal features wait for that milestone.

Update the build log after meaningful changes with the reason, verification, problems, evidence, and remaining work. Distinguish planned, implemented, and verified behavior.
