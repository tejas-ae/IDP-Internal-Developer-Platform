# Measured

Every number is from a single run on AWS in December 2026, taken from the clock of the catalog. They show what is possible with one small service, and they are no promise.

![Three rows of towers, one tower for each step, as high as the seconds it took. The highest ones are the start of the load balancer, and the proof that nobody can write to a service that is deleted](images/plan-times.jpg)

## Web services

| What | Time | Report |
| --- | ---: | --- |
| A new web service, all six steps | 6 min 59 s | [Request](../evidence/aws-install/portal-request-check.json) |
| Its next version | 70 s | [Release](../evidence/aws-install/aws-release-check.json) |
| A release asked for in the portal. Its steps take 84 s, the rest is waiting between them | 97 s | [Release](../evidence/aws-install/portal-release-check.json) |
| Deleting, until the search found nothing | 10 min 11 s of work | [Deletion](../evidence/aws-install/portal-deletion-check.json) |

## An app of your own

| What | Time | Report |
| --- | ---: | --- |
| From the request to the public address | 7 min 49 s | [Pushes](../evidence/aws-install/push-check.json) |
| From `git push` to online | 3 min 31 s | The same |
| The way back from a broken version | 34 s | The same |
| Connected to a database | 52 s | [Database](../evidence/aws-install/app-database-check.json) |

**1,309 of 1,309 requests** were answered during five changes in a row, a broken version among them. During six more changes with a database it was 1,123 of 1,123.

## The other kinds

| Kind | Created | Deleted | Report |
| --- | ---: | ---: | --- |
| Storage bucket | 12 s | 10 s | [Kinds](../evidence/aws-install/other-kinds-check.json) |
| Virtual machine | 35 s | 38 s | The same |
| Message queue | 58 s | 91 s | [Queue](../evidence/aws-install/queue-check.json) |
| PostgreSQL database | 7 min 51 s | 7 min 4 s | [Kinds](../evidence/aws-install/other-kinds-check.json) |

## The platform

| What | Time | Report |
| --- | ---: | --- |
| From an empty account to the running platform | 26 min | [Install](../evidence/aws-install/README.md#how-long-it-took) |
| Of that, the network and the cluster | 17 min | The same |

What nobody has measured yet: how long a person is busy with it, and how it behaves with many teams at once.

The reports of everything that was tried, also of what failed, are [listed by topic](../evidence/README.md).
