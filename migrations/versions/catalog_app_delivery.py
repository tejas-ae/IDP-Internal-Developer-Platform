"""Reserve conditional Application writes before sending them to Kubernetes."""

from alembic import op

revision = "catalog_app_delivery"
down_revision = "catalog_git_delivery"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.application_selections (
            operation_id uuid PRIMARY KEY REFERENCES catalog.git_publications(operation_id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL,
            anchor_uid text NOT NULL CHECK (length(anchor_uid) BETWEEN 1 AND 128),
            manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest)='object'),
            selected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(service_id,generation)
        );
        CREATE TABLE catalog.application_writes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            operation_id uuid NOT NULL REFERENCES catalog.application_selections(operation_id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            expected_version text NOT NULL CHECK (length(expected_version) BETWEEN 1 AND 256),
            state text NOT NULL DEFAULT 'writing' CHECK (state IN ('writing','applied','conflicted')),
            observation jsonb,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            resolved_at timestamptz,
            CHECK ((state='writing')=(resolved_at IS NULL)),
            CHECK ((state='writing')=(observation IS NULL)),
            UNIQUE(operation_id,expected_version)
        );
        CREATE UNIQUE INDEX one_unresolved_application_writer ON catalog.application_writes(service_id)
            WHERE state='writing';
        CREATE UNIQUE INDEX one_applied_application_write ON catalog.application_writes(operation_id)
            WHERE state='applied';

        CREATE FUNCTION catalog.select_application(p_id uuid,p_uid text,p_manifest jsonb)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected catalog.build_requests; published catalog.git_publications;
            existing catalog.application_selections; annotations jsonb;
        BEGIN
            selected:=catalog.lock_current_build(p_id);
            SELECT * INTO published FROM catalog.git_publications WHERE operation_id=p_id;
            annotations:=p_manifest#>'{metadata,annotations}';
            IF published.state IS DISTINCT FROM 'published' OR p_uid IS NULL OR length(p_uid) NOT BETWEEN 1 AND 128
                OR p_manifest->>'apiVersion' IS DISTINCT FROM 'argoproj.io/v1alpha1'
                OR p_manifest->>'kind' IS DISTINCT FROM 'Application'
                OR p_manifest#>>'{metadata,namespace}' IS DISTINCT FROM 'argocd'
                OR p_manifest#>>'{metadata,name}' IS DISTINCT FROM ('svc-'||replace(selected.service_id::text,'-',''))
                OR p_manifest#>>'{metadata,labels,idp.local/owner}' IS DISTINCT FROM 'aws-delivery'
                OR annotations->>'idp.local/operation-id' IS DISTINCT FROM p_id::text
                OR annotations->>'idp.local/generation' IS DISTINCT FROM selected.generation::text
                OR annotations->>'idp.local/source-commit' IS DISTINCT FROM selected.source_commit
                OR annotations->>'idp.local/image-digest' IS DISTINCT FROM
                    (SELECT image_digest FROM catalog.build_results WHERE operation_id=p_id)
                OR p_manifest#>>'{spec,source,targetRevision}' IS DISTINCT FROM published.candidate_commit
                OR p_manifest#>>'{spec,source,path}' IS DISTINCT FROM ('services/'||selected.service_id)
                OR p_manifest#>>'{spec,project}' IS DISTINCT FROM 'aws-delivery'
                OR p_manifest#>>'{spec,destination,namespace}' IS DISTINCT FROM 'idp-apps'
                OR p_manifest#>>'{spec,destination,server}' IS DISTINCT FROM 'https://kubernetes.default.svc'
                THEN RAISE EXCEPTION 'INVALID_APPLICATION_SELECTION'; END IF;
            SELECT * INTO existing FROM catalog.application_selections WHERE operation_id=p_id FOR UPDATE;
            IF existing.operation_id IS NOT NULL THEN
                IF ROW(existing.anchor_uid,existing.manifest) IS DISTINCT FROM ROW(p_uid,p_manifest)
                    THEN RAISE EXCEPTION 'IMMUTABLE_APPLICATION_SELECTION'; END IF;
                RETURN;
            END IF;
            INSERT INTO catalog.application_selections(operation_id,service_id,generation,anchor_uid,manifest)
                VALUES(p_id,selected.service_id,selected.generation,p_uid,p_manifest);
        END $$;
        REVOKE ALL ON FUNCTION catalog.select_application(uuid,text,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.application_snapshot(p_id uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
            SELECT to_jsonb(a) || jsonb_build_object('write',
                (SELECT to_jsonb(w) FROM catalog.application_writes w WHERE w.operation_id=p_id
                 ORDER BY w.created_at DESC,w.id DESC LIMIT 1))
                FROM catalog.application_selections a WHERE a.operation_id=p_id
        $$;
        REVOKE ALL ON FUNCTION catalog.application_snapshot(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.reserve_application_write(p_id uuid,p_uid text,p_version text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected catalog.application_selections; existing catalog.application_writes;
        BEGIN
            PERFORM catalog.lock_current_build(p_id);
            SELECT * INTO selected FROM catalog.application_selections WHERE operation_id=p_id FOR UPDATE;
            IF selected.operation_id IS NULL OR selected.anchor_uid IS DISTINCT FROM p_uid
                OR p_version IS NULL OR length(p_version) NOT BETWEEN 1 AND 256
                THEN RAISE EXCEPTION 'APPLICATION_ANCHOR_UNAVAILABLE'; END IF;
            SELECT * INTO existing FROM catalog.application_writes WHERE operation_id=p_id
                AND state IN ('writing','applied') FOR UPDATE;
            IF existing.id IS NOT NULL THEN RETURN to_jsonb(existing); END IF;
            IF EXISTS(SELECT 1 FROM catalog.application_writes WHERE operation_id=p_id AND expected_version=p_version)
                THEN RAISE EXCEPTION 'APPLICATION_VERSION_REUSED'; END IF;
            INSERT INTO catalog.application_writes(operation_id,service_id,expected_version)
                VALUES(p_id,selected.service_id,p_version) RETURNING * INTO existing;
            RETURN to_jsonb(existing);
        END $$;
        REVOKE ALL ON FUNCTION catalog.reserve_application_write(uuid,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.resolve_application_write(p_write uuid,p_observation jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE pending catalog.application_writes; selected catalog.application_selections;
            next_state text; observed_uid text; observed_version text; annotations jsonb; key text;
        BEGIN
            SELECT * INTO pending FROM catalog.application_writes WHERE id=p_write;
            IF pending.id IS NULL THEN RAISE EXCEPTION 'UNKNOWN_APPLICATION_WRITE'; END IF;
            PERFORM 1 FROM catalog.services WHERE id=pending.service_id FOR UPDATE;
            PERFORM 1 FROM catalog.operations WHERE id=pending.operation_id FOR UPDATE;
            SELECT * INTO pending FROM catalog.application_writes WHERE id=p_write FOR UPDATE;
            SELECT * INTO selected FROM catalog.application_selections WHERE operation_id=pending.operation_id;
            IF pending.state<>'writing' THEN
                IF pending.observation IS DISTINCT FROM p_observation THEN RAISE EXCEPTION 'IMMUTABLE_APPLICATION_RESOLUTION'; END IF;
                RETURN to_jsonb(pending);
            END IF;
            IF p_observation='null'::jsonb THEN
                next_state:='conflicted';
            ELSE
                observed_uid:=p_observation#>>'{metadata,uid}';
                observed_version:=p_observation#>>'{metadata,resourceVersion}';
                IF p_observation IS NULL OR jsonb_typeof(p_observation) IS DISTINCT FROM 'object'
                    OR p_observation->>'apiVersion' IS DISTINCT FROM 'argoproj.io/v1alpha1'
                    OR p_observation->>'kind' IS DISTINCT FROM 'Application'
                    OR p_observation#>>'{metadata,name}' IS DISTINCT FROM selected.manifest#>>'{metadata,name}'
                    OR p_observation#>>'{metadata,namespace}' IS DISTINCT FROM 'argocd'
                    OR jsonb_typeof(p_observation#>'{metadata,uid}') IS DISTINCT FROM 'string'
                    OR jsonb_typeof(p_observation#>'{metadata,resourceVersion}') IS DISTINCT FROM 'string'
                    OR length(observed_uid) NOT BETWEEN 1 AND 128 OR length(observed_version) NOT BETWEEN 1 AND 256
                    THEN RAISE EXCEPTION 'INVALID_APPLICATION_OBSERVATION'; END IF;
                IF observed_uid=selected.anchor_uid AND observed_version=pending.expected_version
                    AND p_observation#>'{metadata,deletionTimestamp}' IS NULL
                    THEN RAISE EXCEPTION 'APPLICATION_WRITER_UNRESOLVED'; END IF;
                next_state:='conflicted';
                IF observed_uid=selected.anchor_uid AND observed_version<>pending.expected_version
                    AND p_observation#>'{metadata,deletionTimestamp}' IS NULL
                    AND p_observation#>>'{metadata,labels,idp.local/owner}'='aws-delivery'
                    AND p_observation#>'{spec}'=selected.manifest#>'{spec}'
                    AND p_observation#>>'{metadata,annotations,idp.local/application-write-id}'=p_write::text THEN
                    next_state:='applied';
                    annotations:=selected.manifest#>'{metadata,annotations}';
                    FOR key IN SELECT jsonb_object_keys(annotations) LOOP
                        IF p_observation#>'{metadata,annotations}'->key IS DISTINCT FROM annotations->key
                            THEN next_state:='conflicted'; END IF;
                    END LOOP;
                END IF;
            END IF;
            UPDATE catalog.application_writes SET state=next_state,observation=p_observation,resolved_at=clock_timestamp()
                WHERE id=p_write RETURNING * INTO pending;
            RETURN to_jsonb(pending);
        END $$;
        REVOKE ALL ON FUNCTION catalog.resolve_application_write(uuid,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.guard_service_application_writer() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        BEGIN
            IF (TG_OP='DELETE' OR ROW(NEW.generation,NEW.desired_state) IS DISTINCT FROM ROW(OLD.generation,OLD.desired_state))
                AND EXISTS(SELECT 1 FROM catalog.application_writes WHERE service_id=OLD.id AND state='writing')
                THEN RAISE EXCEPTION 'APPLICATION_WRITER_UNRESOLVED'; END IF;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_service_application_writer() FROM PUBLIC;
        CREATE TRIGGER unresolved_service_application_writer BEFORE UPDATE OR DELETE ON catalog.services
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_service_application_writer();
        CREATE FUNCTION catalog.guard_operation_application_writer() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        BEGIN
            IF NEW.state IN ('succeeded','failed','cancelled') AND NEW.state IS DISTINCT FROM OLD.state
                AND EXISTS(SELECT 1 FROM catalog.application_writes WHERE operation_id=OLD.id AND state='writing')
                THEN RAISE EXCEPTION 'APPLICATION_WRITER_UNRESOLVED'; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_operation_application_writer() FROM PUBLIC;
        CREATE TRIGGER unresolved_operation_application_writer BEFORE UPDATE ON catalog.operations
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_operation_application_writer();

        GRANT USAGE ON SCHEMA catalog TO idp_catalog_app_publisher;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_app_publisher;
        GRANT EXECUTE ON FUNCTION catalog.application_snapshot(uuid),catalog.reserve_application_write(uuid,text,text),
            catalog.resolve_application_write(uuid,jsonb) TO idp_catalog_app_publisher;
    """)


def downgrade():
    raise RuntimeError("Application writer history requires a reviewed forward repair")
