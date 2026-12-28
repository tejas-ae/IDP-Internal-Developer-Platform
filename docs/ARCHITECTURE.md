# How it works

A request passes three places: your server, GitHub and your AWS account. What was asked for, what should run and what really runs are three different facts there, and the platform never takes one for the other.

![The way of a request. On your server it is saved in the catalog and taken by a program. In your AWS account, Terraform prepares the ground. GitHub builds the image and keeps the branch that says what runs, and Argo CD starts exactly that. A separate check asks the public address from the street](images/plan-platform.jpg)

## Who knows what

| Question | Who answers it |
| --- | --- |
| What was asked for, and by whom? | The catalog, a PostgreSQL database |
| How far is the work? | The workflow. Temporal remembers every step, also after a crash |
| What exists in the cloud? | The Terraform state of this one service, compared with AWS |
| Which version should run? | A branch in Git, one for each service |
| Which version runs? | Only the last check of the public address |

## What does the work

| Part | Its task | In the code |
| --- | --- | --- |
| Portal, command line | Ask, and show how far it is | `portal`, `src/platform_cli` |
| API | Checks who you are and what your team may do, and saves the request | `src/platform_api` |
| Catalog | Keeps every request, its result and its history | `src/platform_core`, `migrations` |
| Program | Takes one request after the other and carries it out | `scripts/service_requests.py` |
| Temporal | Remembers each step of a web service and continues after a crash | `src/platform_worker` |
| Terraform | Makes what the checked plan lists, and nothing else | `infra`, `templates` |
| GitHub Actions | Builds, tests and pushes the image | `.github/workflows` |
| Argo CD | Starts in the cluster what the branch says | `deploy` |

A web service and an app of your own go through all seven steps of the drawing. For a machine, a database, a bucket or a queue, Terraform is enough: plan, apply, and plan once more to see that nothing differs.

## The rules behind it

- **Write it down first.** Before something changes outside, the order is on record. [Whoever continues reads it first](RECOVERY.md).
- **Nothing runs twice.** Every request has a number of its own. Whoever asks again gets the first answer.
- **An old request cannot overwrite a new one.** Each change names the version that it follows.
- **Whoever did the work does not check it.** The result comes from [somebody else](ACCESS.md).
