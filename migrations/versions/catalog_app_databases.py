"""An app may use a database of its team. The choice belongs to the request, like the version does.

Connecting an app is a release: the same version once more, with one thing more in its environment. So it
has its own commit in Git, its own proof and the way back. Whatever comes later keeps the choice of the last
request that succeeded, and a request that failed takes its choice with it.

For every choice the operator's program makes a user, a Secret and a network rule. It writes that down
before it begins, so nothing is forgotten if it stops. When no version needs them any more, the user is
locked and the other two are removed. The data stays in the database, and a database that is in use cannot
be deleted.
"""

from alembic import op

revision = "catalog_app_databases"
down_revision = "catalog_automatic_releases"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.app_databases (
            -- The request that chose this database. Its Secret in the cluster is named after it.
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            database_id uuid NOT NULL REFERENCES catalog.services(id),
            opened_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            closed_at timestamptz CHECK (closed_at>=opened_at)
        );
        REVOKE ALL ON catalog.app_databases FROM PUBLIC;

        -- The request whose choice counts for this one: its own, or the last one before it that succeeded.
        CREATE FUNCTION catalog.database_choice(p_id uuid)
        RETURNS SETOF catalog.operations LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT o.* FROM catalog.operations v JOIN catalog.operations o ON o.service_id=v.service_id
                AND o.generation<=v.generation AND o.request ? 'database' AND (o.id=v.id OR o.state='succeeded')
                WHERE v.id=p_id ORDER BY o.generation DESC LIMIT 1
        $$;
        REVOKE ALL ON FUNCTION catalog.database_choice(uuid) FROM PUBLIC;

        -- What the version of this request finds. An empty object if it uses no database.
        CREATE FUNCTION catalog.database_of(p_id uuid) RETURNS jsonb
        LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT coalesce((SELECT jsonb_build_object('database',jsonb_build_object(
                    'service_id',c.request->>'database','secret','database-'||replace(c.id::text,'-','')))
                FROM catalog.database_choice(p_id) c WHERE c.request->>'database' IS NOT NULL),'{}'::jsonb)
        $$;
        REVOKE ALL ON FUNCTION catalog.database_of(uuid) FROM PUBLIC;

        -- The apps that use this database, or will as soon as their open request is finished.
        CREATE FUNCTION catalog.apps_using(p_database uuid) RETURNS TABLE(service_id uuid,name text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT s.id,s.name FROM catalog.services s
            WHERE s.template='own-app' AND s.observed_health IS DISTINCT FROM 'absent'
                AND EXISTS(SELECT 1 FROM catalog.operations o WHERE o.service_id=s.id
                    AND o.request->>'database'=p_database::text AND (o.state IN ('accepted','running')
                        OR o.id=(SELECT last.id FROM catalog.operations last WHERE last.service_id=s.id
                            AND last.request ? 'database' AND last.state='succeeded'
                            ORDER BY last.generation DESC LIMIT 1)))
            ORDER BY s.name,s.id
        $$;
        REVOKE ALL ON FUNCTION catalog.apps_using(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.apps_using(uuid) TO idp_catalog_api;

        -- Every request with a choice comes through here, from the portal and from the operator.
        CREATE FUNCTION catalog.guard_database_choice() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE app catalog.services; chosen catalog.services;
        BEGIN
            SELECT * INTO app FROM catalog.services WHERE id=NEW.service_id;
            -- Only an app can choose a database, and only a release can take the choice back.
            IF app.template IS DISTINCT FROM 'own-app' OR NEW.kind='delete'
                OR (NEW.request->>'database' IS NULL AND NEW.kind<>'release')
                THEN RAISE EXCEPTION 'DATABASE_NOT_AVAILABLE'; END IF;
            IF NEW.request->>'database' IS NULL THEN RETURN NEW; END IF;
            -- Whoever wants to delete this database waits for this request, or this request for the deletion.
            SELECT * INTO chosen FROM catalog.services WHERE id::text=NEW.request->>'database' FOR SHARE;
            IF NOT FOUND OR chosen.template<>'postgres-database' OR chosen.team_id<>app.team_id
                OR chosen.environment<>app.environment OR chosen.desired_state<>'present'
                OR chosen.observed_health IS DISTINCT FROM 'healthy'
                THEN RAISE EXCEPTION 'DATABASE_NOT_AVAILABLE'; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_database_choice() FROM PUBLIC;
        CREATE TRIGGER guard_database_choice BEFORE INSERT ON catalog.operations
            FOR EACH ROW WHEN (NEW.request ? 'database') EXECUTE FUNCTION catalog.guard_database_choice();

        -- Write down what is about to be made for an open request. NULL if there is nothing to make.
        CREATE FUNCTION catalog.open_app_database(p_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.state NOT IN ('accepted','running')
                OR request.generation<>service.generation OR service.desired_state<>'present'
                THEN RAISE EXCEPTION 'NOT_AN_OPEN_REQUEST'; END IF;
            -- Once the version is in Git, its Secret may be in use. A new password would shut the app out.
            IF request.request->>'database' IS NULL
                OR EXISTS(SELECT 1 FROM catalog.git_publications WHERE operation_id=p_id) THEN RETURN NULL; END IF;
            INSERT INTO catalog.app_databases(operation_id,service_id,database_id)
                VALUES(p_id,service.id,(request.request->>'database')::uuid) ON CONFLICT (operation_id) DO NOTHING;
            RETURN jsonb_build_object('service_id',service.id,'database_id',request.request->>'database');
        END $$;
        REVOKE ALL ON FUNCTION catalog.open_app_database(uuid) FROM PUBLIC;

        -- What was made for a choice that does not count any more. `lock_user`: the app does not use this
        -- database in another way. `close_way`: it uses no database at all. While something is going on with
        -- an app, nothing is taken from it. Its deletion asks for it by name, when the app is gone.
        CREATE FUNCTION catalog.unused_app_databases(p_service uuid)
        RETURNS TABLE(operation_id uuid,service_id uuid,database_id uuid,lock_user boolean,close_way boolean)
        LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            WITH made AS (
                SELECT d.*,s.desired_state='present' AND d.operation_id=(SELECT o.id FROM catalog.operations o
                    WHERE o.service_id=d.service_id AND o.request ? 'database' AND o.state='succeeded'
                    ORDER BY o.generation DESC LIMIT 1) IS TRUE AS used,s.desired_state
                FROM catalog.app_databases d JOIN catalog.services s ON s.id=d.service_id
                WHERE d.closed_at IS NULL
            )
            SELECT m.operation_id,m.service_id,m.database_id,
                NOT EXISTS(SELECT 1 FROM made u WHERE u.used AND u.service_id=m.service_id
                    AND u.database_id=m.database_id),
                NOT EXISTS(SELECT 1 FROM made u WHERE u.used AND u.service_id=m.service_id)
            FROM made m WHERE m.used IS NOT TRUE AND CASE WHEN p_service IS NULL
                THEN NOT EXISTS(SELECT 1 FROM catalog.operations o WHERE o.service_id=m.service_id
                    AND o.state IN ('accepted','running'))
                ELSE m.service_id=p_service AND m.desired_state='absent' END
            ORDER BY m.opened_at,m.operation_id
        $$;
        REVOKE ALL ON FUNCTION catalog.unused_app_databases(uuid) FROM PUBLIC;
    """)
    # Everything else in these functions stays as it was reviewed.
    connection = op.get_bind()

    def change(name, changes):
        definition = connection.exec_driver_sql(
            "SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            f"WHERE n.nspname='catalog' AND p.proname='{name}' ORDER BY p.pronargs DESC LIMIT 1"
        ).scalar_one()
        for old, new in changes:
            if definition.count(old) != 1:
                raise RuntimeError(f"catalog.{name} is not the reviewed version")
            definition = definition.replace(old, new)
        connection.exec_driver_sql(definition.replace("%", "%%") if "%" in definition else definition)

    # Git, Argo CD and the proof learn about the database together with the version.
    change(
        "app_version",
        [
            (
                "'memory',catalog.own_app(o.service_id)->>'memory')",
                "'memory',catalog.own_app(o.service_id)->>'memory')||catalog.database_of(p_id)",
            )
        ],
    )
    change(
        "accept_service_change",
        [
            ("payload jsonb; fingerprint text;", "payload jsonb; fingerprint text; users text;"),
            (
                "IF p_source IS NOT NULL AND service.template='own-app'",
                "IF p_kind='delete' AND service.template='postgres-database' THEN\n"
                "                SELECT string_agg(a.name,', ' ORDER BY a.name) INTO users\n"
                "                    FROM catalog.apps_using(p_service) a;\n"
                "                IF users IS NOT NULL THEN\n"
                "                    RAISE EXCEPTION 'DATABASE_IN_USE' USING DETAIL=users; END IF;\n"
                "            END IF;\n"
                "            IF p_more ? 'database' AND service.template<>'own-app'\n"
                "                THEN RAISE EXCEPTION 'SERVICE_CHANGE_PROFILE_UNSUPPORTED'; END IF;\n"
                "            IF p_source IS NOT NULL AND service.template='own-app'",
            ),
            (
                "-- Existing unresolved Git/Application writer triggers remain authoritative here.",
                "-- The version stays, and only what it finds changes. What runs at this moment is no part of\n"
                "            -- the question, so whoever repeats the question gets the same answer later too.\n"
                "            IF p_more ? 'database' THEN\n"
                "                IF (SELECT c.request->>'database' FROM catalog.database_choice(current_operation.id) c)\n"
                "                    IS NOT DISTINCT FROM p_more->>'database'\n"
                "                    THEN RAISE EXCEPTION 'DATABASE_UNCHANGED'; END IF;\n"
                "                payload:=payload||jsonb_build_object('version_of',\n"
                "                    coalesce(current_operation.request->>'version_of',current_operation.id::text));\n"
                "            END IF;\n"
                "            -- Existing unresolved Git/Application writer triggers remain authoritative here.",
            ),
        ],
    )
    op.execute("""
        CREATE FUNCTION catalog.accept_database_change(p_issuer text,p_subject text,p_service uuid,p_key text,
            p_generation bigint,p_database uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT catalog.accept_service_change(p_issuer,p_subject,p_service,p_key,'release',p_generation,NULL,
                jsonb_build_object('trigger','database','database',p_database))
        $$;
        REVOKE ALL ON FUNCTION catalog.accept_database_change(text,text,uuid,text,bigint,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.accept_database_change(text,text,uuid,text,bigint,uuid) TO idp_catalog_api;
    """)


def downgrade():
    raise RuntimeError("Apps that use a database, and their users in it, require a reviewed forward repair")
