# From a request in the portal to a running web service

A developer requests a Python web service in the portal. A small program on the operator's machine picks the request up and carries it out: infrastructure, image, deployment, load balancer and the final check. The portal shows every step, and at the end the address of the service.

```mermaid
flowchart LR
    Dev["Developer<br/>New service"] --> API["API saves<br/>the request"]
    API --> Catalog[("Catalog")]
    Watch["service_requests.py watch<br/>on the operator's machine"] -->|reserves the oldest request| Catalog
    Watch --> Runner["Runner Job in the cluster<br/>repository and roles"]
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

`caffeinate` keeps a Mac awake. As long as this program runs, requests are carried out one after the other without anybody typing a command. `list` shows what waits and what is in the way, and `create NAME` carries out a single one.

## What has to be true before it starts one

| Condition | If it is not |
| --- | --- |
| There is a valid AWS login. It ends after about 12 hours | The request waits. Sign in again |
| The checkout is at the head of `main`, and that commit passed **Verify platform** | The request waits. The image is built from exactly this commit |
| Fewer web services exist than `--limit` allows, 3 by default | The request waits. Every service has its own load balancer, about $24 a month |

Nothing is started before all of this is true, so a waiting request costs nothing.

## What the developer sees

| Status | Meaning |
| --- | --- |
| Accepted | The request is saved. Nobody has started the work yet, with the time since when |
| Starting | The program has taken it and prepares the infrastructure |
| Running | The workflow is at the step that is shown |
| Completed | The public address answered with the right version. It is shown under **What you can use** |
| Needs reconciliation | A step failed or its result is unclear. A person has to look |

## If a step fails

The program stops, also the watch. It removes nothing and never repeats a step on its own, since a second attempt could build on half a result. The private folder `.local/cloud/services/<id>` holds the journal of the service and `failure.log` with the reason.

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

- It creates services. A release that is requested in the portal still needs the operator's own commands, and a [removal](SERVICE_REMOVAL.md) always does.
- One request at a time, about 7 minutes each. That is a single run and no promise.
- It runs where the operator is signed in. An installation for a team needs a machine that stays on, with an identity of its own.
- All services share the three publishing secrets on GitHub. They only name the account. Each service has its own role, which can reach its own repository and nothing else.

[Command](../scripts/service_requests.py) · [Reservation](../src/platform_core/portal_requests.py) · [Tests](../tests/test_service_requests.py) · [Health check afterwards](HEALTH_CHECK.md)
