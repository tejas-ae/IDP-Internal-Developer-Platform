# Everything once more, in a second AWS account

November 2026. The question was whether the platform can be built again somewhere else. It can, up to the deletion. The account was taken down at the end of the month.

| What was tried | Result | Report |
| --- | --- | --- |
| Network and cluster | 50 new resources, one healthy machine, all six system Pods ready | [Report](verification.json) · [Prices](cost-estimate.json) |
| Network rules and disk | 12 of 12 | [Check](runtime/verification.json) |
| Argo CD, routing controller and catalog | Ready | [Check](delivery/verification.json) |
| Create a service | 5 of 5, in 354 seconds from the request to the result | [Check](service-create/verification.json) |
| Release its second version | 12 of 12, in 70 seconds. A worker was ended on purpose, and its replacement gave the result after 15.8 seconds | [Check](service-release/verification.json) |
| Show both in the portal, only for reading | 43 of 43, directly and through the portal | [Direct](portal-connection/direct-http-check.json) · [Portal](portal-connection/proxy-http-check.json) |
| Show their reports as well | 53 of 53, both ways | [Direct](report-cards/direct-http-check.json) · [Portal](report-cards/proxy-http-check.json) |
| An inventory before the deletion, only reading | 20 of 20 | [Check](removal-preparation/verification.json) |
| Look for parts that nobody uses | Nothing was deleted | [Report](retention/unused-resource-audit.json) |

## Blocking the writers

Before a service is deleted, AWS has to refuse everybody who could write to it. The [way from October](../service-deletions/README.md) was repaired and tried again fifteen times between November 2 and 21, and it never got that far. Seven attempts ran into time limits of their own, most of them a minute or less. Others met a failed request, a missing folder or a wrong assumption. In none of them was a key handed out, and nothing of the service was deleted.

| Day | Attempts |
| --- | --- |
| November 2 and 3 | [1](writer-startup/live-window-execution.json) · [2](writer-startup/successor-window-result.json) · [3](writer-startup/fresh-source-window-result.json) |
| November 5 to 11 | [4](writer-startup/combined-window-execution-result.json) · [5](writer-startup/successor-window-execution-result.json) · [6](writer-startup/prepared-startup-window-outcome.json) · [7](writer-startup/unstarted-helper-window-outcome.json) · [8](writer-startup/prepared-recovery-window-outcome.json) |
| November 13 to 16 | [9](writer-startup/observed-window-cache-timeout-result.json) · [10](writer-startup/pending-helper-window-execution-result.json) · [11](writer-startup/pending-parent-window-execution-result.json) · [12](writer-startup/binding-helper-live-window-outcome.json) · [13](writer-startup/unsent-binding-window-live-outcome.json) |
| November 18 and 21 | [14](writer-startup/retained-helper-fresh-observations.json) · [15](writer-startup/frozen-entry-observed-attempt.json) |

What it taught: a check that needs three programs in three places at the same minute is too complicated. In the [way of today](../../docs/DELETING.md), one short job for each identity sends real requests, sees them work, and sees them refused after the block. It [worked in December](../aws-install/portal-deletion-check.json).

## The folders

`writer-startup`, `writer-selection` and `holder-publication` belong to these attempts. The folders called `operators` hold the programs that were used at that time. They are a record and not a tool, because they need private files of an account that is gone.

**What this does not show:** a deletion, HTTPS, and restoring a backup.

The long texts: [overview](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/aws-rebuild/README.md), and one in [every folder](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/tree/0566472/evidence/aws-rebuild).
