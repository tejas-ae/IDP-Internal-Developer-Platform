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
