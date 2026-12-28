# Real Local Delivery Verification

Verified October 14, 2026, 12:07:40–12:09:50 UTC, against [af21a96](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/af21a9696445a18a2159f15fcf7f37e10e55a22a). The [report](verification.json) records 56 matching committed input checksums, 82 passing tests without skips, and 15 successful experiment checks.

The check authenticated the actual CLI against local Keycloak, accepted a request through the HTTP API, and waited for its persisted Temporal workflow. Operator tooling built and loaded the maintained Python template, published desired configuration to a read-only local Git source, and let Argo CD create real Kubernetes resources. The worker verified that workload's HTTP identity before recording request success.

## Observations

- Dedicated Kubernetes 1.36.1 cluster and private kubeconfig; existing default context unchanged.
- Recorded Docker and node images have matching filesystem layer digests, startup configuration, architecture, and OS. Their reported image IDs differ between stores and are recorded separately.
- Two distinct image builds expose baked versions 1.0.0 and 1.1.0 through the actual endpoint.
- An unavailable image produces ErrImageNeverPull and Argo Degraded while the previous ready replica continues serving version 1.1.0.
- Repairing the desired image in Git restores Argo Healthy at the repaired revision.
- An unsupported Role manifest is rejected by the AppProject and no Role is created.
- Five permission denials pass: controller secret reads in application/system namespaces and Role creation; application secret reads and Deployment changes. Controller Deployment patch permission is allowed.
- Restricted admission rejects a privileged Pod in a server-side dry run.
- Argo CD restores the Git-defined replica count after a live scale-to-zero change; the endpoint is verified afterward.
- Later operator updates preserve the initial request's historical result.
- Application deletion removes Deployment, Service, ServiceAccount, Pods, and ReplicaSets; repeated cleanup leaves desired Git configuration unchanged.

This is local operator-controlled GitOps delivery. Developer release/delete API operations, authenticated production Git transport, trusted CI results, generation-fenced automatic publication, workload network isolation, and AWS resources remain separate work. Local version updates do not constitute a fully implemented platform release.

## Measurements

| Local interval | Seconds |
| --- | --- |
| Durable request acceptance to verified real endpoint completion | 4.624 |
| Two cached template builds and node loads | 2.835 |
| Desired version update publication to verified endpoint version | 3.878 |
| Git image repair to healthy revision | 0.894 |
| Replica drift injection to recovered endpoint | 29.027 |
| Application deletion through dependent inventory and desired-source removal | 31.353 |

Single sample; shared cluster and Argo CD were already running, and images were prepared before request acceptance. Image-repair recovery can reuse the previous ready replica. Intervals and exclusions are defined in [measurements](../../docs/MEASUREMENTS.md). AWS provisioning, trusted release speed, and active human effort remain unmeasured. No manual time-saving baseline is claimed.

## Reviewed manual proof

[argocd-ready.png](screenshots/argocd-ready.png) shows the Ready node with Kubernetes 1.36.1 and all eight Argo/local-source pods at 1/1 Running. It covers both startup checkpoints. It contains no visible credentials and was published without edits or redactions.

The supplied file's modification timestamp is October 14, 2026, 12:01:19 UTC. Capture time is not independently confirmed. It was provided during implementation before the committed-source experiment, so it demonstrates startup state rather than that report's specific workload/run. Source context: the working implementation that became `af21a96`; runtime versions and image selection are recorded in [the delivery lock](../../deploy/local/delivery-lock.json).

Commands visible in the image use the isolated kubeconfig and context for node and `argocd` pod inspection.

Two further supplied captures show the separate demonstration at implementation commit `af21a96`, desired-source revision `ae932741fc4379c09b141cf9732ae055c59fb5eb`. Their file timestamps are recorded below; exact capture times are not independently confirmed. Both were reviewed and published without edits or redactions and contain no visible credentials.

| File and UTC modification time, October 14 | Visible observation |
| --- | --- |
| [application-healthy.png](screenshots/application-healthy.png), 12:17:26 | Service `f4f61d41-83c1-4a7f-a332-28bf685b0797`, expected source revision, Synced/Healthy, one desired and ready replica, ready container with the loaded image |
| [verified-endpoint.png](screenshots/verified-endpoint.png), 12:18:56 | Loopback `/version` address and matching service UUID, generation 1, baked version 1.1.0 |

The supplied failure and recovery captures have also been reviewed locally. Their implementation remains `af21a96`, using the same demonstration UUID. Each filename timestamp below is a file modification time; exact capture times are not independently confirmed.

| File and UTC modification time, October 14 | Visible observation |
| --- | --- |
| [invalid-image.png](screenshots/invalid-image.png), 12:26:27 | Desired-source revision `f6ea76b167a3d6ba087190ee91ef988371324f14`; Synced/Degraded, one ready previous container, and a failed replacement with ErrImageNeverPull |
| [recovered-application.png](screenshots/recovered-application.png), 12:30:14 | Repair revision `89a1ac985f87103169b2f68b26a6fb9987af2973`; Synced/Healthy and one ready replica, with the failed pod still visible during cleanup |

The recovery image includes an initial shell command-not-found attempt followed by the successful full recovery command. It has not been edited to remove that history. It proves recovered desired state and availability, not that every old pod had already disappeared. Runtime final inventory and a cleanup screenshot remain pending. [Manual instructions](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/LOCAL_DELIVERY.md) give the screen, full commands, filenames, and capture sequence.

## Retained environment and cleanup

The check removed its own workload, source directory, temporary catalog, session, and processes. Raw logs and persisted workflow history remain in ignored private storage. The shared project cluster, Argo CD components, and read-only Git source remain for learning. Local catalog and identity containers remain separate. No cloud resources were created.

A separate operator-created demo is retained for manual captures: service `f4f61d41-83c1-4a7f-a332-28bf685b0797`, generation 1, version 1.1.0. It is a capture fixture, not the report's accepted request. Its owner is Tejas Attarde; local review time is October 15, 2026, 12:12 UTC. Capture proof, then remove it with `scripts/local_delivery.py delete` using that UUID. Inspect and remove the dedicated cluster after captures using [shared cleanup](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/LOCAL_DELIVERY.md). No automatic cleanup schedule is configured.
