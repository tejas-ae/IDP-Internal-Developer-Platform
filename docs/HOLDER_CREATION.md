# Retain a holder creation attempt

`HolderCreationJournal` records one Pod and immutable Secret attempt for the original action. The optional `creation` argument of `OriginalKubernetesClient` uses that same open journal, original catalog and retained identity. Ordinary readers retain their existing routes; this is an internal trusted-code seam, not a new public write API or a runnable installer.

## Record before sending

The canonical directory is `.local/cloud/holder-creations/<original-binding-sha256>/`. Trusted setup must prepare it privately. The journal never creates a parent, imports history or initializes over an existing file. Its exclusive lock, directory identity, private file modes and pinned record bytes remain checked. The original operator directory and its fixed journal inventory stay separate.

Preparation hashes the exact Pod manifest or the configuration returned by `RunnerHolderPod.configuration`; it stores no Secret data. Dispatch is saved and synced first. The client then consumes the sole send claim before CLI authentication or HTTPS. Failed authentication can therefore leave an unused but consumed attempt. Neither a restart nor a later 404 refunds it.

A returned UID is recorded only after a 201 response with the expected identity and metadata. Secret type, immutability and data must also match. Later observations preserve that returned UID. A matching object after a lost reply remains an unacknowledged candidate: matching bytes do not prove which request created it.

## Keep the startup dependency intact

The client proves the exact new name absent through a named 404 Status response. A pre-existing object, malformed response or collection/sibling request refuses. No PUT, PATCH, DELETE or generic create route is added.

Secret preparation requires the acknowledged Pod UID and its independent scheduled-Pending selection. Immediately before sending, the client reads the namespace, ServiceAccount and Pod again and applies the complete never-started validator to the retained definition pin. It then proves the Secret absent and starts the same startup budget before dispatch. TLS/token readiness still completes that window separately.

The core API omits a false `tty` field. Selection and the running reader now accept that documented omission while preserving the raw definition pin; true or untyped values still refuse. See the [pinned Kubernetes API type](https://raw.githubusercontent.com/kubernetes/api/v0.36.1/core/v1/types.go).

## Verification and limits

Local verification passes 2,982 units, including 40 new cases: sixteen journal, twelve Pod-client, seven Secret-client and five TTY cases. These groups overlap the full suite; 523 PostgreSQL cases are excluded. Actual private files, locks, local HTTPS and fixture CLI processes use simulated catalog/cloud/Kubernetes replies. The first Secret fixture attempts expose a shared temporary executable name and missing resource versions; those reports remain retained. Production guards are preserved.

No real Pod, Secret, policy or permission is installed by these checks. The original catalog still needs a separately reviewed activation; the live source factory, policy installation and full lifecycle remain unfinished. Unknown creates require reviewed reconciliation, never automatic cleanup or retry. Owner screenshots/video remain deferred, VoiceOver pending, and final shared teardown requires explicit approval. Final source identities and hosted results belong in the [evidence index](../evidence/service-deletions/README.md).
