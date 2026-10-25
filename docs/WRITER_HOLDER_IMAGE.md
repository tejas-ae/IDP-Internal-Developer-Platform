# Package the holder entrypoint

The subsequent [Pod startup preparation](HOLDER_POD_STARTUP.md) supplies the action-bound in-memory manifest and separates scheduled identity/profile preparation from the later Running operator. It deploys nothing; admission and live installation remain separate.

The dedicated `deploy/writer-holder/Dockerfile` supplies the exact interpreter and script paths required by the holder Pod reader. `scripts/writer_holder_image.py` builds it from committed source and checks it in isolated local containers. This packages code; it installs no holder, creates no original action and uploads no image to a registry. Actual build results are recorded separately from the source addition.

## Select a small, complete context

The builder resolves the static repository import closure beginning at `scripts/writer_holder.py`, including parent package initializers and relative imports. It parses source without executing those modules. The public `deploy/ci/trust.json` is an explicit data dependency: Python imports alone cannot discover files opened later by collectors.

At this source the closure contains 32 Python modules and that one data file. Only those files enter the runtime source tree. Worker/operator configuration, credentials, catalogs, journals, tests, unrelated scripts and the host virtual environment are excluded. Shared library modules contain some operator-side definitions; their presence is not a grant of operator authority. No original private state is copied or adopted.

The runtime dependency export comes from `uv.lock`, omits development dependencies and uses pip's required hashes inside a fresh image virtual environment. Python's base image is pinned by digest. Source hashes are compared with Git before building, checked while staging and checked again afterward. The generated build manifest describes source bytes and dependencies; it is provenance metadata, not an authorization source.

The context contains public source only. Its file/directory modes allow the image's non-root user to read the files, while the enclosing local run and logs remain private. Symlinked, unrelated or changed source refuses. Static import analysis is conservative and cannot guarantee every future dynamic import; actual entrypoint/import checks remain necessary.

## Offline container checks

Two newly owned containers use the same inspected image ID, networking disabled, a read-only root filesystem, UID/GID 10000, dropped capabilities, no new privileges and a bounded writable `/tmp`. One executes the actual default entrypoint with `--help`. The other checks exact source files/bytes, dependency consistency, imports, file permissions and absence of operator state or injected credentials.

The second container generates an ephemeral test CA and simulated structural profiles entirely inside its temporary filesystem. It calls the actual holder CLI with `--stdio --check` for runner and publisher shapes, then verifies rejection of a foreign role and unsafe profile permissions. These are isolated test inputs, never current catalog actions, selected holder identities or real readiness proof. No purpose token, issuer session, AWS credential acquisition or holder TLS connection is exercised by check mode.

The checker compares existing running container identities/start times and retained worker-image selector hashes before/after. Cleanup accepts only the exact newly owned container name, full ID when available, image ID, random owner label and isolated runtime. A mismatch preserves uncertainty rather than removing an unrelated container. The owned probe containers are removed; the built local image cache and private reports remain. Shared resources are not torn down.

```text
.venv/bin/python scripts/writer_holder_image.py \
  --output .local/ci/holder-image-local-check.json
```

Commit the reviewed inputs first. An existing output report refuses overwrite; preserve failed reports and select a new report path after correcting a failure. The checker creates no replacement worker-image selection. A local Docker image ID identifies image configuration; it is not a published registry manifest digest suitable for an EKS image reference. Registry publication and a reviewed immutable reference remain later work.

GitHub verification now runs this holder check separately from the existing six application-image checks and preserves its own JSON report. The final proof must distinguish unit tests, actual local containers, hosted containers and live AWS/EKS behavior. Owner screenshots/video remain deferred until the implementation is ready; final shared teardown still requires fresh explicit approval.

## Local verification

Local units pass **2,762 cases**, including 15 new source-selection/cleanup cases and one client fixture-clock regression, excluding 523 PostgreSQL cases. Lint/format pass 288 files. The [unit receipt](../evidence/service-deletions/holder-packaging-check.json) preserves the earlier pass and subsequent stale-fixture/authentication refusal report. The wrapped authentication cause was uncaptured; only the simulated token/client clock alignment is changed. Production freshness limits remain intact. Counts overlap.

At source `fa290e556a2cac748c7be456f23f18b486edd1a1`, the [actual local image check](../evidence/service-deletions/holder-image-local-check.json) passes **22 conditions**. Both isolated containers run against the built Linux AMD64 image; the dependency closure contains 32 modules and one public data file. The [independent review](../evidence/service-deletions/holder-image-local-review.json) matches all 43 build inputs to that source commit. The build takes approximately 24.65 seconds, one local sample. Owned probes are removed, retained running-container identities/start times and image-selector hashes remain unchanged, and the new image cache remains local.

The profiles and CA in these probes are simulated structural fixtures. No image is uploaded, real holder token reviewed, original action created or Pod installed. Source/test inputs remain unchanged while hosted verification runs. Deployment and live startup remain separate work.

## Exact-source hosted verification

[Run #100](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40218063236) verifies the same source: **3,285 Python cases**, including the 15 image-scope cases, one client clock-fixture regression and 523 PostgreSQL cases, plus **49 Terraform mocks, six application-container checks and 22 holder-image checks**. All reported check-job steps pass; publishing identity is skipped. Counts overlap the local suite.

The [source receipt](../evidence/service-deletions/holder-packaging-source-run.json) verifies the original four-report artifact digest, all 369 archived files against their Git blobs, every Terraform/application/holder input and twelve local hashes. Original [holder](../evidence/service-deletions/holder-packaging-source-holder-image-check.json), [application](../evidence/service-deletions/holder-packaging-source-image-check.json) and [Terraform](../evidence/service-deletions/holder-packaging-source-terraform-check.json) reports are preserved. An initial generated verifier used an incorrect archive-count literal; its original source is retained, and the corrected verifier checks the independent Git tree and every blob rather than accepting a count alone.

The [fresh original catalog read](../evidence/service-deletions/holder-image-retained-check.json) after the local image checks still observes generation two present, zero deletion actions/executions and expected exit two. It performs no catalog writes or cloud requests and does not repeat the earlier full-table comparison or observe current workload health/account balance. Later evidence-only commits change no image/runtime inputs. The image remains unpublished and uninstalled; original-action manifest/profile ordering and live startup remain open. Captures stay deferred and final shared teardown remains unapproved.
