# Reports

Every number and every *it works* in this repository has a report here. The program that did the check wrote it, with the commit, the time and each single condition. Reports of attempts that failed stay next to the ones that passed.

## The platform of today

| Folder | Since | What was tried |
| --- | --- | --- |
| [aws-install](aws-install/README.md) | December 25, 2026 | The installation, and every kind of service: created, released, broken, taken back, deleted |

## How it got there

| Folder | When, in 2026 | What it is about |
| --- | --- | --- |
| [local-foundation](local-foundation/README.md) | October 14 | The catalog keeps what was written into it |
| [catalog-api](catalog-api/README.md) | October 14 | Who may ask for what, and nothing is recorded twice |
| [workflows](workflows/README.md) | October 14 | A killed program goes on where it stopped |
| [local-delivery](local-delivery/README.md) | October 14 | Git says what runs, tried on one machine |
| [terraform-storage](terraform-storage/README.md) | October 14 | One service cannot read the state of another |
| [aws-foundations](aws-foundations/README.md) | October 14 and 15 | The first network and cluster on AWS |
| [continuous-delivery](continuous-delivery/README.md) | October 15 and 16 | From a commit to a public address |
| [service-changes](service-changes/README.md) | October 16 | Of two changes at the same moment, only one is accepted |
| [service-releases](service-releases/README.md) | October 16 | The first release on AWS |
| [service-deletions](service-deletions/README.md) | October 16 to 31 | The first way to delete, and why it never got to its end |
| [developer-portal](developer-portal/README.md) | October 19 to 23 | The first portal |
| [aws-rebuild](aws-rebuild/README.md) | November | Everything once more, in a second AWS account |

## How to read a report

| You find | It means |
| --- | --- |
| `success` | Whether everything in it held |
| `checks` | Each single condition |
| `source_commit` | The code that was checked |
| A name with `initial` or `failed` | An attempt that did not work, kept as it was |
| A name with `source-run` | The tests of exactly this code on GitHub |
| A folder `screenshots` | Original pictures, neither cropped nor edited |

## What they do not say

- Account numbers, addresses, bucket names and keys are left out.
- Every time comes from a single run. None of them is a promise.
- Nobody has measured how long a person was busy.

Until December 2026 these pages were much longer. The [long versions](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/tree/0566472/evidence) name every run, commit and picture.
