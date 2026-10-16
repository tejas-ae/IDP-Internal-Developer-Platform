# Service deletion evidence

The dedicated deletion completion protocol is implemented; actual AWS removal remains pending. Exact-source hosted verification at `17ccaa3` passes 924 Python cases, 49 Terraform mocks and six image checks; archive/source/run/job associations are authenticated. A dedicated local worker passes eight offline checks.

| Record | Observed boundary |
| --- | --- |
| [Initial local attempt](execution-check.json) | Actual isolated Docker/SQL/Temporal starts the original delete run, then first synthetic proof admission returns `STALE_DELETE_PROOF`; eleven checks pass, zero proofs admitted, no successful completion |
| [Worker image](worker-images/66636c81a807.json) | Eight offline allowlist/profile/credential/import checks at `17ccaa3`; local cache retained, no registry upload |
| [Platform catalog migration](catalog-migration.json) | Nineteen original-column row sets unchanged; four new tables empty; private 166,579-byte consistent snapshot/archive listing verified |
| [Retained service catalog migration](aws-catalog-migration.json) | Nineteen original-column row sets unchanged; four new tables empty; private 173,658-byte consistent snapshot/archive listing verified; no AWS mutation |
| [Hosted run](source-run.json), [image](source-image-check.json), [Terraform](source-terraform-check.json) | Authenticated exact-source 924/49/6; push identity job correctly skipped; no publication/deployment performed |

Fixture `abdae8b0bc89`, service `1b62a10e-3b41-4468-bbcf-6645b912963c`, delete operation `44fc71c7-8b97-4968-bb1d-54a7a67b7b76`, original run `01a14652-75ce-793b-9ace-0789e2754b59`. All prior create, ownership and external-removal observations are synthetic. The original local catalog, Temporal server/store and fault worker remain retained for reconciliation; no replacement request/run is created. The historical database clock at the failed admission is unrecorded; later agreement cannot establish its cause.

The [guarded continuation](../../docs/DELETION_EXECUTION.md#original-local-proof-refusal-and-guarded-continuation) requires the exact original running/unproven checkpoint, owned runtime, unchanged plan/prior records and current bounded clock readbacks. It preserves the failed report/trace, keeps strict freshness limits and writes separate recovery evidence. Actual continuation and its audit remain pending.

The first full local suite passes 923 in 215.412s; the final core/refresh source passes 924 in 200.776s. Earlier setup/constraint and faulty notification-stub diagnostics stay failed privately. Backup archive inspection is not restoration. No actual AWS service, route, image, branch or workload is removed by the local experiment. Shared final teardown remains unapproved; the real generation-two service and shared project remain retained. All thirteen previous screenshot/report pairs remain unchanged. No new capture is requested before successful recovery and independent audit.
