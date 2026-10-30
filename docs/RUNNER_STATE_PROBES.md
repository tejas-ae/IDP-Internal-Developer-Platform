# Check runner state access on the correct object

The runner may read `services/<service-id>/terraform.tfstate`. Its identity definition lives under `operator/identity/services/<service-id>/terraform.tfstate`, which the runner is intentionally denied. A test against that second key would prove the wrong boundary.

`OperatorRunnerStateProbe` adds an allowed baseline and old/later denial commands to the existing authenticated runner connection. Actual frozen credentials stay inside the holder. The operator retains bounded metadata in the original `holder-observations.json`; it receives neither credentials nor raw state.

## Establish the object before testing permission

The operator uses `OriginalRunnerStateReader` with the retained original identity, pinned CLI and same selected publisher/runner resources. It reads only the exact current service key with expected bucket owner and a bounded range. The encrypted, versioned, complete response must contain the original service repository. The receipt includes version, ETag, byte/content hashes, lineage, serial and size.

No version ID is requested: current `GetObject` and version-specific `GetObjectVersion` test different permissions. Missing objects can return `AccessDenied` when the caller lacks bucket-list permission, so denial alone cannot prove the object exists. [AWS GetObject contract](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html).

Before barriers, the actual old runner session must successfully read the same object version and bytes as the operator control. After the original publisher identity/repository and runner barriers are observed, both the old and genuinely later acquired runner sessions must receive an explicit permission-denial code. Fresh operator reads before and after each command must still observe the same current object. A changed or missing object refuses completion.

This checks read access only. It does not acquire a native Terraform lock, write/delete state, exercise `.tflock`, revoke credentials or prove the absence of previously accepted writes.

## One-shot command and result handoff

1. Recheck the original action, selected holder, acquisition and policy records. Save command preparation in the original observation journal.
2. The holder verifies its actual confirmed session and sends a fresh purpose token plus bounded identity metadata. The operator checks it and saves dispatched intent before acknowledging permission to issue the fixed GET.
3. The holder executes once using the same frozen session. Only `AccessDenied` or `AccessDeniedException` matches denial; missing key/bucket, invalid range, expired token, throttling and unknown transport failures remain uncertainty.
4. Filter the result before saving it. Preserve returned allowed-object identifiers or denial results before later identity, token, object-control and deadline checks. An unexpected success stops without replay.
5. Save observed completion only after all checks agree, then acknowledge the existing runtime's completion exchange.

An optional bounded `runner_state` map extends the existing original observation file. Earlier files without that map remain readable. Pending state checks block later identity observations, and pending identity observations block state checks. No replacement history, restart credential reconstruction, automatic retry or cleanup is introduced.

Each command uses the existing 30-second budget, purpose-token checks and runner's 16-command ceiling. Blocking callbacks must bound their own I/O; elapsed checks cannot cancel an accepted remote request. The CLI requests only a bounded current GET, removes ambient endpoint/provider/proxy/certificate overrides from its frozen environment and keeps the temporary body in a private local file. The body is discarded locally after validation. [CLI GetObject reference](https://docs.aws.amazon.com/cli/latest/reference/s3api/get-object.html).

## Current boundary

Local tests exercise real TLS, actual private journals/files, maintained session objects and CLI subprocesses with simulated services. A separate real operator read verifies the current service object; it is not an actual runner read or permission-denial proof. Final source and report receipts are linked in the evidence index.

The retained earlier holder image cannot execute this new command. Live use requires a verified new runner executable and a concretely reviewed image/installation update, preserving original identities and consumed creation records. The existing scheduled Pod and absent required Secret are untouched by source work. Previous one-Pod/image-cache approvals do not authorize that update.

Actual TLS material, startup/profile orchestration, independent denial evidence, accepted-work reconciliation and continuous native handoff remain unfinished. No holding workflow, Secret, permission change, holder startup, proof admission or resource removal occurs in these tests. Final portal screenshots/video remain deferred; final shared teardown needs explicit owner approval.


## Local and actual-read evidence

[Local verification](../evidence/service-deletions/runner-state-check.json) passes **3,183 units**, including 33 new cases and an overlapping 191-case wiring group; 523 PostgreSQL integrations are excluded. The final 398 inputs and nine critical hashes are retained. Earlier fixture/setup failures and the first passing broad run remain separate.

The [actual operator control read](../evidence/service-deletions/runner-state-live-control-check.json) validates the complete current **2,577-byte** service-state object after original caller/resource selection. It performs 34 logical CLI commands in total, with internal HTTP counts unobserved. Raw state and account/bucket/version values stay private. This recorded working-tree read is not a live runner-denial result; committed-source hosted verification is separate.
