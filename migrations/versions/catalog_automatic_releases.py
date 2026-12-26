"""Release every push, and go back to the last good version when a new one does not become healthy.

A developer can switch on that every new commit of the branch is released. The operator's program looks at
the branch and asks for these releases in the name of the person who switched it on. What this person may
do is checked again every time.

Going back is a release of its own. It takes the image of an earlier version and builds nothing, but it has
its own commit in Git and its own proof. A release that went wrong after its write to Git is closed in the
same transaction that asks for the way back, so one of the two is always on record.
"""

from alembic import op

revision = "catalog_automatic_releases"
down_revision = "catalog_own_apps"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.automatic_releases (
            service_id uuid PRIMARY KEY REFERENCES catalog.services(id),
            enabled boolean NOT NULL,
            -- Whoever switched it on. The releases are asked for in this name.
            issuer text NOT NULL,
            subject text NOT NULL,
            -- The last push that was released or refused. It is not tried twice.
            seen_commit text CHECK (seen_commit ~ '^[a-f0-9]{40}$'),
            changed_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        GRANT SELECT (service_id,enabled) ON catalog.automatic_releases TO idp_catalog_api;

        CREATE FUNCTION catalog.release_every_push(p_issuer text,p_subject text,p_service uuid,p_enabled boolean)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE may text; service catalog.services; saved catalog.automatic_releases;
        BEGIN
            SELECT m.role INTO may FROM catalog.services s JOIN catalog.memberships m ON m.team_id=s.team_id
                WHERE s.id=p_service AND m.issuer=p_issuer AND m.subject=p_subject FOR SHARE OF m;
            IF NOT FOUND THEN RAISE EXCEPTION 'SERVICE_NOT_FOUND'; END IF;
            IF may<>'writer' THEN RAISE EXCEPTION 'TEAM_WRITE_REQUIRED'; END IF;
            SELECT * INTO service FROM catalog.services WHERE id=p_service FOR UPDATE;
            IF service.desired_state<>'present' THEN RAISE EXCEPTION 'SERVICE_ALREADY_ABSENT'; END IF;
            IF service.template<>'own-app' THEN RAISE EXCEPTION 'SERVICE_CHANGE_PROFILE_UNSUPPORTED'; END IF;
            INSERT INTO catalog.automatic_releases(service_id,enabled,issuer,subject)
                VALUES(p_service,p_enabled,p_issuer,p_subject)
                ON CONFLICT (service_id) DO UPDATE SET enabled=excluded.enabled,issuer=excluded.issuer,
                    subject=excluded.subject,changed_at=clock_timestamp()
                    WHERE automatic_releases.enabled<>excluded.enabled;
            SELECT * INTO saved FROM catalog.automatic_releases WHERE service_id=p_service;
            RETURN jsonb_build_object('service_id',saved.service_id,'enabled',saved.enabled);
        END $$;
        REVOKE ALL ON FUNCTION catalog.release_every_push(text,text,uuid,boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.release_every_push(text,text,uuid,boolean) TO idp_catalog_api;

        -- The commit of the last build of an own app, whether it was good or bad.
        CREATE FUNCTION catalog.last_built(p_service uuid) RETURNS text
        LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT a.app_commit FROM catalog.app_builds a JOIN catalog.operations o ON o.id=a.operation_id
                WHERE o.service_id=p_service ORDER BY a.built_at DESC LIMIT 1
        $$;
        REVOKE ALL ON FUNCTION catalog.last_built(uuid) FROM PUBLIC;

        -- A failed release that was put right, or that never changed anything, is not what runs now.
        CREATE OR REPLACE FUNCTION catalog.version_before(p_service uuid,p_generation bigint)
        RETURNS SETOF catalog.operations LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT o.* FROM catalog.operations o
            WHERE o.service_id=p_service AND o.generation<p_generation
                AND NOT (o.kind='release' AND o.state='failed' AND (coalesce(o.result->>'status','')='returned' OR (
                    NOT EXISTS(SELECT 1 FROM catalog.git_publications g WHERE g.operation_id=o.id)
                    AND NOT EXISTS(SELECT 1 FROM catalog.application_writes w WHERE w.operation_id=o.id))))
            ORDER BY o.generation DESC LIMIT 1
        $$;

        -- The new version runs and is not healthy: close its release and ask for the last good one.
        CREATE FUNCTION catalog.return_release(p_id uuid,p_reason text)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; good catalog.operations;
            made catalog.operations; payload jsonb;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            -- The way back never starts another one. If it stops, a person continues it.
            IF request.id IS NULL OR request.kind<>'release' OR request.state<>'running'
                OR request.generation<>service.generation OR service.desired_state<>'present'
                OR coalesce(request.request->>'trigger','')='return'
                THEN RAISE EXCEPTION 'NOT_AN_OPEN_RELEASE'; END IF;
            IF p_reason IS NULL OR length(btrim(p_reason)) NOT BETWEEN 3 AND 300
                THEN RAISE EXCEPTION 'REASON_REQUIRED'; END IF;
            IF NOT EXISTS(SELECT 1 FROM catalog.application_writes WHERE operation_id=p_id AND state='applied')
                THEN RAISE EXCEPTION 'NEW_VERSION_WAS_NOT_STARTED'; END IF;
            SELECT * INTO good FROM catalog.version_before(service.id,request.generation);
            IF good.state IS DISTINCT FROM 'succeeded' THEN RAISE EXCEPTION 'NO_EARLIER_VERSION'; END IF;
            UPDATE catalog.operations SET state='failed',execution_step='complete',finished_at=clock_timestamp(),
                result=jsonb_build_object('status','returned','reason',btrim(p_reason),'running_operation_id',good.id)
                WHERE id=p_id;
            UPDATE catalog.services SET generation=generation+1,observed_health='unknown',observed_at=NULL
                WHERE id=service.id RETURNING * INTO service;
            payload:=jsonb_build_object('kind','release','service_id',service.id,'expected_generation',request.generation,
                'source_commit',NULL,'trigger','return','because',btrim(p_reason),
                'version_of',coalesce(good.request->>'version_of',good.id::text));
            INSERT INTO catalog.operations(id,service_id,team_id,issuer,subject,idempotency_key,request_hash,request,
                kind,generation,workflow_id)
                VALUES(gen_random_uuid(),service.id,request.team_id,request.issuer,request.subject,'return-'||p_id,
                    encode(sha256(convert_to(payload::text,'UTF8')),'hex'),payload,'release',service.generation,
                    'service-'||service.id||'-generation-'||service.generation) RETURNING * INTO made;
            INSERT INTO catalog.outbox(operation_id,workflow_type,dispatch_state)
                VALUES(made.id,'AwsServiceReleaseWorkflowV1','held');
            RETURN jsonb_build_object('operation_id',made.id,'generation',made.generation);
        END $$;
        REVOKE ALL ON FUNCTION catalog.return_release(uuid,text) FROM PUBLIC;

        -- An earlier version was built, tested and proven before. Its records count for this release too.
        CREATE FUNCTION catalog.reuse_build(p_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE existing catalog.build_requests; request catalog.operations; first catalog.build_requests;
            made catalog.build_results;
        BEGIN
            existing:=catalog.lock_current_build(p_id);
            SELECT * INTO request FROM catalog.operations WHERE id=p_id;
            SELECT * INTO first FROM catalog.build_requests
                WHERE operation_id::text=request.request->>'version_of' AND service_id=request.service_id;
            SELECT * INTO made FROM catalog.build_results WHERE operation_id=first.operation_id;
            IF made.operation_id IS NULL THEN RAISE EXCEPTION 'NO_EARLIER_BUILD'; END IF;
            IF existing.operation_id IS NULL THEN
                -- No run of its own: nothing was built and nothing was published for it.
                INSERT INTO catalog.build_requests(operation_id,service_id,generation,source_commit,repository_id,
                    publisher_principal_sha256,expires_at) VALUES(p_id,request.service_id,request.generation,
                    first.source_commit,first.repository_id,first.publisher_principal_sha256,clock_timestamp());
                INSERT INTO catalog.build_results(operation_id,image_digest,proof)
                    VALUES(p_id,made.image_digest,made.proof);
                INSERT INTO catalog.deployment_outbox(operation_id,image_digest) VALUES(p_id,made.image_digest);
            END IF;
            RETURN jsonb_build_object('image_digest',made.image_digest,'image_tag',made.proof->>'image_tag')
                ||catalog.app_version(p_id);
        END $$;
        REVOKE ALL ON FUNCTION catalog.reuse_build(uuid) FROM PUBLIC;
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

    # A request can say what started it, and which earlier version it wants back.
    change(
        "accept_service_change",
        [
            ("p_source text)", "p_source text, p_more jsonb)"),
            ("'source_commit',p_source);", "'source_commit',p_source)||p_more;"),
            (
                "-- Existing unresolved Git/Application writer triggers remain authoritative here.",
                "-- Only what was online before, and is not online now, can come back.\n"
                "            IF p_more ? 'version_of' AND NOT EXISTS(SELECT 1 FROM catalog.operations o\n"
                "                JOIN catalog.build_results r ON r.operation_id=o.id\n"
                "                WHERE o.id::text=p_more->>'version_of' AND o.service_id=p_service\n"
                "                    AND o.state='succeeded' AND NOT o.request ? 'version_of'\n"
                "                    AND o.id::text<>coalesce(current_operation.request->>'version_of',\n"
                "                        current_operation.id::text))\n"
                "                THEN RAISE EXCEPTION 'VERSION_NOT_AVAILABLE'; END IF;\n"
                "            -- Existing unresolved Git/Application writer triggers remain authoritative here.",
            ),
        ],
    )
    # The way back ends only when the good version is online again. Until then the broken one is in Git.
    change(
        "close_release",
        [
            (
                "IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE operation_id=p_id)",
                "IF coalesce(request.request->>'trigger','')='return'\n"
                "                OR EXISTS(SELECT 1 FROM catalog.git_publications WHERE operation_id=p_id)",
            )
        ],
    )
    change(
        "activate_release",
        [
            (
                "chosen:=coalesce(request.request->>'source_commit',p_source);",
                "chosen:=coalesce((SELECT b.source_commit FROM catalog.build_requests b\n"
                "                WHERE b.operation_id::text=request.request->>'version_of'),\n"
                "                request.request->>'source_commit',p_source);",
            )
        ],
    )
    change(
        "app_version",
        [
            (
                "WHERE a.operation_id=p_id",
                "WHERE a.operation_id=coalesce((SELECT (v.request->>'version_of')::uuid\n"
                "                    FROM catalog.operations v WHERE v.id=p_id),p_id)",
            )
        ],
    )
    change(
        "record_app_build",
        [
            (
                "IF EXISTS(SELECT 1 FROM catalog.build_requests WHERE operation_id=p_id)",
                "IF request.request ? 'version_of'\n"
                "                OR EXISTS(SELECT 1 FROM catalog.build_requests WHERE operation_id=p_id)",
            )
        ],
    )
    change(
        "select_build_request",
        [
            (
                "IF catalog.own_app(request.service_id) IS NOT NULL",
                "IF request.request ? 'version_of' THEN RAISE EXCEPTION 'EARLIER_VERSION_IS_BUILT'; END IF;\n"
                "            IF catalog.own_app(request.service_id) IS NOT NULL",
            )
        ],
    )
    op.execute("""
        REVOKE ALL ON FUNCTION catalog.accept_service_change(text,text,uuid,text,text,bigint,text,jsonb) FROM PUBLIC;
        CREATE OR REPLACE FUNCTION catalog.accept_service_change(p_issuer text,p_subject text,p_service uuid,
            p_key text,p_kind text,p_generation bigint,p_source text)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT catalog.accept_service_change(p_issuer,p_subject,p_service,p_key,p_kind,p_generation,p_source,
                '{}'::jsonb)
        $$;

        CREATE FUNCTION catalog.accept_earlier_version(p_issuer text,p_subject text,p_service uuid,p_key text,
            p_generation bigint,p_version uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT catalog.accept_service_change(p_issuer,p_subject,p_service,p_key,'release',p_generation,NULL,
                jsonb_build_object('version_of',p_version))
        $$;
        REVOKE ALL ON FUNCTION catalog.accept_earlier_version(text,text,uuid,text,bigint,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.accept_earlier_version(text,text,uuid,text,bigint,uuid) TO idp_catalog_api;

        -- Ask for the release of a push, once for every commit. NULL if there is nothing new to do.
        CREATE FUNCTION catalog.release_push(p_service uuid,p_commit text)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE rule catalog.automatic_releases; current_generation bigint;
        BEGIN
            SELECT * INTO rule FROM catalog.automatic_releases WHERE service_id=p_service FOR UPDATE;
            IF rule.enabled IS NOT TRUE OR p_commit IS NOT DISTINCT FROM rule.seen_commit
                OR p_commit IS NOT DISTINCT FROM catalog.last_built(p_service) THEN RETURN NULL; END IF;
            IF NOT EXISTS(SELECT 1 FROM catalog.services s JOIN catalog.memberships m ON m.team_id=s.team_id
                WHERE s.id=p_service AND m.issuer=rule.issuer AND m.subject=rule.subject AND m.role='writer') THEN
                -- Whoever switched it on may not release any more. The portal shows that it is off.
                UPDATE catalog.automatic_releases SET enabled=false,changed_at=clock_timestamp()
                    WHERE service_id=p_service;
                RETURN NULL;
            END IF;
            UPDATE catalog.automatic_releases SET seen_commit=p_commit WHERE service_id=p_service;
            SELECT generation INTO current_generation FROM catalog.services WHERE id=p_service;
            -- A key counts for the whole team, and two services can follow the same branch.
            RETURN catalog.accept_service_change(rule.issuer,rule.subject,p_service,
                'push-'||p_service||'-'||current_generation,'release',current_generation,NULL,
                jsonb_build_object('trigger','push'));
        END $$;
        REVOKE ALL ON FUNCTION catalog.release_push(uuid,text) FROM PUBLIC;
    """)


def downgrade():
    raise RuntimeError("Automatic releases and versions that came back require a reviewed forward repair")
