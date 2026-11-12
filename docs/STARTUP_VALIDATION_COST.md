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
