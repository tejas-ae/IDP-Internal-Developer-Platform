# Project status

Current checkpoint: October 22, 2026. This is an operator-assisted learning prototype. Original AWS creation and a subsequent release are verified; the full live removal/recovery lifecycle is unfinished. Current AWS health and credit balance have not been refreshed by the portal review.

| Area | Implemented and demonstrated | Remaining boundary |
| --- | --- | --- |
| Design and decisions | Architecture, scoped lifecycle, engineering-review follow-up and separate decision notes | Independent explanation and reproduction |
| Local platform | Docker Desktop foundation, PostgreSQL catalog/outbox, Keycloak teams/scopes, API/CLI, Temporal workflows, retries and local recovery | Durable unattended hosting and broader restore/reconciliation |
| AWS/Kubernetes/Terraform/IAM | Original EKS/network/state/runner setup and scoped create/release experiments | Actual deletion writer barriers, denial/reconciliation and continuous native handoff |
| Delivery | GitHub Actions, pinned image publication/ECR, desired Git, Argo CD/Kubernetes and public endpoint in the original create/release | End-to-end ordered AWS service removal, recovery and independent absence evidence |
| Developer portal | Local signed-in catalog, separate read-only AWS records, service facts, history/reports/replay, architecture, comparison, keyboard search and exact links | Physical-device/signed-in narrow comparison, pending VoiceOver and original capture review; public hosting is not implemented |
| Verification and measurements | Failed checkpoints preserved; original create/release reports, bounded catalog intervals and one 15.893-second release recovery observation | No comparable speedup, complete manual-effort baseline or current-health claim |
| Documentation and evidence | Separate implementation/learning repositories; 74 reviewed original screenshot/report pairs; final capture route and video script prepared | New portal originals, actual video/transcript and independent exercises |
| Learning | 45 lessons plus design reasoning and exercises documented | Answers and independent demonstrations remain unrecorded; expertise is not established by lesson count |

Latest portal [source](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/e23d7cf914a5e2c1cf9086877cccb5b214d6d752) and [hosted run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39764785990) pass 271 tests/build. Actual 390/768 demo-frame and owner-enabled reduced-motion observations are [separately bounded](../evidence/developer-portal/portal-responsive-check.json). Corrected [backend source](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/cc25e0988ab69835acbbb837db5c9825931acbc4) and [hosted receipt](../evidence/service-deletions/ecr-probes-source-run.json) pass 2,915 Python / 49 Terraform mock / six image checks. Focused writer/ECR verification passes 898, including 66 new ECR cases. External responses are simulated; actual holder installation and live denial remain open. The owner chooses to continue without Tailscale; no account/client setup or replacement VPN is required for this implementation. These groups overlap; no new AWS deployment is implied.

## Remaining order

1. Complete real remote holder/bootstrap and reviewed endpoint/identity installation, effective writer-denial probes and accepted-request reconciliation using original journals/controllers. The [holder runtime](WRITER_RUNTIME.md) supplies a runnable holder and bounded listener; the [fixed ECR seam](ECR_WRITE_PROBES.md) now prepares valid requests and one-shot records. Live write-command handoff, private reachability and actual operator/profile installation remain open. Continue without Tailscale; do not substitute another VPN automatically. Previous scoped diagnostic/maintenance approvals are consumed.
2. Complete continuous native lock handoff, actual ordered service removal/recovery and independent absence proof. Local external-removal simulations do not complete this work.
3. Keep [portal screenshots and the actual video](PORTAL_WALKTHROUGH.md) deferred while implementation continues, per the owner's updated priority. Give a fresh explicit capture reminder when ready; review unchanged originals and derive chapters/transcript from the real recording. VoiceOver remains pending by owner choice.
4. Continue optional application database, broader visibility/recovery, hosting/rotation and billing observations in the established roadmap order. The owner explicitly brought the portal forward; it does not erase backend obligations.
5. Complete independent explanations, exercises and reproduction. Keep the environment for the owner's planned features. Final shared teardown requires fresh explicit owner approval; none is given.

[Original AWS create](ENDPOINT_COMPLETION.md#recorded-aws-create-result), [actual subsequent release](../evidence/service-releases/README.md#actual-subsequent-aws-release-verified), [deletion boundary](DELETION_EXECUTION.md), [review follow-up](https://github.com/tejas-ae/internal-platform-learning/blob/main/decisions/REVIEW_CHECKLIST.md) and [build history](BUILD_LOG.md) retain the detailed evidence.
