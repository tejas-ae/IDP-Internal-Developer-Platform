# New-account runtime verification

The [live receipt](verification.json) records twelve successful checks in one fresh owned namespace: restricted admission, DNS for both clients, exact approved HTTP, blocked unapproved HTTP, ordinary metadata HTTP denial, a repeated positive HTTP control, an owned encrypted one-GiB gp3 volume and retained data under a different Pod UID using the same PVC. Namespace/class, physical volume, PV and test repository absence are independently checked after fixture cleanup.

The [image receipt](image-verification.json) keeps the initial Docker-name preflight failure separate from the corrected single publication. The [hosted source receipt](source-verification.json) binds commit, artifact digest, all 407 Git source inputs and original reports: 3,892 Python cases, 49 Terraform mocks, six application-container checks and 22 holder-container checks. The six new manifest cases are included in the Python count. The publishing-identity job is skipped; CI performs no AWS deployment.

The shared EKS foundation remains Active with one Ready worker, five pinned addons, six Ready system pods and four system policies. [Exact helper archives](operators/README.md) describe actual execution and cleanup scope. Raw identities, manifests, state, registry URLs and logs remain private.

These are fixture-scoped policy/data-retention observations. They do not independently prove IMDS hop-limit enforcement, backups, zone recovery, service IAM isolation, application delivery or writer-removal correctness. No screenshot or video is claimed.
