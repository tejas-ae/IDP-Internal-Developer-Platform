# Continue after closed-history retention

On October 28, one approved local window resumes the exact original workflow server, then stops before recording any service change: its original completed release run returns `NOT_FOUND`. The service stays generation two, desired present, with zero deletion executions/actions. No SQL-only worker starts and no cloud change occurs. The failed execution record and original backups remain intact.

The namespace currently retains closed history for **86,400 seconds**. The original release completed on October 16. Its execution is absent from both the pre-restart SQLite backup and the current original file. This is consistent with retention; the exact historical deletion event is not independently observed. Temporal [documents retention as the period for keeping closed execution history](https://docs.temporal.io/self-hosted-guide/namespaces).

## Retained completion evidence

The original 33-event export still matches the [October 16 independent audit](../evidence/service-releases/aws-release-independent-audit.json), including SHA-256 `9cdf9a95a7a16101966ba034b88cf7cba92c01a4ab15cbd26587ad7aca9a2ec9`. Its original run, memo and terminal result match the current original catalog and the independently saved catalog export. Offline deterministic replay passes with the existing release workflow. The original namespace identity matches, and its current running-workflow inventory is empty. [Dated reconciliation receipt](../evidence/service-deletions/holder-activation-reconciliation-check.json).

This validates saved completion evidence. It does not recreate live history, restore a database, supply a new credential or establish application health.

## Proposed local continuation

The first approved window has stopped. A fresh, separately approved window would:

1. Recheck the exact original server, backups, selectors, SQL functions, generation-two catalog and verified SQL-only worker image.
2. Recheck the original namespace identity, one-day retention, exact missing run, empty running-workflow inventory and unchanged exported completion; replay that export offline again.
3. Record the same reviewed generation-three removal intent and immutable ownership plan in one local transaction.
4. Start the one SQL-only worker on this service's queue and dispatch its matching workflow. A mismatched claim rolls back inside the database transaction.
5. Stop at the first `writers_fenced` reservation. Admit no proof and advance no removal step.

The prepared controller's check mode passes without writes. Execution remains pending. This continuation includes no server replacement, history import, AWS/IAM/Kubernetes change, proof admission, resource deletion or shared teardown. Failure preserves its new execution record alongside the first attempt, with no automatic retry or restoration. Final shared teardown still requires fresh explicit approval.
