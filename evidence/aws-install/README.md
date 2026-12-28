# The platform of today

On December 25, 2026 the platform was built in an empty AWS account, with the commands of the [install guide](../../docs/AWS_INSTALL.md). In the two days after that, every kind of service was created, used and deleted there.

## The installation

| Part | What was checked | Report |
| --- | --- | --- |
| State bucket | Versioned, encrypted, closed to the public, TLS only | [Status](storage-status.json) |
| Network and cluster | 50 new resources from one reviewed plan, and one healthy machine | [Plan](foundation-plan-review.json) · [Apply](foundation-apply.json) · [Status](foundation-status.json) |
| DNS and storage | All system Pods ready, four network policies in place | [Plan](system-addons-plan-review.json) · [Status](system-addons-status.json) · [Policies](system-network-install.json) |
| Network rules and disk | 9 of 9: a forbidden request and the metadata address time out, and data outlives its Pod | [Check](runtime-check.json) |
| Images | The Terraform runner and two workers, each with its own checks | [Runner](terraform-runner-image.json) · [Create](aws-create-worker-image.json) · [Release](release-worker-image.json) |
| Argo CD | Limited to its namespaces, with a key that only reads | [Install](aws-gitops-install.json) |
| Routing | It may register a service at its address. It may not create load balancers | [Install](public-routing-install.json) |

## The services

| What was tried | Result | Report |
| --- | --- | --- |
| The first service | 5 of 5: its public address serves exactly the image that GitHub built | [Create](aws-create-check.json) |
| Its second version | 12 of 12: address, roles and repository stay, and a worker that was stopped on purpose finished its own request | [Release](aws-release-check.json) |
| A request from the portal | 7 of 7: carried out once, and the first service was not touched | [Request](portal-request-check.json) |
| A deletion from the portal | 7 of 7: both writers could write and were then refused by AWS, and nothing was left. The report lists all five attempts | [Deletion](portal-deletion-check.json) |
| A real browser, from the request to the deletion | 8 of 8, twice. The first round needed one correction, the second one ran without help | [First](end-to-end-check.json) · [Second](end-to-end-repeat-check.json) |
| A release from the portal | 8 of 8: all 193 requests were answered meanwhile. Another release, whose build was cancelled, changed nothing | [Release](portal-release-check.json) |
| An app from a repository of its own | 12 of 12: nothing existed on AWS before the app had answered in its test run. The first release lost 1 of 261 requests, the last one none of 310 | [Own app](own-app-check.json) |
| Every push goes online, and the way back | 15 of 15: a version that failed in the cluster was taken back by itself, and all 1,309 requests were answered | [Pushes](push-check.json) |
| A message queue | 7 of 7: a real message went through | [Queue](queue-check.json) |
| A machine, a database and a bucket | 12 of 12. Two faults were found and are corrected: a full bucket lost its protection, and nobody could connect to the database | [Other kinds](other-kinds-check.json) |
| An app and its database | 20 of 20: entries survived a new version and one that was taken back, and all 1,123 requests were answered | [App and database](app-database-check.json) |
| An inventory before a removal, only reading | 20 of 20: every part belongs to this service, and all of it is backed up | [Inventory](removal-inventory.json) · [Worker](removal-worker-image.json) |

## How long it took

| Step | Time |
| --- | ---: |
| Network and cluster | 16 min 47 s |
| Terraform runner, built and published | 1 min 10 s |
| DNS and storage agents | 59 s |
| Argo CD | 58 s |
| **All 24 commands, from the bucket to the routing** | **26 min** |
| The first service, until its address was checked | 7 min 48 s |
| Its second version, with a worker stopped on purpose | 1 min 45 s |
| A service from the portal | 6 min 59 s |
| Its deletion, in two parts | 10 min 11 s |

## What this does not show

- Services answer over plain HTTP, and there is one copy of each on one machine.
- Restoring a backup and losing a zone were not tried.
- One service had to be repaired while it was created, and that has no report.
- How long a person was busy.

The [long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/aws-install/README.md) has every timed step.
