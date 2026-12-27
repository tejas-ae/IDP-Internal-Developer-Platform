"""The portal shows what a service costs while it exists.

The price is in its template, and the catalog knows since when the work on AWS has been going on. Only one
thing was missing for the API: a request that a worker carried out in local development made nothing on AWS,
so it costs nothing. The kind of its workflow says that.
"""

from alembic import op

revision = "catalog_service_costs"
down_revision = "catalog_app_databases"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("GRANT SELECT (workflow_type) ON catalog.outbox TO idp_catalog_api")


def downgrade():
    op.execute("REVOKE SELECT (workflow_type) ON catalog.outbox FROM idp_catalog_api")
