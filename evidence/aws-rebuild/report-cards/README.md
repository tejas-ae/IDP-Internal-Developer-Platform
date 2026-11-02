# Direct create and release reports

The recreated service succeeded on its first create. Its report panel now uses an explicit two-report contract, rather than manufacturing the failed checkpoints required by the historical recovery layout. [Native/HTTP receipt](verification.json).

The reviewed manifest pins the actual [create report](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a62439f94e48a9ae76d23ec60eb35fc2b16f6063/evidence/aws-rebuild/service-create/verification.json) and [release report](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a62439f94e48a9ae76d23ec60eb35fc2b16f6063/evidence/aws-rebuild/service-release/verification.json). Native API-role reads verify their original operation/result correspondence: one card per operation, with five/twelve successful checks. Both files must pass the complete shared-service/create identity, fixed-path, SHA-256 and Git-blob checks. The original recovery layout still requires all its failed checkpoints and digest relationships.

[Backend CI](source-verification.json) verifies source `a62439f` with 3,965 Python cases, 49 Terraform mocks and 28 container checks; all 412 source inputs and original artifacts verify. [Frontend CI](frontend-verification.json) separately verifies 287 cases, formatting and production build, with 59 source inputs. The 26 new backend and six new frontend cases are included in those totals.

The report-enabled observer runs separately; only the AWS proxy destination changes. The previous observer remains available for rollback. [Direct HTTP](direct-http-check.json) and [portal proxy HTTP](proxy-http-check.json) each pass the same 53 conditions, including real developer/reader/outsider PKCE sessions, safe report fields/links, both generations, write refusals and the original pending local request. These counts overlap. Both catalog identities and row digests remain unchanged. No cloud write, grant, migration or service request occurs.

A preparation script fails compilation before execution; that original failure remains retained. A separately compiled correction performs the native binding. No failed live operation is reset or replayed.

Rendered-card inspection remains pending because browser control is unavailable and the native app fallback is denied by computer-use controls. The HTTP and frontend receipts do not substitute for that visual check. Earlier browser verification of catalog/history views remains a separate dated observation. No owner screenshot is claimed; final portal captures and video remain deferred.

This closes native report availability, not writer denial, native lock handoff or ordered removal/recovery/absence. Reports describe recorded execution, not continuous endpoint health. Shared teardown remains unapproved.
