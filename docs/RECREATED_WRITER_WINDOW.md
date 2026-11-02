# Local writer-gate window for the recreated service

The new-account service `release-75070aaa68ca` remains generation two, desired present, after twenty actual ownership/backup checks. The original workflow server is running, its completed release history verifies, and the unstarted SQL-only worker passes eight offline checks. [Evidence](../evidence/aws-rebuild/removal-preparation/README.md).

## Proposed scope

For this one service only:

1. Accept one generation-three removal intent in the existing new local catalog and activate its immutable AWS-mode ownership plan.
2. Start one verified SQL-only worker on the service's existing Docker network and deliver only its workflow through the original server.
3. Once the operation is running, reserve `writers_fenced` exactly once, verify that first gate and stop. Admit no writer proof and advance no further step.

This changes catalog intent and starts one retained local worker. The service's next lifecycle work waits at that gate. It makes no AWS/IAM/Kubernetes change, issues no writer credential, creates no holder or publishing job, and deletes no resource. It does not restart the original server or restore/import history. Final shared teardown remains separately unapproved.

Failure can leave accepted intent, a running worker or a reserved first action. The exclusive claim and durable stage records remain retained; uncertain effects cannot be automatically repeated or cleared. Fresh matching preflight is required at execution. Existing one-use approvals belong to historical old-account attempts and do not cover this new service.

## Reviewed source and pins

The [actual read-only review](../evidence/aws-rebuild/removal-preparation/local-window-review.json) pins the private proposal, SQL plan, exact controller and helper. The [complete controller](../evidence/aws-rebuild/removal-preparation/local-window.py) checks current generation, original shared-catalog identity, SQL function definitions, plan hash, backup hashes, original server identity/mounts, exact image inputs and the restricted worker command. Its [selection adapter](../evidence/aws-rebuild/removal-preparation/new_selection_reviewed.py) pins the genuine release/initial-preparation files and refuses changes. The final reviewed controller SHA-256 is `6ec0143bf0d87eb75654dc8a48c04d15e4f41be3d1b29cccf28d3681a7c61530`; the SQL-plan digest is `407d49df09b9e36bd56c39970c688ea55abb3f42090b7c2a39b5a7922f66a1da`.

Seven isolated [controller tests](../evidence/aws-rebuild/removal-preparation/test_local_window.py) pass, including the complete call sequence and uncertainty/replay failures. Native preflight passes separately. Runtime modules remain the already hosted-verified source `a62439f`; this operator preparation does not establish actual gate execution, holder authentication, effective denials, state-lock handoff or removal.

The owner subsequently approves this exact local-only window once. The [actual result](../evidence/aws-rebuild/removal-preparation/local-window-execution.json) verifies generation-three intent, one running original workflow, one reserved `writers_fenced` action and zero proofs. The worker is running with its restricted SQL-only configuration; the original workflow server is not restarted. Twenty catalog tables remain identical; changes in the other five are limited to this selected service. The existing generation-two endpoint still returns HTTP 200. This approval is consumed; no activation is replayed.

New intent resets catalog health to `unknown` and its observation time to null, as defined by the existing SQL function. That is distinct from the independently healthy older workload. The initial readback comparison omits this reset and stops; its original failure remains, and a separate corrected read passes. No state-changing effect is repeated. Actual holder authentication/denial, lock handoff and removal remain unfinished. Final screenshots/video stay deferred, and shared teardown remains unapproved.
