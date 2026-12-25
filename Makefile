UV := uv --cache-dir .local/uv-cache

.PHONY: configure setup db-up db-check db-down imports catalog-init catalog-check identity-up identity-down api test check temporal worker dispatcher workflow-check delivery-cluster delivery-install delivery-check terraform-check aws-cost-estimate cloud-plan cloud-status cloud-state-check cloud-budget cloud-preflight foundation-prepare foundation-plan foundation-plan-review

configure:
	$(UV) run --no-project --python 3.14.6 scripts/bootstrap_local.py

setup: configure
	$(UV) sync --locked

imports:
	$(UV) run --locked python -c "import platform_api, platform_core, platform_dispatcher, platform_worker, platform_cli; print('All five project packages import successfully.')"

db-up: configure
	$(UV) run --locked python scripts/local_catalog.py up

db-check: configure
	$(UV) run --locked python scripts/local_catalog.py check

db-down:
	$(UV) run --locked python scripts/local_catalog.py down

catalog-init: db-up
	$(UV) run --locked python scripts/catalog_admin.py --seed-local

catalog-check:
	$(UV) run --locked python scripts/catalog_check.py

identity-up: configure
	$(UV) run --locked python scripts/identity_local.py up

identity-down:
	$(UV) run --locked python scripts/identity_local.py down

api:
	$(UV) run --locked uvicorn platform_api.app:create_app --factory --host 127.0.0.1 --port 58000 --no-access-log

temporal:
	$(UV) run --locked python scripts/temporal_local.py

worker:
	$(UV) run --locked python -m platform_worker.main

dispatcher:
	$(UV) run --locked python -m platform_dispatcher.main

workflow-check:
	$(UV) run --locked python scripts/workflow_check.py

delivery-cluster:
	$(UV) run --locked python scripts/local_delivery.py cluster

delivery-install:
	$(UV) run --locked python scripts/local_delivery.py install

delivery-check:
	$(UV) run --locked python scripts/local_delivery_check.py

terraform-check:
	$(UV) run --locked python scripts/terraform_check.py

aws-cost-estimate:
	$(UV) run --locked python scripts/aws_cost_estimate.py

cloud-plan:
	$(UV) run --locked python scripts/cloud_bootstrap.py plan

cloud-status:
	$(UV) run --locked python scripts/cloud_bootstrap.py status

cloud-state-check:
	$(UV) run --locked python scripts/cloud_state_check.py

cloud-budget:
	$(UV) run --locked python scripts/cloud_bootstrap.py budget

test:
	$(UV) run --locked pytest -m 'not integration'

check:
	$(UV) run --locked ruff check src tests scripts migrations templates
	$(UV) run --locked ruff format --check src tests scripts migrations templates

application-writer-check:
	.venv/bin/python scripts/application_writer_check.py check

application-writer-review:
	.venv/bin/python scripts/application_writer_check.py show

endpoint-completion-check:
	.venv/bin/python scripts/endpoint_completion_check.py check

endpoint-completion-review:
	.venv/bin/python scripts/endpoint_completion_check.py show

cloud-preflight:
	.venv/bin/python scripts/cloud_preflight.py

foundation-prepare:
	.venv/bin/python scripts/cloud_foundation.py prepare

foundation-plan:
	.venv/bin/python scripts/cloud_foundation.py plan

foundation-plan-review:
	.venv/bin/python scripts/cloud_foundation.py show-plan

foundation-apply-review:
	.venv/bin/python scripts/cloud_foundation.py show-apply

foundation-status:
	.venv/bin/python scripts/cloud_foundation.py status

system-network-install:
	.venv/bin/python scripts/cloud_system_network.py install

system-network-review:
	.venv/bin/python scripts/cloud_system_network.py show

system-addons-prepare:
	.venv/bin/python scripts/cloud_foundation.py prepare --operation system-addons

system-addons-plan:
	.venv/bin/python scripts/cloud_foundation.py plan --operation system-addons

system-addons-plan-review:
	.venv/bin/python scripts/cloud_foundation.py show-plan --operation system-addons

system-addons-apply-review:
	.venv/bin/python scripts/cloud_foundation.py show-apply --operation system-addons

system-addons-status:
	.venv/bin/python scripts/cloud_foundation.py status --operation system-addons

cloud-runtime-check:
	.venv/bin/python scripts/cloud_runtime_check.py check

cloud-runtime-review:
	.venv/bin/python scripts/cloud_runtime_check.py show

runner-identity-check:
	.venv/bin/python scripts/cloud_runner_identity_check.py check

runner-identity-review:
	.venv/bin/python scripts/cloud_runner_identity_check.py show

terraform-runner-image:
	.venv/bin/python scripts/terraform_runner_image.py build

terraform-runner-cleanup:
	.venv/bin/python scripts/terraform_runner_image.py cleanup

runner-admission-check:
	.venv/bin/python scripts/runner_admission_check.py

terraform-job-check:
	.venv/bin/python scripts/terraform_job_check.py check

terraform-job-review:
	.venv/bin/python scripts/terraform_job_check.py show

operator-recovery-check:
	.venv/bin/python scripts/operator_recovery_check.py check

operator-recovery-review:
	.venv/bin/python scripts/operator_recovery_check.py show

cloud-worker-image:
	.venv/bin/python scripts/cloud_worker_image.py

cloud-workflow-check:
	.venv/bin/python scripts/cloud_workflow_check.py check

cloud-workflow-review:
	.venv/bin/python scripts/cloud_workflow_check.py show

cloud-workflow-cleanup:
	.venv/bin/python scripts/cloud_workflow_cleanup.py

publisher-check:
	.venv/bin/python scripts/publisher_check.py check

publisher-review:
	.venv/bin/python scripts/publisher_check.py show

build-result-check:
	.venv/bin/python scripts/publisher_check.py check --admission

build-result-review:
	.venv/bin/python scripts/publisher_check.py show --admission

git-publication-check:
	.venv/bin/python scripts/publisher_check.py check --git

git-publication-review:
	.venv/bin/python scripts/publisher_check.py show --git

aws-gitops-install:
	.venv/bin/python scripts/cloud_delivery.py install

aws-gitops-review:
	.venv/bin/python scripts/cloud_delivery.py show

aws-delivery-check:
	.venv/bin/python scripts/publisher_check.py check --aws-delivery

aws-delivery-review:
	.venv/bin/python scripts/publisher_check.py show --aws-delivery

routing-prepare:
	.venv/bin/python scripts/cloud_routing.py prepare

routing-install:
	.venv/bin/python scripts/cloud_routing.py install

routing-install-review:
	.venv/bin/python scripts/cloud_routing.py show

public-routing-check:
	.venv/bin/python scripts/publisher_check.py check --public

public-routing-review:
	.venv/bin/python scripts/publisher_check.py show --public

application-observer-check:
	.venv/bin/python scripts/application_observer_check.py check

application-observer-review:
	.venv/bin/python scripts/application_observer_check.py show

aws-completion-check:
	.venv/bin/python scripts/aws_completion_check.py check

aws-completion-review:
	.venv/bin/python scripts/aws_completion_review.py

service-change-check:
	.venv/bin/python scripts/service_change_check.py check

service-change-review:
	.venv/bin/python scripts/service_change_check.py show

release-worker-image:
	.venv/bin/python scripts/release_worker_image.py

release-execution-check:
	.venv/bin/python scripts/release_execution_check.py check

release-execution-review:
	.venv/bin/python scripts/release_execution_check.py show

# Carries out web services that developers request in the portal, until it is stopped.
portal-requests:
	.venv/bin/python scripts/service_requests.py watch

aws-release-images:
	.venv/bin/python scripts/aws_release_check.py images

aws-release-create:
	.venv/bin/python scripts/aws_release_check.py create

aws-release-check:
	.venv/bin/python scripts/aws_release_check.py release

aws-release-review:
	.venv/bin/python scripts/aws_release_check.py show

aws-release-resume-create:
	.venv/bin/python scripts/aws_release_check.py resume-create

.PHONY: delete-worker-image delete-execution-check delete-execution-review delete-execution-resume

delete-worker-image:
	.venv/bin/python scripts/delete_worker_image.py

delete-execution-check:
	.venv/bin/python scripts/delete_execution_check.py check

delete-execution-review:
	.venv/bin/python scripts/delete_execution_check.py show

delete-execution-resume:
	.venv/bin/python scripts/delete_execution_recovery.py check

.PHONY: aws-delete-prepare aws-delete-preparation-review aws-delete-prepare-resume

aws-delete-prepare:
	.venv/bin/python scripts/aws_delete_prepare.py check $(if $(SERVICE),--service $(SERVICE))

aws-delete-preparation-review:
	.venv/bin/python scripts/aws_delete_prepare.py show

aws-delete-prepare-resume:
	.venv/bin/python scripts/aws_delete_prepare.py resume

.PHONY: publication-fence-check publication-fence-review

publication-fence-check:
	.venv/bin/python scripts/publication_fence_check.py check

publication-fence-review:
	.venv/bin/python scripts/publication_fence_repository_recovery.py show

.PHONY: publication-fence-resume

publication-fence-resume:
	.venv/bin/python scripts/publication_fence_check.py resume

.PHONY: publication-fence-repository-resume

publication-fence-repository-resume:
	.venv/bin/python scripts/publication_fence_repository_recovery.py check

.PHONY: publication-fence-read-resume

publication-fence-read-resume:
	.venv/bin/python scripts/publication_fence_repository_recovery.py resume-read

.PHONY: publication-fence-format-check publication-fence-format-review

publication-fence-format-check:
	.venv/bin/python scripts/publication_fence_format_check.py check

publication-fence-format-review:
	.venv/bin/python scripts/publication_fence_format_check.py show

.PHONY: deletion-guard-review

deletion-guard-review:
	.venv/bin/python scripts/delete_guard_review.py

.PHONY: runner-drain-review

runner-drain-review:
	.venv/bin/python scripts/runner_drain_review.py

.PHONY: operator-writer-review

operator-writer-review:
	.venv/bin/python scripts/operator_writer_review.py
