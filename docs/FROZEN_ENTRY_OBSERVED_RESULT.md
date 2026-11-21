# Bounded writer attempt stopped; cache defaults restored

The owner approved published entry `913bfb9110000481cc060910e048ae1f281c83c6` once under frozen scope `e0c8361c799484692cce76b847583ba52220d6f54766f225fbaf576b9e8cf120`. That entry is **consumed and stopped**. Writer verification did not complete. No automatic retry or shared teardown is authorized. [Original sanitized result and artifact bindings](../evidence/aws-rebuild/writer-startup/frozen-entry-observed-attempt.json).

## Observed effects

| Area | Result |
| --- | --- |
| Entry and source | One exact approval, outer entry and core execution claim. Source remains `d546ec2649c8fa6891e5b90c463c3e1675966f30`; all 487 verified inputs are unchanged. |
| Approved helper maintenance | One owned failed-helper configuration deletion, one terminal Pod deletion and one same-image successor creation were requested through the original acknowledged/absence gates. Replacement returned `scheduled_pending_secret_absent`. |
| Private delivery | One private fetch secret and one [holding run, attempt one](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44932244260), at the exact pinned source. The holding step failed with allowlisted diagnostic `profile_fetch_deadline`. No diagnostic/replacement job was dispatched. |
| Startup | Sources were prepared; no `operator_assembled` checkpoint, runner-authenticated record or complete writer result was produced. The configuration slot retains claimed/dispatched flags without acknowledgment. Those flags do not prove a successful Kubernetes send. Independent reads verify that the configuration is absent and the successor remains Pending/unstarted with zero restarts. Do not resend the claimed configuration. |
| Credential cache | Original apply and owned restore both verify. Independent native reads confirm default configuration, Active/healthy addon and Ready daemon generation **27**. No additional restoration window was needed. |
| Service barriers | None of the three service-only denies was installed. Original role-policy names remain intact and the service repository has no deny policy. Effective writer denial remains unproven. |
| Application and state | Argo CD reports Healthy/Synced; no fresh public-endpoint probe is claimed. Terraform's canonical parsed-state checksum, exact S3 object version, lineage and serial match the retained selection. |
| Custody | All **25 catalog snapshots / 162 retained pins / 418 runtime inputs / nineteen frozen inputs / 487 verified source inputs** match. Original histories, partial new records and private logs are preserved. No SQL proof admission, application-resource removal or teardown occurred. |

## Timing and stop decision

The publisher has a **120-second bootstrap-fetch bound**, separate from its fifteen-minute grant lifetime and the holder's startup/handshake limits. Its holding step ran from **17:50:56 to 17:52:58 UTC** on November 21 and failed at profile fetching. The original grant ran from **17:46:24 to 18:01:24 UTC**. It was not renewed.

Startup diagnostics, measured from writer-verification entry rather than native process start, record `publisher_ready` at **339.227s**, `deployment_observed` at **352.939s** and `sources_prepared` at **380.480s**. No later `operator_assembled` checkpoint appears. A one-second native process sample shows active Python processing, PostgreSQL calls, file hashing and file metadata checks; it does not identify an exact Python guard or establish a complete latency profile. The last completed Kubernetes-request diagnostic is about **6.045s** and explicitly need not identify the failure cause.

After independently observing the failed holding job and expired original grant, the still-running local setup could not complete this attempt within the original contract. One SIGINT was delivered to the verified original controller. Its existing `BaseException` failure/finally path saved `stopped_requires_review` at **18:02:35 UTC**, retained the claims and restored the independently verified owned cache change. No process replacement, new entry, renewed grant or changed deadline was used.

The earlier retained-helper GET model did not measure this actual seven-deep successor setup. It cannot establish that bootstrap delivery or startup fits. The next work is offline timing/recovery analysis with representative retained history, not a live retry or timer increase.

## Independent observation diagnostics

The first post-attempt observer omitted catalog inspection before creating its catalog-bound reader; it refused before helper/cache reads and its output is retained. A corrected read-only observer completed the native checks.

That observer initially compared raw S3 byte hashing against a frozen **canonical parsed-JSON checksum**, producing a false mismatch. Preserve that output; a separate read-only check using the original checksum definition verifies the canonical checksum and exact object version, lineage and serial. This was an observer interpretation error, not evidence of a Terraform mutation. Both original observations are bound by their hashes in the result.

The GitHub connector rejected the job-log endpoint. The existing authenticated CLI downloaded only the completed job's failed-step log privately; public evidence contains its hash and allowlisted reason, not secrets, storage URLs or raw credential material.

## Remaining boundary

Preserve the Pending successor, unacknowledged configuration reservation, separate coordinator/delivery records and failed job. Closing the process does not recover a sender or execution lease. Any recovery design must account for all of that state and receive fresh explicit approval before another live attempt or send. Physical credential absence, old/later denial evidence, accepted-work reconciliation and ordered lifecycle/removal/recovery acceptance remain unfinished. Final portal captures and video remain deferred until the project is ready.
