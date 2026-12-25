# Create the platform in an AWS account

These are all commands from an empty account to a service with a second release, in order. They follow the deployment of November 1 and 2, 2026. Each Terraform step prints a plan first and then needs that plan's checksum.

**Cost.** The running platform costs about $7.83 per day before credits ([price inputs](../evidence/aws-foundations/cost-estimate.json)). Most of it starts with step 3. Nothing stops by itself, so decide before you start when you will take it down.

**Time.** The two slow parts are the cluster, about 13 minutes, and the hosted checks that a release needs, up to an hour. The rest is minutes per step. Plan half a day.

## Before you start

- An AWS account and an administrator that is **not** the root user, with its own named CLI profile. Use an account that holds nothing else.
- A budget alert in that account.
- Docker Desktop, uv, Terraform 1.15.8, kubectl, the AWS CLI and the GitHub CLI. [Versions](TOOL_VERSIONS.md)
- A `main` branch whose head has passed **Verify platform**. The first service is built from exactly that commit.
- For your own copy of the project: the repository name and its GitHub ids are pinned, so that no other repository can publish images. Change them in every file that `git grep tejas-ae -- src infra deploy scripts` lists, and get the checks green once.
- No `IDP_PUBLISH_*` secrets in the GitHub repository. If an earlier environment left them, check that it is gone and remove them. The create step refuses to overwrite them.

## 1. A separate checkout

Each environment gets its own folder. The reports of earlier environments stay out of it, because a command refuses to overwrite a report.

```bash
git clone --no-checkout https://github.com/tejas-ae/IDP-Internal-Developer-Platform.git idp-new
cd idp-new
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

Write `.local/cloud/bootstrap.tfvars.json`. It stays private.

```json
{
  "account_id": "<12 digits>",
  "region": "us-east-1",
  "state_bucket_name": "idp-state-<12 to 40 random lowercase letters or digits>",
  "owner": "<who is responsible>",
  "expires_at": "<date of the next review, for example 2027-01-31T00:00:00Z>"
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
make cloud-runtime-check
```

The last command tries allowed and blocked traffic and replaces a Pod to see whether its encrypted data survives. It removes what it created.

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

[Start the portal API and the portal](../portal/README.md#connect-a-live-catalog) with the ports from `.env`, and sign in as `developer`. The password is in `.local/secrets/developer-password`.

## 10. Remove the service

[Service removal](SERVICE_REMOVAL.md) takes away the service and leaves the platform running.

## If a step stops

Read the message before you repeat anything. A plan is valid for 30 minutes. A command that may have changed something keeps its records and asks for them to be reconciled, and starting again from the beginning would hide what happened. Private logs are in `.local/cloud`.

Taking down the shared platform has no command here on purpose. It is a separate decision with its own review.
