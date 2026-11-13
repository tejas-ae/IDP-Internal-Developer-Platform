# Read-only startup validation timing

The corrected source `bdd30c7` passed complete verification: 4,726 Python tests, 49 Terraform checks and 28 container checks. Its native preflight passed the corrected lineage checks, reconstructed eight failed deliveries, then stopped on an outdated seven-parent assertion. No scope or execution was created. The offline correction now matches the exact selected digest chain rather than a separate count; all 46 focused controller/TLS cases pass, including missing/extra, foreign digest and unauthorized-creation refusal. That correction needs fresh full verification.

## Actual measurements

[Read-only timing evidence](../evidence/aws-rebuild/writer-startup/observed-read-only-timing.json). The first diagnostic stopped on an SDK transport read failure before measurement; its record is retained. One fresh read-only diagnostic completed against the existing retained helper. It returned the actual eight-parent report unchanged and let the original count assertion stop. No assertion was bypassed.

| Measurement | Seconds |
| --- | ---: |
| Retained selection validation, median of five | 1.734 |
| Retained selection validation, range | 1.694–1.984 |
| Fresh catalog guard, median of five | 0.013 |
| Namespace GET | 8.526 |
| Service-account GET | 8.392 |
| Existing Pod GET | 8.256 |
| Modeled six-GET context collection | 50.348 |
| Modeled two authentication context collections, twelve GETs | 100.695 |
| Original handshake limit | 30 |
| Original native startup limit | 60 |

The model repeats the three measured GET costs in the existing reader's before/after order: two of each per context, and two contexts around purpose-token verification. It excludes TLS, TokenReview, other setup, future-child overhead and latency variance. These are actual existing-parent request timings plus a model, not an exact future replacement benchmark.

The measured hot spot is retained-history validation: each request performs repeated full custody walks, while fresh catalog checks are much cheaper. Removing one extra context collection and preparing static work earlier does not make this path ready for a live retry. The modeled authentication reads alone exceed the handshake limit.

## Next offline work

Profile the repeated recursive history walks and reuse validated immutable local history within bounded validation operations. Preserve file/lock/claim drift checks at authority boundaries, keep catalog/cloud observations fresh and retain the existing time limits. Then test the exact composition and repeat read-only timing before proposing another bounded live window. Increasing the timeout is not part of this correction.

The local startup budget remained prepared during measurement. No holder process or holding job started; no configuration, cache/policy update, SQL proof or teardown occurred. All eighty-four retained file pins and twenty-five catalog table sets were unchanged during timing; 418 runtime inputs also still match. A fresh native scope remains unprepared, and no live retry approval exists.

## Offline duplicate-walk correction

The inventory correction now passes exact-source hosted verification: 4,733 Python tests, 49 Terraform checks and 28 container checks, with 460 archived inputs matched. [Receipt](../evidence/aws-rebuild/writer-startup/observed-inventory-source-verification.json).

Two completed-history wrappers called their base ancestry validator and then an inventory callback which called that same validator again. Each now calls the base directly before callback installation, or the callback (which begins with the base check) afterward. No cross-call cache is introduced. File bytes, private permissions, inventory, held lock identities, claims and original ancestry checks remain.

A single profiled retained-history test passes before and after: 44.23 seconds versus 29.84 seconds. Base continuation calls fall from 8,014 to 4,400. These measurements include fixture setup and profiler overhead; the after run overlapped another test process. They demonstrate removed duplicate work, not a reliable live latency estimate. The first regression batch had eleven passes and two fixture setup errors; an isolated rerun passes all five integrity cases plus the new traversal regression. The new test checks actual completed histories twice and requires a fresh base validation on each call. [Local evidence](../evidence/aws-rebuild/writer-startup/history-walk-local-verification.json).

This optimization still needs full hosted verification and fresh read-only timing. The existing roughly 101-second model remains the last native timing evidence; no live-ready claim or new execution approval follows from the local improvement.

The combined Kubernetes/prepared-runner transport suite passes all 113 cases with local loopback permission. An earlier standalone integration invocation exposed an import-order failure (16 passed); a combined restricted invocation could not bind local servers (17 passed, 96 setup errors). The authorized local rerun passes without a production-code or test change. No cloud API is exercised by this suite.

## Optimized source verified; native timing unavailable

Source `f9f397e` passes 4,734 Python tests, 49 Terraform checks and 28 container checks, with 460 source inputs matched. [Exact-source receipt](../evidence/aws-rebuild/writer-startup/history-walk-source-verification.json). A further local fixture diagnostic measures only ancestry validation: medians 19.93 ms optimized, 34.16 ms with duplicate base calls restored, then 17.09 ms optimized again (five samples each). External services are simulated, and this does not replace native timing.

The fresh read-only timing diagnostic stops before measurement because the original operator client is unavailable. A separate single authentication diagnostic records `http_timeout` at `http_headers`, with no HTTP response. AWS reports the cluster Active; a TCP connection succeeds, but an independent TLS handshake using the cluster CA times out after four seconds. No proxy environment is set. This establishes a connection-path problem, without establishing rejected credentials or a particular network cause. [Sanitized stop](../evidence/aws-rebuild/writer-startup/history-walk-readonly-stop.json).

The two new exact-source proof files are supplied to the unchanged source verifier through two explicitly redirected dependency paths; all archive/import/runtime checks remain active. The timing harness has an explicit stop before scope preparation, and the connection diagnostic stops immediately after the operator check. Both attempts are retained separately. No helper, Secret, holding job, policy/cache change, new execution scope or teardown occurs. Eighty-four historical file hashes remain unchanged. The earlier 100.7-second native model remains the latest completed measurement, and no live retry is ready or approved.

## Completed native read-only timing after connection recovery

TLS connectivity recovers after the owner changes the active VPN connection. At the successful check Dausos is disconnected, while a Surfshark WireGuard connection is still reported active; the existing endpoint accepts TLS 1.3 without an access-rule change. The first restored-network diagnostic stops because its own wrapper passes a list to the source verifier's tuple-only interface. The original controller already supplies a tuple. A separate diagnostic fixes only that harness input, retains the stopped attempt and completes. Production source remains `f9f397e`.

| Measurement | Earlier source | Optimized source |
| --- | ---: | ---: |
| Selection validation median | 1.734 s | 1.366 s |
| Namespace GET | 8.526 s | 6.780 s |
| Service-account GET | 8.392 s | 6.287 s |
| Pod GET | 8.256 s | 6.479 s |
| Modeled six-GET context | 50.348 s | 39.092 s |
| Modeled twelve-GET authentication contexts | 100.695 s | 78.185 s |
| Handshake limit | 30 s | 30 s |

[Full timing result](../evidence/aws-rebuild/writer-startup/history-walk-readonly-timing.json). The model improves about 22%, but still exceeds the limit before TLS/TokenReview and future-child costs. Network latency and machine load can differ between observations; this is no controlled attribution of the whole improvement to the source change. All metadata reads return 200, the eight selected delivery ancestors verify, the startup budget remains prepared, and all 84 history files plus 25 catalog table snapshots match before/after. No execution scope is prepared.

Further offline work must reduce repeated ancestry walks substantially while preserving fresh catalog observations, file/lock/claim checks and request authority boundaries. No deadline increase or live retry follows from this result. The separate [local validation-only comparison](../evidence/aws-rebuild/writer-startup/history-walk-validation-only.json) remains a fixture result with simulated external services.

## Shared-root validation through retained custody

The next offline correction makes parent validation explicit. The original continuation validates its root view directly. A successor instead validates its retained custody, which already checks that same root and every ancestor, before checking its own claim. Root object identity must match the retained ancestor's root; a substituted view is refused. Every separate call still checks the root afresh, and the oldest inventory keeps its before/after root checks. No validation result is cached. Receipt validation also stops calling `current()` immediately before `receipt()`, since `receipt()` performs that same check before returning its fields.

All 176 retained-history cases pass, including fresh root checks on repeated calls, root-view substitution and changed ancestor claim rejection. Required lint and formatting checks pass. A local fixture-only comparison measures medians of 6.57 ms optimized, 19.03 ms with the earlier repeated-root checks restored, then 6.62 ms optimized again (five samples per group). [Local receipt](../evidence/aws-rebuild/writer-startup/root-custody-local-verification.json), [timing samples](../evidence/aws-rebuild/writer-startup/root-custody-validation-only.json). These are simulated-external-service results, not native timings or proof that the thirty-second deadline fits. Full hosted source verification remains required. The last completed native model remains 78.18 seconds. All 84 historical file hashes and 418 runtime inputs match. No live retry, native timing attempt, policy/cache change or teardown occurs during this correction.

The combined Kubernetes/prepared-runner integration suite also passes all 113 cases, using real local loopback TLS/child processes with simulated external services. No cloud API or retained runtime is used by those tests.

## Shared-root correction fully verified and measured

[Exact-source verification](../evidence/aws-rebuild/writer-startup/root-custody-source-verification.json) for `fea4119` passes 4,736 Python tests, 49 Terraform checks and 28 container checks; all 460 source inputs match the archived reports. [Read-only native timing](../evidence/aws-rebuild/writer-startup/root-custody-readonly-timing.json) completes on that source and stops before scope preparation.

| Measurement | Before shared-root correction | After shared-root correction |
| --- | ---: | ---: |
| Selection validation median | 1.366 s | 0.838 s |
| Namespace GET | 6.780 s | 4.423 s |
| Service-account GET | 6.287 s | 4.322 s |
| Pod GET | 6.479 s | 4.314 s |
| One six-GET context model | 39.092 s | 26.119 s |
| Two contexts, twelve GETs total | 78.185 s | 52.238 s |
| Handshake limit | 30 s | 30 s |

The modeled request cost improves about 33% from the previous measurement and about 48% from the original 100.695-second baseline. These are separate observations with possible network/load differences, not a controlled attribution of all improvement to the code. The model excludes TLS, TokenReview, future-child costs and variance; it remains above the fixed limit.

All metadata reads return 200. The eight selected delivery ancestors match; all 84 history files and 25 catalog table snapshots are unchanged; 418 runtime source inputs also still match. The local startup budget stays prepared. No new scope, holder, holding job, configuration, policy/cache change, proof admission, removal or shared teardown occurs.

Continue offline profiling of creation/selection ancestry before proposing another live window. A faster fixture result and passing source suite do not remove the remaining timing gap.

## Bracket local read preparation at request boundaries

A six-generation local creation fixture profiles one preparation layer with simulated external services: one selection check performs six creation reads, five replacement reviews, seventeen catalog guards and 304 private JSON reads. It is not the complete live lineage. [Profile summary](../evidence/aws-rebuild/writer-startup/creation-ancestry-offline-profile.json). Three earlier fixture-composition/one-use-selection stops remain retained privately.

The next correction groups side-effect-free GET preparation and local signing inside the existing request brackets. Full validation happens before preparation, immediately before HTTP, and after the response. Local signing still validates credential shape, audience/signature scope, token timestamps and original startup limits. Each request generates fresh token bytes. No guard result or cloud response is cached. CLI signing and every non-GET route retain the original before/after token checks as well as request checks.

| Request path | Full checks |
| --- | ---: |
| GET with local signing | 3 |
| GET with CLI signing | 5 |
| POST with local signing | 5 |

[Local verification](../evidence/aws-rebuild/writer-startup/local-read-brackets-local-verification.json) covers 128 distinct cases: a broader 127-case Kubernetes/TLS run and seven final drift cases overlap. Configuration, catalog, transport, both clocks and signing-mode changes during preparation refuse before an HTTP send and poison the client. Response-time configuration/clock drift and expired or reversed clocks still refuse on both signing paths. Repeated GETs perform fresh brackets; POST keeps five checks. Required source checks pass.

Full hosted verification remains pending. No new native timing is claimed; the last completed model remains 52.238 seconds against thirty. No live retry, holder/job, policy/cache change or teardown occurs. The unrelated working-tree edit to a historical controller is excluded from clean archive testing and publication.

## Local read brackets fully verified and measured

[Exact-source verification](../evidence/aws-rebuild/writer-startup/local-read-brackets-source-verification.json) for `78816c5` passes 4,751 Python tests, 49 Terraform checks and 28 container checks. All 460 source inputs match, including 22 selected request-bracket cases. [Read-only native timing](../evidence/aws-rebuild/writer-startup/local-read-brackets-readonly-timing.json) completes against the existing helper.

| Measurement | Prior source | Local read brackets |
| --- | ---: | ---: |
| Selection validation median | 0.838 s | 0.835 s |
| Namespace GET | 4.423 s | 2.729 s |
| Service-account GET | 4.322 s | 2.970 s |
| Pod GET | 4.314 s | 2.569 s |
| One context, six GETs | 26.119 s | 16.536 s |
| Two contexts, twelve GETs total | 52.238 s | 33.073 s |
| Handshake limit | 30 s | 30 s |

The native model improves about 37% from the prior measurement, but remains above the fixed limit. It excludes TLS, TokenReview, future-child overhead and variance. Separate observations can differ in machine/network load, so do not treat this as a controlled attribution of all improvement to the code. One selection sample is 1.182 seconds, with the other four at 0.812–0.851 seconds; do not infer ample deadline margin from the median.

Every metadata read returns 200. Eight delivery ancestors verify; all 84 history files and 25 catalog snapshots remain unchanged, and 418 runtime inputs match. The startup budget stays prepared and the diagnostic stops before scope preparation. No live retry, holder/job, configuration, policy/cache change, proof admission or teardown occurs. The next offline target is cost within full creation/selection validation; request brackets and the original timing limits remain in place.

## Validate acknowledgment and parent together

A read-only profile on verified `78816c5` reconstructs the actual retained lineage and stops before scope preparation. The profiled selection validation performs 16 creation reads, 13 replacement checks and 49 catalog guards. A separate local selector-file check is only about 0.26 ms, so selector JSON parsing is not pursued as the primary target. [Actual profile](../evidence/aws-rebuild/writer-startup/creation-validation-native-profile.json). Profiling itself uses local files/read-only SQL; its setup includes native identity/metadata reads. All 84 history files and 25 catalog snapshots stay unchanged. Cumulative profile timings overlap and must not be summed.

The duplication is concentrated in acknowledged replacement: the base review reads the parent, acknowledgment validation reads it again, then its selected-plan lookup reads it a third time. The correction makes parent validation an explicit hook. Normal replacements keep the direct read. An acknowledged replacement delegates to its acknowledgment, which validates a freshly read record and selected plan together, then verifies the separate immutable reservation response. The base review still checks its original parent, scope, digest, depth and open lock. No result is cached across calls. Existing image-update validation is retained.

[Local verification](../evidence/aws-rebuild/writer-startup/ack-parent-read-local-verification.json) passes all 293 focused cases across creation, replacement, image selection, acknowledgment, Kubernetes and real local TLS/child integration. Tests require one parent read per review in the original non-image-update fixture, two reads for two separate calls, independent returned snapshots and rejection of changed acknowledgment pointers/scopes, reservation digests, review pins and selected plans. Existing no-resend/creation gates still pass. Required source checks pass.

[Local timing](../evidence/aws-rebuild/writer-startup/ack-parent-read-cost.json) records medians of 2.95 ms optimized, 8.54 ms with the two redundant parent reads restored, then 3.00 ms optimized (five samples per group). External services and the preparation are simulated; this does not establish a native deadline. Full hosted verification and fresh native timing remain required. The last completed model remains 33.073 seconds against thirty before other costs. All 84 history files and 418 runtime inputs match, and none of the changed modules belongs to the retained holder image. No new sender, live retry, holder/job, policy/cache change, proof admission or teardown occurs. The unrelated historical-controller edit remains untouched.

## Acknowledgment traversal fully verified; model below the limit

[Exact-source verification](../evidence/aws-rebuild/writer-startup/ack-parent-read-source-verification.json) for `5405b20` passes 4,757 Python tests, 49 Terraform checks and 28 container checks. All 460 archived source inputs match, including eight acknowledgment regressions. [Read-only timing and separate call profile](../evidence/aws-rebuild/writer-startup/ack-parent-read-readonly-timing.json) complete on that source and stop before scope preparation.

| Measurement | Before acknowledgment delegation | After acknowledgment delegation |
| --- | ---: | ---: |
| Selection validation median | 0.835 s | 0.311 s |
| Namespace GET | 2.729 s | 1.092 s |
| Service-account GET | 2.970 s | 1.095 s |
| Pod GET | 2.569 s | 1.092 s |
| One context, six GETs | 16.536 s | 6.558 s |
| Two contexts, twelve GETs total | 33.073 s | 13.116 s |
| Handshake limit | 30 s | 30 s |
| Profiled creation reads in one selection validation | 16 | 6 |

The separate instrumented call confirms that duplicate ancestry walks were removed. Instrumented timing is not mixed into the five ordinary selection samples, whose range is 0.310–0.315 seconds. Cumulative profile timings overlap. The native model improves about 60% from the prior observation; different load/network conditions can affect comparisons.

The model is below thirty seconds, but excludes TLS, TokenReview, future-child overhead and variance. It does not prove a complete future handshake or the sixty-second native startup. All three metadata reads return 200; eight delivery ancestors verify; 84 historical file hashes and 25 catalog snapshots match before/after, and 418 runtime inputs still match. The budget remains prepared. No new scope, holder/job, policy/cache change, proof admission, removal or shared teardown occurs.

The diagnostic supplies the new exact-source receipts through two explicit dependency-path redirects while retaining the original verifier. The unconsumed controller still names its older fixed proof directory. Integrate latest-source proof selection without replacing historical receipts, then complete full read-only preflight and whole-startup accounting before preparing a bounded live proposal. No live retry is approved by this result.
