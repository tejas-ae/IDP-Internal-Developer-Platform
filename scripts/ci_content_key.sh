#!/usr/bin/env bash
# One key for every file that the complete check reads. A test result is stored under it.
# Documentation, the portal's own code and new evidence do not change it, because no test reads them.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
paths=(
  .env.example .github/workflows .gitignore .python-version Makefile alembic.ini pyproject.toml uv.lock
  deploy infra migrations scripts src templates tests
  evidence/aws-foundations evidence/aws-rebuild evidence/service-deletions evidence/service-releases
  portal/identity
)
git ls-tree -r HEAD -- "${paths[@]}" | git hash-object --stdin
