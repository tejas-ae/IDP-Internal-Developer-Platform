"""Create team ownership, service requests, and pending workflow handoffs."""

from alembic import op

revision = "catalog_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.teams (
            id uuid PRIMARY KEY,
            slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z][a-z0-9-]{1,39}$')
        );
        CREATE TABLE catalog.memberships (
            team_id uuid NOT NULL REFERENCES catalog.teams(id),
            issuer text NOT NULL,
            subject text NOT NULL,
            role text NOT NULL CHECK (role IN ('reader', 'writer')),
            PRIMARY KEY (team_id, issuer, subject)
        );
        CREATE TABLE catalog.services (
            id uuid PRIMARY KEY,
            team_id uuid NOT NULL REFERENCES catalog.teams(id),
            name text NOT NULL CHECK (name ~ '^[a-z][a-z0-9-]{1,39}$'),
            template text NOT NULL CHECK (template = 'python-http'),
            environment text NOT NULL CHECK (environment = 'dev'),
            desired_state text NOT NULL DEFAULT 'present' CHECK (desired_state IN ('present', 'absent')),
            generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
            observed_health text NOT NULL DEFAULT 'unknown' CHECK (observed_health IN ('unknown', 'healthy', 'unhealthy', 'absent')),
            observed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (team_id, name, environment),
            UNIQUE (id, team_id)
        );
        CREATE TABLE catalog.operations (
            id uuid PRIMARY KEY,
            service_id uuid NOT NULL,
            team_id uuid NOT NULL,
            issuer text NOT NULL,
            subject text NOT NULL,
            idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 8 AND 128),
            request_hash text NOT NULL CHECK (request_hash ~ '^[a-f0-9]{64}$'),
            request jsonb NOT NULL,
            kind text NOT NULL DEFAULT 'create' CHECK (kind IN ('create', 'release', 'migrate', 'delete')),
            generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
            state text NOT NULL DEFAULT 'accepted' CHECK (state IN ('accepted', 'running', 'succeeded', 'failed', 'cancelled')),
            accepted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            finished_at timestamptz,
            result jsonb,
            workflow_id text NOT NULL UNIQUE,
            FOREIGN KEY (service_id, team_id) REFERENCES catalog.services(id, team_id),
            UNIQUE (team_id, issuer, subject, idempotency_key),
            UNIQUE (service_id, generation),
            CHECK ((state IN ('accepted', 'running') AND finished_at IS NULL)
                OR (state IN ('succeeded', 'failed', 'cancelled') AND finished_at IS NOT NULL))
        );
        CREATE UNIQUE INDEX one_active_operation ON catalog.operations (service_id)
            WHERE state IN ('accepted', 'running');
        CREATE TABLE catalog.outbox (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            delivered_at timestamptz,
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0)
        );
        GRANT USAGE ON SCHEMA catalog TO idp_catalog_api;
        GRANT SELECT ON catalog.teams, catalog.memberships, catalog.services,
            catalog.operations, catalog.alembic_version TO idp_catalog_api;
        GRANT INSERT ON catalog.services, catalog.operations, catalog.outbox TO idp_catalog_api;
    """)


def downgrade():
    raise RuntimeError(
        "Export the catalog and use a reviewed forward repair; automatic data deletion is disabled"
    )
