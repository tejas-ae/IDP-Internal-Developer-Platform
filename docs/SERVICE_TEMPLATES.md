# Create any kind of service

A developer chooses what they need, answers a few questions and sends the request. That works for a web service, an app of their own, a file store, a queue, a machine and a database. None of the last four is built into the platform. Each one is a folder under `templates/`, and the portal, the API and the operator command all read that folder.

"Any service" therefore means anything that Terraform can create, once somebody has described it in such a folder and somebody else has reviewed it. Developers choose from reviewed kinds. They cannot send Terraform of their own.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="images/templates-light.jpg">
  <img src="images/templates-dark.jpg" alt="The first step of a request in the portal: six kinds of services, each with a line drawing, one sentence and its cost">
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
| AWS still lists something after a removal | Repeat the same `apply` a few minutes later, since that list is slow. If something stays, it needs a person |
| Terraform was killed and its lock in S3 stayed | This needs a person too. Compare the owner and time of the lock with the stopped run before anybody removes it |

## Remove one

The developer requests the deletion in the portal. The commands stay the same, and `plan` now lists what will go. A removal is finished when the saved state is empty and AWS lists nothing with the service's tag any more.

Data gets special care. A bucket that still holds files is not removed. A database leaves one last snapshot, which stays until somebody deletes it. The disk of a machine is removed with it, and the form says so before anybody asks for one.

## Add a kind

Three files are enough. The new kind then appears in the portal, the API and the command line.

**1. `templates/<name>/template.json`** is the form and the promise.

| Field | Meaning |
| --- | --- |
| `title`, `summary`, `cost`, `removal` | What a developer reads before asking. Say what it costs while idle and what happens to the data |
| `monthly` | Dollars a month that do not depend on the settings, 0 if there are none |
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

- **Of the four Terraform templates, only the queue has run on AWS.** On December 26, 2026 one was requested in the portal, created in 58 seconds, used with a real message and deleted in 91. [Report](../evidence/aws-install/queue-check.json). For the other three, the request, the catalog and the operator commands were run together against a real PostgreSQL server, with simulated answers from Terraform and AWS. The Terraform files went through the real Terraform and AWS provider against a local imitation of AWS: created, compared without a difference and removed.
- Settings cannot be changed after the creation. Remove the service and ask for a new one.
- If a template changes later, remove an older service from the commit that created it. The catalog records that commit.
- These plans run with the operator's own rights, on the operator's machine. The web service uses a [restricted runner](RUNNER_PERMISSIONS.md) in the cluster.
- A web service does not learn the address of a database by itself, and nothing gives it access to a bucket or a queue yet.
- One region and one development environment.

[Templates](../templates) · [Reading and checking them](../src/platform_core/templates.py) · [Operator commands](../src/platform_core/template_delivery.py) · [Catalog](../migrations/versions/catalog_service_templates.py) · [Request form](../portal/src/RequestDialog.tsx)
