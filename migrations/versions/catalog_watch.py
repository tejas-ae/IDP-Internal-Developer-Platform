"""Whoever waits for something can read why.

A program outside of the API takes the requests one after the other. Only it knows which kinds it starts without
a person, and what is in the way of each request. Now it writes that down with every look, and until when this
is good. After that, nobody is looking. There is one row, the newest word, and none in local development.
"""

from alembic import op

revision = "catalog_watch"
down_revision = "catalog_proposals"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.watch (
            only_one boolean PRIMARY KEY DEFAULT true CHECK (only_one),
            -- What it creates, releases and deletes without a person.
            kinds text[] NOT NULL,
            -- For each request that waits, its ID and one sentence. A request that is free to start has none.
            waits jsonb NOT NULL CHECK (jsonb_typeof(waits)='object'),
            looked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            good_until timestamptz NOT NULL
        );
        REVOKE ALL ON catalog.watch FROM PUBLIC;
        GRANT SELECT ON catalog.watch TO idp_catalog_api;
    """)


def downgrade():
    op.execute("DROP TABLE catalog.watch")
