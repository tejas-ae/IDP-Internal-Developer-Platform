# Automatic health check

The API asks every web service every 30 seconds whether it is ready, and the portal shows the answer: **Healthy now** with the time of the check, or **Not answering** with the time since when. It starts together with the API. Nothing has to be set up.

## What it asks

The address comes from the last finished create or release of the service, where the verifier recorded it. The API calls `/health/ready` there. The answer counts only if it says `ready` and names this service, so another service behind the same address is not mistaken for it.

An [own app](OWN_APPS.md) is asked at the path that its developer named. There, status 200 is enough. It does not tell its version, so the portal shows the newest one that was proven.

| Situation | What the portal shows |
| --- | --- |
| Ready | Healthy now, checked 11:09:12 AM |
| One missing or wrong answer | No change. A single one is often just the network |
| Two in a row | Not answering since 11:10:42 AM |
| No news for two minutes, for example because the API stopped | Last answer, with its date |
| No address yet, or a kind of service without one | The last recorded value, as before |
| Removal requested | Nothing is asked any more |

## What it does not do

- **It does not write to the catalog.** The recorded health belongs to a finished request and stays as it is. The answers live in the memory of the API and are asked again after a restart.
- **It does not say that everything is right.** A service that answers `ready` can still do its work badly.
- **It needs no AWS rights.** Only load balancer names in the platform's region and addresses on the same machine are called, without credentials and without following redirects. A name that leads into a private network is refused.
- It sends no alerts. A change of the state is written to the log of the API as `service_health_changed`.

`HEALTH_CHECK_SECONDS` changes the pause between two checks, from 5 to 3600 seconds. `0` turns the check off.

## The status in the list

The list of services also carries the current request of each service. A request that nobody has started says since when it has been waiting. Before, a service had to be opened first to see that.

[Monitor](../src/platform_api/health_monitor.py) · [What the portal shows](../portal/src/health.ts) · [Tests](../tests/test_health_monitor.py)
