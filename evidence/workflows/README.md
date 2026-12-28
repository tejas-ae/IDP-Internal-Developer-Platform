# A killed program goes on where it stopped

October 14, 2026, on one machine. Each program was ended at the worst possible moment.

| What was ended | What came of it | Time |
| --- | --- | ---: |
| The program that hands requests over, right after it had started the work | It found the same work again | 2.1 s |
| The worker, after it had saved its preparation | The second try used what was saved | 11.0 s |
| Temporal, which remembers every step | The waiting request and its history were still there | 1.3 s |
| The worker, after it had saved the success | The first result came back, although the service could not be reached any more | 14.0 s |

A wrong address never counted as a success, and the same work could not be started a second time. The report has [12 of 12 conditions](verification.json).

**What this does not show:** a real service. A small local web server stood in for it.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/workflows/README.md)
