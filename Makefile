UV := uv --cache-dir .local/uv-cache

.PHONY: configure setup db-up db-check db-down imports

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
