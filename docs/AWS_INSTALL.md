# Install

From an empty AWS account to a running platform in 24 commands. In the recorded run it took 26 minutes, 17 of them for the network and the cluster. Each Terraform step prints its plan first and then needs the checksum of exactly this plan.

![The platform is built on an empty piece of ground: a vault for the state, the foundation with the cluster, rules and storage, the gate for GitHub, Argo CD with the road to the public, and the first service](images/plan-install.jpg)

**It costs about $7.83 a day**, most of it from step 3 on ([prices](../evidence/aws-foundations/cost-estimate.json)). Nothing stops by itself, so decide before you start when you will take it down.

## Before you start

- An AWS account that holds nothing else, with a budget alert.
- A user with `AdministratorAccess` and a second factor, **not** the root user. Sign in with `aws login --profile idp-rebuild`. No access key is stored.
- Docker Desktop, uv, Terraform 1.15.8, kubectl, the AWS CLI and the GitHub CLI.
- Your own copy of the repository. Its name is pinned, so that no other one can publish images. Change it in every file that `git grep tejas-ae -- src infra deploy scripts` lists, and let the checks of `main` pass once.
- No secrets called `IDP_PUBLISH_*` in that repository. The first service creates them and does not overwrite any.

## 1. Your server

```sh
git clone --no-checkout https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git idp-rebuild
cd idp-rebuild
git sparse-checkout set --no-cone '/*' '!/evidence/'
git checkout main
mkdir -p evidence/aws-foundations evidence/continuous-delivery evidence/service-releases evidence/service-deletions
make setup
make catalog-init
make identity-up
export OPERATOR_CATALOG_DB=<the CATALOG_DB from .env>
```

The reports of other installations stay out of the checkout, because no command overwrites a report. `make setup` creates `.env`. If you run several platforms on one machine, give each its own project name, ports, database and `AWS_PROFILE` there.

## 2. A vault for the state

Create a private folder with `mkdir -m 700 .local/cloud` and write two files into it. `bootstrap.tfvars.json`:

```json
{
  "account_id": "<12 digits>",
  "region": "us-east-1",
  "state_bucket_name": "idp-state-<12 to 40 random lowercase letters or digits>",
  "owner": "<who is responsible>",
  "expires_at": "<date of the next review, for example 2027-01-31T00:00:00Z>"
}
```

And `context.json`, which names the operator:

```json
{
  "account_id": "<12 digits>",
  "region": "us-east-1",
  "profile": "idp-rebuild",
  "principal_type": "user",
  "principal_arn": "arn:aws:iam::<12 digits>:user/<name>"
}
```

```sh
make cloud-plan
.venv/bin/python scripts/cloud_bootstrap.py show-plan
.venv/bin/python scripts/cloud_bootstrap.py apply --plan-sha256 <checksum>
make cloud-status
```

## 3. Network and cluster

```sh
make cloud-preflight
make foundation-prepare
make foundation-plan
make foundation-plan-review
.venv/bin/python scripts/cloud_foundation.py apply --plan-sha256 <checksum>
make foundation-status
```

The cluster answers only to your current public address. If that changes, for example with a VPN, nobody reaches it until the address is updated.

## 4. Rules, names and storage

```sh
make system-network-install
make system-addons-prepare
make system-addons-plan
make system-addons-plan-review
.venv/bin/python scripts/cloud_foundation.py apply --operation system-addons --plan-sha256 <checksum>
make system-addons-status
```

## 5. A gate for GitHub

```sh
.venv/bin/python scripts/operator_terraform.py plan  --profile oidc
.venv/bin/python scripts/operator_terraform.py apply --profile oidc --checksum <checksum>
make terraform-runner-image
make aws-release-images
make release-worker-image
```

## 6. Argo CD and the road

```sh
make aws-gitops-install
make routing-prepare
.venv/bin/python scripts/operator_terraform.py plan  --profile routing-controller
.venv/bin/python scripts/operator_terraform.py apply --profile routing-controller --checksum <checksum>
make routing-install
```

## 7. The first service

```sh
.venv/bin/python scripts/aws_release_check.py create --catalog-db "$OPERATOR_CATALOG_DB"
```

It is built from the newest commit of `main`, so its checks have to be green. For a second release, bring another change into `main`, run `git pull --ff-only` and repeat the command with `release`.

## 8. Open it for others

[Start the portal](DEVELOPMENT.md#the-portal-with-a-real-catalog) and [the program that carries out requests](SERVICE_REQUESTS.md#start-the-program). The password of the first user is in `.local/secrets/developer-password`.

## Bring an installation up to date

Stop the program and the API first.

```sh
git pull --ff-only
uv sync --locked
.venv/bin/python scripts/update_installation.py check
.venv/bin/python scripts/update_installation.py update
```

`update` saves a backup of the catalog, migrates it, compares every row that was there before, and builds only the images that are too old. It does not start while a service is created, released or deleted.

## If a step stops

Read the message before you repeat anything. A plan is good for 30 minutes. A command that may have changed something keeps its records and says how to go on. Private logs are in `.local/cloud`.

There is no command that takes the whole platform down. That is a decision of its own.
