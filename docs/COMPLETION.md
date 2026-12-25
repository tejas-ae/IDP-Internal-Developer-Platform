# Completion and retention

Full project acceptance is still pending. Keep the existing roadmap order and distinguish implemented behavior, simulated checks and actual cloud evidence. The AWS demonstration environment was torn down on November 29, 2026, so its results are historical. Earlier one-use writer approvals are consumed. Building the platform in a new account was approved on December 25, 2026. Live writer checks, service removal and any later teardown each need their own reviewed scope and explicit approval.

| Acceptance item | Verified position | Remaining condition |
| --- | --- | --- |
| Local development, API, catalog and workflow recovery | Implemented and covered by complete source verification | Preserve reproducible setup and independent learning/reproduction evidence |
| AWS foundations and delivery | Created and verified in two earlier accounts. [Running in the new account](../evidence/aws-install/README.md) with fresh identities and state | Keep it running until the owner decides otherwise |
| Actual service create and subsequent release | Verified in three accounts. [Create](../evidence/aws-install/aws-create-check.json) and [release](../evidence/aws-install/aws-release-check.json) in the new account passed on December 25 | Done. Keep these facts separate from a later removal |
| Web services from the portal | [Carried out automatically](SERVICE_REQUESTS.md), step by step with the status in the portal. Tested with a real catalog and simulated outside steps | One request from the portal on AWS |
| Developer portal | Implemented, connected read-only workspaces and scoped browser/accessibility checks recorded | Final owner screenshots/video; VoiceOver remains deferred by owner choice |
| CI runtime | 5,747 Python / 49 Terraform / 28 container checks [pass](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51759388406) on `main` at `043addd`. The earlier `7a764a4` run stopped on one timing-sensitive test, since corrected | Keep `main` green. A second release needs a second verified commit |
| Retained helper recovery | Closed with the retired environment. The successor never started, and its records are kept as history | A first attempt in the new account with its own identities and records |
| Physical writer barriers | Both writers [test their own block](WRITER_CHECK.md) in a complete simulated run. No live attempt reached a denial check | One live check in the new account, including accepted-work reconciliation |
| Ordered service removal and recovery | [Every step is connected to AWS](SERVICE_REMOVAL.md) and passes with a real catalog and a simulated account, including a stop at each outside call | One approved removal in the new account, with an interruption, recovery and the separate absence proof |
| Other kinds of services | A machine, a database, a bucket and a queue come from [reviewed templates](SERVICE_TEMPLATES.md). Request, approval, comparison, removal and refusal pass with a real catalog and a simulated account | One approved creation and removal of each kind on AWS |
| Demonstration and learning | Evidence/capture instructions and separate learning repository exist | Actual owner recording, derived transcript/chapters, final original captures and independent exercises/reproduction |
| Resource retention and costs | The [retention audit](RESOURCE_RETENTION.md) describes the retired environment before its teardown | Set spending limits and retention rules for the new account; separate approval for any cleanup or teardown |

Connecting a web service to a database, expanded runtime/environment support and broader hosting scope remain deferred under the existing priority to finish the database-free lifecycle first. Do not call the project complete merely because CI is green or a recovery review passes. Destructive acceptance work is pending approval, not passed or silently waived.

[Roadmap](ROADMAP.md), [current status](PROJECT_STATUS.md), [CI verification](CI_RUNTIME.md), [resource retention audit](RESOURCE_RETENTION.md), [actual new-account evidence](../evidence/aws-rebuild/README.md), [capture/video instructions](PORTAL_WALKTHROUGH.md).
