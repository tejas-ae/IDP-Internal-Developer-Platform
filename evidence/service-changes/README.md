# Of two changes at the same moment, only one is accepted

October 16, 2026, on one machine.

| What was tried | Result |
| --- | --- |
| A release and a deletion of the same service at the same moment | The deletion was accepted, and the release was refused |
| The API is restarted, and the same request comes again | It got the first answer |
| A failure while saving | Nothing stayed half saved, and the next try worked |
| The results from before | Unchanged |

The report has [18 of 18 conditions](request-check.json), and a second look at the catalog [14 of 14](request-readback.json). [The picture](screenshots/request-checks.png) shows the summary.

**What this does not show:** carrying a change out. The services in this check were invented, and the first [release](../service-releases/README.md) came a few hours later.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/service-changes/README.md)
