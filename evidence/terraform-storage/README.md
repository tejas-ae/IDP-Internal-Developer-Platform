# Terraform State Configuration Checks

This checkpoint uses a mock AWS provider. It does not create a bucket, assume a restricted role, acquire a real S3 lock, or prove cloud denials.

[configuration-check.json](configuration-check.json) records the input revision, checksums, counts, and cloud limitations. Reproduce with `make terraform-check`; raw logs remain ignored under `.local/terraform/`.

Four bootstrap cases check protected private-storage configuration and rejection of unrelated bucket names, malformed account IDs, and invalid deadlines. Six policy cases check shared/service separation, lock-only deletion, scoped workspace discovery, and rejection of cross-scope IDs, path injection, and wildcards.

Real-AWS follow-up requires bucket settings, same-key contention, independent locks, denied other-service/foundation state access, and cleanup inventories. [AWS setup](../../docs/AWS_SETUP.md) lists manual captures; images remain pending until supplied and reviewed.
