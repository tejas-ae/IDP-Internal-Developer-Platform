# Release execution evidence

Source `15a9d9ac73da0797bc800f451b818fee9116bff3`, fixture `1c98750f3869`, passes 18/18 actual local Docker/PostgreSQL/Temporal recovery checks. All prior create and external deployment records are synthetic. No application image is published, Kubernetes workload changed or actual subsequent AWS release observed.

| Record | Observation |
| --- | --- |
| [Release experiment](execution-check.json) | Generation two, dedicated release workflow, proof-only completion, actual worker exit 47, same-image/original-run recovery, replay and owned cleanup |
| [Independent audit](execution-independent-audit.json) | 34/34; SQL/SDK/history result joins, replay, actual worker exit/mounts/hardening, owned absence, eighteen retained row sets and eleven unchanged captures |
| [Worker image](worker-images/643f4a560263.json) | Eight actual offline checks; allowlisted image built at `37933ef`, unchanged relevant inputs at experiment source |
| [Hosted source verification](source-run.json), [image](source-image-check.json), [Terraform](source-terraform-check.json) | Authenticated exact-source 788 Python / 49 Terraform / 6 image conditions |
| [Retained migration](catalog-migration.json) | All eighteen original-column row sets unchanged; new release activation table empty; verified private 141,157-byte snapshot archive/listing |
| [Initial failure](execution-initial-failure.json), [reconciliation](execution-initial-reconciliation.json) | Administrator mistakenly targets a not-yet-created database; six independent conditions confirm no database/container, request dispatch or workflow |

Service `525405fe-3492-484e-851b-d50e08890a7d`, original create operation `ddc24dd8-9c90-4414-aa5c-f1bdfc13344e`, release operation `ee4512ba-b6c3-46c3-9e1c-53fe452d81cc`, original release run `01a1457e-1463-71fe-b692-3b46a40493fc`. UTC bounds are 2026-10-16 16:14:11.698100 through 16:14:37.446911. The result is verified generation two with the exact requested project source; fake image/Git identities remain visible and explicitly synthetic.

The actual history contains 49 events and exactly two deployment signals: a bare signal with no admitted proof, then the valid notification. The first returns to waiting; the second reaches SQL success. The notification callback is deliberately interrupted after signal acceptance but before acknowledgement; this is not a notifier process kill. The actual worker then exits 47 after durable success before replying. Its replacement recovers the same run/result. Closed-run acknowledgement adds no signal. The exported history independently replays with only begin, prepare, wait and verify-release activities. Earlier create and runner snapshots remain unchanged.

Request-method/pool latency is 0.010610s; acceptance through catalog result is 8.035302s, including setup, bare-signal retry and synthetic evidence preparation; replacement Docker launch through original SDK result is 15.759894s. These are local single samples, not actual deployment speed or an objective. [Measurement boundaries](../../docs/MEASUREMENTS.md#local-release-recovery-sample) disclose what is included. Manual effort, a comparable baseline and actual bills remain unknown.

The public result is an exact projection omitting the synthetic endpoint; the full result stays private with its hash. SQL and SDK results match the completed Temporal payload. Owned fixture containers and isolated catalog are absent only after history reconciliation. Private SQLite/history/catalog exports and backups remain; archive listing is not restoration. The independent audit compares all 275 previously tracked evidence files and all eleven image/report/dimension pairs unchanged.

Full local regression at source `37933ef` passes 788 cases in 131.87s; the corrected fixture/protocol subset passes 20 in 1.45s. An earlier full run had one faulty test stub, then was corrected; it is not relabelled successful. The first source's hosted verification is superseded/cancelled by the corrective push, not claimed as passing. Exact corrective-source hosted verification passes 788 Python cases, 49 Terraform mocks and six image checks; original run/job associations and artifact archive digest are authenticated.

Actual subsequent AWS release and developer deletion, continuous hosting/rotation, field admission, TLS, restore, billing, video and independent learner reproduction remain open. Delete requests stay held. Shared local/AWS resources remain retained; final shared teardown requires explicit approval.

## Manual capture pending

In the project Terminal, maximize the window, clear with Command-K and run `make release-execution-review`. Keep the entire synthetic classification, source/fixture/service/operation/run IDs, generation-two result, original UTC bounds, all three intervals, 49-event count, same-image flag, success, 18/18 and four limitations visible. If needed, reduce Terminal font size before capture. Use Command-Shift-4 and save the untouched original as `evidence/service-releases/screenshots/execution-checks.png`. Do not edit/crop it. Original pixels, report hash and committed renderer must be reviewed before publishing. Existing captures need no repeat.

Exact-source [GitHub run 38930335894](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/38930335894) passes 788 Python cases, 49 Terraform mocks and six application-image checks at `15a9d9a`. Original source/run/job associations and the artifact archive digest are authenticated. The push identity job is correctly skipped; this verifies source without a publisher role assumption, upload or actual AWS application release. Local full regression was at `37933ef`; the corrected fixture/protocol subset passes 20. Image inputs remain unchanged between the image-build and corrected experiment sources. Later documentation heads are not covered by this exact-source run.
