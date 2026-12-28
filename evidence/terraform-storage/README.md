# One service cannot read the state of another

October 14, 2026, on AWS. In its state, Terraform writes down what exists. Every service has one of its own, and all of them are in one bucket.

| What was tried | Result |
| --- | --- |
| Two programs write to the same state | The second one was refused |
| Two programs write to different states | Both could work at the same time |
| Reading the state or the lock of another service | Refused |
| Deleting its own state, reading earlier versions, changing the bucket | Refused |
| The settings of the bucket | [Versioned, encrypted, closed to the public, TLS only](storage-status.json) |

The report has [21 of 21 conditions](live-state-check.json). In the [first run](initial-state-check.json) one failed, because the check had expected three saved versions where two are right. Six new resources came from [one reviewed plan](bootstrap-plan-review.json).

Pictures: [the plan](screenshots/bootstrap-plan.png), [the settings](screenshots/storage-controls.png), [the first run](screenshots/initial-locking-and-isolation.png), [the second run](screenshots/locking-and-isolation.png).

**What this does not show:** the Terraform job in the cluster. That is in [the next step](../aws-foundations/README.md).

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/terraform-storage/README.md)
