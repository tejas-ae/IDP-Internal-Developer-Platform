# Create the platform in an AWS account

These are all commands from an empty account to a service with a second release, in order. They follow the deployment of November 1 and 2, 2026. Each Terraform step prints a plan first and then needs that plan's checksum.

**Cost.** The running platform costs about $7.83 per day before credits ([price inputs](../evidence/aws-foundations/cost-estimate.json)). Most of it starts with step 3. Nothing stops by itself, so decide before you start when you will take it down.

**Time.** The two slow parts are the cluster, about 13 minutes, and the hosted checks that a release needs, up to an hour. The rest is minutes per step. Plan half a day.

## Before you start

- An AWS account that holds nothing else, and an administrator that is **not** the root user. [How to set one up](#the-operator)
- A budget alert in that account.
- Docker Desktop, uv, Terraform 1.15.8, kubectl, the AWS CLI and the GitHub CLI. [Versions](TOOL_VERSIONS.md)
- A `main` branch whose head has passed **Verify platform**, at the latest before step 7. The first service is built from exactly that commit.
- For your own copy of the project: the repository name and its GitHub ids are pinned, so that no other repository can publish images. Change them in every file that `git grep tejas-ae -- src infra deploy scripts` lists, and get the checks green once.
- No `IDP_PUBLISH_*` secrets in the GitHub repository. If an earlier environment left them, check that it is gone and remove them. The create step refuses to overwrite them.

## The operator

Every command refuses the root user, because nothing can limit it.

1. Sign in to the AWS console as root. In **IAM → Users**, create a user with console access and the `AdministratorAccess` policy. Turn on MFA for it, and sign out.
2. In a terminal, run `aws login --profile idp-rebuild` and sign in as that user in the browser.
3. Check that `aws sts get-caller-identity --profile idp-rebuild` ends with `user/<name>` and not with `root`.

There is no access key to store. By default the session renews itself for 12 hours, then you sign in again. Steps 2 to 8 [ran with such a profile](../evidence/aws-install/README.md) on December 25, 2026, including Terraform's remote state, the first service and its second release.

## 1. A separate checkout

Each environment gets its own folder. The reports of earlier environments stay out of it, because a command refuses to overwrite a report.

```bash
git clone --no-checkout https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git idp-rebuild
cd idp-rebuild
git sparse-checkout set --no-cone '/*' '!/evidence/'
git checkout main
mkdir -p evidence/aws-foundations evidence/continuous-delivery evidence/service-releases evidence/service-deletions
make setup
```

`make setup` creates `.env`. Change the project name, the ports, the database, the Temporal namespace and `AWS_PROFILE` in it. [What has to differ and why](ACCOUNT_MIGRATION.md#settings-that-keep-environments-apart). Then start the catalog and the login server:

```bash
make catalog-init
make identity-up
export OPERATOR_CATALOG_DB=<the CATALOG_DB from .env>
```

## 2. The bucket for Terraform state

Create a private folder with `mkdir -m 700 .local/cloud`, and write two files in it. `bootstrap.tfvars.json` describes the environment:

```json
{
  "account_id": "<12 digits>",
  "region": "us-east-1",
  "state_bucket_name": "idp-state-<12 to 40 random lowercase letters or digits>",
  "owner": "<who is responsible>",
  "expires_at": "<date of the next review, for example 2027-01-31T00:00:00Z>"
}
```

`context.json` names the operator. The first service, the release and the removal read it:

```json
{
  "account_id": "<12 digits>",
  "region": "us-east-1",
  "profile": "idp-rebuild",
  "principal_type": "user",
  "principal_arn": "arn:aws:iam::<12 digits>:user/<name>"
}
```

```bash
make cloud-plan
.venv/bin/python scripts/cloud_bootstrap.py show-plan
.venv/bin/python scripts/cloud_bootstrap.py apply --plan-sha256 <checksum>
make cloud-status
```

`expires_at` is a label for people. Nothing is deleted on that date.

## 3. Network and cluster

```bash
make cloud-preflight
make foundation-prepare
make foundation-plan
make foundation-plan-review
.venv/bin/python scripts/cloud_foundation.py apply --plan-sha256 <checksum>
make foundation-status
```

The cluster accepts only your current public address. If it changes, for example with a VPN, the cluster becomes unreachable until the address is updated.

## 4. Network rules, then DNS and storage

```bash
make system-network-install
make system-addons-prepare
make system-addons-plan
make system-addons-plan-review
.venv/bin/python scripts/cloud_foundation.py apply --operation system-addons --plan-sha256 <checksum>
make system-addons-status
```

An optional check tries allowed and blocked traffic, and replaces a Pod to see whether its encrypted data survives. It removes its test namespace and disk itself. The last command removes the test image.

```bash
.venv/bin/python scripts/cloud_probe_image.py prepare
make cloud-runtime-check
.venv/bin/python scripts/cloud_probe_image.py cleanup
```

## 5. Trust for GitHub and the worker images

```bash
.venv/bin/python scripts/operator_terraform.py plan  --profile oidc
.venv/bin/python scripts/operator_terraform.py apply --profile oidc --checksum <checksum>
make terraform-runner-image
make aws-release-images
make release-worker-image
```

GitHub gets no AWS key. It proves its identity for each run, and AWS trusts only this repository's `main` branch.

## 6. Argo CD and the public route

```bash
make aws-gitops-install
make routing-prepare
.venv/bin/python scripts/operator_terraform.py plan  --profile routing-controller
.venv/bin/python scripts/operator_terraform.py apply --profile routing-controller --checksum <checksum>
make routing-install
```

## 7. The first service

```bash
.venv/bin/python scripts/aws_release_check.py create --catalog-db "$OPERATOR_CATALOG_DB"
```

This accepts a request, creates the image repository from a Job in the cluster, publishes the image from GitHub Actions, deploys it through Argo CD and checks the public address. The recorded run took 5 minutes and 54 seconds from the accepted request to the result.

## 8. A second release

Bring another change into `main` and wait until its checks have passed. Then update the checkout and release it:

```bash
git pull --ff-only
.venv/bin/python scripts/aws_release_check.py release --catalog-db "$OPERATOR_CATALOG_DB"
```

If the change touched the worker sources, the command asks for new images first. The recorded release took 70 seconds from the accepted request to the result.

## 9. Look at it in the portal

From here on, developers can request web services in the portal. [Start the program that carries them out](SERVICE_REQUESTS.md).


[Start the portal API and the portal](../portal/README.md#connect-a-live-catalog). In `portal/.env.local`, set `VITE_OIDC_URL` to the address of your login server, for example `http://127.0.0.1:58081` when `KEYCLOAK_PORT` is 58081. Sign in as `developer`. The password is in `.local/secrets/developer-password`. The service is in the normal workspace, because step 7 uses the catalog from `.env`.

## 10. Remove the service

[Service removal](SERVICE_REMOVAL.md) takes away the service and leaves the platform running.

## Bring an installation up to date

Stop the watching program and the portal API, then update the checkout and everything that belongs to it:

```bash
git pull --ff-only
uv sync --locked
.venv/bin/python scripts/update_installation.py check
.venv/bin/python scripts/update_installation.py update
```

`uv sync` renews the Python packages that both programs run with, for example after a security fix. `check` says what is behind. `update` saves a backup of the catalog, migrates it, compares every row that was there before, and builds only the worker images that are too old. It refuses to start while a service is created, released or deleted. Start both programs again afterwards.

## If a step stops

Read the message before you repeat anything. A plan is valid for 30 minutes. A command that may have changed something keeps its records and asks for them to be reconciled, and starting again from the beginning would hide what happened. Private logs are in `.local/cloud`.

Taking down the shared platform has no command here on purpose. It is a separate decision with its own review.
