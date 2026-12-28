# The first way to delete

October 16 to 31, 2026, in the first AWS account. A service should only be deleted when it is certain that nobody can write to it any more. On one machine that worked. On AWS, this way never got past its first step.

Today it is done in a [simpler way](../../docs/DELETING.md). The [first real deletion](../aws-install/portal-deletion-check.json) followed on December 25.

| What was tried | Result | Report |
| --- | --- | --- |
| The whole deletion on one machine, with invented answers from AWS | It stopped at its first proof, was continued and finished: 15 of 15 | [Stop](execution-check.json) · [End](execution-recovery-check.json) · [Second look](execution-recovery-independent-audit.json) |
| An inventory of a real service, only reading | 20 of 20, after a first try in which the check itself was wrong | [First](aws-preparation-check.json) · [Second](aws-preparation-recovery-check.json) |
| AWS refuses whoever publishes images | It did, also in a session that had been allowed shortly before. The report ends as failed at the next step, the repository | [Report](publication-fence-recovery-check.json) |
| The repository refuses new images | It did, at the fourth try. The report counts 16 of 17, because the check had expected another answer for a missing layer | [Report](publication-fence-approved-diagnostic.json) · [Second look](publication-fence-approved-independent-audit.json) |
| Update two catalogs that are in use | Twice, and every row stayed. Before that, both backups had been restored as a rehearsal | [October 17](catalog-window-reconciliation-check.json) · [October 18](catalog-adoptions/fb567a64079b.json) |
| A place in the cluster for the check of the writers | Made at the third try, never started | [First](holder-native-install-attempt-check.json) · [Second](holder-projection-native-attempt-check.json) · [Third](holder-native-installed-check.json) |
| AWS refuses every writer | Three attempts on October 31. Each one stopped before a key was handed out | [First](live-writer-window-execution.json) · [Second](publisher-recovery/execution.json) · [Third](publisher-continuation/execution.json) |

**Why it was given up:** a program on the Mac, a job on GitHub and a program in the cluster had to meet within one minute. Every fault ended an attempt safely, and nothing of the service was ever deleted. But it took more and more parts to repair the parts before. The story goes on in [the second account](../aws-rebuild/README.md#blocking-the-writers).

About 400 reports are in this folder. Most of them are tests of single parts, and names that begin with `holder`, `writer`, `publisher` or `runner` belong to the last two lines of the table. The 57 original pictures are in [screenshots](screenshots).

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/service-deletions/README.md)
