# Terraform State Storage and Isolation

One protected S3 bucket is created in us-east-1. Two restricted fifteen-minute federation sessions verified real backend locking and state isolation. Fixtures use Terraform's built-in data resource; EKS runner roles, Job adoption, service provisioning, and partial cloud apply remain separate work.

## Recorded checks

| Record | Inputs and result |
| --- | --- |
| [Mock configuration](configuration-check.json) | Source 24ef50a; ten cases passed, twelve files; no AWS calls |
| [Saved-plan guards](plan-guard-tests.json) | Source 34a3603; eighteen passed; changed bytes/inputs/source, wrong account/region, expiry, extra resources, destructive actions, and credential-log misuse rejected |
| [Operator plan](bootstrap-plan-review.json) | Source 34a3603; six creates, zero updates/deletes, account guard and checksum; historical planning event |
| [Actual apply](bootstrap-apply.json) | Source 34a3603; completed with a private backup outside the checkout; one 4.507-second interval including backup |
| [Live bucket settings](storage-status.json) | Versioning, AES256, ownership, public blocks, TLS denial, and no granting bucket-policy statement |
| [Initial experiment](initial-state-check.json) | Source 34a3603; locking/isolation passed but an incorrect three-version expectation failed; cleanup passed |
| [Corrected experiment](live-state-check.json) | Source 8addf2f; twenty-one passed against twelve matching committed files |

The initial expectation assumed an extra empty-state version during initialization. The two actual writes retained two state versions. The corrected check reads saved values and verifies receipts 1 and 2, matching identity and latest version. Both attempts remain recorded.

The live check held two independent writers, rejected a same-key contender, and completed the second while the first stayed held. It denied other-service state/lock reads, shared-state reads, own-state deletion, bucket administration, unscoped listing, and historical state reads by the service session. The operator read previous versions. All fixture versions and delete markers were removed; the bucket remains for foundation work.

Corrected single-run intervals were 1.259 seconds for contender rejection, 0.382 seconds from holder release to completion, and 7.117 seconds for cleanup. They include command overhead and configured waits, not service deployment or human effort.

Use `make terraform-check` for mocks, `make cloud-state-check` for live experiments, `make cloud-status` for current settings, and `uv run --locked python scripts/cloud_bootstrap.py state-report` for the recorded summary. Diagnostics, credentials configuration, plans, and state stay private. The checker did not write temporary credentials; CLI history was disabled.

## Reviewed manual images

Original manually supplied images were reviewed without pixel edits or redactions. No visible credentials or account identifiers appeared. Modification times are file metadata, not independently confirmed capture times.

| Image | Visible event and limitation | File modified UTC |
| --- | --- | --- |
| [bootstrap-plan.png](screenshots/bootstrap-plan.png) | Reopened 14:49:33 event, source 34a3603, checksum, six creates. Supplied after apply; does not show current approval or a pending apply. | October 14, 2026, 14:55:34 |
| [storage-controls.png](screenshots/storage-controls.png) | Manual live observation at 14:53:23; six controls true, separate from the experiment's later read. | October 14, 2026, 14:54:06 |
| [initial-locking-and-isolation.png](screenshots/initial-locking-and-isolation.png) | Initial report, source 34a3603, ended 14:54:50; overall false, selected locking/denial/cleanup checks true. Renamed without altering pixels. | October 14, 2026, 14:57:41 |
| [locking-and-isolation.png](screenshots/locking-and-isolation.png) | Reopened corrected report, source 8addf2f, ended 14:58:29; overall true with correlated fixture IDs, locking/denials/cleanup true, and runner-role limitation visible. | October 14, 2026, 15:06:34 |

The corrected image was supplied and reviewed after the experiment's cleanup. [AWS setup](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/AWS_SETUP.md) gives capture commands. [Owned resources](../aws-foundations/owned-resources.json) account for retained shared resources. Budget-alert proof and independent learner execution remain pending.
