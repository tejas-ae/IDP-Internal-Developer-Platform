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
