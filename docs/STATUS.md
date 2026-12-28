# Status

The whole life of a service has run on AWS: create, release, recover, delete. It is a working platform for one team on one machine, and not yet one for a whole company.

## What works

| Part | Tried on AWS |
| --- | --- |
| Web services from the portal: create, release, delete | Several times, the last ones without any help |
| An app of your own, with every push released by itself | Created, released, broken, taken back, deleted |
| An app with a database | Connected, used through two releases, disconnected, connected again |
| Machine, database, bucket and queue | Each one created, tried out and deleted |
| A coding agent that proposes | Its first proposal became a virtual machine |
| A killed program, a lost answer | A release and a deletion went on where they had stopped |
| Costs and health check | Counted and asked for every service that ran |

## Before a whole company depends on it

| Part | Today | What to add |
| --- | --- | --- |
| **Sign-in** | Keycloak on your machine, in development mode | Your company sign-in with a second factor, in production mode |
| **Network** | Services answer over plain HTTP | HTTPS under your own domain |
| **Operation** | The program runs where somebody is signed in | A server that stays on, with an identity of its own |
| **Data** | Backups before a deletion and before an update | Regular backups, restore tests, alerts |
| **Reach** | One region, one cluster, one environment | More environments, private repositories, secrets for apps |

## What is open

- Nobody outside has rebuilt the platform from these pages yet.
- A session with a screen reader. Automated rules find nothing, but they do not see everything.
- How long a person is busy with an installation.
- Many teams and many services at the same time.

Numbers that were measured stand under [Measured](MEASUREMENTS.md), each with its report.
