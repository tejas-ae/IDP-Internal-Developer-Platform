# Review the retained helper without starting it

The integrated core `3eff3ee` passes **4,883 Python tests, 49 Terraform checks and 28 container checks**, matching all 470 selected source inputs. The exact archive, artifact digest and reports are retained separately. Publishing identity was skipped; verification made no registry upload or AWS resource creation. [Hosted proof](../evidence/aws-rebuild/writer-startup/binding-integration-source-verification.json).

## Current native intake

A new 116-file metadata/hash intake records the current state without changing the consumed 97-file intake. The original configuration reservation is retained, not reset. The actual read-only check confirms the same Pending, never-started helper with its configuration Secret absent; default credential caching Active/Ready at generation 21; the application Healthy/Synced; and all three service-only deny policies absent.

The 84 historical files and 25 catalog table snapshots are unchanged. A separate locked review holds all 13 original preparation locks, refreshes resource targets and matches the retained IAM/ECR/state/association selection. Proposed coordinator, claim, send-reservation and delivery paths are absent. It constructs a prospective successor without initializing it. [Native evidence](../evidence/aws-rebuild/writer-startup/binding-helper-native-intake.json).

## Separate reviewed driver

The [driver](../evidence/aws-rebuild/writer-startup/binding-helper-window.py) uses `BindingPreparationSuccessor`, `BindingPublisherDelivery` and `prepare_binding_holder`. It preserves the complete stopped coordinator, original reserved send, unused delivery journal and failed fork. Future execution would use separate canonical paths and one exclusive window claim. An exact matching explicit approval is required before the execution entry opens native clients.

The proposed bounds allow no helper creation/deletion, permission grant, SQL proof admission, application removal or shared teardown. A future approved window would reuse the existing helper, initialize one separate coordinator/send reservation, create one configuration Secret and one private fetch-secret/holding job, use bounded private S3 delivery, collect four credential samples, perform service-only probes and install three service-only denies. It would temporarily disable and restore credential caching through two shared-agent rollouts. This would briefly affect new credential requests and block the selected service's publishing/infrastructure work. None of these effects is authorized by the read-only review.

## Database correction and verification

The first locked review stopped because its forced PostgreSQL READ ONLY mode rejected the catalog guard's `SELECT … FOR UPDATE`. That guard locks service/action rows to check one coherent action; it does not change application data. The corrected driver permits those short locks while ordinary before/after snapshots retain explicit READ ONLY transactions. The failed diagnostic is preserved.

The actual guard and an empty row-locking read now pass; all 25 catalog snapshots remain identical. **112 offline cases pass**, including driver and existing controller regressions. A separate real PostgreSQL regression is included in the driver's normal hosted verification. [Local evidence](../evidence/aws-rebuild/writer-startup/binding-helper-driver-local.json).

The corrected driver source `285bb0c` has its own [verification run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43637790302), currently in progress. Retain and check that exact source before its final native `review` entry. No final driver scope is claimed yet. Do not run the consumed launcher, reuse its approval, reset its send slot or repin the old intake. A new live retry and any teardown still require explicit owner approval.
