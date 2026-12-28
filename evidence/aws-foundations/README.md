# The first network and cluster on AWS

October 14 and 15, 2026, in an AWS account that is not used any more.

| What was tried | Result | Report |
| --- | --- | --- |
| Network and cluster | 50 new resources from one reviewed plan, in 13 minutes and 12 seconds | [Plan](foundation-plan-review.json) · [Apply](foundation-apply.json) · [Status](foundation-status.json) |
| DNS and storage agents | All system Pods ready, at the third try | [Status](system-addons-status.json) |
| Network rules and disk | 9 of 9: a forbidden request and the metadata address time out, and data outlives its Pod | [Check](runtime-check.json) |
| What the Terraform job may do | 25 of 25: only its own service, even if somebody gives it more rights by mistake | [Check](runner-identity-check.json) |
| Terraform inside the cluster | 30 of 30: it applies exactly the reviewed plan, refuses a changed one, and a lost answer starts nothing twice | [Check](terraform-job-check.json) |
| A failure in the middle of Terraform | 20 of 20: the resource was found again and not made a second time | [Check](operator-recovery-check.json) |
| The program that watches the job is killed | 18 of 18: its replacement found the same job after 13 seconds | [Check](cloud-workflow-check.json) |

## What failed first

| Attempt | Reason | Report |
| --- | --- | --- |
| DNS and storage agents | A setting was there twice | [Apply](system-addons-apply.json) |
| Their repair | The storage agent could not reach an address that it needs, and gave up after 20 minutes | [Apply](initial-storage-repair-apply.json) |
| Network rules and disk | The test itself was wrong, and its image could not be loaded | [Check](initial-runtime-check.json) |
| Rights of the job, twice | The test began before the identity was there, and then a tool was missing | [First](initial-runner-identity-check.json) · [Second](runner-identity-injection-attempt.json) |

## What it costs

About $7.83 a day for the network, the cluster and one machine, calculated from [the public prices](cost-estimate.json). It is an estimate and not a bill.

Eleven original pictures are in [screenshots](screenshots). The files with `captures` in their names say which report each of them belongs to.

**What this does not show:** more than one machine, the loss of a zone, and restoring a backup.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/aws-foundations/README.md)
