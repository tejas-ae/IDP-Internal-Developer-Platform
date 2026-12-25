# Remove a service from AWS

A developer deletes a service in the portal, and the [watching program](SERVICE_REQUESTS.md#delete-a-service) carries it out. This page explains what happens then, and how an operator does the same with single commands. Each part records what it proved before the next one may start, and the shared cluster, network and Argo CD are never touched.

On December 25, 2026 it [removed its first live service](#the-first-live-removal). The tests use a real PostgreSQL catalog, a real Git repository and a simulated AWS account, cluster and GitHub.

## Before you start

- The creation of the service was verified, and also its release if there was one. A service that stopped halfway needs a person first.
- `make aws-delete-prepare` has saved its inventory, state copies, catalog backup and Git history. It only reads, before or after the developer asked for the removal.
- `make delete-worker-image` has built the worker from the current commit.
- [`writer-check.yml`](../.github/workflows/writer-check.yml) is on `main`, because GitHub starts workflows by hand only from there.
- You are signed in with the operator's own AWS profile. The root account is refused.

## Commands

The developer uses the delete button in the portal, or `idp delete`. This only records the request. Without the watching program, the operator then runs:

```bash
.venv/bin/python scripts/service_removal.py start
.venv/bin/python scripts/service_removal.py start  --plan-sha256 <checksum>
.venv/bin/python scripts/service_removal.py block  --plan-sha256 <checksum>
.venv/bin/python scripts/service_removal.py remove --plan-sha256 <checksum>
.venv/bin/python scripts/service_removal.py verify --plan-sha256 <checksum>
.venv/bin/python scripts/service_removal.py show
```

This is the first service of the installation. For one that was [requested in the portal](SERVICE_REQUESTS.md), name it everywhere: `make aws-delete-prepare SERVICE=<id>`, and `--service <id>` with each command. Stop the watching program until the removal is finished.

The first `start` changes nothing. It prints the plan and its checksum. Read the plan, then pass the checksum to the other commands. A different plan has a different checksum and is refused.

| Command | What it does |
| --- | --- |
| `start` | Activates the request and starts its workflow. Everything happens on the operator's machine |
| `block` | Runs the [writer check](WRITER_CHECK.md), records its proof and [takes over the Terraform lock](STATE_LOCK_HANDOFF.md) |
| `remove` | Deletes the resources in the order below |
| `verify` | Looks for leftovers and finishes the workflow |
| `show` | Prints each step with its times |

## Order

| Recorded step | What goes | Why at this point |
| --- | --- | --- |
| `writers_fenced` | Nothing. Both writers are refused by AWS | Nobody can put anything back |
| `git_retired` | The delivery branch. A tag `archive/<branch>` keeps its commits | Argo CD must not deploy the service again |
| `application_removed` | Target binding, Argo CD application, Deployment, Service, network policy, helper role | The binding goes first, so the load balancer stops sending requests to a Pod that is ending |
| `route_removed` | Load balancer, target groups, security group | AWS keeps a target group while a binding still uses it |
| `registry_removed` | Images, then the repository | Only images that the catalog admitted are deleted. This is where the reserved lock object goes too |
| `identities_removed` | Runner namespace, admission rules, both roles. With the last web service also the three publishing secrets on GitHub | The roles carry the blocks, so they go last. The secrets only name the account, and every web service uses the same ones |
| `absence_verified` | Nothing | A second program looks for leftovers |

A role loses its access policy first and our block 15 seconds later. IAM changes take a moment to spread, and the role must not be allowed again in between.

## What it checks before it deletes

- An object in the cluster is deleted only if its UID and version are the ones just read, and its UID and definition are the reviewed ones. Something new under the same name stops the run. Notes that a controller keeps for itself do not count as a change.
- The inventory is made right before the removal starts, for every service. An older one would describe a cluster that no longer exists.
- A repository, role or secret with another id or date stops the run.
- An image that the writer check did not compare with an admitted build stops the run before any image is deleted.
- Terraform may destroy only resources from the reviewed list. After an interrupted destroy the list may be shorter, never longer.

## Continue after an interruption

Run the same command again. Recorded steps are skipped. The open step looks at each resource again and deletes only what is still there. If Terraform was running, the command first makes sure that it has ended.

`block` can also need a new attempt. If it stops with `sessions_are_too_old_to_block` or `publisher_ended_early`, add `--attempt 2`. This starts new writer sessions and keeps the records of the first attempt. The [other reasons](WRITER_CHECK.md#when-it-stops) need a look before anything else happens.

## The final check

The removal asks for each resource by its exact identity. The final check uses other questions: it lists every repository, load balancer, target group, security group, role, policy and cluster object, and searches the lists for the service. A mistake in one of the two therefore does not hide in the other.

It also confirms that the old state versions, the backups, the archive tag and every earlier catalog row are still there, and that the shared objects are unchanged. The findings are saved in `audit.json` in the private removal folder, also when something is left. Fix the leftover and run `verify` again.

## The first live removal

On December 25, 2026 the owner typed the name of `test-service` in the portal. Two other services kept running next to it. The work took about ten minutes, without the breaks between the attempts.

| Part | Seconds |
| --- | ---: |
| Backups and twenty checks | 86 |
| Block, until both writers were refused | 211 |
| Last observation and lock handoff | 41 |
| Delivery branch | 2 |
| Application, with the program killed on purpose | 100 |
| Load balancer, target groups, firewall rules | 35 |
| Images and repository | 32 |
| Namespace and both roles | 101 |
| Search for leftovers | 3 |

**The interruption.** The program was killed three seconds after it began to delete the application. The target binding was gone, everything else was still there. Started again with the same command, it recognized the recorded steps in less than a second and finished. Every step has exactly one record.

**What was left:** nothing. No resource in AWS, no object in the cluster, four empty Terraform states. The archive tag, all earlier state versions, every catalog row and the backups are still there.

**It needed five attempts, and three of them stopped by themselves.** None of these three deleted anything.

| It stopped | Because | Now |
| --- | --- | --- |
| During the backup | The inventory expected a healthy service. The catalog forgets the health when it accepts a deletion | The inventory follows the catalog |
| During the backup | Fetching the Git history took longer than a minute on a slow line | Requests to GitHub get five minutes |
| After both writers had been refused | The last observation took 32 seconds, and it counts as one moment only within 30. It asked about each service one after another | Independent questions are asked at the same time. It takes 17 seconds |

The first two came from the order in the portal, where the request comes before the inventory, and from the network. The third came from the number of services. No test had more than one. [Report](../evidence/aws-install/portal-deletion-check.json)

## Left on purpose

- The catalog history, all state versions and all backups stay.
- The first service has a second, empty repository with its own service id, for the publisher test. It is not part of the service. Remove it with `scripts/operator_terraform.py --profile service --mode delete` and its own reviewed plan.
- The shared environment stays. Taking it down is a separate decision.

## Code

[Operator command](../scripts/service_removal.py) · [Removal steps](../src/platform_core/service_removal.py) · [Final check](../src/platform_core/removal_audit.py) · [Simulated runs](../tests/test_service_removal.py) · [Run with a real catalog](../tests/test_service_removal_command.py)
