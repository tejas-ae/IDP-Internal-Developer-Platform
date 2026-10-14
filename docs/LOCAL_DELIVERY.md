# Local Kubernetes Application Delivery

The local environment deploys the maintained Python HTTP template through Argo CD. An operator builds and loads a recorded image, commits desired resources into a disposable local Git source, and verifies the actual endpoint. The delivery check also accepts a real authenticated request and completes its existing workflow using that endpoint.

GitHub holds implementation and reviewed evidence. The local Git source holds generated application configuration and is served read-only inside the dedicated cluster. It uses no GitHub token or deploy key. This development transport does not establish production repository authentication, trusted CI, or network isolation.

## Prepare the environment

Complete [local setup](LOCAL_SETUP.md) and start the catalog and local identity provider. Then:

    make delivery-cluster
    make delivery-install

The cluster is `idp-local`, with a digest-pinned Kubernetes 1.36.1 node. Every project command uses `.local/kubeconfig` and context `kind-idp-local`. Existing Kubernetes contexts remain separate. The API server binds to loopback. Do not use the default context for these commands.

Argo CD 3.5.5 uses the namespace installation profile. Bootstrap installs its pinned custom-resource definitions separately, checks upstream checksums, and resolves runtime images from the recorded [delivery lock](../deploy/local/delivery-lock.json). Redis uses the same selected official version from Docker Hub because the initial upstream registry request was rate-limited.

The controller can change Deployments, Services, and ServiceAccounts in `idp-apps`. It can read workload status and Roles there, but cannot create Roles or read application or system secrets. The AppProject permits only the selected local source, namespace, and supported resource kinds. The default project permits no deployment destinations. Namespace admission enforces the restricted pod profile. The local kind networking plugin does not prove NetworkPolicy enforcement; workload network isolation remains separate work.

The read-only Git daemon is a platform bootstrap component in `argocd`. Its host mount exposes only `.local/gitops/repos`, containing disposable manifests. It has no service-account token, write mount, or receive-pack permission. Application pods cannot mount that directory under the restricted profile.

## Deploy and inspect

For an accepted operation, obtain its service UUID and generation from the catalog. Replace the placeholders:

    uv run --locked python scripts/local_delivery.py deploy SERVICE_UUID --generation 1 --version 1.0.0
    uv run --locked python scripts/local_delivery.py status SERVICE_UUID
    uv run --locked python scripts/local_delivery.py forward SERVICE_UUID

Leave forwarding in its own terminal. Visit `http://127.0.0.1:58081/version` and `/health/ready`. The version endpoint reports the service, generation, and version baked into its image. Readiness matches the workflow's identity contract. Forwarding attaches to a selected pod; restart it after a version update or pod replacement.

To complete a running request, register the verified target using [workflow operations](WORKFLOWS.md):

    uv run --locked python scripts/deployment_local.py OPERATION_UUID http://127.0.0.1:58081/health/ready

Keep forwarding alive while the worker verifies the endpoint. These are operator commands. Developer release/delete API operations, automatic Git publication with generation fencing, and trusted build-result delivery are still to be implemented.

## Manual demonstration and screenshots

    uv run --locked python scripts/local_delivery.py demo

This creates or reuses a separate demonstration workload and writes its actual UUID to ignored `.local/delivery/demo.json`. It is a capture fixture, separate from the check's accepted request and cleanup. Its owner, purpose, review time, and cleanup action are recorded locally. Replace `SERVICE_UUID` below with that UUID.

| Checkpoint | Command or screen | Save in `evidence/local-delivery/screenshots/` |
| --- | --- | --- |
| Cluster ready | `kubectl --kubeconfig .local/kubeconfig --context kind-idp-local get nodes -o wide` | `cluster-ready.png` |
| Argo components ready | `kubectl --kubeconfig .local/kubeconfig --context kind-idp-local get pods -n argocd` | `argocd-ready.png` |
| Desired revision delivered | `uv run --locked python scripts/local_delivery.py status SERVICE_UUID` showing Synced, Healthy, revision, and ready replica | `application-healthy.png` |
| Real endpoint | Keep `forward SERVICE_UUID` running; open `http://127.0.0.1:58081/version` showing matching UUID and version | `verified-endpoint.png` |
| Failed update | Run `fault SERVICE_UUID`, then `status SERVICE_UUID`; show Degraded and ErrImageNeverPull | `invalid-image.png` |
| Recovery | Run `recover SERVICE_UUID`, then `status SERVICE_UUID`; restart forwarding and verify the endpoint | `recovered-application.png` |
| Cleanup | Run `delete SERVICE_UUID`, then list applications and workloads showing the demo is gone | `workload-cleanup.png` |

Each abbreviated command above uses `uv run --locked python scripts/local_delivery.py` before its command name. The fault command preserves a private recovery record and leaves the failed update visible until recovery is requested. The previous ready replica stays available because the rolling strategy allows no unavailable replicas. Stop forwarding before a successful replacement; restart it afterward.

On macOS press Shift–Command–4, select the relevant terminal or page, then rename and move the resulting image to the exact destination. Keep identifiers and status visible. Exclude `.env`, kubeconfig contents, password files, tokens, and secret resources. Record capture time, source commit, expected and observed behavior, and any redaction alongside reviewed images. The [evidence guide](EVIDENCE.md) covers all future components. No manual capture is marked complete until its image is reviewed.

## Verify and clean up

    make delivery-check

The check uses a temporary catalog, actual CLI login, persisted Temporal execution, and real Kubernetes pods. It verifies initial endpoint completion, two distinct image versions, missing-image behavior, Git repair, project resource rejection, runtime permission denials, restricted admission, replica self-healing, immutable initial request history, and repeated workload cleanup. It records committed inputs, single-run timings, and environment details. Results belong in [local delivery evidence](../evidence/local-delivery/README.md).

The check removes only its workload, application source directory, temporary database, sessions, and processes. Shared Argo CD, the read-only source, and the project cluster remain for learning and manual capture. A separate demo remains until its operator deletion command is used.

For shared teardown after captures, remove all project applications and verify their finalizers finished, then run:

    kind delete cluster --name idp-local --kubeconfig .local/kubeconfig

This removes the dedicated cluster, including Argo CD and the Git source pod. It preserves other clusters, local PostgreSQL and Keycloak containers, and ignored history/source files. The isolated kubeconfig contains credentials; keep it private even after cluster deletion. Production backup restoration, IAM, Terraform runners, AWS routing, authenticated Git transport, and full platform deletion need their own verification.

## References

- [kind 0.32.0 node images](https://github.com/kubernetes-sigs/kind/releases/tag/v0.32.0)
- [Argo CD namespace installation and supported Kubernetes versions](https://argo-cd.readthedocs.io/en/stable/operator-manual/installation/)
- [Argo CD project restrictions](https://argo-cd.readthedocs.io/en/stable/user-guide/projects/)
- [Kubernetes deployment rollout behavior](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
