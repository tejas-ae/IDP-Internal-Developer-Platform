"""Require fresh release evidence before opt-in workflow completion."""

from alembic import op

revision = "catalog_endpoint_proof"
down_revision = "catalog_app_delivery"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.endpoint_selections (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            application_write_id uuid NOT NULL REFERENCES catalog.application_writes(id),
            profile text NOT NULL CHECK (profile IN ('aws_http','local_fixture')),
            endpoint text NOT NULL,
            selected_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE TABLE catalog.endpoint_observations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            operation_id uuid NOT NULL REFERENCES catalog.endpoint_selections(operation_id),
            proof jsonb NOT NULL,
            observed_at timestamptz NOT NULL,
            admitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            valid_until timestamptz NOT NULL
        );
        CREATE TABLE catalog.completion_notifications (
            observation_id uuid PRIMARY KEY REFERENCES catalog.endpoint_observations(id),
            delivered_at timestamptz
        );

        CREATE FUNCTION catalog.lock_current_endpoint_request(p_id uuid)
        RETURNS catalog.operations LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE request catalog.operations; service catalog.services;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.generation<>service.generation OR service.desired_state<>'present'
                OR request.state NOT IN ('accepted','running') OR request.kind<>'create'
                THEN RAISE EXCEPTION 'STALE_ENDPOINT_OPERATION'; END IF;
            IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE service_id=service.id AND state='writing')
                OR EXISTS(SELECT 1 FROM catalog.application_writes WHERE service_id=service.id AND state='writing')
                THEN RAISE EXCEPTION 'DEPLOYMENT_WRITER_UNRESOLVED'; END IF;
            RETURN request;
        END $$;
        REVOKE ALL ON FUNCTION catalog.lock_current_endpoint_request(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.select_endpoint_verification(p_id uuid,p_write uuid,p_profile text,p_endpoint text)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE request catalog.operations; selected catalog.endpoint_selections; binding catalog.application_selections;
            writer catalog.application_writes; target text; selected_type text;
        BEGIN
            request:=catalog.lock_current_endpoint_request(p_id);
            SELECT workflow_type INTO selected_type FROM catalog.outbox WHERE operation_id=p_id;
            SELECT * INTO writer FROM catalog.application_writes WHERE id=p_write;
            SELECT * INTO binding FROM catalog.application_selections WHERE operation_id=p_id;
            IF writer.operation_id IS DISTINCT FROM p_id OR writer.state IS DISTINCT FROM 'applied'
                OR binding.generation IS DISTINCT FROM request.generation
                OR p_profile IS NULL OR p_endpoint IS NULL
                OR NOT ((p_profile='aws_http' AND selected_type='AwsServiceRequestWorkflowV1'
                         AND p_endpoint ~ '^http://[a-z0-9-]+\\.(us-east-1\\.elb|elb\\.us-east-1)\\.amazonaws\\.com([:]80)?/health/ready$')
                     OR (p_profile='local_fixture' AND selected_type='ServiceRequestWorkflowV1'
                         AND p_endpoint ~ '^http://127\\.0\\.0\\.1:[1-9][0-9]{0,4}/health/ready$'))
                THEN RAISE EXCEPTION 'INVALID_ENDPOINT_SELECTION'; END IF;
            SELECT * INTO selected FROM catalog.endpoint_selections WHERE operation_id=p_id;
            IF selected.operation_id IS NOT NULL THEN
                IF ROW(selected.application_write_id,selected.profile,selected.endpoint)
                    IS DISTINCT FROM ROW(p_write,p_profile,p_endpoint) THEN RAISE EXCEPTION 'IMMUTABLE_ENDPOINT_SELECTION'; END IF;
                RETURN;
            END IF;
            SELECT endpoint INTO target FROM catalog.deployment_targets
                WHERE service_id=request.service_id AND generation=request.generation FOR UPDATE;
            IF target IS NOT NULL AND target<>p_endpoint THEN RAISE EXCEPTION 'IMMUTABLE_ENDPOINT_TARGET'; END IF;
            INSERT INTO catalog.deployment_targets(service_id,generation,endpoint)
                VALUES(request.service_id,request.generation,p_endpoint) ON CONFLICT DO NOTHING;
            INSERT INTO catalog.endpoint_selections(operation_id,application_write_id,profile,endpoint)
                VALUES(p_id,p_write,p_profile,p_endpoint);
        END $$;
        REVOKE ALL ON FUNCTION catalog.select_endpoint_verification(uuid,uuid,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.endpoint_snapshot(p_id uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
            SELECT jsonb_build_object('operation_id',o.id,'service_id',o.service_id,'generation',o.generation,
                'state',o.state,'service_generation',s.generation,'desired_state',s.desired_state,
                'workflow_id',o.workflow_id,'workflow_run_id',o.workflow_run_id,'workflow_namespace',o.workflow_namespace,
                'workflow_type',b.workflow_type,'profile',e.profile,'endpoint',e.endpoint,
                'source_commit',r.source_commit,'image_digest',v.image_digest,'git_commit',g.candidate_commit,
                'application_write_id',w.id,'application_write_state',w.state,'anchor_uid',a.anchor_uid,'manifest',a.manifest)
            FROM catalog.endpoint_selections e JOIN catalog.operations o ON o.id=e.operation_id
            JOIN catalog.services s ON s.id=o.service_id JOIN catalog.outbox b ON b.operation_id=o.id
            JOIN catalog.application_writes w ON w.id=e.application_write_id
            JOIN catalog.application_selections a ON a.operation_id=o.id
            JOIN catalog.build_requests r ON r.operation_id=o.id JOIN catalog.build_results v ON v.operation_id=o.id
            JOIN catalog.git_publications g ON g.operation_id=o.id WHERE o.id=p_id
        $$;
        REVOKE ALL ON FUNCTION catalog.endpoint_snapshot(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.admit_endpoint_observation(p_id uuid,p_proof jsonb,p_observed timestamptz)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE request catalog.operations; selected jsonb; expected jsonb; result catalog.endpoint_observations;
        BEGIN
            request:=catalog.lock_current_endpoint_request(p_id);
            selected:=catalog.endpoint_snapshot(p_id);
            IF selected IS NULL OR selected->>'application_write_state'<>'applied'
                OR request.workflow_run_id IS NULL OR request.state<>'running'
                THEN RAISE EXCEPTION 'ENDPOINT_RUN_UNAVAILABLE'; END IF;
            IF p_observed IS NULL OR p_observed<clock_timestamp()-interval '15 seconds'
                OR p_observed>clock_timestamp()+interval '2 seconds'
                THEN RAISE EXCEPTION 'STALE_ENDPOINT_OBSERVATION'; END IF;
            p_observed:=least(p_observed,clock_timestamp());
            expected:=jsonb_build_object('service_id',request.service_id,'generation',request.generation,
                'source_commit',selected->>'source_commit','image_digest',selected->>'image_digest',
                'git_commit',selected->>'git_commit','application_uid',selected->>'anchor_uid',
                'application_write_id',selected->>'application_write_id','argo_revision',selected->>'git_commit',
                'argo_health','Healthy','ready',jsonb_build_object('service_id',request.service_id,
                    'generation',request.generation,'status','ready'),
                'version',jsonb_build_object('service_id',request.service_id,'generation',request.generation,
                    'version','build-'||left(selected->>'source_commit',12)));
            IF p_proof IS NULL OR p_proof-'application_resource_version' IS DISTINCT FROM expected
                OR jsonb_typeof(p_proof->'application_resource_version') IS DISTINCT FROM 'string'
                OR length(p_proof->>'application_resource_version') NOT BETWEEN 1 AND 256
                THEN RAISE EXCEPTION 'INVALID_ENDPOINT_PROOF'; END IF;
            INSERT INTO catalog.endpoint_observations(operation_id,proof,observed_at,valid_until)
                VALUES(p_id,p_proof,p_observed,p_observed+interval '30 seconds') RETURNING * INTO result;
            INSERT INTO catalog.completion_notifications(observation_id) VALUES(result.id);
            RETURN jsonb_build_object('id',result.id,'operation_id',p_id,'observed_at',result.observed_at,
                'valid_until',result.valid_until);
        END $$;
        REVOKE ALL ON FUNCTION catalog.admit_endpoint_observation(uuid,jsonb,timestamptz) FROM PUBLIC;

        CREATE FUNCTION catalog.pending_completion_notifications(p_namespace text,p_limit integer)
        RETURNS SETOF jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
            SELECT jsonb_build_object('observation_id',v.id,'operation_id',o.id,'generation',o.generation,
                'workflow_id',o.workflow_id,'run_id',o.workflow_run_id,'namespace',o.workflow_namespace,
                'workflow_type',b.workflow_type,'operation_state',o.state)
            FROM catalog.completion_notifications n JOIN catalog.endpoint_observations v ON v.id=n.observation_id
            JOIN catalog.operations o ON o.id=v.operation_id JOIN catalog.outbox b ON b.operation_id=o.id
            WHERE n.delivered_at IS NULL AND o.workflow_namespace=p_namespace
                AND (v.valid_until>clock_timestamp() OR o.state IN ('succeeded','failed','cancelled'))
            ORDER BY v.admitted_at,v.id LIMIT greatest(0,least(p_limit,100))
        $$;
        REVOKE ALL ON FUNCTION catalog.pending_completion_notifications(text,integer) FROM PUBLIC;
        CREATE FUNCTION catalog.ack_completion_notification(p_id uuid)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
            UPDATE catalog.completion_notifications SET delivered_at=coalesce(delivered_at,clock_timestamp())
                WHERE observation_id=p_id
        $$;
        REVOKE ALL ON FUNCTION catalog.ack_completion_notification(uuid) FROM PUBLIC;

        CREATE OR REPLACE FUNCTION catalog.worker_action(p_id uuid,p_generation bigint,p_workflow text,
            p_run text,p_namespace text,p_action text,p_result jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected_type text; request catalog.operations; proof catalog.endpoint_observations; answer jsonb;
        BEGIN
            SELECT workflow_type INTO selected_type FROM catalog.outbox WHERE operation_id=p_id;
            IF (session_user='idp_catalog_worker' AND selected_type IS DISTINCT FROM 'ServiceRequestWorkflowV1')
                OR (session_user='idp_catalog_cloud_worker' AND selected_type IS DISTINCT FROM 'AwsServiceRequestWorkflowV1')
                THEN RAISE EXCEPTION 'WRONG_EXECUTION_PROFILE'; END IF;
            IF p_action='complete' AND EXISTS(SELECT 1 FROM catalog.endpoint_selections WHERE operation_id=p_id) THEN
                PERFORM 1 FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id WHERE o.id=p_id FOR UPDATE OF s;
                SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
                IF request.state NOT IN ('succeeded','failed','cancelled') THEN
                    PERFORM catalog.lock_current_endpoint_request(p_id);
                    SELECT * INTO proof FROM catalog.endpoint_observations WHERE operation_id=p_id
                        AND valid_until>clock_timestamp()
                        AND (p_result->>'deployment_observation_id' IS NULL OR id::text=p_result->>'deployment_observation_id')
                        ORDER BY observed_at DESC,admitted_at DESC,id DESC LIMIT 1;
                    IF proof.id IS NULL THEN RAISE EXCEPTION 'FRESH_ENDPOINT_PROOF_REQUIRED'; END IF;
                    p_result:=p_result||jsonb_build_object('deployment_observation_id',proof.id,
                        'source_commit',proof.proof->>'source_commit','image_digest',proof.proof->>'image_digest',
                        'git_commit',proof.proof->>'git_commit','application_write_id',proof.proof->>'application_write_id');
                END IF;
            END IF;
            answer:=catalog.worker_action_impl(p_id,p_generation,p_workflow,p_run,p_namespace,p_action,p_result);
            IF p_action='target' AND answer->>'state'='running'
                AND EXISTS(SELECT 1 FROM catalog.endpoint_selections WHERE operation_id=p_id) THEN
                PERFORM catalog.lock_current_endpoint_request(p_id);
                SELECT * INTO proof FROM catalog.endpoint_observations WHERE operation_id=p_id
                    AND valid_until>clock_timestamp() ORDER BY observed_at DESC,admitted_at DESC,id DESC LIMIT 1;
                IF proof.id IS NULL THEN RAISE EXCEPTION 'FRESH_ENDPOINT_PROOF_REQUIRED'; END IF;
                answer:=answer||jsonb_build_object('deployment_observation_id',proof.id);
            END IF;
            RETURN answer;
        END $$;

        CREATE FUNCTION catalog.guard_selected_endpoint_target() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        BEGIN
            IF TG_OP='UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
            IF EXISTS(SELECT 1 FROM catalog.endpoint_selections e JOIN catalog.operations o ON o.id=e.operation_id
                WHERE o.service_id=OLD.service_id AND o.generation=OLD.generation)
                THEN RAISE EXCEPTION 'IMMUTABLE_ENDPOINT_TARGET'; END IF;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_selected_endpoint_target() FROM PUBLIC;
        CREATE TRIGGER immutable_selected_endpoint_target BEFORE UPDATE OR DELETE ON catalog.deployment_targets
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_selected_endpoint_target();
        CREATE FUNCTION catalog.guard_endpoint_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'IMMUTABLE_ENDPOINT_HISTORY'; END $$;
        REVOKE ALL ON FUNCTION catalog.guard_endpoint_history() FROM PUBLIC;
        CREATE TRIGGER immutable_endpoint_selection BEFORE UPDATE OR DELETE ON catalog.endpoint_selections
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_endpoint_history();
        CREATE TRIGGER immutable_endpoint_observation BEFORE UPDATE OR DELETE ON catalog.endpoint_observations
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_endpoint_history();

        GRANT USAGE ON SCHEMA catalog TO idp_catalog_endpoint_verifier;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_endpoint_verifier;
        GRANT EXECUTE ON FUNCTION catalog.endpoint_snapshot(uuid),catalog.admit_endpoint_observation(uuid,jsonb,timestamptz),
            catalog.pending_completion_notifications(text,integer),catalog.ack_completion_notification(uuid)
            TO idp_catalog_endpoint_verifier;
    """)


def downgrade():
    raise RuntimeError("Endpoint observations and notification history require a reviewed forward repair")
