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

The exact source verification must pass before this window can run. The original review creates no live object; the separately approved execution and independent readback are recorded below. The successful image check does not establish original holder TLS startup, writer permission denial or lifecycle proof. Final portal captures/video remain deferred, and final shared teardown still needs explicit approval.


The required [exact-source verification](../evidence/service-deletions/writer-resource-source-run.json) now passes all 3,641 Python, 49 Terraform, six application and 22 holder-image checks. Original reports and all 393 Git inputs agree. This verification passed before the owner approved the additional namespace/Pod window.


## Actual result: October 30

The explicitly approved window succeeds once. It acknowledges the new namespace and Pod, passes target-namespace admission and complete stored-spec comparison, then observes the exact published manifest in the runtime image identity. The `--help` process exits zero with no restart and expected options. The single observed controller interval is **19.202308 seconds**; it is not a startup benchmark. [Execution and independent readback receipt](../evidence/service-deletions/holder-image-cache-check.json).

Independent later reads confirm the same test object UIDs, full current Pod-definition pin, reviewed command/security/resource settings, disabled API-token mount and absent IRSA/EKS role association. The existing main node is Ready. The original holder retains its selected UID/definition on that node, remains Pending/never-started and still has no required Secret. The first independent-read launch was blocked by restricted network access; the unchanged read-only reader then succeeds with network access, preserving both attempts.

Both check objects remain. No existing policy, permission, original holder, Secret, writer proof or service resource is changed by this check. Live private profile delivery, TLS/session startup, writer barriers and complete lifecycle verification remain open. Image availability on this node does not guarantee cache retention or later startup latency.
