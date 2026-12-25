# Completion and retention

Full project acceptance is still pending. Keep the existing roadmap order and distinguish implemented behavior, simulated checks and actual cloud evidence. The AWS demonstration environment was torn down on November 29, 2026, so its results are historical. Earlier one-use writer approvals are consumed. Building the platform in a new account was approved on December 25, 2026, and so was the deletion of services that the owner confirms in the portal by typing their name. Taking down the shared environment needs its own approval.

| Acceptance item | Verified position | Remaining condition |
| --- | --- | --- |
| Local development, API, catalog and workflow recovery | Implemented and covered by complete source verification | Preserve reproducible setup and independent learning/reproduction evidence |
| AWS foundations and delivery | Created and verified in two earlier accounts. [Running in the new account](../evidence/aws-install/README.md) with fresh identities and state | Keep it running until the owner decides otherwise |
| Actual service create and subsequent release | Verified in three accounts. [Create](../evidence/aws-install/aws-create-check.json) and [release](../evidence/aws-install/aws-release-check.json) in the new account passed on December 25 | Done. Keep these facts separate from a later removal |
| Web services from the portal | [Carried out automatically](SERVICE_REQUESTS.md#the-first-one). Requests from the portal became running services in the new account on December 25, and a confirmed deletion was carried out | Done for creation and deletion. A requested release still needs the operator's commands |
| Developer portal | Implemented, connected read-only workspaces and scoped browser/accessibility checks recorded | Final owner screenshots/video; VoiceOver remains deferred by owner choice |
| CI runtime | [Five machines in parallel](CI_RUNTIME.md), about 13 minutes, and the same files are not tested twice. All checks [pass](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51818446544) for `main` at `4ca18e8` | Keep `main` green. New services are built from it |
| Retained helper recovery | Closed with the retired environment. The successor never started, and its records are kept as history | A first attempt in the new account with its own identities and records |
| Physical writer barriers | Both writers could write and were then refused by AWS, with their running and with new sessions, in the [first live check](WRITER_CHECK.md#the-first-live-check). The accepted work was compared with the catalog before anything was deleted | Done |
| Ordered service removal and recovery | [One live service was removed](SERVICE_REMOVAL.md#the-first-live-removal) in order, with a killed and continued program and a separate search for leftovers. [Report](../evidence/aws-install/portal-deletion-check.json) | Done. Killing Terraform itself in the middle was only simulated |
| Other kinds of services | A machine, a database, a bucket and a queue come from [reviewed templates](SERVICE_TEMPLATES.md). Request, approval, comparison, removal and refusal pass with a real catalog and a simulated account | One approved creation and removal of each kind on AWS |
| Demonstration and learning | Evidence/capture instructions and separate learning repository exist | Actual owner recording, derived transcript/chapters, final original captures and independent exercises/reproduction |
| Resource retention and costs | The [retention audit](RESOURCE_RETENTION.md) describes the retired environment before its teardown | Set spending limits and retention rules for the new account; separate approval for any cleanup or teardown |

Connecting a web service to a database, expanded runtime/environment support and broader hosting scope remain deferred under the existing priority to finish the database-free lifecycle first. Do not call the project complete merely because CI is green or a recovery review passes. The recording, the final pictures and an independent reproduction are still open.

[Roadmap](ROADMAP.md), [current status](PROJECT_STATUS.md), [CI verification](CI_RUNTIME.md), [resource retention audit](RESOURCE_RETENTION.md), [actual new-account evidence](../evidence/aws-rebuild/README.md), [capture/video instructions](PORTAL_WALKTHROUGH.md).
