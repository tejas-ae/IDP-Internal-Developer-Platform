"""Admit a selected verified build and its deployment handoff atomically."""

from alembic import op

revision = "catalog_build_results"
down_revision = "catalog_cloud_runner"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.build_requests (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL CHECK (generation>0),
            source_commit text NOT NULL CHECK (source_commit ~ '^[a-f0-9]{40}$'),
            repository_id text NOT NULL CHECK (repository_id ~ '^[1-9][0-9]{0,19}$'),
            publisher_principal_sha256 text NOT NULL CHECK (publisher_principal_sha256 ~ '^[a-f0-9]{64}$'),
            expires_at timestamptz NOT NULL,
            run_id text CHECK (run_id ~ '^[1-9][0-9]{0,19}$'),
            run_attempt text CHECK (run_attempt ~ '^[1-9][0-9]{0,19}$'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK ((run_id IS NULL)=(run_attempt IS NULL)),
            UNIQUE (service_id,generation),
            UNIQUE (repository_id,run_id,run_attempt)
        );
        CREATE TABLE catalog.build_results (
            operation_id uuid PRIMARY KEY REFERENCES catalog.build_requests(operation_id),
            image_digest text NOT NULL CHECK (image_digest ~ '^sha256:[a-f0-9]{64}$'),
            proof jsonb NOT NULL CHECK (jsonb_typeof(proof)='object'),
            admitted_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE TABLE catalog.deployment_outbox (
            operation_id uuid PRIMARY KEY REFERENCES catalog.build_results(operation_id),
            image_digest text NOT NULL CHECK (image_digest ~ '^sha256:[a-f0-9]{64}$'),
            state text NOT NULL DEFAULT 'pending' CHECK (state='pending'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );

        CREATE FUNCTION catalog.lock_current_build(p_id uuid)
        RETURNS catalog.build_requests LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE service catalog.services; request catalog.operations; selected catalog.build_requests;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.generation<>service.generation OR service.desired_state<>'present'
                OR request.state NOT IN ('accepted','running') OR request.kind<>'create'
                OR NOT EXISTS (SELECT 1 FROM catalog.outbox WHERE operation_id=p_id AND workflow_type='AwsServiceRequestWorkflowV1')
                THEN RAISE EXCEPTION 'STALE_BUILD_OPERATION'; END IF;
            SELECT * INTO selected FROM catalog.build_requests WHERE operation_id=p_id FOR UPDATE;
            RETURN selected;
        END $$;
        REVOKE ALL ON FUNCTION catalog.lock_current_build(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.select_build_request(p_id uuid,p_source text,p_repository text,p_principal text,p_expires timestamptz)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE existing catalog.build_requests; request catalog.operations;
        BEGIN
            existing:=catalog.lock_current_build(p_id);
            IF p_source IS NULL OR p_source !~ '^[a-f0-9]{40}$' OR p_repository IS NULL OR p_repository !~ '^[1-9][0-9]{0,19}$'
                OR p_principal IS NULL OR p_principal !~ '^[a-f0-9]{64}$' OR p_expires IS NULL
                OR p_expires<=clock_timestamp() OR p_expires>clock_timestamp()+interval '30 minutes'
                THEN RAISE EXCEPTION 'INVALID_BUILD_SELECTION'; END IF;
            IF existing.operation_id IS NOT NULL THEN
                IF ROW(existing.source_commit,existing.repository_id,existing.publisher_principal_sha256,existing.expires_at)
                    IS DISTINCT FROM ROW(p_source,p_repository,p_principal,p_expires)
                    THEN RAISE EXCEPTION 'IMMUTABLE_BUILD_SELECTION'; END IF;
                RETURN;
            END IF;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id;
            INSERT INTO catalog.build_requests(operation_id,service_id,generation,source_commit,repository_id,publisher_principal_sha256,expires_at)
                VALUES(p_id,request.service_id,request.generation,p_source,p_repository,p_principal,p_expires);
        END $$;
        REVOKE ALL ON FUNCTION catalog.select_build_request(uuid,text,text,text,timestamptz) FROM PUBLIC;

        CREATE FUNCTION catalog.bind_build_run(p_id uuid,p_run text,p_attempt text)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected catalog.build_requests;
        BEGIN
            selected:=catalog.lock_current_build(p_id);
            IF selected.operation_id IS NULL OR selected.expires_at<=clock_timestamp() THEN RAISE EXCEPTION 'BUILD_SELECTION_UNAVAILABLE'; END IF;
            IF p_run IS NULL OR p_attempt IS NULL OR p_run !~ '^[1-9][0-9]{0,19}$' OR p_attempt !~ '^[1-9][0-9]{0,19}$'
                THEN RAISE EXCEPTION 'INVALID_BUILD_RUN'; END IF;
            IF selected.run_id IS NOT NULL AND ROW(selected.run_id,selected.run_attempt) IS DISTINCT FROM ROW(p_run,p_attempt)
                THEN RAISE EXCEPTION 'IMMUTABLE_BUILD_RUN'; END IF;
            UPDATE catalog.build_requests SET run_id=p_run,run_attempt=p_attempt WHERE operation_id=p_id;
        END $$;
        REVOKE ALL ON FUNCTION catalog.bind_build_run(uuid,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.build_snapshot(p_id uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
            SELECT to_jsonb(b) || jsonb_build_object('state',o.state,'desired_state',s.desired_state,
                'service_generation',s.generation,'admitted_proof',r.proof)
            FROM catalog.build_requests b JOIN catalog.operations o ON o.id=b.operation_id
            JOIN catalog.services s ON s.id=b.service_id LEFT JOIN catalog.build_results r ON r.operation_id=b.operation_id
            WHERE b.operation_id=p_id
        $$;
        REVOKE ALL ON FUNCTION catalog.build_snapshot(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.admit_build_result(p_id uuid,p_proof jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected catalog.build_requests; existing catalog.build_results; key text;
            keys text[]:=ARRAY['service_id','operation_id','source_commit','repository_id','run_id','run_attempt',
                'image_digest','image_config_digest','image_tag','artifact_id','archive_sha256','receipt_sha256',
                'publisher_principal_sha256','workflow_path','ref'];
        BEGIN
            selected:=catalog.lock_current_build(p_id);
            IF selected.operation_id IS NULL OR selected.run_id IS NULL OR selected.expires_at<=clock_timestamp()
                THEN RAISE EXCEPTION 'BUILD_SELECTION_UNAVAILABLE'; END IF;
            IF p_proof IS NULL OR jsonb_typeof(p_proof) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION 'INVALID_BUILD_PROOF'; END IF;
            FOREACH key IN ARRAY keys LOOP
                IF jsonb_typeof(p_proof->key) IS DISTINCT FROM 'string' THEN RAISE EXCEPTION 'INVALID_BUILD_PROOF'; END IF;
            END LOOP;
            IF p_proof-(keys||ARRAY['generation'])<>'{}'::jsonb
                OR jsonb_typeof(p_proof->'generation') IS DISTINCT FROM 'number'
                OR p_proof->>'generation' IS DISTINCT FROM selected.generation::text
                OR p_proof->>'service_id' IS DISTINCT FROM selected.service_id::text
                OR p_proof->>'operation_id' IS DISTINCT FROM selected.operation_id::text
                OR p_proof->>'source_commit' IS DISTINCT FROM selected.source_commit
                OR p_proof->>'repository_id' IS DISTINCT FROM selected.repository_id
                OR p_proof->>'run_id' IS DISTINCT FROM selected.run_id
                OR p_proof->>'run_attempt' IS DISTINCT FROM selected.run_attempt
                OR p_proof->>'publisher_principal_sha256' IS DISTINCT FROM selected.publisher_principal_sha256
                OR p_proof->>'workflow_path' IS DISTINCT FROM '.github/workflows/publish.yml'
                OR p_proof->>'ref' IS DISTINCT FROM 'refs/heads/main'
                OR p_proof->>'image_tag' IS DISTINCT FROM ('g'||selected.generation||'-'||left(selected.source_commit,12)||'-r'||selected.run_id||'-a'||selected.run_attempt)
                OR p_proof->>'image_digest' !~ '^sha256:[a-f0-9]{64}$'
                OR p_proof->>'image_config_digest' !~ '^sha256:[a-f0-9]{64}$'
                OR p_proof->>'archive_sha256' !~ '^sha256:[a-f0-9]{64}$'
                OR p_proof->>'receipt_sha256' !~ '^[a-f0-9]{64}$'
                OR p_proof->>'artifact_id' !~ '^[1-9][0-9]{0,19}$'
                THEN RAISE EXCEPTION 'INVALID_BUILD_PROOF'; END IF;
            SELECT * INTO existing FROM catalog.build_results WHERE operation_id=p_id;
            IF existing.operation_id IS NOT NULL THEN
                IF existing.proof IS DISTINCT FROM p_proof THEN RAISE EXCEPTION 'BUILD_RESULT_CONFLICT'; END IF;
                RETURN jsonb_build_object('image_digest',existing.image_digest,'duplicate',true);
            END IF;
            INSERT INTO catalog.build_results(operation_id,image_digest,proof) VALUES(p_id,p_proof->>'image_digest',p_proof);
            INSERT INTO catalog.deployment_outbox(operation_id,image_digest) VALUES(p_id,p_proof->>'image_digest');
            RETURN jsonb_build_object('image_digest',p_proof->>'image_digest','duplicate',false);
        END $$;
        REVOKE ALL ON FUNCTION catalog.admit_build_result(uuid,jsonb) FROM PUBLIC;
        GRANT USAGE ON SCHEMA catalog TO idp_catalog_build_verifier;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_build_verifier;
        GRANT EXECUTE ON FUNCTION catalog.build_snapshot(uuid),catalog.admit_build_result(uuid,jsonb) TO idp_catalog_build_verifier;

        CREATE FUNCTION catalog.guard_build_result() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'IMMUTABLE_BUILD_RESULT'; END $$;
        REVOKE ALL ON FUNCTION catalog.guard_build_result() FROM PUBLIC;
        CREATE TRIGGER immutable_build_result BEFORE UPDATE OR DELETE ON catalog.build_results
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_build_result();
    """)


def downgrade():
    raise RuntimeError("Admitted build and deployment handoff history require a reviewed forward repair")
