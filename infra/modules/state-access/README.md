# State Access Policy

This module emits a state key, workspace discovery prefix, and IAM policy for foundation scope or one canonical service UUID. It creates no resources and attaches no policy.

State receives Get/Put; only its lock also receives Delete. Configure the S3 backend with the exact emitted `workspace_key_prefix`, `use_lockfile = true`, and the default workspace. Discovery supports initialization without granting workspace state writes.

An allow policy cannot cancel broader allows elsewhere. Compose it with provisioning permissions under a reviewed runner boundary; real cross-service and shared-state denial tests remain required.

Run its adversarial configuration cases:

    terraform -chdir=infra/modules/state-access init -backend=false
    terraform -chdir=infra/modules/state-access test

These check configuration, not cloud enforcement. [Terraform's backend implementation](https://github.com/hashicorp/terraform/blob/v1.15.8/internal/backend/remote-state/s3/backend_state.go) explains initialization's workspace-prefix list.
