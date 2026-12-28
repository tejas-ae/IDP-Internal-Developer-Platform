# Requests

You ask in the portal, and a small program carries it out. It runs on the machine of whoever runs the platform, with their short AWS login. The portal itself has no rights in the cloud.

![A road with four gates leads from the waiting requests to the building site. The gates ask for a login, for room under the limit, for the kind, and for the check of the code](images/plan-requests.jpg)

## Why something waits

The portal says it in one sentence under the name of the service, and an agent gets the same answer.

| What is in the way | What helps |
| --- | --- |
| Another request is at work | Nothing. One at a time is carried out, a deletion first |
| The AWS login has ended | Whoever runs the platform signs in again |
| It would go above the monthly limit | Delete something, or raise the limit. A smaller request may pass |
| This kind waits for a person | Somebody starts it with `service_requests.py create NAME` |
| The code is not checked yet | For an app, push a commit that answers. For the example, the checks of `main` have to pass |
| Nobody is looking | The program does not run. The portal says when it last looked |

A waiting request costs nothing, and you can cancel it.

## Start the program

```sh
caffeinate -is .venv/bin/python scripts/service_requests.py watch
```

`caffeinate` keeps a Mac awake. On its own, the program takes the two web services, with a limit of $75 a month for all services together. Allow more once you have watched the first run of a kind:

```sh
caffeinate -is .venv/bin/python scripts/service_requests.py watch --budget 100 \
  --kinds python-http own-app storage-bucket virtual-machine
```

| Command | What it does |
| --- | --- |
| `list` | Shows what waits, what it would cost and what is in the way |
| `create`, `release` or `delete` with a name | Carries out this one, or continues it |

## Release a new version

Press **Release** on the card of a service. Nobody has to know a commit. The new version starts next to the old one, which answers until the new one is ready. Address, roles and repository stay.

| If it fails | What happens |
| --- | --- |
| Before the new version is written to Git | The release is closed with a reason. The running version was never touched |
| Because it is not healthy | [The last good version comes back](OWN_APPS.md#the-way-back) |
| For any other reason | It stops, and [a person continues](RECOVERY.md#continue-by-hand) |

## Keep the lists short

**Move all to the archive** under **Services** takes deleted and cancelled services out of every list. Nothing is erased, and every writer of the team can bring one back.

## Limits

- One request at a time: about 7 minutes for a new web service, 8 to 10 for its deletion.
- Do not merge into `main` while a web service is created or released. GitHub builds from there.
- The name of a deleted service stays reserved.
- It works while somebody is signed in. A team needs a machine that stays on, with an identity of its own.
