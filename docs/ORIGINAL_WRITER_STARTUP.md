# Assemble the original writer operator

October 24: `OriginalWriterOperator` assembles the existing policy controllers, holder readers, acquisition/remote/observation records and publisher probe journal under one retained local lock. It is an internal trusted-code entry point, not a new live CLI or permission approval. Focused local checks pass **31 cases** using real private files, advisory locks and a competing process; catalog, GitHub, Kubernetes, issuer and AWS responses are simulated. One authenticated acquisition/observation retains the actual credential object inside the holder.

## Dependencies and authority

Trusted bootstrap supplies an existing `RetainedWriterSelection`, `WriterOperatorCatalog` and `WriterBootstrapSources`. The sources contain the freshly selected publisher/runner resources, existing authenticated policy APIs, state/association collectors, concrete hosted-job/stdio-Pod readers, publication/job readers and deployment selection/collector. They are in-memory dependencies; there is no JSON bundle importer or action parameter accepted from a request.

The catalog must match the original private selector and rediscover its current original AWS `writers_fenced` action. No action means refusal **before any operator file creation**. The actual retained service's last check has no deletion action; this new code has not activated one. The [readiness CLI](WRITER_OPERATOR.md) remains read-only and reports runtime readiness false.

Both supplied holder readers must use that same catalog guard and binding. Publication inventory must use the same authenticated repository reader as the publisher holder. The assembly creates its own concrete `GithubHoldingReader` and `PodStdioHoldingReader` with a common lifetime guard. Existing hosted-job, Pod UID/image/main-process/projection and purpose-token checks remain unchanged. Trusted callers must still review the actual client configuration and origins; Python type/identity checks do not authenticate a cloud account or cluster.

## One original directory

The directory is derived, not supplied:

```text
<original-project-root>/.local/cloud/writer-actions/<original-binding-sha256>/
```

It must already exist at its exact resolved path, be owned by the operator and have mode `0700`. The assembly creates no parent or directory. Trusted setup must prepare this location as part of a concrete service-specific installation review. Another directory, a moved directory followed through a changed object reference, symlink resolution, inode replacement or unsafe ownership/mode refuses.

`operator.lock` is held exclusively and nonblocking for the assembly's lifetime. `acquisitions.lock` remains the existing per-command child lock. Both are private empty regular single-link files with mode `0600`. The named operator lock must remain the same file as the open descriptor. A second actual process cannot acquire it while the original assembly holds it. These locks serialize cooperating local operators; they do not fence another administrator, malicious same-user code or AWS work already accepted.

The six original child records are:

| File | Existing component |
| --- | --- |
| `publisher-fence.json` | Action-bound publisher identity/repository policy intent |
| `runner-fence.json` | Runner policy intent and selected state/association |
| `acquisitions.json` | Original old/later session acquisition intent |
| `remote-acquisitions.json` | Authenticated holder acquisition exchange |
| `holder-observations.json` | Authenticated holder observation dispatch/result |
| `publisher-probes.json` | Fixed ECR request/result records |

No new parent journal or takeover record replaces them. Initial `create=True` requires a reviewed **empty** directory and initializes only these original child formats and lock files. It does not create an AWS action or install policy. Reopening defaults to `create=False` and requires **all eight files**. Missing, unknown, unsafe, foreign or malformed histories refuse before reconstruction. Originals are neither copied, renamed, imported, upgraded nor cleared by this component.

Initial save failure can leave partial history. Preserve it: fresh initialization then refuses the nonempty directory, and ordinary reopen refuses the missing children. There is deliberately no automatic completion, rollback or reset. A concrete reconciliation review is needed; replacing the directory would hide the uncertainty.

## Shared lifetime and durable writes

The publisher/runner controllers, context readers, verifier and child coordinators share one guard. Before and after guarded work it checks the original selector/catalog, current action, source-selection digest, exact canonical directory, directory inode and named/open lock identity. Publisher/runner policy saves keep the existing atomic private replacement and fsync behavior, with original-action checks and persistence readback. Child command journals keep their own existing locking/persistence rules.

The returned objects share references: the acquisition coordinator uses these exact publisher/runner controllers and context reader; remote acquisition, observations and ECR probes use that exact coordinator; the verifier uses that exact holding selection. No credential can be reconstructed from saved hashes. Reopening produces an empty in-memory session map, and an already consumed acquisition is not replayed.

Construction makes fresh catalog/ownership/holder **reads** through trusted dependencies. In live use those reads may contact AWS, GitHub and Kubernetes. It does not invoke `advance`, install a policy, dispatch a workflow, collect credentials, sign a mailbox capability, connect TLS, attach a Pod or admit SQL proof. Tests explicitly exercise simulated subsequent operations; none is an actual cloud operation.

Caller code must deliberately preserve the existing operation order: acquire both old sessions before barriers, install publisher identity before its later sample, then install repository/runner policy before the later runner sample. Existing child checks enforce their sample prerequisites. Calling the complete barrier pass too early cannot produce valid old-session evidence. Actual remote ECR commands and accepted-work reconciliation still need integration.

Closing releases only this assembly's lock descriptor and invalidates its guarded operations. It neither closes caller-owned clients nor stops external holders or accepted cloud work. Trusted orchestration must finish/close its selected transports before releasing administration. Some historical child read methods remain readable after close; that is not fresh authority or resumed capability.

## Failure evidence and next work

A first test setup omitted catalog discovery before constructing its guarded readers: 29 setup errors, corrected without changing production guard behavior. The initial corrected subset passes 29. A further path regression then exposes a real defect: inode-only validation lets the object follow renamed history if its directory reference changes. Preserve the failed test and exact inputs; require the path derived from the original root and binding on every guard check as well as the inode. The corrected 31 cases include authenticated acquisition/observation and restart replay refusal. An intermediate test-import collection error is retained too. [Local source/report receipt](../evidence/service-deletions/writer-bootstrap-check.json).

This completes trusted original component composition. Actual authenticated client/selection construction, the runnable live operator command, exact workflow/image/profile packaging, private job handoff and concrete installation/activation review remain unfinished. S3 and EKS reachability, effective permission denial, accepted-work reconciliation, continuous native handoff and actual ordered removal/recovery are unverified. No real action, holder or AWS write is performed here.

Owner screenshots/video remain deferred, with an explicit capture reminder when implementation is ready. Final shared teardown still requires fresh explicit owner approval.

Full local verification passes **2,591 unit cases**, excluding 523 PostgreSQL integration cases, with lint/format passing 274 files. The 31 startup cases are included; these groups overlap.

The next [private profile handoff proposal](PUBLISHER_PROFILE_HANDOFF.md) resolves the job-identity/secret-read ordering constraint on paper: prepare an exact private fetch capability before dispatch, then publish a job-bound payload only after observing the actual run/check run. It explicitly adds a separate bootstrap object beyond the four transport objects. The fetcher, workflow and live operator orchestration are unimplemented; no secret, object or capability is installed.

## Exact-source hosted verification

[Run #95](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40111171566) checks source `2e38fe9bd5f9a792f52571b429068fbe989ce079`: **3,114 Python cases**, including the 31 startup cases and 523 disposable PostgreSQL cases, plus **49 Terraform mock cases and six application-container checks**. All check-job steps pass; publishing identity is skipped. The original archive matches GitHub's published digest. All 353 archived files match the source Git tree, every Terraform/image input agrees and all nine local-receipt source hashes verify. [Source/report receipt](../evidence/service-deletions/writer-bootstrap-source-run.json). Local/hosted counts overlap. Later evidence/proposal-only commits change no runtime; this remains component verification with simulated startup dependencies, not actual live startup or cloud access proof.

The later [job-side fetcher/manual workflow implementation](PUBLISHER_PROFILE_HANDOFF.md#implemented-fetcher-and-manual-workflow) now validates the grant/profile and starts the existing holder once. Its manual workflow is registered without runs. The earlier unimplemented-fetcher statement describes that prior design checkpoint; actual operator grant preparation, one-shot publication/private secret delivery and live orchestration remain unfinished.


The later [original resource connection](WRITER_RESOURCE_SOURCES.md) supplies actual frozen-identity publisher/runner API reads, current state and cluster association collectors. It can build the source bundle and bind its exact policy adapters to the same open operator's dispatched records. The original assembly now passes its selected runner reader into the complete inventory check, retaining the live holder separately from completed Job Pods. Actual resource reads and pre-start inventory collection succeed; live profile/session orchestration and startup remain unfinished.


The [approved isolated image execution](HOLDER_IMAGE_CACHE.md#actual-result-october-30) now runs the unchanged manifest with `--help` successfully on the selected main node. Independent readback verifies the retained check objects and original holder still Pending/never-started, with no required Secret. This resolves the observed image/runtime compatibility check before timed startup; TLS material, private profile/session orchestration and the original shared startup window remain unfinished.


The later [publisher command handoff](PUBLISHER_PROBE_HANDOFF.md) now connects the original probe journal to fixed job-local ECR execution over the authenticated publisher connection. Real credentials and fixture bytes stay in the job. Complete live orchestration, runner state checks and the remaining independent proof boundaries stay open; no startup approval is inferred from source verification.


The [runner credential-cache preflight](RUNNER_CREDENTIAL_CACHE.md) is an additional live-startup gate. The installed agent has no explicit cache override; referenced defaults exceed the holder window. Complete and review a cache-aware fresh-issuance method before consuming old/later acquisition records. No shared agent setting or identity is changed by the inspection.
