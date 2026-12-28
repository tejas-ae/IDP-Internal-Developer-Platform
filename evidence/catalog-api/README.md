# Who may ask for what

October 14, 2026, on one machine, with the real command line and a real sign-in.

| What was tried | Result |
| --- | --- |
| The same request, eight times at the same moment | One request was recorded |
| Six different requests for one name at the same moment | One was accepted |
| Somebody from another team, a reader, an invalid sign-in | Refused |
| A failure while saving | Nothing stayed half saved |
| A new API process and a restarted database | Both still knew the accepted request, after 0.66 and 1.66 seconds |

All 44 tests passed, and an answer took 0.19 seconds. Reports: [the check](verification.json) and [its environment](environment-check.json).

**What this does not show:** creating something. At that time a request was only written down.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/catalog-api/README.md)
