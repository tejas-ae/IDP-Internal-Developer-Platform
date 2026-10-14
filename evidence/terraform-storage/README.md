# Terraform State Configuration Checks

This checkpoint uses a mock AWS provider. It does not create a bucket, assume a restricted role, acquire a real S3 lock, or prove cloud denials.

[configuration-check.json](configuration-check.json) records the input revision, checksums, counts, and cloud limitations. Reproduce with `make terraform-check`; raw logs remain ignored under `.local/terraform/`.

Four bootstrap cases check protected private-storage configuration and rejection of unrelated bucket names, malformed account IDs, and invalid deadlines. Six policy cases check shared/service separation, lock-only deletion, scoped workspace discovery, and rejection of cross-scope IDs, path injection, and wildcards.

The committed-source run for [24ef50a](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/24ef50a57bab1e36f03223a3de8c28103e50ddab) passed all ten cases with twelve matching input files. [The sanitized operator plan](bootstrap-plan-review.json) records six create actions, zero updates/deletes, the provider account check, and the saved-plan checksum. The raw plan and private inputs are excluded from Git. No apply or operator approval is recorded; the review window expires and a later apply requires a new validity check or plan.

Real-AWS follow-up requires bucket settings, same-key contention, independent locks, denied other-service/foundation state access, and cleanup inventories. [AWS setup](../../docs/AWS_SETUP.md) lists manual captures; images remain pending until supplied and reviewed.
