# Keep the complete CI suite within its runtime budget

The serial run for `04f426a` reached the 60-minute job boundary at roughly 95% Python progress. The retained log puts about forty minutes in the preparation-continuation module. A local profile of the concrete recovery case records about 225 million calls, with 95.85 seconds spent in fixture setup under profiling. This is retained-history validation work, rather than evidence that a cloud request is hanging.

## Change

Source `6d9cd0c` adds the locked `pytest-xdist` development dependency and `scripts/ci_python_check.py`. Independent unit tests use two workers with work stealing; the database group runs afterward in one process because its fixtures share database roles. Automatic worker restarts are disabled. No test is deselected from the combined suite, and the existing 60-minute job limit is unchanged. [Distribution behavior](https://pytest-xdist.readthedocs.io/en/stable/distribution.html).

The runner requires both groups to finish successfully and merges their JUnit suites into the original `tests.xml` artifact. Missing reports, duplicate cases, inconsistent counts or outcome totals are rejected. A failed process, failure/error or skipped test cannot become a complete passing receipt. The Terraform and both container checks still follow the Python checks.

The first full parallel run exposes volatile test IDs containing generated UUIDs and timestamps. Workers must collect the same case names; that run fails before execution and remains retained. Source `bbf02de` gives eight affected parameter groups explicit stable labels, including two in the serial database group. Random test inputs and assertions remain unchanged, confirmed by an AST comparison. No global random seed, frozen production clock or skipped test is introduced. [Worker collection requirement](https://pytest-xdist.readthedocs.io/en/stable/known-limitations.html#order-and-amount-of-test-must-be-consistent).

## Offline verification

- **184** related recovery/report/compatibility regressions pass in **271.14 seconds**, using the clean source and two workers.
- A real-process smoke check passes **seven cases** across parallel-unit and serial-database groups, with a merged report.
- Two independent whole-suite collections with different hash seeds produce the same **4,989 unique cases**: **4,461 unit** and **528 integration**.
- **189 affected unit cases** pass after the label correction. Lint/formatting pass for 383 files and the auxiliary driver; 480 committed source inputs match.

The 184-case run initially hits a local permission restriction while opening simulated loopback HTTPS servers. Its diagnostics remain retained; the complete authorized local run then passes. Earlier formatting/metadata checks and a temporary collection helper import-path failure also remain local diagnostics, without changing production guards or old evidence.

The actual retained holder still has 49 image inputs. The compatibility check permits exactly the test command change and two checksum-pinned development packages; removing those additions must recover the original project/lock metadata. Runtime dependency resolution and the earlier runtime compatibility review remain unchanged. Extra workflow changes, a larger timeout, runtime package changes and altered new-package checksums are rejected. No retained image rebuild/upload occurs during this review.

[Local runtime proof](../evidence/aws-rebuild/writer-startup/ci-runtime-local-verification.json), [collection correction](../evidence/aws-rebuild/writer-startup/ci-runtime-collection-local.json).

## Hosted result

The corrected source's [normal CI is running](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44456329723). Local checks establish the implementation and collection behavior; full hosted runtime and its four-report exact-source receipt remain pending. The earlier timeout and worker-collection failure are not relabeled as passes.

## Retained recovery review

A separate existing-only review reopens the original coordinator and six creation predecessors, preserving their owners and locks. Fresh authenticated GETs supply the actual original Pod and full Secret to `BindingRecoveryContext.inspect_helper`. The original Failed, nonzero, unrestarted process and immutable acknowledged body match. All 116 original, eighteen earlier and twenty-eight latest partial pins, 418 runtime inputs and 25 catalog table snapshots remain unchanged. Secret values stay in memory.

The first read-only review stops on a local ancestry-iteration error; its output remains preserved. The corrected read-only review succeeds without creating or claiming a coordinator, sender, reservation, helper or execution. It restores no startup deadline and does not prove remote credential absence. [Concrete readback](../evidence/aws-rebuild/writer-startup/concrete-retained-recovery-readback.json).

Complete hosted source verification before a separate concrete execution design and reviewed scope. No live retry, helper replacement/deletion, holding job, cache/policy change, SQL proof admission, application removal or teardown is authorized by this work.
