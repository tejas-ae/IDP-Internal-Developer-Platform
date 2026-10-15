# Infrastructure Ownership

Bootstrap owns protected state storage. Foundation owns shared networking, EKS and system dependencies. Each service has separate resource state identified by its stable UUID. An operator-owned identity root manages that service's runner role, boundary and Pod Identity association in a different state key.

The shared foundation and backend are deployed. Five addons are active, and dated experiments verify networking, storage, service permissions and restricted selected-plan Jobs. [AWS setup](../docs/AWS_SETUP.md) and [dated evidence](../evidence/aws-foundations/README.md) distinguish configuration, execution, failures and remaining work.

- [Bootstrap storage](bootstrap/README.md)
- [State access contract](modules/state-access/README.md)
- [Shared foundation](foundation/README.md)
- [Runner permission contract](modules/runner-access/README.md)
- [Operator-managed service identity](runner-identity/README.md)
- [Restricted repository Jobs](../docs/TERRAFORM_JOBS.md)
- [Isolated failed-apply experiment](experiments/repository-recovery/README.md)

The service runner cannot change IAM or read operator identity state. Remove workload consumers and service resources before removing identity authority. A service deletion must never destroy shared foundation/backend resources. State-history retention and final backend removal remain separate teardown decisions.
