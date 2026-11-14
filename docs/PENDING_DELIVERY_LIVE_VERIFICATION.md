# Corrected pending-helper verification proposal

Status: owner approved exact publication `cb98a58` and one preclaim continuation at `f3f86fd`. The original window is now claimed and consumed; it stopped at pre-release resource binding, and default cache restoration verified. No further replay is authorized. This new window targets `demo-team/release-75070aaa68ca`. The preceding approved window stopped at local preparation and is consumed. Its source, claims and execution record remain intact.

## Exact binding

- Reviewed scope SHA-256: `00870efc61a4418728997b9b6458c4a4674d322e141fec48dea890f83c022279`.
- Verified implementation: `6f03573054292cc6ff47fdd8dd3883f6424e21f0`.
- Controller SHA-256: `a36705cacd1c8a3fd9e3b14b7c457ab73c2d58e7b17247f0e47699387d207bd8`.
- Canonical proof: `verified-sources/6f03573054292cc6ff47fdd8dd3883f6424e21f0`.
- New private records: `writer-pending-helper-window-2` and `writer-pending-helper-cache-2`.
- Consumed predecessor scope: `d5c47f9e131bb746283eace548cac8bd33838d5de62b95e6c26eb94a7526f5fa`; its execution SHA-256 is explicitly bound into the new scope.

[Full verification](../evidence/aws-rebuild/writer-startup/pending-parent-source-verification.json) passes 4,841 Python tests, 49 Terraform checks and 28 container checks, matching all 466 source inputs. The three directory regressions use the actual delivery component through the controller with simulated services: missing parents succeed; insecure parents and an existing leaf refuse.

The complete private `writer-pending-helper-window-2/window-review.json` binds identities, original action, helper/image, historical records, catalog, TLS/tools, fresh cache requests, resource targets and limits. It stays private. A publication approving this proposal must contain the exact controller bytes; execution reconstructs the current scope and consumes one exclusive claim only after it matches.

## Preparation now completed

Actual native review and a separate fresh-process reconstruction produce the identical scope with zero cloud changes. Eleven preparation locks and seven creation locks reject competing descriptors. The same helper remains Pending/unstarted, its configuration Secret is absent, and its local configuration send is unprepared. Caching is default Active/Ready generation nineteen. Eight actual failed deliveries and the unused no-grant/no-step journal remain checked. All ninety-seven intake files, eighty-four older histories, twenty-five catalog snapshots and 418 runtime inputs match. The existing coordinator remains empty/unclaimed; the new delivery leaf and all approval/execution records are absent. [Native proof](../evidence/aws-rebuild/writer-startup/pending-parent-native-preflight.json).

The two canonical delivery parent directories have also been created locally at mode 0700 and their canonical paths/ownership verified. No delivery leaf, journal, grant or coordinator claim was created. Future execution validates these parents again and keeps leaf creation exclusive. [Local prerequisite proof](../evidence/aws-rebuild/writer-startup/pending-parent-local-prerequisites.json).

Read-only GETs on the actual selected helper model two authentication contexts at **14.990 seconds** against the unchanged thirty-second limit. TLS/TokenReview, other setup and latency variance are excluded. Actual timed startup and effective writer denial remain unproven. [Timing](../evidence/aws-rebuild/writer-startup/pending-parent-readonly-timing.json).

## One permitted window, if approved

| Effect | Maximum scope |
| --- | --- |
| Helper | Reuse the exact existing Pod/image; zero Pod creates/deletes and zero existing-Secret deletions |
| Local preparation | Validate the private parents; initialize one distinct delivery leaf and the reviewed empty coordinator, with one configuration-send reservation |
| GitHub holding path | One private fetch secret and one holding workflow dispatch |
| Helper configuration | One configuration Secret; this starts the existing helper's timed process |
| Private S3 delivery | One bootstrap object and four bounded transport objects |
| Credential samples | Four old/later samples |
| Service-only probes | ECR baseline writes and sixteen publisher denials; two read-only runner-state denials |
| Service-only denies | Two existing-role inline deny policies and one existing-repository deny policy |
| Credential caching | Temporarily disable and restore defaults through two shared-agent rollouts |

Request/startup/handshake/release/session limits stay 15/60/30/240/900 seconds. Cache updates wait up to thirty seconds for one SDK attempt; each cache process is bounded to 720 seconds for preparation, polling and readiness checks. Static source/resource binding and attachment/TLS preparation precede configuration release; native process start is still charged.

## Tradeoffs and stopping

Agent rollouts may briefly interrupt new credential requests. The three denies intentionally block this service's publishing/infrastructure work. Failure may retain local claims/journals, helper configuration/process state, private job/secret/transport and partial deny policies. Unknown cache responses remain unresolved and are never resent; conditional default restoration requires this window's verified application acknowledgment. Any failure stops for review without automatic retry or cleanup.

No helper replacement, new image/repository, permission grant, SQL proof admission, application removal or shared teardown is included. Success establishes writer checks only. Keep all preceding failed and uncertain records intact. These read-only results and this proposal are not execution approval.

## Initial preflight transport stop

The approved launcher passes local provenance checks, but native preparation stops during a publisher-role IAM read with `sdk_transport_read_failed`, before `execute_combined` creates its exclusive claim. The initial launcher intent, stderr and unsuccessful return remain retained. No cache/holder/job/policy operation occurs. A separate read-only audit later succeeds and verifies unchanged resources, all ninety-seven file pins and twenty-five catalog snapshots. The original transport root cause is not established.

At that initial stop, the window approval existed while its execution claim did not; the later claimed result below supersedes that checkpoint. This is distinct from a claimed window stopping after partial effects. Neither state permits silent replay under the published no-automatic-retry rule. [One proposed preclaim continuation](PENDING_PREFLIGHT_CONTINUATION.md) preserves the original approval and failed diagnostics and adds no second set of effects. It remains unapproved.

## Claimed window result

The separately approved preclaim continuation now claims and executes this window once. Actual effects include two cache rollouts, one private fetch secret/holding job, a distinct local delivery branch, the complete coordinator and a reserved configuration send. Resource binding stops before Secret delivery on `secret_release_effects_not_started`. Independent readback confirms default cache Ready generation twenty-one, Pending/unstarted helper/Secret absence, healthy application, absent denies and zero credential/probe records. The holding job is completed with failure. Preserve all claims, the reserved send and the original failed preflight. [Diagnosis, actual evidence and required offline correction](PRE_RELEASE_RESOURCE_BINDING.md). No further live retry or teardown is authorized.
