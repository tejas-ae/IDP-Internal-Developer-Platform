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
