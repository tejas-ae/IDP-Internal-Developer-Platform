# Package the holder entrypoint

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
