#!/usr/bin/env bash
# One key for every file that the complete check reads. A test result is stored under it.
# The portal's own code, new evidence and the guides do not change it, because no test here reads them. There is
# one exception: agents get the rules for an app from its guide.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
paths=(
  .env.example .github/workflows .gitignore .python-version Makefile alembic.ini pyproject.toml uv.lock
  deploy infra migrations scripts src templates tests
  evidence/aws-foundations evidence/aws-rebuild evidence/service-deletions evidence/service-releases
  portal/identity docs/OWN_APPS.md
)
git ls-tree -r HEAD -- "${paths[@]}" | git hash-object --stdin
