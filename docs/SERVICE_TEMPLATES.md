# Create any kind of service

A developer chooses what they need, answers a few questions and sends the request. That works for a web service, an app of their own, a file store, a queue, a machine and a database. None of the last four is built into the platform. Each one is a folder under `templates/`, and the portal, the API and the operator command all read that folder.

"Any service" therefore means anything that Terraform can create, once somebody has described it in such a folder and somebody else has reviewed it. Developers choose from reviewed kinds. They cannot send Terraform of their own.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="images/templates-light.jpg">
  <img src="images/templates-light.jpg" alt="The first step of a request in the portal: six kinds of services, each with a line drawing, one sentence and its cost">
</picture>

| Kind | What the developer chooses | What the owner gets | Cost |
| --- | --- | --- | --- |
| Python web service | Nothing, the code decides | A container with its own public address | About $24 a month for the load balancer |
| Your own app | A public GitHub repository, its branch, the path that answers, and memory | [Their own code](OWN_APPS.md) in a container with its own public address | About $24 a month for the load balancer |
| Virtual machine | Size and disk | A private Linux machine on EC2, opened through AWS Session Manager without a key or an open port | From about $14 a month |
| PostgreSQL database | Size, storage and how long backups are kept | A private RDS database. AWS creates the password and keeps it in Secrets Manager | From about $14 a month |
| Storage bucket | Whether earlier versions are kept | A private, encrypted S3 bucket | A few cents per GB and month |
| Message queue | How long messages wait, and after how many failures they are moved aside | An SQS queue and a second one for failed messages | The first million requests a month are free |

The costs are from the public AWS price list for us-east-1 in December 2026. The form in the portal shows the price for the chosen size and disk. The two web services keep [their own delivery](RELEASE_EXECUTION.md) with a build, Git and Argo CD. The rest of this page is about the other four.

## What happens to a request

```mermaid
flowchart LR
    Form["Form in the portal<br/>or idp create"] --> API["API checks every setting<br/>against the template"]
    API --> Catalog[("Catalog saves it<br/>and holds it")]
    Catalog --> Plan["The exact plan is checked<br/>and approved by its checksum"]
    Plan --> Apply["Terraform applies<br/>that plan once"]
    Apply --> Compare["Terraform plans again:<br/>nothing may differ"]
    Compare --> Done["Catalog records the result<br/>and the addresses"]
```

The portal shows three steps for this: accepted, provisioned, verified. When the request is finished, the owner finds the names and addresses under **What you can use**. If an operator refuses it, the reason is the first sentence on the page.

## Ask for one

In the portal, choose **New service**. On the command line:

```sh
uv run --locked idp templates
uv run --locked idp create build-machine --team demo-team \
  --template virtual-machine --set size=t4g.small --set disk_gb=50
```

A setting that is left out gets the default of the form.

## Carry it out

Only the operator has an AWS login, and only for the time of the work. There are two ways. The [watching program](SERVICE_REQUESTS.md) creates and deletes the kinds that it was allowed to handle, within a monthly budget. Or a person reads each plan. The first run of a kind belongs to a person:

```sh
uv run --locked python scripts/template_service.py list
uv run --locked python scripts/template_service.py plan SERVICE_ID
uv run --locked python scripts/template_service.py apply SERVICE_ID --plan-sha256 CHECKSUM
```

1. `list` shows every request that waits, with its settings.
2. `plan` changes nothing. It shows who asked for what, the cost of exactly these settings, every resource and the checksum of the plan.
3. `apply` takes only that checksum, within 30 minutes. It applies the plan, compares the result with the template and closes the request.

`refuse SERVICE_ID --reason "..."` closes a request that nobody will carry out. The developer sees the reason.

The commands need the same private files as the [installation](AWS_INSTALL.md), and `OPERATOR_CATALOG_DB` names the catalog. An existing installation has to migrate its catalog first and build its worker images from the same commit. [Catalog rollout](CATALOG_ROLLOUT.md)

| If this happens | Do this |
| --- | --- |
| Terraform stopped halfway | Read its private log, then `plan` again. The new plan contains only what is missing, and makes again what was half made |
| The terminal closed or the laptop slept during an apply | `plan` again. It refuses as long as the old Terraform is still working. Afterwards it closes that run and continues from what is there |
| The comparison finds a difference | The request stays open. Look at the difference in `comparison.log`, then repeat the same `apply`. It only checks |
| The bucket still holds files | Nothing was removed, and the portal says what the deletion waits for. `plan` again when its owner has emptied it. The watching program looks once a minute |
| AWS still lists something after a removal | Repeat the same `apply` a few minutes later, since that list is slow. If something stays, it needs a person |
| Terraform was killed and its lock in S3 stayed | This needs a person too. Compare the owner and time of the lock with the stopped run before anybody removes it |

## Remove one

The developer requests the deletion in the portal. The commands stay the same, and `plan` now lists what will go. A removal is finished when the saved state is empty and AWS lists nothing with the service's tag any more.

Data gets special care. S3 is asked for files before anything is removed. A bucket that still holds some keeps them, and with them the rules that protect them. Earlier versions count too, and **Empty** in the S3 console removes all of them. A database leaves one last snapshot, which stays until somebody deletes it. The disk of a machine is removed with it, and the form says so before anybody asks for one.

## The first run of each kind

On December 26, 2026 each of the four was requested in the portal, created on AWS, tried out and deleted again. An operator compared every plan with its template first.

| Kind | Created, seconds | Deleted, seconds | What was tried |
| --- | ---: | ---: | --- |
| Message queue | 58 | 91 | A message was sent, received and finished |
| Storage bucket | 12 | 10 | A file and its earlier version came back. A stranger, a connection without encryption and an attempt to make a file public were refused |
| Virtual machine | 35 | 38 | Its shell opened through AWS 45 seconds after its start. It has no public address, no key and no open port, HTTPS was the only way out, and it may not list other resources |
| PostgreSQL database | 471 | 424 | It is private and encrypted and has a first backup, and the operator's laptop gets no answer from it. Its own log says that it takes connections. Nobody has connected to it, for the reason below |

The database left its last snapshot behind, as the form says. It was deleted later the same day, and after that the account held as many resources of each kind as before.

Two things were wrong that a simulated AWS could not show. Both are corrected:

- **A full bucket lost its protection.** Its deletion was requested with a file inside. The file stayed, as promised. But Terraform removes the bucket last, so the public access block, the rule for encrypted connections and the versioning were gone already. Now S3 is asked first. The same bucket was then refused before anything started, emptied and deleted.
- **Nobody could use the database.** It lets in the network of the platform, but the machines of the cluster and the virtual machines had no way out to it. A virtual machine has one now, for PostgreSQL and inside this network only. A day later one of them reached a database this way, encrypted and with a checked certificate. An app [gets its own way](OWN_APPS.md#the-first-app-with-a-database-on-aws).

[Report](../evidence/aws-install/other-kinds-check.json) · [Report on the queue](../evidence/aws-install/queue-check.json)

## Add a kind

Three files are enough. The new kind then appears in the portal, the API and the command line.

**1. `templates/<name>/template.json`** is the form and the promise.

| Field | Meaning |
| --- | --- |
| `title`, `summary`, `cost`, `removal` | What a developer reads before asking. Say what it costs while idle and what happens to the data |
| `monthly` | Dollars a month that do not depend on the settings, 0 if there are none. The budget of the watching program and [the costs in the portal](SERVICE_REQUESTS.md#what-a-service-costs) come from here |
| `inputs` | The questions. A `choice` has fixed options, a `number` has a range, a `switch` is yes or no. Free text does not exist. Only an own app takes text, in one of [three fixed formats](../src/platform_core/templates.py), and never for Terraform. An option, or one unit of a number, can have a `monthly` price of its own |
| `creates` | Every resource, by its Terraform address |
| `reads` | Every data source |
| `outputs` | What the owner needs afterwards. Never a secret, only its name |
| `delivery` | `terraform` |

**2. `templates/<name>/main.tf`** creates it. Start from [the queue](../templates/message-queue/main.tf), the smallest one. It has to keep the fixed versions, the S3 backend, the `account_id` and `service_id` variables and the default tags. Derive names from the service ID, and repeat every limit of the form as a `validation`, since Terraform should not trust a form.

**3. `templates/<name>/tests/template.tftest.hcl`** proves the parts that matter: private, encrypted, tagged, and that wrong values are refused.

Copy `.terraform.lock.hcl` from another template, then check both sides without an AWS login:

```sh
uv run --locked pytest tests/test_templates.py
uv run --locked python scripts/terraform_check.py --output .local/ci/terraform-check.json
```

Both find new folders on their own. A drawing in [the portal](../portal/src/TemplateMark.tsx) is optional.

## What keeps this safe

| Risk | What prevents it |
| --- | --- |
| A developer asks for something that nobody reviewed | The API knows only the folders of its own commit |
| A setting carries something unexpected | Only offered values pass, first in the API and again in Terraform |
| A template creates more than it says | The plan is refused unless it matches the list exactly. Changes to existing resources, modules, provisioners and other providers are refused too |
| Somebody approves one plan and applies another | The approval names the checksum. The files, the account, the operator and the catalog have to be the same as in the plan |
| Something expensive is created without a person | The watching program takes only the kinds that it was allowed to create, and only within its monthly budget |
| Two people work on the same service | [One launch per service](OPERATOR_ADMISSION.md) in the catalog, only with the plan that was approved for its open request, and the state lock in S3 |
| "Done" is only a claim | The result comes from a second plan or from the AWS tag list, not from the apply |

## Limits

- Each kind has run on AWS once, in its smallest size. These are single runs and no promise.
- **A virtual machine is not connected to a database by itself.** It has the way, but somebody has to enter the address and the password. An [app of your own](OWN_APPS.md#use-a-database) gets both from the platform.
- The shell of a machine and the password of a database need an AWS login. The portal shows their names, not their content.
- Settings cannot be changed after the creation. Remove the service and ask for a new one.
- If a template changes later, remove an older service from the commit that created it. The catalog records that commit.
- These plans run with the operator's own rights, on the operator's machine. The web service uses a [restricted runner](RUNNER_PERMISSIONS.md) in the cluster.
- Nothing gives a web service access to a bucket or a queue yet.
- One region and one development environment.

[Templates](../templates) · [Reading and checking them](../src/platform_core/templates.py) · [Operator commands](../src/platform_core/template_delivery.py) · [Catalog](../migrations/versions/catalog_service_templates.py) · [Request form](../portal/src/RequestDialog.tsx)
