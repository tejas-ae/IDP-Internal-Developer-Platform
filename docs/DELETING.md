# Deleting

*Deleted* means that a separate search found nothing left. A service goes in a fixed order, nothing after a failed step is touched, and the other services stay as they are.

![First two barriers close, so that nobody can bring anything back. Then the branch goes into the archive, the house and its load balancer are taken away, then the images and the keys. At last a surveyor looks over the empty ground](images/plan-deleting.jpg)

## Delete a service

Press the bin next to its name. The dialog says what goes and what stays, and waits until you have typed the name.

| Goes | Stays |
| --- | --- |
| The app, its address and its load balancer | The history of its requests and what it has cost |
| Its images and the repository for them | Backups of the Terraform state and of the catalog |
| Its roles | The Git branch, as a tag `archive/…` |
| The disk of a machine | One last snapshot of a database, until you delete it in AWS |

A bucket that still holds files is not deleted. The portal says so, and it goes on when the bucket is empty.

## The order

| Recorded step | What goes | Why now |
| --- | --- | --- |
| `writers_fenced` | Nothing. AWS has to refuse both identities that could write, in running and in new sessions | Nobody can bring anything back |
| `git_retired` | The branch. A tag keeps its commits | Argo CD must not start it again |
| `application_removed` | The app in the cluster | The load balancer lets go of it first |
| `route_removed` | Load balancer and firewall rules | AWS keeps them as long as something uses them |
| `registry_removed` | The images, then their repository | Only images that the catalog knows |
| `identities_removed` | Both roles | They carried the blocks, so they go last |
| `absence_verified` | Nothing | A second program lists everything in the account and looks for this service |

For a machine, a database, a bucket or a queue it is shorter: Terraform plans the removal, applies exactly that plan, and AWS may not list anything of it afterwards.

## If it stops

Read the log that the program names. When the reason is gone, `service_requests.py delete NAME` goes on at the same place. Every step looks at what is still there and takes away only that. In the first live run, the program was killed on purpose while it deleted the app. Started again, it went on, and no step ran twice.

## Not from here

Nothing in the portal takes down the platform itself. The cluster, the network and Argo CD belong to everybody.
