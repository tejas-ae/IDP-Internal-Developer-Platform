"""Activate a pinned release against prior verified ownership, without a runner Job."""

from alembic import op

revision = "catalog_release_execution"
down_revision = "catalog_lifecycle_requests"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.release_executions (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL,
            previous_operation_id uuid NOT NULL REFERENCES catalog.operations(id),
            provisioning_operation_id uuid NOT NULL REFERENCES catalog.runner_selections(operation_id),
            source_commit text NOT NULL CHECK(source_commit ~ '^[a-f0-9]{40}$'),
            repository_id text NOT NULL,
            publisher_principal_sha256 text NOT NULL,
            anchor_uid text NOT NULL,
            branch text NOT NULL,
            endpoint text NOT NULL,
            workflow_namespace text NOT NULL,
            task_queue text NOT NULL,
            activated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(service_id,generation)
        );
        CREATE FUNCTION catalog.guard_release_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'IMMUTABLE_RELEASE_EXECUTION'; END $$;
        REVOKE ALL ON FUNCTION catalog.guard_release_history() FROM PUBLIC;
        CREATE TRIGGER immutable_release_execution BEFORE UPDATE OR DELETE ON catalog.release_executions
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_release_history();

        CREATE FUNCTION catalog.activate_release(p_id uuid)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; previous catalog.operations;
            delivery catalog.outbox; existing catalog.release_executions; prior catalog.release_executions;
            selected catalog.build_requests; observed catalog.endpoint_observations; endpoint catalog.endpoint_selections;
            applied catalog.application_writes; anchor catalog.application_selections; provision uuid; branch text;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO existing FROM catalog.release_executions WHERE operation_id=p_id;
            IF FOUND THEN RETURN to_jsonb(existing); END IF;
            SELECT * INTO delivery FROM catalog.outbox WHERE operation_id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.kind<>'release' OR request.state<>'accepted'
                OR request.generation<>service.generation OR service.desired_state<>'present'
                OR request.workflow_run_id IS NOT NULL OR request.request->>'kind' IS DISTINCT FROM 'release'
                OR request.request->>'source_commit' IS NULL OR request.request->>'source_commit' !~ '^[a-f0-9]{40}$'
                OR delivery.operation_id IS NULL OR delivery.workflow_type<>'AwsServiceReleaseWorkflowV1'
                OR delivery.dispatch_state<>'held' OR delivery.attempts<>0 OR delivery.delivered_at IS NOT NULL
                OR delivery.lease_token IS NOT NULL
                THEN RAISE EXCEPTION 'RELEASE_NOT_ACTIVATABLE'; END IF;
            SELECT * INTO previous FROM catalog.operations
                WHERE service_id=service.id AND generation=request.generation-1;
            SELECT * INTO selected FROM catalog.build_requests WHERE operation_id=previous.id;
            SELECT * INTO endpoint FROM catalog.endpoint_selections WHERE operation_id=previous.id;
            SELECT * INTO observed FROM catalog.endpoint_observations
                WHERE operation_id=previous.id AND id::text=previous.result->>'deployment_observation_id';
            SELECT * INTO applied FROM catalog.application_writes WHERE id=endpoint.application_write_id;
            SELECT * INTO anchor FROM catalog.application_selections WHERE operation_id=previous.id;
            SELECT g.branch INTO branch FROM catalog.git_publications g WHERE operation_id=previous.id AND state='published';
            IF previous.id IS NULL OR previous.kind NOT IN ('create','release') OR previous.state<>'succeeded'
                OR previous.workflow_run_id IS NULL OR previous.workflow_namespace IS NULL
                OR previous.result->>'status' IS DISTINCT FROM 'verified'
                OR previous.result->>'service_id' IS DISTINCT FROM service.id::text
                OR previous.result->>'generation' IS DISTINCT FROM previous.generation::text
                OR previous.result->>'endpoint' IS DISTINCT FROM endpoint.endpoint
                OR previous.result->>'application_write_id' IS DISTINCT FROM applied.id::text
                OR observed.id IS NULL OR applied.state IS DISTINCT FROM 'applied'
                OR anchor.anchor_uid IS NULL OR endpoint.profile IS DISTINCT FROM 'aws_http'
                OR selected.operation_id IS NULL OR branch IS NULL
                OR previous.result->>'source_commit' IS DISTINCT FROM selected.source_commit
                OR observed.proof->>'source_commit' IS DISTINCT FROM selected.source_commit
                OR previous.result->>'image_digest' IS DISTINCT FROM observed.proof->>'image_digest'
                OR previous.result->>'git_commit' IS DISTINCT FROM observed.proof->>'git_commit'
                OR NOT EXISTS(SELECT 1 FROM catalog.build_results WHERE operation_id=previous.id)
                OR NOT EXISTS(SELECT 1 FROM catalog.git_publications WHERE operation_id=previous.id AND state='published')
                THEN RAISE EXCEPTION 'VERIFIED_PREVIOUS_RELEASE_REQUIRED'; END IF;
            IF previous.kind='create' THEN provision:=previous.id;
            ELSE
                SELECT * INTO prior FROM catalog.release_executions WHERE operation_id=previous.id;
                provision:=prior.provisioning_operation_id;
            END IF;
            IF provision IS NULL OR NOT EXISTS(SELECT 1 FROM catalog.runner_selections r
                JOIN catalog.operations o ON o.id=r.operation_id WHERE r.operation_id=provision
                    AND r.service_id=service.id AND r.state='provisioned' AND r.job_uid IS NOT NULL
                    AND o.kind='create' AND o.state='succeeded')
                THEN RAISE EXCEPTION 'PROVISIONED_SERVICE_REQUIRED'; END IF;
            IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE service_id=service.id AND state='writing')
                OR EXISTS(SELECT 1 FROM catalog.application_writes WHERE service_id=service.id AND state='writing')
                THEN RAISE EXCEPTION 'DEPLOYMENT_WRITER_UNRESOLVED'; END IF;
            INSERT INTO catalog.release_executions(operation_id,service_id,generation,previous_operation_id,
                provisioning_operation_id,source_commit,repository_id,publisher_principal_sha256,
                anchor_uid,branch,endpoint,workflow_namespace,task_queue)
                VALUES(p_id,service.id,request.generation,previous.id,provision,request.request->>'source_commit',
                    selected.repository_id,selected.publisher_principal_sha256,anchor.anchor_uid,branch,endpoint.endpoint,
                    previous.workflow_namespace,'release-'||replace(service.id::text,'-',''))
                RETURNING * INTO existing;
            UPDATE catalog.outbox SET dispatch_state='ready',workflow_namespace=existing.workflow_namespace,
                task_queue=existing.task_queue WHERE operation_id=p_id;
            RETURN to_jsonb(existing);
        END $$;
        REVOKE ALL ON FUNCTION catalog.activate_release(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.lock_current_release(p_id uuid)
        RETURNS catalog.release_executions LANGUAGE plpgsql SECURITY DEFINER
            SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; selected catalog.release_executions;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO selected FROM catalog.release_executions WHERE operation_id=p_id;
            IF request.id IS NULL OR request.kind<>'release' OR request.state NOT IN ('accepted','running')
                OR request.generation<>service.generation OR service.desired_state<>'present'
                OR selected.operation_id IS NULL OR selected.source_commit IS DISTINCT FROM request.request->>'source_commit'
                OR NOT EXISTS(SELECT 1 FROM catalog.outbox b WHERE b.operation_id=p_id
                    AND b.workflow_type='AwsServiceReleaseWorkflowV1' AND b.dispatch_state='ready'
                    AND b.workflow_namespace=selected.workflow_namespace AND b.task_queue=selected.task_queue)
                THEN RAISE EXCEPTION 'STALE_RELEASE_OPERATION'; END IF;
            RETURN selected;
        END $$;
        REVOKE ALL ON FUNCTION catalog.lock_current_release(uuid) FROM PUBLIC;

        CREATE OR REPLACE FUNCTION catalog.lock_current_build(p_id uuid)
        RETURNS catalog.build_requests LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE service catalog.services; request catalog.operations; selected catalog.build_requests;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.generation<>service.generation OR service.desired_state<>'present'
                OR request.state NOT IN ('accepted','running') THEN RAISE EXCEPTION 'STALE_BUILD_OPERATION'; END IF;
            IF request.kind='release' THEN
                PERFORM catalog.lock_current_release(p_id);
            ELSIF request.kind<>'create' OR NOT EXISTS(SELECT 1 FROM catalog.outbox WHERE operation_id=p_id
                    AND workflow_type='AwsServiceRequestWorkflowV1') THEN RAISE EXCEPTION 'STALE_BUILD_OPERATION';
            END IF;
            SELECT * INTO selected FROM catalog.build_requests WHERE operation_id=p_id FOR UPDATE;
            RETURN selected;
        END $$;

        CREATE FUNCTION catalog.guard_release_build_selection() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.release_executions;
        BEGIN
            IF EXISTS(SELECT 1 FROM catalog.operations WHERE id=NEW.operation_id AND kind='release') THEN
                selected:=catalog.lock_current_release(NEW.operation_id);
                IF ROW(NEW.service_id,NEW.generation,NEW.source_commit,NEW.repository_id,NEW.publisher_principal_sha256)
                    IS DISTINCT FROM ROW(selected.service_id,selected.generation,selected.source_commit,
                        selected.repository_id,selected.publisher_principal_sha256)
                    THEN RAISE EXCEPTION 'RELEASE_BUILD_SELECTION_MISMATCH'; END IF;
            END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_release_build_selection() FROM PUBLIC;
        CREATE TRIGGER pinned_release_build BEFORE INSERT ON catalog.build_requests
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_release_build_selection();

        CREATE FUNCTION catalog.guard_release_application_anchor() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.release_executions;
        BEGIN
            IF EXISTS(SELECT 1 FROM catalog.operations WHERE id=NEW.operation_id AND kind='release') THEN
                selected:=catalog.lock_current_release(NEW.operation_id);
                IF ROW(NEW.service_id,NEW.generation,NEW.anchor_uid)
                    IS DISTINCT FROM ROW(selected.service_id,selected.generation,selected.anchor_uid)
                    THEN RAISE EXCEPTION 'RELEASE_ANCHOR_CHANGED'; END IF;
            END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_release_application_anchor() FROM PUBLIC;
        CREATE TRIGGER same_release_application BEFORE INSERT ON catalog.application_selections
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_release_application_anchor();

        CREATE FUNCTION catalog.guard_release_git_target() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.release_executions;
        BEGIN
            IF EXISTS(SELECT 1 FROM catalog.operations WHERE id=NEW.operation_id AND kind='release') THEN
                selected:=catalog.lock_current_release(NEW.operation_id);
                IF NEW.branch IS DISTINCT FROM selected.branch THEN RAISE EXCEPTION 'RELEASE_GIT_TARGET_CHANGED'; END IF;
            END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_release_git_target() FROM PUBLIC;
        CREATE TRIGGER same_release_git_target BEFORE INSERT ON catalog.git_targets
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_release_git_target();

        CREATE OR REPLACE FUNCTION catalog.lock_current_endpoint_request(p_id uuid)
        RETURNS catalog.operations LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE request catalog.operations; service catalog.services;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.generation<>service.generation OR service.desired_state<>'present'
                OR request.state NOT IN ('accepted','running') OR request.kind NOT IN ('create','release')
                THEN RAISE EXCEPTION 'STALE_ENDPOINT_OPERATION'; END IF;
            IF request.kind='release' THEN PERFORM catalog.lock_current_release(p_id); END IF;
            IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE service_id=service.id AND state='writing')
                OR EXISTS(SELECT 1 FROM catalog.application_writes WHERE service_id=service.id AND state='writing')
                THEN RAISE EXCEPTION 'DEPLOYMENT_WRITER_UNRESOLVED'; END IF;
            RETURN request;
        END $$;

        CREATE FUNCTION catalog.select_release_endpoint(p_id uuid,p_write uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.release_executions; writer catalog.application_writes;
            existing catalog.endpoint_selections; target text;
        BEGIN
            selected:=catalog.lock_current_release(p_id);
            PERFORM catalog.lock_current_endpoint_request(p_id);
            SELECT * INTO writer FROM catalog.application_writes WHERE id=p_write;
            IF writer.operation_id IS DISTINCT FROM p_id OR writer.state IS DISTINCT FROM 'applied'
                THEN RAISE EXCEPTION 'APPLIED_RELEASE_WRITE_REQUIRED'; END IF;
            SELECT * INTO existing FROM catalog.endpoint_selections WHERE operation_id=p_id;
            IF FOUND THEN
                IF ROW(existing.application_write_id,existing.profile,existing.endpoint)
                    IS DISTINCT FROM ROW(p_write,'aws_http'::text,selected.endpoint)
                    THEN RAISE EXCEPTION 'IMMUTABLE_ENDPOINT_SELECTION'; END IF;
                RETURN;
            END IF;
            SELECT endpoint INTO target FROM catalog.deployment_targets WHERE service_id=selected.service_id
                AND generation=selected.generation FOR UPDATE;
            IF target IS NOT NULL AND target<>selected.endpoint THEN RAISE EXCEPTION 'IMMUTABLE_ENDPOINT_TARGET'; END IF;
            INSERT INTO catalog.deployment_targets(service_id,generation,endpoint)
                VALUES(selected.service_id,selected.generation,selected.endpoint) ON CONFLICT DO NOTHING;
            INSERT INTO catalog.endpoint_selections(operation_id,application_write_id,profile,endpoint)
                VALUES(p_id,p_write,'aws_http',selected.endpoint);
        END $$;
        REVOKE ALL ON FUNCTION catalog.select_release_endpoint(uuid,uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.release_worker_action(p_id uuid,p_generation bigint,p_workflow text,
            p_run text,p_namespace text,p_action text,p_result jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.release_executions; request catalog.operations; proof catalog.endpoint_observations;
            answer jsonb;
        BEGIN
            PERFORM 1 FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO selected FROM catalog.release_executions WHERE operation_id=p_id;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF selected.operation_id IS NULL OR request.kind IS DISTINCT FROM 'release'
                OR p_namespace IS DISTINCT FROM selected.workflow_namespace
                OR p_action IS NULL OR p_action NOT IN ('begin','prepare','wait','target','complete','fail')
                THEN RAISE EXCEPTION 'WRONG_RELEASE_PROFILE'; END IF;
            IF request.state NOT IN ('succeeded','failed','cancelled') THEN
                PERFORM catalog.lock_current_release(p_id);
                IF p_action IN ('target','complete') THEN
                    PERFORM catalog.lock_current_endpoint_request(p_id);
                    SELECT * INTO proof FROM catalog.endpoint_observations WHERE operation_id=p_id
                        AND valid_until>clock_timestamp()
                        AND (p_action='target' OR id::text=p_result->>'deployment_observation_id')
                        ORDER BY observed_at DESC,admitted_at DESC,id DESC LIMIT 1;
                    IF proof.id IS NULL THEN RAISE EXCEPTION 'FRESH_ENDPOINT_PROOF_REQUIRED'; END IF;
                    IF p_action='complete' THEN
                        IF p_result->>'environment' IS DISTINCT FROM 'aws'
                            OR p_result->'generation' IS DISTINCT FROM to_jsonb(p_generation)
                            THEN RAISE EXCEPTION 'INVALID_OBSERVATION'; END IF;
                        p_result:=p_result||jsonb_build_object('source_commit',proof.proof->>'source_commit',
                            'image_digest',proof.proof->>'image_digest','git_commit',proof.proof->>'git_commit',
                            'application_write_id',proof.proof->>'application_write_id');
                    END IF;
                ELSIF p_action='wait' AND request.state='running' THEN
                    UPDATE catalog.operations SET execution_step='waiting_deployment' WHERE id=p_id;
                END IF;
            END IF;
            answer:=catalog.worker_action_impl(p_id,p_generation,p_workflow,p_run,p_namespace,p_action,p_result);
            IF p_action='target' AND answer->>'state'='running' THEN
                answer:=answer||jsonb_build_object('deployment_observation_id',proof.id);
            END IF;
            RETURN answer;
        END $$;
        REVOKE ALL ON FUNCTION catalog.release_worker_action(uuid,bigint,text,text,text,text,jsonb) FROM PUBLIC;
        GRANT USAGE ON SCHEMA catalog TO idp_catalog_release_worker;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_release_worker;
        GRANT EXECUTE ON FUNCTION catalog.release_worker_action(uuid,bigint,text,text,text,text,jsonb)
            TO idp_catalog_release_worker;
    """)


def downgrade():
    raise RuntimeError("Release ownership and execution history require a reviewed forward repair")
