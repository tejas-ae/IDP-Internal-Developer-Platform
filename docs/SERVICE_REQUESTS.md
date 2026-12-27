# From the portal to AWS: create, release and delete a service

A developer requests a service in the portal. A small program on the operator's machine picks the request up and carries it out. The portal shows every step, and at the end what the developer can use: the address of a web service, or the names of a machine, a database, a bucket or a queue.

A web service goes through infrastructure, image, deployment, load balancer and a final check. An [app that a developer brings along](OWN_APPS.md) takes the same way, but it is built and tested before anything else. Everything else is [one Terraform template](SERVICE_TEMPLATES.md): plan, apply, compare.

```mermaid
flowchart LR
    Dev["Developer<br/>New service"] --> API["API saves<br/>the request"]
    API --> Catalog[("Catalog")]
    Watch["service_requests.py watch<br/>on the operator's machine"] -->|takes the oldest request that fits| Catalog
    Watch -->|any other kind| Terraform["Terraform<br/>plan, apply, compare"]
    Terraform --> Catalog
    Watch -->|web service| Runner["Runner Job in the cluster<br/>repository and roles"]
    Runner --> Build["GitHub Actions<br/>image"]
    Build --> Argo["Argo CD<br/>deployment"]
    Argo --> Balancer["Load balancer"]
    Balancer --> Check["Public address checked,<br/>result recorded"]
    Check --> Catalog
```

## Start it

In the [checkout of the installation](AWS_INSTALL.md), signed in with `aws login`:

```sh
caffeinate -is .venv/bin/python scripts/service_requests.py watch
```

`caffeinate` keeps a Mac awake. As long as this program runs, requests are carried out one after the other without anybody typing a command. `list` shows what waits, what it would cost and what is in the way. `create NAME`, `release NAME` and `delete NAME` carry out a single one. A deletion goes first because it makes room, then a release, then a new service.

On its own the watch works on the two kinds of web services, `python-http` and `own-app`. Allow another kind after you have watched its first run:

```sh
caffeinate -is .venv/bin/python scripts/service_requests.py watch --budget 100 \
  --kinds python-http own-app storage-bucket virtual-machine
```

## What has to be true before it starts one

| Condition | If it is not |
| --- | --- |
| There is a valid AWS login. It lasts at least 12 hours | The request waits. Sign in again |
| All services together stay within `--budget`, $75 a month by default. That is enough for three web services | The request waits. A smaller one may pass it |
| Its kind is in `--kinds`, or a person names the request with `create` | The request waits for a person |
| For a web service: the checkout is at the head of `main`, and that commit passed **Verify platform** | The request waits. The image is built from exactly this commit |
| For an own app: its newest commit was built and answered in a test run | The request waits for the next commit, and the portal shows the reason |

Only one operation at a time changes the installation. If you create a database by hand while a developer asks for an app, the app waits for its turn, up to 20 minutes, and the log says so.

Nothing is started before all of this is true, so a waiting request costs nothing. As long as nobody works on it, the developer can cancel it with the button next to its name.

The monthly cost comes from the prices in each [template](../templates), for the size and disk that the developer chose. It is what the service costs while nobody uses it. Traffic, stored files and messages come on top. A service counts from its start until its removal is finished. What that adds up to is [in the portal](#what-a-service-costs).

## What the developer sees

| Status | Meaning |
| --- | --- |
| Accepted | The request is saved. Nobody has started the work yet, with the reason and the time since when |
| Awaiting operator | The same, but somebody who runs the platform has to start this kind. The sentence says with which command |
| Building | An own app is built on GitHub and started once as a test. Nothing exists on AWS yet |
| Build failed | The app was not accepted. The first sentence says why, and the next commit is tried on its own |
| Starting | The program has taken it and prepares the infrastructure |
| Running | The work is at the step that is shown |
| Completed | The public address answered with the right version, or Terraform found no difference. The address or the names are shown under **What you can use** |
| Going back | An earlier version is put online again, by itself or because somebody asked for it |
| Taken back | This version was started and was not healthy, so the one from before came back. The reason is next to it |
| Needs reconciliation | A step failed or its result is unclear. A person has to look |

### Why something waits

Only this program knows what it takes by itself and what is in the way of a request. It writes both into the catalog with every look, and the portal and the [agents](CODING_AGENTS.md) read it there. So nobody has to guess, and nobody has to ask for the log:

- **Before the request:** the form, the dialogs and the question of an agent say whether this kind starts by itself, whether somebody has to start it, or that nobody is looking right now.
- **While it waits:** the sentence under its name says why. It is not its turn yet, it would go above the limit, the AWS login has ended, or this kind waits for a person.
- **When the program does not run:** its last word is good until its next look should have come. After that, the portal says when the last look was.

In local development there is no such program. Then the portal says that nobody has started the request yet, and promises nothing.

## What a service costs

The page **Spending** lists what every service has cost this month and counts on, once a second. The same number is on the card of the service and next to its other facts. `idp spending` shows the prices and the times behind it.

It is an estimate: the monthly price for the chosen size and disk, times how long the service exists. The time runs from the moment in which the work on AWS begins until the removal is proven. So a waiting request costs nothing, and a removal that takes half an hour is paid for.

| Part of it | Not part of it |
| --- | --- |
| The load balancer of a web service with its two addresses | Traffic, stored files and messages |
| Size and disk of a machine, size and storage of a database | The last snapshot of a deleted database, a few cents a month |
| | The platform itself, about $7.83 a day. The page says so in a line of its own |

AWS shows what was really spent about a day later. The bill is a little higher after short tests, because AWS rounds a load balancer up to full hours. To see it for each service, switch on the tag `ServiceId` as a cost allocation tag in the billing settings. Every resource already has it.

## If a step fails

The request stops, and the watch goes on with the others. It removes nothing and never repeats a step on its own, since a second attempt could build on half a result. The private folder `.local/cloud/services/<id>` holds `failure.log` with the reason, and for a web service its journal.

A web service whose app was already deployed can be continued, for example if AWS took too long to start the load balancer: read the log, then run `service_requests.py create NAME`. Every step looks first at what is there. If it stopped earlier, a second run could build or create something twice, so the command refuses and names the folder with the records. There is one exception. A request that stopped before its first plan has created nothing, for example because Docker was not running. The same command then keeps the old records in `.local/cloud/stopped` and begins again.

A Terraform kind can continue from there: read the log, then use [`plan` and `apply`](SERVICE_TEMPLATES.md#carry-it-out) of the template command. The new plan contains only what is missing.

**Do not merge into `main` while a web service is created or released.** GitHub builds from the head of `main`. The program looks at it again right before the build and takes a newer head once it is checked. After that moment the commit is fixed, and a merge within the next seconds stops the request. `list` shows what is at work.

## Release a new version

The release button is on every card of a web service and next to its name. Nobody has to know a commit. The dialog says what changes and what stays, and then the program starts by itself:

1. It checks that the service is still the one from its records, and fixes the commit: the head of `main`, once that passed all checks.
2. GitHub builds the image. The program accepts it only with the matching proof.
3. The new version is written to the Git branch of this service. Argo CD starts it next to the old one, and the old one answers until the new one is ready.
4. The public address has to answer with the new version and the running image has to be the one that was built. Only then is the release recorded.

The address, the load balancer, the repository and the roles stay. A service can be released as often as needed.

For an [own app](OWN_APPS.md#release), the newest commit of its branch is taken instead. It has to answer in a test run before step 2. Its team can also have [every push released by itself](OWN_APPS.md#release-every-push).

```mermaid
flowchart LR
    Ask["Release"] --> Build["GitHub builds<br/>the newest version"]
    Build -->|failed| Closed["Release closed.<br/>The old version keeps running"]
    Build -->|proof accepted| Git["New version<br/>in Git"]
    Git --> Swap["Argo CD replaces<br/>the old version"]
    Swap --> Done["Public address checked,<br/>result recorded"]
    Swap -->|not healthy| Back["The last good version<br/>comes back"]
    Swap -->|result unclear| Person["A person continues<br/>the same release"]
    Person --> Swap
    Closed --> Ask
    Back --> Ask
```

**What happens if it fails** depends on how far it came.

| When it stops | What the program does | What the developer can do |
| --- | --- | --- |
| Before the write to Git, for example because the build failed | It closes the release as **Failed** and says why. The running version was never touched | Release again, or delete the service |
| After it, because the new version is not healthy | It closes the release as **Taken back** and brings [the last good version back](OWN_APPS.md#if-a-new-version-is-not-healthy), without a build | Correct the version and release again |
| After it, for any other reason | It stops at **Needs reconciliation**. `service_requests.py release NAME` continues: every step looks first at what is already there, and nothing is built twice | Wait |

A request without a commit cannot go stale. If `main` moves while it waits, the newer version is released. The API still accepts a full commit, but GitHub builds only from the head of `main`. A release that names another commit is closed, with that reason.

The database keeps this order, not only the program. A release can be closed only as long as nothing was written, or together with the request that brings the last good version back. The next release or deletion starts from the version that really runs.

Any earlier version of a web service can also be [put online again by hand](OWN_APPS.md#go-back-by-hand).

### The first release from the portal

On December 26, 2026 a test service was created in the portal and then released there, with a real browser and nothing behind the page.

| Step | Seconds |
| --- | ---: |
| Compare the service with its records, start the worker | 5 |
| Image on GitHub | 51 |
| New version in Git | 10 |
| Argo CD replaces the running version | 11 |
| Public address and recorded result | 7 |

From the request to the recorded result it took 97 seconds. Meanwhile a small program asked the public address twice a second, as a user would. **All 193 requests were answered**, first by the old version and then by the new one, at the same address.

The next release was made to fail: its build was cancelled on GitHub. The program closed it, the portal said why, and the running version stayed. After that the service was deleted, with one good and one closed release in its history. [Report with eight checks](../evidence/aws-install/portal-release-check.json)

## Delete a service

The delete button is on every card and next to the name of the service. The dialog says what goes and what stays, and it waits until the name is typed. Then the program starts by itself:

1. It saves backups and checks that every resource belongs to this service.
2. It blocks both writers and proves that they are refused. This part takes the longest.
3. It deletes the resources [in a fixed order](SERVICE_REMOVAL.md#order).
4. A separate check looks for anything that is left.

For a machine, a database, a bucket or a queue it is shorter: Terraform plans the removal, applies exactly that plan, and AWS may not list anything of it afterwards. The dialog says what happens to the data.

The portal shows **Waiting to be deleted**, **Deleting** and **Deleted**. After that the service is off the page, and a link brings the deleted ones back into view. The history of its requests, the backups and the archived Git branch stay.

| Condition | If it is not true |
| --- | --- |
| The latest request of the service has succeeded, or it was a release that failed and changed nothing | There is no delete button. A service that is still created or released, or stopped halfway, cannot be deleted yet. A request that nobody has started is cancelled instead |
| Somebody with write access to the team asked for it | The API refuses |
| This installation created the service | The program leaves it alone |
| There is a valid AWS login | The deletion waits |

If a part stops, nothing after it is deleted. Read the log that the program names. When the reason is gone, `service_requests.py delete NAME` continues at the same place.

At the end, the workflow server and the workers of this service on the operator's machine are stopped. They are not removed.

The [first deletion on AWS](SERVICE_REMOVAL.md#the-first-live-removal) used this on December 25, 2026. It stopped three times before anything was deleted, was killed once on purpose, and continued at the same place each time.

## Keep the lists short

A deleted service stays in the list with its history. When there are too many of them, **Move all to the archive** under **Services** takes the deleted and cancelled ones out of every list, also out of the overview, the requests and the search. The button on a card does the same for a single one, and so does `idp archive ID`.

Nothing is erased. The requests, the proof that nothing was left on AWS and [what it has cost](#what-a-service-costs) stay in the catalog, and the name stays reserved. **Archive** at the end of the page shows what is in there, and every writer of the team can bring a service back.

What still exists cannot go there. Otherwise somebody would tidy away a service that costs money.

## The first one

On December 25, 2026 the owner requested `test-service` in the portal, and this program created it on AWS. No command named the service.

| Step | Seconds |
| --- | ---: |
| Infrastructure and workflow | 88 |
| Publisher role | 36 |
| Image on GitHub | 79 |
| Deployment with Argo CD | 21 |
| Load balancer | 189 |
| Public address and recorded result | 6 |

About seven minutes, almost half of it waiting for AWS to start the load balancer. The service that was already running was not touched. [Report with seven checks](../evidence/aws-install/portal-request-check.json)

## Why requests are reserved first

A dispatcher takes the oldest delivery that belongs to nobody. With one waiting request from the portal, the release or removal of another service would have started that request by mistake. Every waiting request therefore gets its own workflow namespace before any dispatcher runs. The release and the removal do the same.

## Limits

- A release takes the newest version of `main`, or one that was online before. A version that was never online cannot be chosen.
- After a release is recorded, nobody goes back by itself any more. The portal shows an unhealthy service, and a person decides.
- A **Python web service** runs the [ready-made example](../templates/python-http/app.py). For code of your own, choose [Your own app](OWN_APPS.md).
- The name of a deleted service stays reserved.
- The other kinds have [run on AWS once each](SERVICE_TEMPLATES.md#the-first-run-of-each-kind), with the operator's commands. An [app with a database](OWN_APPS.md#the-first-app-with-a-database-on-aws) has run there once.
- One request at a time, between 6 and 7 minutes for a new web service and 8 to 10 for its deletion. These are a few runs and no promise.
- It runs where the operator is signed in. An installation for a team needs a machine that stays on, with an identity of its own.
- All services share the three publishing secrets on GitHub. They only name the account. Each service has its own role, which can reach its own repository and nothing else.

[Command](../scripts/service_requests.py) · [Builds of own apps](../scripts/own_app_build.py) · [Reservation](../src/platform_core/portal_requests.py) · [When a version counts as not healthy](../src/platform_core/rollout.py) · [Tests](../tests/test_service_requests.py) · [Health check afterwards](HEALTH_CHECK.md)
