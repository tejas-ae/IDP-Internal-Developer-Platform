"""Restrict API inserts to acceptance fields; execution results belong to workers."""

from alembic import op

revision = "catalog_api_permissions"
down_revision = "catalog_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        REVOKE INSERT ON catalog.services, catalog.operations, catalog.outbox FROM idp_catalog_api;
        GRANT INSERT (id, team_id, name, template, environment)
            ON catalog.services TO idp_catalog_api;
        GRANT INSERT (id, service_id, team_id, issuer, subject, idempotency_key,
                      request_hash, request, workflow_id)
            ON catalog.operations TO idp_catalog_api;
        GRANT INSERT (operation_id) ON catalog.outbox TO idp_catalog_api;
    """)


def downgrade():
    raise RuntimeError("Restoring broader API privileges requires a reviewed forward migration")
