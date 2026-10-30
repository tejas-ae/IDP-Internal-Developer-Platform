# Check the held image before timed startup

The actual startup metadata check confirms the holding workflow is active with zero runs, no fetch Secret for this action and no original operator/delivery/trust directory. The retained verification Pod is still scheduled Pending, never started, with its required Secret absent. Its checked image digest is not present in the selected node's reported image list. [Dated readiness observation](../evidence/service-deletions/writer-startup-readiness-check.json). That list is not an exhaustive proof of cache absence.

The original holder has one conservative 60-second startup window after Secret dispatch. Prepare an isolated image pull/execution check before beginning that window, using the existing node and exact published image. The proposed Pod runs the existing holder entrypoint with **`--help` only**, then exits. It supplies no profile, purpose token, API token or AWS role association and cannot acquire a writer session through that entrypoint.

## Reviewed scope

- Create one action-owned namespace: `idp-holder-check-09a59d709af2`, with restricted Pod Security enforcement.
- Create one Pod in it: `image-check-09a59d709af2`, bound to the same existing main node.
- Use the unchanged Linux image manifest `sha256:fc14ad8e05f8582fc9f4dd5637e65024ce61f6fbb644ceb46d8b746d8ec18b99`, fixed entrypoint and `--help` arguments.
- Keep the container nonroot with a read-only root, dropped capabilities, bounded CPU/memory and one memory-backed temporary volume. The default API token is disabled; the new namespace/ServiceAccount must have no EKS role association or IRSA annotation.
- Compare the complete stored Pod specification with the exact target dry-run, then observe successful exit zero, exact runtime image identity and expected help output, and independently recheck that the original holder is unstarted and its required Secret is absent.

The test process has a 120-second deadline. The namespace and Pod are retained after the check. This includes no original-holder change, Secret, IAM/RBAC grant, existing policy change, resource deletion or shared teardown. It adds no node, repository, image upload or VPN.

Review SHA-256: `0787e4e9f09dc8c76b2c5d270054945bdddc6f43f7b7fc8982a65b1b61bf7d2a`.

[Content-bound review receipt](../evidence/service-deletions/holder-image-cache-review.json).

## Admission and failure boundaries

The new namespace passes actual server dry-run. A compatibility Pod dry-run passes in `default`, whose default ServiceAccount has no AWS association/IRSA annotation. This checks the actual API shape without creating a temporary namespace, but it does not establish admission in the new target namespace. After the reviewed namespace is created, its exact Pod must pass another server dry-run before any Pod create.

Each caller-level creation is recorded before dispatch and its returned UID is retained before later checks. Unknown responses or failure preserve the attempt without automatic replay, rollback or cleanup. Kubectl's internal HTTP request count is not observed; the scope permits one logical namespace-create and one logical Pod-create invocation. The target namespace or failed Pod may remain for reviewed reconciliation. No existing resource is deleted or overwritten.

The exact source verification must pass before this window can run. The review is currently unapplied; preparation creates no live object. A successful image check will still not establish original holder TLS startup, writer permission denial or lifecycle proof. Final portal captures/video remain deferred, and final shared teardown still needs explicit approval.


The required [exact-source verification](../evidence/service-deletions/writer-resource-source-run.json) now passes all 3,641 Python, 49 Terraform, six application and 22 holder-image checks. Original reports and all 393 Git inputs agree. Preparation is complete; the additional namespace/Pod creation still requires the owner's explicit scope approval.
