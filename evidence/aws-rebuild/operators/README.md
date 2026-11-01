# Retained rebuild operators

These are byte-for-byte archives of the local operational helpers used to inspect the new account, create and verify its protected bootstrap storage, and prepare, execute and verify the foundation deployment. The receipt in the parent directory describes the actual outcome.

They read private deployment files under `.local/accounts/idp-new` and selected retained preparation records. Those private files, credentials, plans, Terraform state, raw outputs and account-specific identities are not included. These archives are evidence, not a general setup interface or permission to replay an operation.

The apply helpers consume their original dispatch records and refuse an automatic repeat. Preserve failed/unknown responses and reconcile partial state at its original location. The original reviewed Terraform sources are separately hash-bound in the deployment receipts. `SHA256SUMS.json` identifies the archived Python bytes; it does not claim that every helper hash was recorded before dispatch.

System-policy, addon and independent verification helpers are included with their actual successful results. The system-policy/addon dispatches and independent verification summaries also bind their controller hashes. Final shared teardown is outside every helper.
