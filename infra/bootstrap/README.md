# Operator Bootstrap

This root defines state storage before foundation and service roots exist. Its private local state must survive until final teardown; its backend cannot depend on the bucket it creates.

Follow [AWS setup](../../docs/AWS_INSTALL.md) for inputs, commands, cost checks, manual capture, and cleanup. `make terraform-check` verifies configuration with a mock provider. The provider lock records signed checksums for this Mac and the Linux runner platform.

The operator manages this bucket. A future service runner receives only its exact state and lock permissions. IAM attachment and live enforcement remain pending.
