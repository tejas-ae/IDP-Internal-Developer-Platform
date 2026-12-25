# Completion and retention

Full project acceptance is still pending. Keep the existing roadmap order and distinguish implemented behavior, simulated checks and actual cloud evidence. The AWS demonstration environment was torn down on November 29, 2026, so its results are historical. Earlier one-use writer approvals are consumed. Provisioning a new account, live writer checks, service removal and any later teardown each need their own reviewed scope and explicit approval.

| Acceptance item | Verified position | Remaining condition |
| --- | --- | --- |
| Local development, API, catalog and workflow recovery | Implemented and covered by complete source verification | Preserve reproducible setup and independent learning/reproduction evidence |
| AWS foundations and delivery | Created and verified in two accounts. Nothing is running now | Recreate in a new account with fresh identities and state |
| Actual service create and subsequent release | Verified in both accounts | Repeat in the new account; keep actual facts separate from later removal intent and historical observations |
| Developer portal | Implemented, connected read-only workspaces and scoped browser/accessibility checks recorded | Final owner screenshots/video; VoiceOver remains deferred by owner choice |
| CI runtime | Last complete run on `main`: 5,249 Python / 49 Terraform / 28 container checks at `56c9bc0`. The `7a764a4` run stopped on one timing-sensitive test, since corrected | A complete run of the current source |
| Retained helper recovery | Closed with the retired environment. The successor never started, and its records are kept as history | A first attempt in the new account with its own identities and records |
| Physical writer barriers | Both writers [test their own block](WRITER_CHECK.md) in a complete simulated run. No live attempt reached a denial check | One live check in the new account, including accepted-work reconciliation |
| Ordered service removal and recovery | The request, the seven recorded steps and the completion workflow run locally with synthetic cloud results. [No AWS command is connected to the steps](DELETION_EXECUTION.md) | An AWS executor for each step on top of the [lock handoff](STATE_LOCK_HANDOFF.md), then approved ordered removal/recovery and independent absence proof |
| Demonstration and learning | Evidence/capture instructions and separate learning repository exist | Actual owner recording, derived transcript/chapters, final original captures and independent exercises/reproduction |
| Resource retention and costs | The [retention audit](RESOURCE_RETENTION.md) describes the retired environment before its teardown | Set spending limits and retention rules for the new account; separate approval for any cleanup or teardown |

Optional application database, expanded runtime/environment support and broader hosting scope remain deferred under the existing priority to finish the database-free lifecycle first. Do not call the project complete merely because CI is green or a recovery review passes. Destructive acceptance work is pending approval, not passed or silently waived.

[Roadmap](ROADMAP.md), [current status](PROJECT_STATUS.md), [CI verification](CI_RUNTIME.md), [resource retention audit](RESOURCE_RETENTION.md), [actual new-account evidence](../evidence/aws-rebuild/README.md), [capture/video instructions](PORTAL_WALKTHROUGH.md).
