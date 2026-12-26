"""Releases from the portal: ask for the newest version, and close a release that failed early.

A developer does not know which commit is the newest checked one. The operator's program does, at the
moment it starts, so a release may now be requested without a commit.

A build can fail. As long as nothing was written to Git or to Argo CD, the version from before still
runs. Such a release is closed, and the service can be released again or deleted.
"""

from alembic import op

revision = "catalog_portal_releases"
down_revision = "catalog_service_templates"
branch_labels = None
depends_on = None

PREVIOUS = "WHERE service_id=service.id AND generation=request.generation-1;"
SKIPPING = "WHERE id=(SELECT id FROM catalog.version_before(service.id,request.generation));"


def upgrade():
    op.execute("""
        -- The request that describes what runs now. A closed release changed nothing, so it is skipped.
        CREATE FUNCTION catalog.version_before(p_service uuid,p_generation bigint)
        RETURNS SETOF catalog.operations LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT o.* FROM catalog.operations o
            WHERE o.service_id=p_service AND o.generation<p_generation
                AND NOT (o.kind='release' AND o.state='failed'
                    AND NOT EXISTS(SELECT 1 FROM catalog.git_publications g WHERE g.operation_id=o.id)
                    AND NOT EXISTS(SELECT 1 FROM catalog.application_writes w WHERE w.operation_id=o.id))
            ORDER BY o.generation DESC LIMIT 1
        $$;
        REVOKE ALL ON FUNCTION catalog.version_before(uuid,bigint) FROM PUBLIC;

        CREATE FUNCTION catalog.close_release(p_id uuid,p_reason text)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; running catalog.operations; answer jsonb;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.kind<>'release' OR request.state NOT IN ('accepted','running')
                OR request.generation<>service.generation OR service.desired_state<>'present'
                THEN RAISE EXCEPTION 'NOT_AN_OPEN_RELEASE'; END IF;
            IF p_reason IS NULL OR length(btrim(p_reason)) NOT BETWEEN 3 AND 300
                THEN RAISE EXCEPTION 'REASON_REQUIRED'; END IF;
            IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE operation_id=p_id)
                OR EXISTS(SELECT 1 FROM catalog.application_writes WHERE operation_id=p_id)
                THEN RAISE EXCEPTION 'RELEASE_ALREADY_WRITTEN'; END IF;
            SELECT * INTO running FROM catalog.version_before(service.id,request.generation);
            answer:=jsonb_build_object('status','unchanged','reason',btrim(p_reason),
                'running_operation_id',running.id);
            UPDATE catalog.operations SET state='failed',execution_step='complete',
                finished_at=clock_timestamp(),result=answer WHERE id=p_id;
            -- No dispatcher may take it later, in place of the next release of this service.
            UPDATE catalog.outbox SET dispatch_state='held' WHERE operation_id=p_id AND delivered_at IS NULL;
            -- What was proven for the running version is still the last proof, with its own date.
            UPDATE catalog.services SET observed_health='healthy',observed_at=running.finished_at
                WHERE id=service.id;
            RETURN answer;
        END $$;
        REVOKE ALL ON FUNCTION catalog.close_release(uuid,text) FROM PUBLIC;

        -- The portal shows which commit was chosen for a request without one.
        GRANT SELECT (operation_id,source_commit) ON catalog.release_executions TO idp_catalog_api;
    """)
    # Everything else in these functions stays as it was reviewed.
    connection = op.get_bind()

    def change(name, changes):
        definition = connection.exec_driver_sql(
            "SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            f"WHERE n.nspname='catalog' AND p.proname='{name}'"
        ).scalar_one()
        for old, new in changes:
            if definition.count(old) != 1:
                raise RuntimeError(f"catalog.{name} is not the reviewed version")
            definition = definition.replace(old, new)
        connection.exec_driver_sql(definition.replace("%", "%%") if "%" in definition else definition)

    change(
        "accept_service_change",
        [
            (
                "(p_source IS NULL OR p_source !~ '^[a-f0-9]{40}$')",
                "(p_source IS NOT NULL AND p_source !~ '^[a-f0-9]{40}$')",
            ),
            (
                "SELECT * INTO current_operation FROM catalog.operations\n"
                "                WHERE service_id=p_service AND generation=service.generation FOR UPDATE;",
                "SELECT * INTO current_operation FROM catalog.operations\n"
                "                WHERE id=(SELECT id FROM catalog.version_before(p_service,service.generation+1))\n"
                "                FOR UPDATE;",
            ),
        ],
    )
    change(
        "lock_current_release",
        [
            (
                "selected.source_commit IS DISTINCT FROM request.request->>'source_commit'",
                "selected.source_commit IS DISTINCT FROM\n"
                "                    coalesce(request.request->>'source_commit',selected.source_commit)",
            )
        ],
    )
    change("activate_deletion", [(PREVIOUS, SKIPPING)])
    # Without a commit in the request, the operator names the one to build. A named one stays as it is.
    change(
        "activate_release",
        [
            ("activate_release(p_id uuid)", "activate_release(p_id uuid, p_source text)"),
            ("provision uuid; branch text;", "provision uuid; branch text; chosen text;"),
            (
                "IF request.id IS NULL OR request.kind<>'release'",
                "chosen:=coalesce(request.request->>'source_commit',p_source);\n"
                "            IF request.id IS NULL OR request.kind<>'release'",
            ),
            (
                "request.request->>'source_commit' IS NULL"
                " OR request.request->>'source_commit' !~ '^[a-f0-9]{40}$'",
                "chosen IS NULL OR chosen !~ '^[a-f0-9]{40}$'\n"
                "                OR (p_source IS NOT NULL AND p_source<>chosen)",
            ),
            (PREVIOUS, SKIPPING),
            ("previous.id,provision,request.request->>'source_commit',", "previous.id,provision,chosen,"),
        ],
    )
    op.execute("""
        REVOKE ALL ON FUNCTION catalog.activate_release(uuid,text) FROM PUBLIC;
        CREATE OR REPLACE FUNCTION catalog.activate_release(p_id uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT catalog.activate_release(p_id,NULL)
        $$;
    """)


def downgrade():
    raise RuntimeError("Accepted releases and their results require a reviewed forward repair")
