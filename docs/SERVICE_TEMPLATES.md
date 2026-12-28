# Kinds of services

You choose from six reviewed kinds, answer a few questions and send the request. Nobody writes Terraform for that, and nobody can slip some in.

![Six pieces of ground: a web service with a door to the street, an app made of the boxes that you bring, a machine without a door to the street, a database, an open store full of files, and a belt with messages](images/plan-kinds.jpg)

| Kind | What you choose | What you get | Cost |
| --- | --- | --- | --- |
| Python web service | Nothing | The example that comes with the platform, at a public address | About $24 a month |
| [Your own app](OWN_APPS.md) | A public repository, its branch, the path that answers, memory | Your code at a public address | About $24 a month |
| Virtual machine | Size and disk | A private Linux machine without a key and without an open port | From about $13 a month |
| [PostgreSQL database](DATABASES.md) | Size, storage, how long backups are kept | A private database. AWS keeps its password | From about $14 a month |
| Storage bucket | Whether earlier versions are kept | A private, encrypted store for files | A few cents for each GB and month |
| Message queue | How long messages wait, and how often they are tried | A queue, and a second one for messages that failed | The first million requests a month are free |

The prices are from the AWS list for us-east-1 in December 2026. The form shows the one for your size.

## Ask for one

In the portal, choose **New service**. Or on the command line, where a setting that you leave out gets the default of the form:

```sh
uv run --locked idp templates
uv run --locked idp create build-machine --team demo-team \
  --template virtual-machine --set size=t4g.small --set disk_gb=50
```

When it is finished, its names and addresses stand under **What you can use**. A machine is opened in the AWS console with **Connect → Session Manager**.

## Which ones start by themselves

The two web services do. The other kinds wait for a person until [you allow them](SERVICE_REQUESTS.md#start-the-program). The form says so before you ask.

A person can also read each plan first:

```sh
uv run --locked python scripts/template_service.py list
uv run --locked python scripts/template_service.py plan SERVICE_ID
uv run --locked python scripts/template_service.py apply SERVICE_ID --plan-sha256 CHECKSUM
```

`refuse SERVICE_ID --reason "..."` closes a request that nobody will carry out, and the developer reads the reason.

## Add a kind

Three files are enough. The new kind then appears in the portal, in the API and on the command line.

| File in `templates/<name>/` | What it is |
| --- | --- |
| `template.json` | The form and the promise: questions, prices, what happens to the data, and every resource that a plan may create |
| `main.tf` | What Terraform makes. Start from [the queue](../templates/message-queue/main.tf), the smallest one |
| `tests/template.tftest.hcl` | The proof that it is private, encrypted and tagged, and that wrong values are refused |

```sh
uv run --locked pytest tests/test_templates.py
uv run --locked python scripts/terraform_check.py --output .local/ci/terraform-check.json
```

Both find a new folder on their own and need no AWS login.

## What keeps this safe

- **Only offered values pass**, first in the API and again in Terraform.
- **The plan has to match the list exactly.** One resource more, and it is refused.
- **The approval names the checksum** of one plan. No other one can be applied.
- **"Done" comes from a second plan**, not from the first one.

## Limits

- Settings cannot be changed afterwards. Ask for a new service and delete the old one.
- A web service cannot use a bucket or a queue yet.
- One region and one environment.
