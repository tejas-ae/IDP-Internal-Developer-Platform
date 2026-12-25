# From a request in the portal to a running service

A developer requests a service in the portal. A small program on the operator's machine picks the request up and carries it out. The portal shows every step, and at the end what the developer can use: the address of a web service, or the names of a machine, a database, a bucket or a queue.

A web service goes through infrastructure, image, deployment, load balancer and a final check. Everything else is [one Terraform template](SERVICE_TEMPLATES.md): plan, apply, compare.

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

`caffeinate` keeps a Mac awake. As long as this program runs, requests are carried out one after the other without anybody typing a command. `list` shows what waits, what it would cost and what is in the way. `create NAME` carries out a single one.

On its own the watch creates only web services. Allow another kind after you have watched its first run:

```sh
caffeinate -is .venv/bin/python scripts/service_requests.py watch --budget 100 \
  --kinds python-http storage-bucket virtual-machine
```

## What has to be true before it starts one

| Condition | If it is not |
| --- | --- |
| There is a valid AWS login. It ends after about 12 hours | The request waits. Sign in again |
| All services together stay within `--budget`, $75 a month by default. That is enough for three web services | The request waits. A smaller one may pass it |
| Its kind is in `--kinds`, or a person names the request with `create` | The request waits for a person |
| For a web service: the checkout is at the head of `main`, and that commit passed **Verify platform** | The request waits. The image is built from exactly this commit |

Nothing is started before all of this is true, so a waiting request costs nothing.

The monthly cost comes from the prices in each [template](../templates), for the size and disk that the developer chose. It is what the service costs while nobody uses it. Traffic, stored files and messages come on top. A service counts from its start until its removal is finished.

## What the developer sees

| Status | Meaning |
| --- | --- |
| Accepted | The request is saved. Nobody has started the work yet, with the time since when |
| Awaiting operator | The same for every kind other than the web service |
| Starting | The program has taken it and prepares the infrastructure |
| Running | The work is at the step that is shown |
| Completed | The public address answered with the right version, or Terraform found no difference. The address or the names are shown under **What you can use** |
| Needs reconciliation | A step failed or its result is unclear. A person has to look |

## If a step fails

The program stops, also the watch. It removes nothing and never repeats a step on its own, since a second attempt could build on half a result. The private folder `.local/cloud/services/<id>` holds `failure.log` with the reason, and for a web service its journal.

A Terraform kind can continue from there: read the log, then use [`plan` and `apply`](SERVICE_TEMPLATES.md#carry-it-out) of the template command. The new plan contains only what is missing.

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

- It creates services and never removes one. A release that is requested in the portal still needs the operator's own commands, and a [removal](SERVICE_REMOVAL.md) always does.
- The other kinds than the web service have not been created on AWS yet.
- One request at a time, about 7 minutes for a web service. That is a single run and no promise.
- It runs where the operator is signed in. An installation for a team needs a machine that stays on, with an identity of its own.
- All services share the three publishing secrets on GitHub. They only name the account. Each service has its own role, which can reach its own repository and nothing else.

[Command](../scripts/service_requests.py) · [Reservation](../src/platform_core/portal_requests.py) · [Tests](../tests/test_service_requests.py) · [Health check afterwards](HEALTH_CHECK.md)
