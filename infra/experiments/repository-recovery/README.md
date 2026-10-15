# Failed Apply and Resource Reconciliation

This isolated operator-only root creates one empty `idp-recovery/<uuid>` repository. It is not a service-runner template. A deliberate postcondition compares the returned registry ID with an impossible fixture value when fault injection is enabled. The computed registry ID is unknown on a fresh plan, so creation can finish before the apply reports the failed condition.

The purpose is to observe an actual failed apply with a resource and state remaining. There is no arbitrary shell command, provisioner, widened runner role or modified production template. The repository stays immutable/AES256, tagged by fixture service UUID, and cannot be force-deleted with images.

`make operator-recovery-check` creates the unique fixture, selects exact saved plans and verifies this sequence:

1. Create with the deliberate condition enabled; require the specific apply failure, stopped writer, actual repository and verified partial-state backup.
2. Inspect retained state and the actual AWS repository. Preserve its identity.
3. Disable the fixture condition and review a fresh plan. Require no resource mutation.
4. Apply that new plan, require success and confirm the same repository still exists.
5. Review/apply a delete plan and read actual repository absence. Retain empty state, version history and private recovery copies.

The helper binds source, account/actor, UUID, inputs, exact backend and plan bytes with a thirty-minute window. It refuses another unresolved writer or an untracked repository at the intended name. It does not automatically erase failed state or remove locks to make a retry pass. Backend state is under `operator/recovery/services/<uuid>/terraform.tfstate`, outside all service-runner grants.

The failure test needs fresh state. Its first mock case reused another test's created registry ID, causing a planning failure rather than the intended apply-time failure. Separate test files now isolate state, and the initial failed configuration report is preserved. Configuration mocks remain distinct from the actual AWS result.

This experiment does not test a killed EKS writer, loss between AWS creation and state persistence, import of an untracked resource, backup restoration or an application deployment. Those need their own guarded experiments. [Terraform postconditions](https://developer.hashicorp.com/terraform/language/expressions/custom-conditions) stop execution on a failed result; they are not automatic rollback.
