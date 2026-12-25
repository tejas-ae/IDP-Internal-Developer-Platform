# Keep the complete CI suite within its runtime budget

A complete check runs on five machines at once. On one machine it took 38 to 65 minutes, and every merge needed it twice: once in the pull request and once more on `main`.

```mermaid
flowchart LR
    PR["Pull request"] --> U["Unit tests<br/>4 equal parts"]
    PR --> D["Catalog, Terraform,<br/>images"]
    U --> C["Proof: every collected test<br/>ran exactly once"]
    D --> C
    C --> R[("Result, under the key<br/>of the tested files")]
    M["Every commit on main"] --> K{"Same files tested by a<br/>commit that is in main?"}
    R -.-> K
    K -->|yes| S["Passed, with a link<br/>to that run"]
    K -->|no| U
```

- **Equal parts.** Machine *n* of 4 takes every fourth test. Slow tests are usually neighbours, so each machine gets its share of them.
- **Nothing gets lost.** The last job counts what pytest collects and compares it with the reports of all machines. One test missing, repeated, failed or skipped, and the result does not exist.
- **Nothing is tested twice.** The result is stored under [one key for all files that a check reads](../scripts/ci_content_key.sh). `main` takes it over if its files have the same key and the tested commit is part of its history. A change in the documentation does not change the key, so `main` stays checked and [requests from the portal](SERVICE_REQUESTS.md) can go on. If somebody else's code was merged in between, the key differs and everything runs again. A result expires after 14 days, and a run that is started by hand always does the whole work.

| Same day, nearly the same tests | Waiting | Minutes that GitHub counts |
| --- | ---: | ---: |
| One machine, two runs | 51 and 65 min | 52 and 65 |
| Five machines, two runs | 14.5 and 12.5 min | 56 and 52 |
| `main` after the merge, before | another 51 to 65 min | another 52 to 65 |
| `main` after the merge, now | 12 seconds | 1 |

Splitting does not save minutes, because each machine has to prepare itself. Not testing the same files twice does. Before the split, about three quarters of the time went into one old test file. [Runs with five machines](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51818209286) · [first reused result](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/51824816636)

[Workflow](../.github/workflows/verify.yml) · [Test runner](../scripts/ci_python_check.py) · [Its tests](../tests/test_ci_python_check.py)

## How it got here

The serial run for `04f426a` reached the 60-minute job boundary at roughly 95% Python progress. The retained log puts about forty minutes in the preparation-continuation module. A local profile of the concrete recovery case records about 225 million calls, with 95.85 seconds spent in fixture setup under profiling. This is retained-history validation work, rather than evidence that a cloud request is hanging.

### Change

Source `6d9cd0c` adds the locked `pytest-xdist` development dependency and `scripts/ci_python_check.py`. Independent unit tests use two workers with work stealing; the database group runs afterward in one process because its fixtures share database roles. Automatic worker restarts are disabled. No test is deselected from the combined suite, and the existing 60-minute job limit is unchanged. [Distribution behavior](https://pytest-xdist.readthedocs.io/en/stable/distribution.html).

The runner requires both groups to finish successfully and merges their JUnit suites into the original `tests.xml` artifact. Missing reports, duplicate cases, inconsistent counts or outcome totals are rejected. A failed process, failure/error or skipped test cannot become a complete passing receipt. The Terraform and both container checks still follow the Python checks.

The first full parallel run exposes volatile test IDs containing generated UUIDs and timestamps. Workers must collect the same case names; that run fails before execution and remains retained. Source `bbf02de` gives eight affected parameter groups explicit stable labels, including two in the serial database group. Random test inputs and assertions remain unchanged, confirmed by an AST comparison. No global random seed, frozen production clock or skipped test is introduced. [Worker collection requirement](https://pytest-xdist.readthedocs.io/en/stable/known-limitations.html#order-and-amount-of-test-must-be-consistent).

### Offline verification

- **184** related recovery/report/compatibility regressions pass in **271.14 seconds**, using the clean source and two workers.
- A real-process smoke check passes **seven cases** across parallel-unit and serial-database groups, with a merged report.
- Two independent whole-suite collections with different hash seeds produce the same **4,989 unique cases**: **4,461 unit** and **528 integration**.
- **189 affected unit cases** pass after the label correction. Lint/formatting pass for 383 files and the auxiliary driver; 480 committed source inputs match.

The 184-case run initially hits a local permission restriction while opening simulated loopback HTTPS servers. Its diagnostics remain retained; the complete authorized local run then passes. Earlier formatting/metadata checks and a temporary collection helper import-path failure also remain local diagnostics, without changing production guards or old evidence.

The actual retained holder still has 49 image inputs. The compatibility check permits exactly the test command change and two checksum-pinned development packages; removing those additions must recover the original project/lock metadata. Runtime dependency resolution and the earlier runtime compatibility review remain unchanged. Extra workflow changes, a larger timeout, runtime package changes and altered new-package checksums are rejected. No retained image rebuild/upload occurs during this review.

[Local runtime proof](../evidence/aws-rebuild/writer-startup/ci-runtime-local-verification.json), [collection correction](../evidence/aws-rebuild/writer-startup/ci-runtime-collection-local.json).

### Hosted result

The full run for `bbf02de` completes its unit step in **32 minutes 14.83 seconds**, but is a failure: 4,426 cases pass and 27 errors remain. One test module relies on a script import path supplied by the local harness; 26 recovery fixture setups copy observations older than the unchanged 30-second freshness bound. The run stops before integration/Terraform/container checks and produces no complete artifact. Preserve its log and metadata; this is not a pass.

Source `547cf57` uses a normal `scripts.ci_python_check` import. Its fixture constructs a new original resource collector and performs fresh simulated SDK observations before building each configuration, instead of copying the earlier selected dictionary. A new regression first reproduces the stale-31-second failure, then passes with fresh reads while preserving the old observations. Production code, clocks and freshness limits are unchanged.

All **26 formerly failing fixture cases**, nine report tests and the new regression pass: **36 cases in 397.46 seconds**. The two independent whole-suite inventories match **4,990 cases** (4,462 unit / 528 integration) without an extra scripts import path. Lint/formatting pass for 383 files; all 480 committed inputs match. [Correction evidence](../evidence/aws-rebuild/writer-startup/ci-fixture-freshness-local.json).

Source `547cf57` [passes full normal CI](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44560211223): **4,990 Python cases**, **49 Terraform mock checks** and **28 container checks** (six application, twenty-two holder), with zero Python failures, errors or skips. Both required suites are present: 4,462 unit and 528 serial database cases. The four original reports and archive digest verify against **480 exact source inputs**. The publishing-identity job is skipped on this push; no AWS resource or registry upload is performed.

The complete workflow takes **2,439 seconds (40m39s)** under the unchanged sixty-minute job limit. The earlier timeout, worker-collection failure and fixture/import failure remain separate unsuccessful runs. [Exact-source receipt](../evidence/aws-rebuild/writer-startup/ci-fixture-source-verification.json), [timing and completion record](../evidence/aws-rebuild/writer-startup/ci-runtime-completion.json).

### Retained recovery review

A separate existing-only review reopens the original coordinator and six creation predecessors, preserving their owners and locks. Fresh authenticated GETs supply the actual original Pod and full Secret to `BindingRecoveryContext.inspect_helper`. The original Failed, nonzero, unrestarted process and immutable acknowledged body match. All 116 original, eighteen earlier and twenty-eight latest partial pins, 418 runtime inputs and 25 catalog table snapshots remain unchanged. Secret values stay in memory.

The first read-only review stops on a local ancestry-iteration error; its output remains preserved. The corrected read-only review succeeds without creating or claiming a coordinator, sender, reservation, helper or execution. It restores no startup deadline and does not prove remote credential absence. [Concrete readback](../evidence/aws-rebuild/writer-startup/concrete-retained-recovery-readback.json).

A fresh read-only review using the extracted, fully verified source also passes at **2026-11-20 04:08 UTC**. It reopens the existing coordinator and six creation predecessors, authenticates the original Failed/unrestarted helper and complete immutable acknowledged configuration, and preserves all 116 original/eighteen earlier/twenty-eight latest pins, 418 runtime inputs and 25 catalog table snapshots. Secret values stay in memory. [Verified-source readback](../evidence/aws-rebuild/writer-startup/verified-source-retained-review.json).

CI correction and existing-state review are complete. A separate concrete execution design and reviewed scope remain before a live retry. No sender, startup deadline or remote credential-absence proof is restored. These results authorize no helper replacement, holding job, cache/policy change, SQL proof admission, application removal or shared teardown. Full project acceptance remains pending the required live lifecycle evidence and owner approval; it is not implied by CI success.
