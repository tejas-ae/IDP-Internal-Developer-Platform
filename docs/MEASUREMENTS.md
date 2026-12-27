# Measurement Definitions

Record observations from the first applicable operation. Separate simulated, local, and AWS results. An estimate or unmeasured benefit is not a measured outcome.

| Measure | Start | End | Additional context |
| --- | --- | --- | --- |
| Service provisioning | Request accepted durably | Running service verified through its endpoint | Infrastructure, build, and deployment portions when available |
| Deployment speed | Trusted release accepted by the platform | Expected release verified through its endpoint | Commit-to-endpoint time separately, including CI |
| Recovery | Controlled fault injected or failure first detected | Required behavior restored and verified | Fault, automatic actions, manual actions, and final resource inventory |
| Manual effort | Human starts an intervention | Human finishes active work | Active minutes and count of interventions; do not count unattended waits as active work |

For every result include environment, source revision or input checksums, start and end times, sample count, concurrency where relevant, outcome, and evidence. A single sample describes that run; it does not establish a performance objective.

The local foundation records catalog startup and record recovery after restart and replacement. These observations cover database behavior; service provisioning and application deployment need their own measurements. Unavailable measures remain null or explicitly unmeasured.

Establish a manual reference when an equivalent task is actually performed. Compare matching scope and environment. Do not infer time saved from an assumed manual baseline.

The catalog API experiment separately measures CLI request acceptance, API process recovery, and catalog restart recovery. Acceptance starts when the CLI create process launches and ends when it receives durable acceptance. API recovery starts before stopping its process and ends when the replacement returns the original operation. Catalog recovery starts before restart and ends after reading that operation and its pending handoff. These measures do not represent service provisioning or application deployment. See [the local results](../evidence/catalog-api/README.md).

Workflow recovery intervals start immediately after killing the selected dispatcher or worker and include starting its replacement. Dispatcher recovery ends when the original run is acknowledged. Preparation recovery ends at `waiting_deployment` with one receipt. Completion recovery ends when Temporal returns the already committed result. Temporal restart recovery starts before server shutdown and ends when the persisted run is described as running. Single-run results include configured lease and activity timeout waits. The HTTP fixture does not provide a service-provisioning or deployment-speed measurement. See [workflow results](../evidence/workflows/README.md).

Local delivery provisioning spans the catalog's durable acceptance timestamp through the worker's verified real-endpoint completion timestamp. The shared local cluster and Argo CD are already running, and template images are prepared before acceptance. Operator Git-update timing starts before publishing the new desired image and ends after its version is read through a new endpoint forward. Image-repair recovery spans the repair publication through Argo Healthy at the repaired revision; replica-drift recovery spans the scale fault through endpoint verification after self-healing. Local deletion spans application deletion through dependent-resource inventory and removal of its desired configuration. These local operator updates are distinct from a trusted platform release and AWS provisioning. Build/load time is recorded separately.

AWS bootstrap timing starts immediately before applying the selected storage plan and ends after the command returns and private state is backed up. It excludes planning and the later status reads. State contention spans the competing command launch through its lock rejection, including its one-second configured lock wait. Holder completion spans creation of the release signal through the held command's exit. Fixture cleanup covers exact state/lock version and delete-marker removal and final inventory. These intervals use synthetic data-resource states, not service provisioning or a human baseline. [State evidence](../evidence/terraform-storage/README.md) records both the failed initial assertion and corrected experiment.

Registry publication timing starts when the hosted publication script begins and ends after its tested image is uploaded, the manifest/configuration digests are checked and temporary local credential configuration is removed. The broader experiment interval also includes operator preparation, two hosted runs, locked catalog candidate checks and fixture cleanup. Keep both separate from endpoint deployment speed. A rejected branch run measures that failed assumption only. The evidence retains actual UTC bounds, run/attempt/source and one sample; active manual effort, a comparable manual baseline and actual billed charges remain unknown.

The build-result experiment includes actual hosted publication, authenticated artifact import, a verifier exit after commit, re-observation/replay, stale/conflicting/permission checks and owned cleanup. Its whole-fixture UTC interval is recorded. An isolated verifier-recovery interval was not instrumented and remains null; the successful recovery check is an outcome, not a recovery-speed claim.

The Git publication experiment records a replay observation interval from immediately before the recovery publisher call until its catalog resolution returns. This excludes earlier branch readback, deliberate exit detection and gate-denial checks; it is not total fault-to-recovery time or application recovery. The full fixture interval also includes build, admission and cleanup. Active human effort, an equivalent manual baseline, endpoint deployment speed and actual billed costs remain unknown.


AWS GitOps measures Application submission immediately before the operator's Kubernetes apply through the first verified ready/version response, including Argo reconciliation, image pull, health observation and tunnel setup. This starts after build admission and Git publication; it is not catalog acceptance-to-endpoint or public routing time. The first installer retry interval is separate from the earlier failed install and manual pod retries; total installation fault-to-recovery and active human effort remain unknown. Replica-drift repair spans the scale request through a fresh matching endpoint response. Pod-loss repair spans deletion through a different Ready Pod UID, matching image digest and fresh endpoint response. Neither single-replica experiment measures continuous availability or a latency percentile.

Public routing starts immediately before operator route planning/initialization and the exact selected Terraform apply. It ends after AWS reports the current Ready Pod as a healthy IP target and an external client verifies both ready and baked-version responses. This includes ALB provisioning and target health propagation, and excludes earlier image build, admission, Git publication and application startup. Public Pod recovery starts before the UID-selected deletion and ends after replacement UID, current target health and a fresh matching external response. API target-list withdrawal and public HTTP 503 are separately observed because data-plane propagation can lag control-plane reads. The whole disposable experiment also includes hosted jobs and cleanup. None establishes continuous availability, manual effort, a manual speedup baseline or actual billing.

Application-writer recovery starts at accepted-patch readback immediately before the injected child exit and ends when another process observes its applied catalog resolution. It includes intervening gate-denial probes and excludes earlier fixture setup. The monotonic clock is shared by these local processes. The 0.039508s sample measures this paused metadata experiment, not workload recovery, a deployment latency or an availability objective. The full fixture lasts 1.741602s. The retained catalog migration interval, 0.077231s, starts before initialization and ends after retained-row readback, excluding the earlier exported-snapshot backup and archive listing. Active human effort, manual baseline and actual bills remain unmeasured.

Endpoint-completion worker recovery starts immediately before launching the replacement worker and ends when the original Temporal handle returns its committed result: 12.967269s in this local fixture. Proof-to-ack recovery starts after proof/notification commit immediately before verifier exit and ends after final notification acknowledgement: 13.880261s, including accepted signal, result-commit worker exit and replacement. Whole fixture time is 17.412464s and includes setup/cleanup. The actual exported history records a heartbeat retry and sticky workflow-task schedule-to-start timeout; do not interpret restart as immediate task reassignment. These are single local HTTP/SQL/Temporal observations with synthetic deployment inputs, not AWS provisioning/deployment or continuous availability measures. Human effort, manual baseline and actual charges remain unknown. Retained migration plus row readback took 0.071684s, excluding its earlier private backup/listing.

## Observer credential boundary samples

Actual EKS fixture `83562cf9162c` at source `b654b8a` runs from 2026-10-16T05:53:50.862684Z to 05:54:15.276504Z (24.413820s). After binding deletion, absence readback and journal save return, probing both tokens to 403 takes 0.147552s. After account deletion, absence readback and journal save return, polling both to 401 takes 7.026770s. These probe intervals exclude deletion/readback time and are single observations, not revocation latency guarantees. Both invalid tokens are independently rejected before returned expiry; natural expiry is untested. Human effort, comparable manual baseline, actual billed charges and AWS workflow completion latency remain unknown. [Original result](../evidence/continuous-delivery/application-observer-check.json) and [independent captions/readback](../evidence/continuous-delivery/application-observer-cleanup-check.json) retain the boundaries.

## Original AWS create completion sample

Source `362bf89`, fixture `6b6ec80d8eee`, one recovered operation/run. [Repository measurement](../evidence/continuous-delivery/aws-completion-repository-interval.json) records 480.796556s from durable acceptance to repository postcondition recorded, including operator preparation/configuration recovery. The selected runner's Terraform create interval is 3.667853s; it excludes approval/setup and later application work.

[Completion evidence](../evidence/continuous-delivery/aws-completion-check.json) records 1098.636040s from durable acceptance through catalog successful result using the same PostgreSQL clock. This includes preparation/recovery, hosted publication, GitOps/public routing and controlled faults. It is not a normal unattended latency sample. Application submission through first verified tunnel endpoint is 17.299701s, including Application identity/profile preparation. Public route submission through verified external response is 175.767525s, excluding earlier build/Git/Application work.

The legacy `proof_start_to_workflow_result_seconds` field is 0.587355s, but its actual end also includes result retrieval, history export/replay and final catalog readback. The review correctly labels it verification-through-history-audit; do not describe it as isolated signal or result latency. Full fixture UTC bounds include reconciliation/cleanup and are a different interval. Nested drift, private/public Pod replacement and target withdrawal retain their own recorded boundaries; overlapping counts/intervals are not additive.

Active human effort, equivalent manual baseline and actual billed charges remain unknown. These samples establish neither a speedup nor an availability or performance objective.

## Later service request samples

Source `b5600d0`, fixture `5e65b88521dc`, uses actual local login, CLI/HTTP and PostgreSQL with synthetic prior success and requested source. Release response is 0.184258s; delete response is 0.191905s. Each starts immediately before launching its CLI subprocess and ends after decoding the acceptance response, including process imports, session read, HTTP, transaction and response parsing. These are not acceptance-to-deployment or resource-removal measurements; execution is held.

API recovery is 0.684310s from immediately before terminating the owned API through readiness of its replacement and decoding the original request's replayed CLI response. It includes process shutdown/startup, polling and the CLI retry. This is not a lost-response or isolated database-recovery interval. The whole fixture also includes login, competing requests, injected handoff failure and cleanup. There is one sample per named interval; human effort, a comparable manual baseline and actual bills remain unknown.

Retained migration/readback is 0.068560s, starting before initialization/migration and ending after all eighteen original-column row sets, required revision and existing-row defaults are checked. The exact exported-snapshot archive/listing are prepared earlier and excluded. The new outbox column is compared separately; existing retained outbox rows number zero and its SQL default is independently checked. Restoration and any performance objective remain unestablished. [Recorded reports](../evidence/service-changes/README.md) retain source, boundaries and limits.

## Local release recovery sample

Source `15a9d9a`, fixture `1c98750f3869`, observed October 16, 2026. One actual local Docker/SQL/Temporal run uses synthetic prior create and external deployment evidence.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Release request method | 0.010610 | Monotonic timer before API-role pool construction through committed `Catalog.change` response; not CLI/HTTP latency |
| Acceptance through catalog result | 8.035302 | Persisted accepted/finished timestamps; includes activation, local server/worker startup, bare-signal retries and synthetic evidence preparation |
| Replacement through original result | 15.759894 | Before replacement Docker launch through SDK result from the original run; includes timeout/retry and workflow scheduling |
| Entire fixture | 25.748811 | Report UTC start through finish; includes setup, checks, recovery and owned cleanup |
| Retained migration/readback | 0.090810 | Forward initialization through row-set/readback; excludes earlier snapshot export and archive inspection |

Groups overlap. Wall-clock timestamps and monotonic timers serve different boundaries; do not sum them or infer a speedup. The worker really exits 47 after SQL success; notifier acknowledgement is interrupted by a callback, not a process termination. No actual AWS release latency, continuous availability, human effort, manual baseline or charge is measured. Backup listing is not restoration. See [reports and limits](../evidence/service-releases/README.md).

## Retained actual create before subsequent release

Source `3c06fe6`, fixture `1a66b92c1fc9`, service `cbc248c4-7b7e-4a1e-85c5-f74c1cc91c61`. Acceptance at the original request through SQL result is 2168.181861s; it includes a VPN pause, source verification, an IAM collision-read timeout and operator reconciliation. The later publication-sequence timer through result is 285.674321s; it starts before build selection/hosted dispatch and includes publication, Git/Application, new public ALB provisioning, endpoint proof and original SDK result. These intervals overlap and are single operator-integration observations, not subsequent-release deployment speed or a speedup claim. Human effort, baseline and billed cost remain unknown. Both failed reports stay failed. [The successful continuation and live audit](../evidence/service-releases/README.md#actual-create-retained-for-subsequent-release) bind the source, original identities and limits.

## Actual subsequent AWS release verified

Source `5cf7f14`, fixture `1a66b92c1fc9`, one same-service generation-two release. Acceptance through SQL result is 68.684065s using persisted database timestamps; it includes activation, worker setup, hosted publication, Git/Application and endpoint proof but ends before reply-loss recovery completes. Publication-sequence start through original SDK result is 87.783183s, including the deliberate fault/retry. Replacement Docker launch through original result is 15.892704s, including timeout/retry and workflow scheduling. Experiment UTC bounds are `2026-10-16T18:42:41.152318+00:00` to `2026-10-16T18:44:13.983274+00:00`.

Intervals overlap and end at different boundaries. They are not additive, isolated component latencies, an availability objective or a representative normal release distribution. No comparable human baseline, active effort or actual charges were measured. [Actual reports](../evidence/service-releases/README.md#actual-subsequent-aws-release-verified) retain source/publication/result/history bindings and unchanged ownership.

## Recovered local deletion completion sample

Source `1668650`, fixture `abdae8b0bc89`. Original acceptance through SQL tombstone is 3746.315155s using persisted database timestamps; it includes the first proof refusal and a long operator/source-verification pause. Fresh synthetic proof-sequence start through recovered original SDK result is 16.214473s, including proof admission, notification callback interruption, actual worker exit and replacement, but excluding earlier readback and later replay/cleanup. Replacement Docker launch through original result is 15.821801s. Continuation UTC bounds are `2026-10-16T21:08:37.140116+00:00` to `2026-10-16T21:08:54.171330+00:00`.

Intervals overlap and use different endpoints/clocks; do not add/subtract them to infer component latency. All cloud removal/absence inputs are synthetic, and final inventory refresh does not wait for natural expiry. No AWS deletion speed, normal-operation distribution, continuous availability, active human effort, comparable manual baseline or billed cost is established. The first freshness-refusal cause is unconfirmed because its database clock at admission was not independently recorded. [Original and recovered records](../evidence/service-deletions/README.md) preserve those limits.


## Read-only deletion ownership observations

Source `56e9ca9` first records a 9.921821s wall-clock observation from its report start through the network-policy checker refusal after six prefix conditions. Source `8eecb48` separately records 66.537476s from successful observation start through completion after catalog backup/listing, state/Git copies and resource reads. Both exclude the initial source/operator/address preflight before their report start; the second excludes the first failure, correction/CI/tool-review waits and later independent audit. UTC bounds are retained in [the separate reports](../evidence/service-deletions/README.md#fresh-aws-preparation-observed). These cover different condition sets and establish no speedup, deletion duration or normal-operation objective. They are wall-clock differences, without a separately recorded monotonic interval. No active manual effort or comparable manual baseline is measured.


The isolated publication-fence observer names its interval from the report's `started_at` through final reconciliation. On a guarded continuation this begins after initial identity/catalog checks and excludes the original failed setup, corrective development, hosted CI and later independent audit. It must not be described as time from the original fixture creation or as normal service-deletion speed. No new live result is claimed before observation.


## Isolated fence failure samples

These are wall-clock differences from each report start through its own refusal, excluding pre-report source/operator/network checks, earlier attempts, development, hosted CI and later audit. They cover different condition sets and are not service-deletion latency, a speedup or active human effort.

| Source | Conditions before refusal | Report interval, seconds | Boundary |
| --- | --- | --- | --- |
| `78b4703` | 1/18 | 36.153025 | TimeoutExpired; overall failed |
| `10295c0` | 12/20 | 44.136845 | AwsFailure; overall failed |
| `bbf1c71` | 2/16 | 35.525367 | TimeoutExpired; overall failed |
| `e85b860` | 7/16 | 21.335090 | AwsFailure; overall failed |

The earlier identity/session and lost-reply probes are saved at `10295c0`; later sessions are different credentials. The latest read-only/policy refusal does not establish repository fencing. Human effort, comparable baseline and actual charges remain unknown. [Checkpoint evidence](../evidence/service-deletions/README.md#publication-fence-checkpoint-and-unresolved-ecr-policy) preserves each failure separately.


## Separately approved repository-policy diagnostic sample

Source `477cba3` report start to final recorded observation: **15.831929 seconds**, from `2026-10-17T03:33:23.125190+00:00` through `2026-10-17T03:33:38.957119+00:00`. The interval includes its network/identity/catalog/resource checks, one request and subsequent checks reached by the diagnostic. It excludes source development/hosted verification and the later independent audit. Result: 16/17, overall success `false`. This is one bounded diagnostic sample, not normal service-removal latency or a speedup. Active human effort, comparable manual baseline and actual charges remain unknown. See [Approved diagnostic and retention review](../evidence/service-deletions/README.md#approved-single-request-diagnostic).


## Local deletion-guard test intervals

Two disjoint local PostgreSQL runs cover 13 cases in 11.717 seconds and one combined guard/proof-boundary case in 1.236 seconds. These are JUnit test-execution intervals including isolated-fixture work, not individual guard-call or normal service-removal latency. The separate local 211-unit group and hosted 1158-case suite overlap; do not add these as independent cloud experiments. No new provisioning/deployment/recovery/removal performance sample, active manual effort, comparable baseline, speedup or actual charge is established. [Exact source/receipt hashes and limits](../evidence/service-deletions/deletion-guard-check.json).


## Runner observation test intervals

The local 173-case unit group ran in 0.33 seconds. Sixteen PostgreSQL cases ran in 14.741 seconds; the final two-case reader verification repeated two of those cases in 2.07 seconds. These are overlapping JUnit execution intervals including fixture work, not guard latency, service-removal speed, active manual effort or a comparable baseline. Hosted 1254 cases overlap the local groups. No new cloud performance or actual charge was measured. [Receipt hashes and preserved attempts](../evidence/service-deletions/runner-drain-check.json).


## Operator writer test interval

The local 199-case group ran in 0.631 seconds, including 47 new cases and three actual owned Python observer/child faults. This is JUnit execution including fixture setup/release, not Terraform apply time, service-removal latency, active manual effort or a comparable baseline. Hosted 1301 cases include the local group; counts overlap. No Terraform apply, AWS performance sample or actual charge was measured. [Receipt hashes and limits](../evidence/service-deletions/operator-writer-check.json).

## Approved local admission maintenance interval

One actual controller execution took **6.780 seconds**, from `2026-10-18T13:03:18.341992+00:00` through `2026-10-18T13:03:25.124015+00:00` (monotonic elapsed). It includes fresh backups, two selected worker stops, temporary database admission closure, two additive migrations, reopening, compatible starts, poller/readback gates and selector publication. It excludes code preparation, CI, review and independent postcheck. Exact admission downtime, active human effort and a comparable manual baseline remain unmeasured. It is not service provisioning/deployment/recovery latency, savings or an AWS charge sample. [Bound receipt](../evidence/service-deletions/catalog-adoptions/fb567a64079b.json).

## First service in the third account

Source `6045290`, fixture `9fe8ac1f4aa0`, December 25, 2026. One actual create on the first attempt, without an injected fault.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Request to verified result | 449.686 | Catalog acceptance through the catalog's successful result, same database clock |
| Publication to verified result | 316.952 | Before the hosted build is dispatched through the original workflow result |
| Public address | 16.311 | Waiting for the expected version after the route existed |
| Whole command | 468 | Including its own preconditions and the report |

The November create has the same first two boundaries with 353.726 and 268.740 seconds. The runs differ in account, date and hosted runner, so they show the range of two samples and no trend. Active human time was not measured. [Report](../evidence/aws-install/aws-create-check.json)

## First service from a request in the portal

Source `4ca18e8`, service `test-service`, December 25, 2026. One actual create by the [watching program](SERVICE_REQUESTS.md), on the first attempt.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Start to recorded result | 414.9 | The program takes the request through the catalog's successful result |
| Delivery to recorded result | 342.7 | The workflow is delivered through the same result |
| Load balancer | 189 | The step in the program's log, with the wait until the address answers |

The first service in this account needed 449.7 seconds from its request. The two starting points differ, so this is not a comparison of speed. The request itself had waited for two hours, because the program did not exist yet. Active human time was not measured. Nobody typed a command for this service. [Report](../evidence/aws-install/portal-request-check.json)

## First release from the portal

Source `fcf386c`, service `release-check`, December 26, 2026. One actual release by the [watching program](SERVICE_REQUESTS.md#release-a-new-version), requested in the portal.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Request to recorded result | 97 | Catalog acceptance through the catalog's successful result, with the seconds until the program saw the request |
| Compare the service with its records, start the worker | 5 | The step in the program's log |
| Image on GitHub | 51 | The step in the program's log |
| New version in Git | 10 | The step in the program's log |
| Argo CD replaces the running version | 11 | The step in the program's log |
| Public address and recorded result | 7 | The step in the program's log |

A probe asked the public address twice a second during the whole time. It got 193 answers to 193 requests, the slowest one after 137 milliseconds. This says that nothing was refused in one release of a small service with little traffic. It is no promise for a large one. The [releases before](#second-release-in-the-third-account) were started by an operator and measured from another point, so the times are not compared. Active human time was not measured. [Report](../evidence/aws-install/portal-release-check.json)

## First app of a developer

Sources `9e35333` and `98252dc`, service `own-check`, December 26, 2026. One creation, three releases and one refused release of the [example app](https://github.com/tejas-ae/idp-example-app), all requested in the portal.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Creation until the address answers | 431 | The program starts the build through the first answer of the public address. The request had waited 84 seconds behind another one |
| Last check, after a correction | 23 | The creation is continued through the recorded result. Hours passed in between |
| First release | 147 | Catalog acceptance through the recorded result |
| Second release | 141 | The same |
| Third release | 157 | The same. The version before it now answers for 15 seconds longer |
| Refused release | 155 | Catalog acceptance through the recorded reason. The test run waits 90 seconds for an answer |
| Deletion | 495 | Catalog acceptance through the recorded result |

A probe asked the public address twice a second. Not answered were 1 of 261 requests during the first release, 1 of 269 during the second, none of 310 during the third and none of 307 during the refused one. A release of an own app takes longer than one of the [web service that comes with the platform](#first-release-from-the-portal), because its code is tried out first. These are single runs of a small app that nobody else used. Active human time was not measured. [Report](../evidence/aws-install/own-app-check.json)

## First pushes that were released by themselves

Source `7b0d6e5`, service `push-check`, December 26, 2026. The [example app](https://github.com/tejas-ae/idp-example-app) followed a branch of its repository. Three pushes, one way back by itself and one by hand.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Creation, without any help | 469 | Catalog acceptance through the recorded result |
| Good push | 211 | `git push` through the recorded result. The program looks at the branch once a minute |
| Broken push until it is taken back | 289 | `git push` through the closed release. Kubernetes waits two minutes for a healthy version |
| Way back, by itself | 34 | Catalog acceptance through the recorded result |
| Correction | 211 | `git push` through the recorded result |
| Way back, by hand | 47 | Catalog acceptance through the recorded result |
| Deletion | 505 | Catalog acceptance through the recorded result |

A probe asked the public address twice a second. All 1,309 requests between the acceptance and the result of these five changes were answered, the slowest after 1,046 milliseconds. These are single runs of a small app that starts in two seconds and that nobody else used. Active human time was not measured. [Report](../evidence/aws-install/push-check.json)

## First machine, database and bucket

December 26, 2026. Requested in the portal, planned and applied by an operator with the [commands for these kinds](SERVICE_TEMPLATES.md#carry-it-out), smallest size each.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Bucket, creation | 12 | Start of the apply through the recorded result, with the comparison by a second plan |
| Machine, creation | 35 | The same |
| Machine, until its shell can be opened | 45 | Its start through its first report to AWS |
| Machine, deletion | 38 | Start of the apply through the recorded result, with the search for leftovers |
| Database, creation | 471 | Start of the apply through the recorded result |
| Database, deletion | 424 | The same, with the last snapshot |
| Bucket, deletion | 10 | The apply after it had been emptied, through the recorded result |

These are single runs. The time an operator needs to read a plan is not in them. [Report](../evidence/aws-install/other-kinds-check.json)

## First app with a database

Source `f39fb1e`, service `guest-check`, December 27, 2026. An app of its own from the [example repository](https://github.com/tejas-ae/idp-example-app) and the smallest database.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Database, creation | 475 | Start of the apply through the recorded result |
| Connection | 52 | Catalog acceptance through the recorded result. The user and its database take 16 of them |
| Release of a new version | 155 | The same boundary |
| Broken version, until it is taken back | 249 | The same. Kubernetes waits two minutes for a healthy version |
| Way back, by itself | 34 | The same |
| End of the use | 31 | The same |
| Connection to the same database again | 45 | The same |
| App, deletion | 514 | Its start until the last look, which stopped it by mistake. The continuation after the correction took 11 more |
| Database, deletion | 304 | Start of the apply through the recorded result, with the last snapshot |

A probe asked the public address twice a second. All 1,123 requests during these six changes were answered, the slowest after 1,049 milliseconds. These are single runs of a small app that nobody else used. Active human time was not measured. [Report](../evidence/aws-install/app-database-check.json)

## First live removal

Source `dcecd2d`, service `test-service`, December 25, 2026. One actual deletion after a confirmation in the portal, with the program killed once on purpose.

| Interval | Seconds | Boundary |
| --- | ---: | --- |
| Backups and inventory | 86 | Start of the program through the twentieth check |
| Block | 211 | Start of the check through the last refused session |
| Last observation and lock handoff | 41 | Start of the repeated check through the claimed lock |
| Resources | 270 | First deleted resource through the last one, including 26 seconds in which the program was dead |
| Search for leftovers | 3 | Start of the search through the recorded result |

These intervals add up to 611 seconds. The service was not deleted in one go. Three attempts stopped before anything was deleted, and hours passed between the block and the rest. The sum describes the work and not a waiting time. From the kill to the finished deletion it took 268 seconds, 26 of them before the program was started again. Active human time was not measured. [Report](../evidence/aws-install/portal-deletion-check.json)

## Second release in the third account

Source `043addd`, fixture `9fe8ac1f4aa0`, December 25, 2026. One release of the service that the create above left running, with one worker stopped on purpose.

| Interval | Seconds | October | November | Boundary |
| --- | ---: | ---: | ---: | --- |
| Request to verified result | 69.834 | 68.684 | 70.366 | Catalog acceptance through the catalog's successful result, before the recovery |
| Publication to original result | 88.262 | 87.783 | 89.110 | Before the hosted build is dispatched through the original workflow result, with the recovery |
| Recovery | 15.806 | 15.893 | 15.756 | Start of the replacement worker through the original result, including timeouts and retries |
| Deployment to public answer | 12.712 | 12.991 | not recorded | Application submission through the expected version at the public address |

The three releases use the same boundaries and the same kind of service in three accounts. They lie within two seconds of each other. That is a stable path in three single runs, not a distribution and not a limit that a user can rely on. Active human time was not measured. [Report](../evidence/aws-install/aws-release-check.json)
