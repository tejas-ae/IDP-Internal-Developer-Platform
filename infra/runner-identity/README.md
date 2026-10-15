# Operator-managed Runner Identity

This root owns four resources for one stable service UUID: the permissions boundary, role, inline access policy and EKS Pod Identity association. It reuses the reviewed `runner-access` contract. The role is created with its boundary attached; the association depends on access-policy creation. Session tags remain enabled for the exact cluster/namespace/service-account trust conditions.

The selected non-root foundation operator executes this root. The service runner still has no IAM administration or PassRole grant. Namespace/service-account/admission setup remains a separate operator responsibility; creating an association alone does not create Kubernetes objects.

## State and ordering

Private backend input selects `operator/identity/services/<uuid>/terraform.tfstate`. Service resources use `services/<uuid>/terraform.tfstate`. The role's scoped S3 permissions cannot reach the operator key. Both use the existing encrypted, versioned bucket with lockfiles. State, actor/account identifiers, plans and policy observations remain private.

The operator helper accepts initial creates/no-ops or exact deletion of these four addresses. It rejects updates/replacement, another resource/name, missing ownership, changed source/inputs/backend/actor, untracked name collisions and expired or altered plan selections. Apply requires the selected checksum and rechecks the same bindings. Normal tag or permission maintenance requires a separately implemented review mode; it is not silently accepted here.

Identity deletion requires the service namespace and repository to be absent and service state to be absent or verified empty. This removes workload consumers first. It does not independently revoke already issued sessions or establish a credential-revocation SLA. The root does not force-detach unexpected managed policies.

## Commands

In Terminal at the project root, replace `<service-uuid>` with the catalog's stable lowercase UUID:

```text
.venv/bin/python scripts/operator_terraform.py plan --profile identity --service-id <service-uuid>
.venv/bin/python scripts/operator_terraform.py apply --profile identity --service-id <service-uuid> --checksum <selected-plan-sha256>
.venv/bin/python scripts/operator_terraform.py show --profile identity --service-id <service-uuid>
```

After service cleanup, prepare a new `plan` with `--mode delete`, inspect its exact four-delete scope, and apply that new checksum. Do not reuse an earlier create selection. The thirty-minute review window does not restart when a saved report is reopened.

Private process records block another plan/apply while an original writer has unresolved status. The apply observer has no automatic kill deadline. If contact is interrupted, inspect the original PID/process and state before reconciliation. A general interrupted-process reconciliation command is not implemented; do not edit a running journal to bypass this guard.

Exact state versions are backed up outside the checkout under `.private-recovery/operator/identity/<uuid>/`. Apply receipts retain partial results. Empty final state and its version history are deliberately retained for audit/recovery and later owned teardown; removing IAM resources does not erase history.

## Verification and manual proof

`make terraform-check` includes mock identity composition/ownership cases. `make operator-recovery-check` is the separate real lifecycle experiment. Its private journal refuses another incomplete fixture; inspect/reconcile that original rather than generating another service UUID.

After the actual experiment, clear Terminal with Command–K and run `make operator-recovery-review`. Use Shift–Command–4 to capture only sanitized source/service/times, passing checks, identity/recovery groups, timings and limitations. Save the original as `evidence/aws-foundations/screenshots/operator-recovery.png`. Review original pixels and report bindings before publishing. It reopens recorded results, not a new deployment.

References: [pinned association resource](https://github.com/hashicorp/terraform-provider-aws/blob/v6.68.0/website/docs/r/eks_pod_identity_association.html.markdown), [Pod Identity trust tags](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-role.html).
