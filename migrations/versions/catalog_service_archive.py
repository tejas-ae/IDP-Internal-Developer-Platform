"""Deleted services can go into an archive, so that the lists show what people work with.

Nothing is erased. The requests, the proof of the removal and the reserved name stay as they are. The lists
leave the service out, and every writer of its team can bring it back.
"""

from alembic import op

revision = "catalog_service_archive"
down_revision = "catalog_service_costs"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.archived_services (
            service_id uuid PRIMARY KEY REFERENCES catalog.services(id),
            -- Whoever put it there.
            issuer text NOT NULL,
            subject text NOT NULL,
            archived_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        REVOKE ALL ON catalog.archived_services FROM PUBLIC;
        GRANT SELECT (service_id,archived_at) ON catalog.archived_services TO idp_catalog_api;

        -- Put these services into the archive, or bring them back: all of them or none. Asking again changes
        -- nothing. The answer is how many of them were somewhere else before.
        CREATE FUNCTION catalog.archive_services(p_issuer text,p_subject text,p_services uuid[],p_archived boolean)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE mine bigint; may bigint; moved bigint;
        BEGIN
            SELECT count(*),count(*) FILTER (WHERE m.role='writer') INTO mine,may
                FROM catalog.services s JOIN catalog.memberships m ON m.team_id=s.team_id
                WHERE s.id=ANY(p_services) AND m.issuer=p_issuer AND m.subject=p_subject;
            IF mine<>(SELECT count(DISTINCT id) FROM unnest(p_services) id) THEN RAISE EXCEPTION 'SERVICE_NOT_FOUND'; END IF;
            IF may<>mine THEN RAISE EXCEPTION 'TEAM_WRITE_REQUIRED'; END IF;
            IF NOT p_archived THEN
                DELETE FROM catalog.archived_services WHERE service_id=ANY(p_services);
                GET DIAGNOSTICS moved=ROW_COUNT;
                RETURN moved;
            END IF;
            -- What still exists, or could, has to stay in sight. Its last request says so. After a deletion
            -- or a cancelled creation there is never another one.
            IF EXISTS(SELECT 1 FROM catalog.services s JOIN catalog.operations o
                ON o.service_id=s.id AND o.generation=s.generation WHERE s.id=ANY(p_services)
                AND (o.kind,o.state) NOT IN (('delete','succeeded'),('create','cancelled')))
                THEN RAISE EXCEPTION 'SERVICE_STILL_EXISTS'; END IF;
            INSERT INTO catalog.archived_services(service_id,issuer,subject)
                SELECT DISTINCT id,p_issuer,p_subject FROM unnest(p_services) id ON CONFLICT (service_id) DO NOTHING;
            GET DIAGNOSTICS moved=ROW_COUNT;
            RETURN moved;
        END $$;
        REVOKE ALL ON FUNCTION catalog.archive_services(text,text,uuid[],boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.archive_services(text,text,uuid[],boolean) TO idp_catalog_api;
    """)


def downgrade():
    raise RuntimeError(
        "The archive says what people wanted out of their lists. It requires a reviewed repair"
    )
