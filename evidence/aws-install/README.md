# Rebuild in a new AWS account

On December 25, 2026 the platform was built again in an empty AWS account with the commands of the [install guide](../../docs/AWS_INSTALL.md). These are the reports that the commands wrote. They contain no account number, bucket name or address.

## What is there

| Part | What was checked | Report |
| --- | --- | --- |
| State bucket | Versioned, encrypted, closed to the public, TLS only | [Status](storage-status.json) |
| Network and cluster | A plan with 50 new resources and nothing to change or delete, then one healthy private machine | [Plan](foundation-plan-review.json) · [Apply](foundation-apply.json) · [Status](foundation-status.json) |
| DNS and storage | Two new agents, all system Pods ready, four network policies with the reviewed content | [Plan](system-addons-plan-review.json) · [Status](system-addons-status.json) · [Policies](system-network-install.json) |
| Network rules and disk | DNS answers, an allowed request passes, a blocked request and the metadata address time out. Data on the encrypted disk is still there after its Pod was replaced | [Check](runtime-check.json) |
| Images | Terraform runner, create worker and release worker, each with its offline checks | [Runner](terraform-runner-image.json) · [Create](aws-create-worker-image.json) · [Release](release-worker-image.json) |
| Argo CD | Three workloads limited to their namespaces, with a read-only deploy key | [Install](aws-gitops-install.json) |
| Routing | A controller that can register targets but cannot create load balancers or change security groups | [Install](public-routing-install.json) |
| First service | Five checks: the runner provisions it, the hosted build is admitted and published to Git, the public address serves exactly that image, and the workflow returns the observed result | [Create](aws-create-check.json) |
| Second release | Twelve checks: a new commit becomes generation 2 of the same service, the public address serves its image, and a worker that is stopped on purpose finishes its own request after a restart. The repository, roles, service and route are the same as before, and so is the record of the create | [Release](aws-release-check.json) |
| Service from the portal | Seven checks: the request was delivered and published once, the running image is the published one, the service has a repository, roles, a route and a branch of its own, and the first service was not touched | [Request](portal-request-check.json) |
| Deletion from the portal | Seven checks: both writers could write and were then refused by AWS, every step is recorded once and in order, nothing is left, history and backups are kept, and the shared environment and the two other services did not change. The report lists all five attempts | [Deletion](portal-deletion-check.json) |
| Complete test through the portal | Eight checks: a real browser requested a web service and deleted it again. The first round stopped once before the deletion and was corrected. The second one ran from the request to the last check without help. Nothing was left, and the two other services never restarted | [First](end-to-end-check.json) · [Second](end-to-end-repeat-check.json) |
| Release from the portal | Eight checks: nobody typed a commit, another image runs at the same address, and all 193 requests during the release were answered. A second release was closed because its build was cancelled, and it changed nothing. The deletion afterwards worked with both in the history | [Release](portal-release-check.json) |
| A developer's own app | Twelve checks: nothing existed on AWS before the app had answered in its test run, only the tested image was published and ran, and from inside the app nothing outside answered. The creation stopped once at its last check and was continued after a correction. The first release lost 1 of 261 requests, the last one none of 310. Two broken versions were refused, and after the deletion the account was as before | [Own app](own-app-check.json) |
| Every push, and the way back | Fifteen checks: an app was created without help, each push became exactly one release, and a version that had passed its test run was taken back because it failed in the cluster. The way back built nothing and brought exactly the image from before. A person then chose an earlier version, and the program left it alone. All 1,309 requests were answered, none by the broken version, and after the deletion the account was as before | [Pushes](push-check.json) |
| Message queue | Seven checks: both plans named only the two queues, a second plan found no difference, a real message went through, and nothing was left after the deletion | [Queue](queue-check.json) |
| Machine, database and bucket | Twelve checks: every plan had exactly the parts of its template, a second plan found no difference, each of them was tried out, and nothing but the database's last snapshot was left. It was deleted later the same day. A full bucket kept its files but lost its protection, which is corrected. Nobody could connect to the database. The correction for that was tried a day later, see the next line | [Other kinds](other-kinds-check.json) |
| An app and its database | Twenty checks: a choice in the portal gave the app a user and a database of its own, and its entries survived a new version, a version that was taken back, and a while without the database. A second user could not look into them, the database could not be deleted while it was used, and a virtual machine reached it encrypted. All 1,123 requests were answered. The app had to be started twice, and its deletion to be continued once. Both reasons are corrected | [App and database](app-database-check.json) |
| Inventory before a removal | Twenty checks that only read: every resource still belongs to this service, five Terraform states and the catalog are backed up, and the Git history is saved. No removal was requested and nothing was changed | [Inventory](removal-inventory.json) · [Worker](removal-worker-image.json) |

The namespace, storage class, disk and image repository of the optional check are removed again.

## How long it took

| Step | Start, UTC | Seconds | Result |
| --- | --- | ---: | --- |
| Create the state bucket | 06:51:11 | 5 | done |
| Read the bucket's settings back | 06:51:16 | 4 | done |
| Write the foundation inputs | 06:51:28 | 1 | done |
| Plan the network and the cluster | 06:51:30 | 20 | done |
| Create the network and the cluster | 06:52:09 | 1007 | done |
| Read the cluster back | 07:08:58 | 7 | done |
| Install the system network policies | 07:09:10 | 7 | done |
| Write the system agent inputs | 07:09:17 | 2 | done |
| Plan DNS and storage agents | 07:09:19 | 13 | done |
| Create DNS and storage agents | 07:09:42 | 59 | done |
| Read the system agents back | 07:10:41 | 9 | done |
| Publish the test image for the optional check | 07:10:50 | 5 | done |
| Build and check the release worker image | 07:10:55 | 10 | done |
| Check network rules and disk recovery | 07:11:12 | 97 | done |
| Plan the trust for GitHub | 07:12:49 | 18 | done |
| Create the trust for GitHub | 07:13:20 | 6 | done |
| Remove the test image | 07:13:26 | 2 | done |
| Build and publish the Terraform runner image | 07:13:28 | 70 | done |
| Install Argo CD | 07:14:44 | 58 | done |
| Build and check the create worker image | 07:15:43 | 12 | done |
| Write the routing inputs | 07:15:59 | 6 | done |
| Plan the routing controller's identity | 07:16:05 | 20 | done |
| Create the routing controller's identity | 07:16:30 | 8 | done |
| Install the routing controller | 07:16:38 | 30 | done |
| Create the first service, from the request to the verified endpoint | 08:49:33 | 468 | done |
| Ship the second release, with a worker stopped on purpose | 10:31:55 | 105 | done |
| Create a second service from a request in the portal | 17:53:02 | 419 | done |
| Delete that service: backups and block, until both writers were refused | 19:28:03 | 297 | done |
| Delete that service: last observation, resources and search, with one deliberate kill | 23:01:23 | 314 | done |

It took 26 minutes from creating the bucket to the installed routing controller, 17 of them for the network and the cluster. The 24 commands up to that point ran one after another, and each of the five Terraform plans was read before it was applied. The plan for the bucket was made a few minutes earlier and is not in the table. The first service then had to wait until the checks of `main` were finished.

From the accepted request to the verified result, the first service took 7 minutes and 30 seconds. About half of that is the hosted build and the wait for the new load balancer. The second release took 1 minute and 10 seconds, because everything except the image already existed. All of these are single runs, not a promise.

## What this does not show

Services run over plain HTTP and with one copy. One of them needed a repair during its creation, which has no report of its own. The [build log](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/BUILD_LOG.md#delete-a-service-from-the-portal) describes it. One machine and single copies of each controller are not high availability. The disk check does not cover restoring a backup or losing a zone. Active human time was not measured.
