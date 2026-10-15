# AWS System Bootstrap

The cluster configuration enables strict VPC CNI network enforcement. Ordinary pods start denied until their allow policies exist. Host-network system agents are exempt and belong to the trusted operator boundary.

The initial foundation plan installs the Pod Identity agent, VPC CNI, kube-proxy and a private worker. CoreDNS and EBS CSI remain disabled until `system-network.json` is installed on the new cluster with a dedicated private kubeconfig/context. Then review a fresh plan that enables `system_addons_enabled`; do not reuse the initial plan.

The reviewed policies target only kube-system. CoreDNS accepts cluster DNS requests and reaches VPC DNS/private API endpoints. The EBS controller reaches DNS, private HTTPS API endpoints, external AWS HTTPS APIs and the Pod Identity agent at `169.254.170.23:80`. The storage node agent has its own narrower DNS/API policy and reads node metadata from Kubernetes. That agent address differs from EC2 instance metadata at `169.254.169.254`; metadata access is not granted. The policies use the reviewed `10.42.0.0/16` profile and must be revised together if that network changes.

These four policies are installed and read back on AWS. All five addons and six system pods are ready; the separate runtime experiment verifies DNS, permitted/blocked HTTP, ordinary-pod metadata timeout, restricted admission and persistent storage. [Dated evidence](../../evidence/aws-foundations/README.md) states the exact observations and limits. A NetworkPolicy's presence alone does not prove enforcement. Application/platform policies and delegated runner admission remain subsequent work.

The operator commands check that the dedicated context's endpoint/certificate matches the selected active AWS cluster, validate existing ownership/content, use server-side dry-run, install without forcing conflicts, then read all four exact policy specs back:

    make system-network-install
    make system-network-review
    make system-addons-prepare
    make system-addons-plan
    make system-addons-plan-review

The addon operation uses separate private input/plan/receipt files. It accepts creation or unchanged state for CoreDNS and EBS CSI only; all fifty existing foundation addresses must be unchanged. Updates, replacement, deletion, missing addresses and another resource are rejected. Apply must supply the current checksum:

    .venv/bin/python scripts/cloud_foundation.py apply --operation system-addons --plan-sha256 EXACT_REVIEWED_CHECKSUM
    make system-addons-apply-review
    make system-addons-status

The managed template supplies AWS_REGION. The storage controller disables SDK instance-metadata fallback; its Pod Identity association is its credential path, and its network rules permit the identity agent and exclude instance metadata. An explicit extra AWS_REGION entry caused a real duplicate-key creation failure and was removed. See [the driver's installation guide](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/master/docs/install.md). The runtime experiment subsequently verified disk creation, mounting, persistence and deletion. This does not audit every action in the storage role's managed policy or every credential path.

The first corrected creation then timed out while the storage node plugin restarted. Logs showed failed IMDS lookup followed by a Kubernetes API attempt; the default-deny policy had no node-agent allow rule. The node now explicitly uses `metadataSources=kubernetes`, with SDK metadata fallback disabled and a separate DNS/API allow policy. Host networking stays disabled. This preserves the metadata restriction rather than opening it to make startup pass.

A failed stored addon may require replacement rather than the creation-only scope. `--operation storage-repair` is restricted to the selected EBS addon currently in CREATE_FAILED; prepare, plan and apply recheck that state, exact network policies and normal plan binding. Only that addon may be deleted/recreated; DNS and all fifty existing foundation addresses must remain unchanged. Healthy, creating or updating addons cannot enter this repair. Preserve the failed receipt and exact state before generating the repair selection.

After the actual rollout, clear Terminal and capture `make system-network-review` to `evidence/aws-foundations/screenshots/system-network.png`, showing source/time, namespace, four exact policies and the enforcement limitation. Capture `make system-addons-status` to `evidence/aws-foundations/screenshots/system-addons-ready.png`, showing source/time, ACTIVE addons, ready system pods and version/policy checks. Use Shift–Command–4; exclude account IDs, ARN, personal IPs, credentials and full workspace paths. The owner supplied addon readiness and runtime-summary captures; both are reviewed and published unchanged. A separate network-installation image is optional.

Never use the existing default kubeconfig for cloud commands. The dedicated AWS context will be `idp-aws`; local kind verification remains `kind-idp-local` with its own file. Preserve both and specify the intended file/context on every operation.

## Runtime proof

Mirror the immutable official amd64 BusyBox probe through a uniquely tagged temporary regional ECR repository with `.venv/bin/python scripts/cloud_probe_image.py prepare`. Docker Hub layer downloads can use an S3 bucket outside the endpoint allowlist; the fixture follows the intended regional ECR path instead of broadening that policy. Login input stays in memory and temporary private Docker authentication is removed. Repository identifiers and private image URI stay out of public reports.

Run `make cloud-runtime-check` after addon readiness. The ordinary probes use Deployments, a restricted namespace, default-deny traffic and narrow DNS/server rules. The test compares an allowed HTTP response with a denied connection to the same server, checks metadata timeout, rejects a schema-valid privileged pod by server dry-run, provisions an encrypted 1 GiB gp3 claim and verifies a marker after replacing its writer. It removes its exact owned namespace/storage class/volume, then `.venv/bin/python scripts/cloud_probe_image.py cleanup` removes the tagged fixture repository after image use. Preserve any failed reports before rerunning.

`make cloud-runtime-review` reopens the recorded experiment after cleanup. Capture its source/time, fixture ID, checks, measurements, cleanup results and limits with Shift–Command–4 as `evidence/aws-foundations/screenshots/runtime-checks.png`. This is recorded verification evidence, not a claim that the temporary workloads still exist. Keep raw image-pull diagnostics private because registry download URLs can contain temporary signed parameters.
