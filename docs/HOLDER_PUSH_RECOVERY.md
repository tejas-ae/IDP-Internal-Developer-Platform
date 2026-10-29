# Review the first holder push

The first actual publication at source `266db137e313ce661f3dda11b2f0b3c16ca1599b` creates its dedicated immutable repository and records the returned repository identity. Its Docker push exits unsuccessfully before acknowledgement. The original dispatch stays consumed. No Pod, Secret, policy, writer proof or resource deletion occurs.

## What the checks establish

The original repository incarnation still matches. ECR returns `ImageNotFound` for the exact selected tag and reports no repository policy. Identity-policy simulation allows the five selected upload/read actions, but simulation does not prove effective wire permission or account-level controls. A separate Docker manifest read authenticates and returns “no such manifest.” These observations do not diagnose the original push failure.

The first command discards Docker's captured error detail, so that cause remains unknown. Corrected code now retains a bounded private diagnostic on a failed Docker command, redacting the registry authorization and decoded password. Tests verify that redaction. Earlier reports and the failed attempt remain unchanged.

## Correct the local digest interpretation

On this Mac's Docker 29.8.2 store, image inspection returns an OCI manifest ID. Its configuration is a different content-addressed object. The actual export contains eleven verified layers. The corrected reader checks the exported manifest/configuration chain, compressed layer digests and uncompressed layer identities. A legacy store with a configuration-based ID is checked separately; there is no assumption that one field has the same meaning on both stores.

This corrects earlier prose and receipt labels that called this local image ID a configuration digest. The original producer report bytes remain preserved. The issue would invalidate the old post-push validator; it is **not established as the cause of the first push failure**. Exact observed digests and source/report associations belong in the evidence index. [Docker's containerd store](https://docs.docker.com/engine/storage/containerd/) and [single-platform push behavior](https://docs.docker.com/reference/cli/docker/image/push/) explain the relevant store/platform boundaries.

## One additional reviewed push

A separately prepared local controller can complete one explicitly approved additional invocation against the **same repository, tag and retained image**. Before writing, it checks the current original action, unchanged original plan/attempt, repository incarnation/tags, exact tag absence, actual exported artifact and local tag. The review pins both manifest and configuration digests and the selected `linux/amd64` platform.

It preserves the original failed journal and records its new attempt separately before invoking Docker. It creates no repository, changes no permission/policy, installs no holder, admits no proof and deletes no resource. The returned manifest must hash to the exact exported local manifest and reference the separately verified configuration. A further failure preserves both attempts and diagnostic evidence; there is no automatic loop or cleanup.

The prepared check and explicit approval are separate from execution. Final shared teardown still requires fresh approval.

## Recorded continuation

The owner explicitly approves one additional push. Its separate retained record completes successfully, and an independent read by tag and digest returns the exact local OCI manifest/configuration chain. The original failed journal remains byte-for-byte unchanged. [Actual publication receipt](../evidence/service-deletions/holder-registry-published-check.json). No new repository, policy, holder, proof or deletion occurs during that continuation. The first failure cause remains unknown; success does not retroactively supply its missing diagnostic.
