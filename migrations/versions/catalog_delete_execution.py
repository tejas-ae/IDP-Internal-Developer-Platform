"""Fence ordered service deletion behind a pinned plan and separately admitted absence proofs."""

from alembic import op

revision = "catalog_delete_execution"
down_revision = "catalog_release_execution"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE catalog.operations DROP CONSTRAINT operations_execution_step_check;
        ALTER TABLE catalog.operations ADD CONSTRAINT operations_execution_step_check CHECK (
            execution_step IN ('accepted','preparing','waiting_runner_approval','provisioning','reconciliation_required',
                'waiting_deployment','verifying_endpoint','complete',
                'deleting','waiting_deletion'));
        CREATE TABLE catalog.delete_executions (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL,
            previous_operation_id uuid NOT NULL REFERENCES catalog.operations(id),
            provisioning_operation_id uuid NOT NULL REFERENCES catalog.runner_selections(operation_id),
            plan jsonb NOT NULL,
            plan_sha256 text NOT NULL,
            workflow_namespace text NOT NULL,
            task_queue text NOT NULL,
            activated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(service_id,generation)
        );
        CREATE TABLE catalog.delete_actions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            operation_id uuid NOT NULL REFERENCES catalog.delete_executions(operation_id),
            ordinal integer NOT NULL CHECK(ordinal BETWEEN 1 AND 7),
            step text NOT NULL,
            run_id text NOT NULL,
            reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(operation_id,ordinal), UNIQUE(operation_id,step)
        );
        CREATE TABLE catalog.delete_observations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            action_id uuid NOT NULL REFERENCES catalog.delete_actions(id),
            proof_sha256 text NOT NULL,
            proof jsonb NOT NULL,
            observed_at timestamptz NOT NULL,
            admitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(action_id,proof_sha256)
        );
        CREATE TABLE catalog.delete_notifications (
            operation_id uuid PRIMARY KEY REFERENCES catalog.delete_executions(operation_id),
            observation_id uuid NOT NULL UNIQUE REFERENCES catalog.delete_observations(id),
            run_id text NOT NULL,
            acknowledged_at timestamptz
        );
        CREATE FUNCTION catalog.guard_delete_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'IMMUTABLE_DELETE_HISTORY'; END $$;
        REVOKE ALL ON FUNCTION catalog.guard_delete_history() FROM PUBLIC;
        CREATE TRIGGER immutable_delete_execution BEFORE UPDATE OR DELETE ON catalog.delete_executions
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_delete_history();
        CREATE TRIGGER immutable_delete_action BEFORE UPDATE OR DELETE ON catalog.delete_actions
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_delete_history();
        CREATE TRIGGER immutable_delete_observation BEFORE UPDATE OR DELETE ON catalog.delete_observations
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_delete_history();

        CREATE FUNCTION catalog.delete_step_checks(p_step text) RETURNS jsonb
        LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
            SELECT CASE p_step
                WHEN 'writers_fenced' THEN '["publication_runs_closed","publisher_access_fenced","no_unresolved_catalog_writers"]'::jsonb
                WHEN 'git_retired' THEN '["expected_ref_retired","git_history_retained"]'::jsonb
                WHEN 'application_removed' THEN '["application_absent","workload_absent","service_absent","binding_absent"]'::jsonb
                WHEN 'route_removed' THEN '["load_balancer_absent","target_group_absent","route_state_empty"]'::jsonb
                WHEN 'registry_removed' THEN '["repository_absent","service_state_empty","images_reconciled"]'::jsonb
                WHEN 'identities_removed' THEN '["publisher_absent","runner_absent","association_absent","runner_jobs_absent","admission_absent","identity_states_empty"]'::jsonb
                WHEN 'absence_verified' THEN '["fresh_full_inventory_matches","history_and_backups_retained","shared_environment_retained"]'::jsonb
            END;
        $$;
        REVOKE ALL ON FUNCTION catalog.delete_step_checks(text) FROM PUBLIC;

        CREATE FUNCTION catalog.activate_deletion(p_id uuid,p_plan jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; previous catalog.operations;
            delivery catalog.outbox; existing catalog.delete_executions; provision uuid;
            anchor catalog.application_selections; selected catalog.build_requests; branch text;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO existing FROM catalog.delete_executions WHERE operation_id=p_id;
            IF FOUND THEN
                IF p_plan IS DISTINCT FROM existing.plan THEN RAISE EXCEPTION 'IMMUTABLE_DELETE_PLAN'; END IF;
                RETURN to_jsonb(existing);
            END IF;
            SELECT * INTO delivery FROM catalog.outbox WHERE operation_id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.kind<>'delete' OR request.state<>'accepted'
                OR request.generation<>service.generation OR service.desired_state<>'absent'
                OR request.workflow_run_id IS NOT NULL OR request.request->>'kind' IS DISTINCT FROM 'delete'
                OR delivery.operation_id IS NULL OR delivery.workflow_type<>'AwsServiceDeleteWorkflowV1'
                OR delivery.dispatch_state<>'held' OR delivery.attempts<>0 OR delivery.delivered_at IS NOT NULL
                OR delivery.lease_token IS NOT NULL OR delivery.quarantined_at IS NOT NULL
                THEN RAISE EXCEPTION 'DELETE_NOT_ACTIVATABLE'; END IF;
            SELECT * INTO previous FROM catalog.operations
                WHERE service_id=service.id AND generation=request.generation-1;
            SELECT * INTO anchor FROM catalog.application_selections WHERE operation_id=previous.id;
            SELECT * INTO selected FROM catalog.build_requests WHERE operation_id=previous.id;
            SELECT g.branch INTO branch FROM catalog.git_publications g
                WHERE operation_id=previous.id AND state='published';
            IF previous.id IS NULL OR previous.kind NOT IN ('create','release') OR previous.state<>'succeeded'
                OR previous.workflow_run_id IS NULL OR previous.workflow_namespace IS NULL
                OR previous.result->>'status' IS DISTINCT FROM 'verified'
                OR previous.result->>'service_id' IS DISTINCT FROM service.id::text
                OR previous.result->>'generation' IS DISTINCT FROM previous.generation::text
                OR previous.result->>'application_write_id' IS NULL
                OR anchor.anchor_uid IS NULL OR selected.operation_id IS NULL OR branch IS NULL
                OR NOT EXISTS(SELECT 1 FROM catalog.endpoint_observations WHERE operation_id=previous.id
                    AND id::text=previous.result->>'deployment_observation_id')
                OR NOT EXISTS(SELECT 1 FROM catalog.endpoint_selections WHERE operation_id=previous.id AND profile='aws_http')
                THEN RAISE EXCEPTION 'VERIFIED_PREVIOUS_RELEASE_REQUIRED'; END IF;
            IF previous.kind='create' THEN provision:=previous.id;
            ELSE SELECT provisioning_operation_id INTO provision FROM catalog.release_executions WHERE operation_id=previous.id;
            END IF;
            IF provision IS NULL OR NOT EXISTS(SELECT 1 FROM catalog.runner_selections r
                JOIN catalog.operations o ON o.id=r.operation_id WHERE r.operation_id=provision
                AND r.service_id=service.id AND r.state='provisioned' AND r.job_uid IS NOT NULL
                AND o.kind='create' AND o.state='succeeded') THEN RAISE EXCEPTION 'PROVISIONED_SERVICE_REQUIRED'; END IF;
            IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE service_id=service.id AND state='writing')
                OR EXISTS(SELECT 1 FROM catalog.application_writes WHERE service_id=service.id AND state='writing')
                THEN RAISE EXCEPTION 'DEPLOYMENT_WRITER_UNRESOLVED'; END IF;
            IF jsonb_typeof(p_plan) IS DISTINCT FROM 'object'
                OR p_plan->'schema' IS DISTINCT FROM '1'::jsonb
                OR p_plan->>'service_id' IS DISTINCT FROM service.id::text
                OR p_plan->'generation' IS DISTINCT FROM to_jsonb(request.generation)
                OR p_plan->>'previous_operation_id' IS DISTINCT FROM previous.id::text
                OR p_plan->>'provisioning_operation_id' IS DISTINCT FROM provision::text
                OR p_plan->>'retention' IS DISTINCT FROM 'preserve-catalog-history-and-state'
                OR p_plan->>'evidence_mode' IS NULL OR p_plan->>'evidence_mode' NOT IN ('aws','synthetic')
                OR p_plan->'steps' IS DISTINCT FROM '["writers_fenced","git_retired","application_removed","route_removed","registry_removed","identities_removed","absence_verified"]'::jsonb
                OR jsonb_typeof(p_plan->'ownership') IS DISTINCT FROM 'object'
                OR p_plan->'ownership'->>'application_uid' IS DISTINCT FROM anchor.anchor_uid
                OR p_plan->'ownership'->>'endpoint' IS DISTINCT FROM previous.result->>'endpoint'
                OR p_plan->'ownership'->>'branch' IS DISTINCT FROM branch
                THEN RAISE EXCEPTION 'INVALID_DELETE_PLAN'; END IF;
            IF (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(p_plan) key)
                IS DISTINCT FROM ARRAY['evidence_mode','generation','ownership','previous_operation_id','provisioning_operation_id','retention','schema','service_id','steps']
                OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(p_plan->'ownership') key)
                IS DISTINCT FROM ARRAY['application_uid','binding_uid','branch','deployment_uid','endpoint','load_balancer_arn','publisher_role_id','repository_arn','repository_created_at','service_uid','target_group_arn']
                OR EXISTS(SELECT 1 FROM jsonb_each(p_plan->'ownership') WHERE jsonb_typeof(value)<>'string' OR length(value#>>'{}') NOT BETWEEN 1 AND 2048)
                THEN RAISE EXCEPTION 'INVALID_DELETE_OWNERSHIP'; END IF;
            IF p_plan->>'evidence_mode'='aws' AND (
                p_plan->'ownership'->>'repository_arn' !~ ('^arn:aws:ecr:[a-z0-9-]+:[0-9]{12}'||chr(58)||'repository/idp/services/'||service.id::text||'$')
                OR encode(sha256(convert_to(p_plan->'ownership'->>'publisher_role_id','UTF8')),'hex')
                    IS DISTINCT FROM selected.publisher_principal_sha256)
                THEN RAISE EXCEPTION 'DELETE_PHYSICAL_BINDING_REQUIRED'; END IF;
            INSERT INTO catalog.delete_executions(operation_id,service_id,generation,previous_operation_id,
                provisioning_operation_id,plan,plan_sha256,workflow_namespace,task_queue)
                VALUES(p_id,service.id,request.generation,previous.id,provision,p_plan,
                    encode(sha256(convert_to(p_plan::text,'UTF8')),'hex'),previous.workflow_namespace,
                    'delete-'||replace(service.id::text,'-','')) RETURNING * INTO existing;
            UPDATE catalog.outbox SET dispatch_state='ready',workflow_namespace=existing.workflow_namespace,
                task_queue=existing.task_queue WHERE operation_id=p_id;
            RETURN to_jsonb(existing);
        END $$;
        REVOKE ALL ON FUNCTION catalog.activate_deletion(uuid,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.lock_current_deletion(p_id uuid)
        RETURNS catalog.delete_executions LANGUAGE plpgsql SECURITY DEFINER
            SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; selected catalog.delete_executions;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO selected FROM catalog.delete_executions WHERE operation_id=p_id;
            IF request.id IS NULL OR request.kind<>'delete' OR request.state NOT IN ('accepted','running')
                OR service.generation<>request.generation OR service.desired_state<>'absent'
                OR selected.operation_id IS NULL OR NOT EXISTS(SELECT 1 FROM catalog.outbox WHERE operation_id=p_id
                    AND workflow_type='AwsServiceDeleteWorkflowV1' AND dispatch_state='ready'
                    AND workflow_namespace=selected.workflow_namespace AND task_queue=selected.task_queue)
                THEN RAISE EXCEPTION 'STALE_DELETE_OPERATION'; END IF;
            IF EXISTS(SELECT 1 FROM catalog.git_publications WHERE service_id=service.id AND state='writing')
                OR EXISTS(SELECT 1 FROM catalog.application_writes WHERE service_id=service.id AND state='writing')
                THEN RAISE EXCEPTION 'DEPLOYMENT_WRITER_UNRESOLVED'; END IF;
            RETURN selected;
        END $$;
        REVOKE ALL ON FUNCTION catalog.lock_current_deletion(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.reserve_delete_step(p_id uuid,p_step text,p_hash text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.delete_executions; request catalog.operations; action catalog.delete_actions; n integer;
        BEGIN
            selected:=catalog.lock_current_deletion(p_id);
            SELECT * INTO request FROM catalog.operations WHERE id=p_id;
            IF p_hash IS DISTINCT FROM selected.plan_sha256 OR request.workflow_run_id IS NULL
                OR request.state<>'running' THEN RAISE EXCEPTION 'DELETE_PLAN_OR_RUN_MISMATCH'; END IF;
            SELECT ordinal::integer INTO n FROM jsonb_array_elements_text(selected.plan->'steps') WITH ORDINALITY x(step,ordinal) WHERE step=p_step;
            IF n IS NULL THEN RAISE EXCEPTION 'INVALID_DELETE_STEP'; END IF;
            SELECT * INTO action FROM catalog.delete_actions WHERE operation_id=p_id AND ordinal=n;
            IF FOUND THEN RETURN to_jsonb(action); END IF;
            IF (SELECT count(*) FROM catalog.delete_actions a JOIN catalog.delete_observations v ON v.action_id=a.id
                WHERE a.operation_id=p_id AND a.ordinal<n)<>n-1 THEN RAISE EXCEPTION 'DELETE_STEP_NOT_READY'; END IF;
            INSERT INTO catalog.delete_actions(operation_id,ordinal,step,run_id)
                VALUES(p_id,n,p_step,request.workflow_run_id) RETURNING * INTO action;
            UPDATE catalog.operations SET execution_step='deleting' WHERE id=p_id;
            RETURN to_jsonb(action);
        END $$;
        REVOKE ALL ON FUNCTION catalog.reserve_delete_step(uuid,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.admit_delete_step(p_id uuid,p_action uuid,p_hash text,p_proof jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.delete_executions; request catalog.operations; action catalog.delete_actions;
            existing catalog.delete_observations; expected jsonb; observed timestamptz;
        BEGIN
            PERFORM 1 FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO selected FROM catalog.delete_executions WHERE operation_id=p_id;
            SELECT * INTO action FROM catalog.delete_actions WHERE id=p_action AND operation_id=p_id;
            IF p_hash IS DISTINCT FROM selected.plan_sha256 OR action.id IS NULL
                OR request.workflow_run_id IS DISTINCT FROM action.run_id
                THEN RAISE EXCEPTION 'DELETE_PLAN_OR_RUN_MISMATCH'; END IF;
            SELECT * INTO existing FROM catalog.delete_observations WHERE action_id=p_action
                AND proof_sha256=encode(sha256(convert_to(p_proof::text,'UTF8')),'hex');
            IF FOUND THEN
                IF p_proof IS DISTINCT FROM existing.proof THEN RAISE EXCEPTION 'IMMUTABLE_DELETE_PROOF'; END IF;
                RETURN to_jsonb(existing);
            END IF;
            IF action.ordinal<>7 AND EXISTS(SELECT 1 FROM catalog.delete_observations WHERE action_id=p_action)
                THEN RAISE EXCEPTION 'IMMUTABLE_DELETE_PROOF'; END IF;
            PERFORM catalog.lock_current_deletion(p_id);
            IF request.state<>'running' THEN RAISE EXCEPTION 'DELETE_PLAN_OR_RUN_MISMATCH'; END IF;
            expected:=catalog.delete_step_checks(action.step);
            IF jsonb_typeof(p_proof) IS DISTINCT FROM 'object'
                OR (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(p_proof) key)
                    IS DISTINCT FROM ARRAY['checks','evidence_mode','observed_at','snapshot_sha256']
                OR p_proof->>'evidence_mode' IS DISTINCT FROM selected.plan->>'evidence_mode'
                OR p_proof->>'snapshot_sha256' IS NULL OR p_proof->>'snapshot_sha256' !~ '^[a-f0-9]{64}$'
                OR jsonb_typeof(p_proof->'checks') IS DISTINCT FROM 'object'
                THEN RAISE EXCEPTION 'INVALID_DELETE_PROOF'; END IF;
            IF (SELECT array_agg(key ORDER BY key) FROM jsonb_object_keys(p_proof->'checks') key)
                IS DISTINCT FROM (SELECT array_agg(value ORDER BY value) FROM jsonb_array_elements_text(expected))
                OR EXISTS(SELECT 1 FROM jsonb_each(p_proof->'checks') WHERE value IS DISTINCT FROM 'true'::jsonb)
                THEN RAISE EXCEPTION 'DELETE_POSTCONDITION_NOT_PROVEN'; END IF;
            observed:=(p_proof->>'observed_at')::timestamptz;
            IF observed IS NULL OR observed>clock_timestamp()+interval '5 seconds'
                OR observed<action.reserved_at-interval '5 seconds' OR observed<clock_timestamp()-interval '60 seconds'
                THEN RAISE EXCEPTION 'STALE_DELETE_PROOF'; END IF;
            IF action.ordinal=7 AND EXISTS(SELECT 1 FROM catalog.delete_observations
                WHERE action_id=p_action AND observed_at>=observed) THEN RAISE EXCEPTION 'STALE_DELETE_PROOF'; END IF;
            INSERT INTO catalog.delete_observations(action_id,proof_sha256,proof,observed_at)
                VALUES(p_action,encode(sha256(convert_to(p_proof::text,'UTF8')),'hex'),p_proof,observed)
                RETURNING * INTO existing;
            IF action.ordinal=7 THEN
                INSERT INTO catalog.delete_notifications(operation_id,observation_id,run_id)
                    VALUES(p_id,existing.id,request.workflow_run_id)
                    ON CONFLICT(operation_id) DO UPDATE SET observation_id=excluded.observation_id,acknowledged_at=NULL;
            END IF;
            RETURN to_jsonb(existing);
        END $$;
        REVOKE ALL ON FUNCTION catalog.admit_delete_step(uuid,uuid,text,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.delete_worker_action(p_id uuid,p_generation bigint,p_workflow text,
            p_run text,p_namespace text,p_action text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.delete_executions; request catalog.operations;
            final catalog.delete_observations; answer jsonb;
        BEGIN
            PERFORM 1 FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO selected FROM catalog.delete_executions WHERE operation_id=p_id;
            IF selected.operation_id IS NULL OR request.kind IS DISTINCT FROM 'delete'
                OR p_action IS NULL OR p_action NOT IN ('begin','wait','complete')
                THEN RAISE EXCEPTION 'WRONG_DELETE_PROFILE'; END IF;
            IF p_generation IS DISTINCT FROM request.generation OR p_workflow IS DISTINCT FROM request.workflow_id
                OR p_namespace IS DISTINCT FROM selected.workflow_namespace OR p_run IS NULL OR length(p_run)=0
                THEN RAISE EXCEPTION 'STALE_DELETE_REFERENCE'; END IF;
            IF request.workflow_run_id IS NOT NULL AND ROW(request.workflow_run_id,request.workflow_namespace)
                IS DISTINCT FROM ROW(p_run,p_namespace) THEN RAISE EXCEPTION 'STALE_RUN'; END IF;
            IF request.state IN ('succeeded','failed','cancelled') THEN
                RETURN jsonb_build_object('state',request.state,'result',request.result);
            END IF;
            PERFORM catalog.lock_current_deletion(p_id);
            IF p_action='begin' THEN
                UPDATE catalog.operations SET state='running',workflow_run_id=p_run,workflow_namespace=p_namespace,
                    execution_step=CASE WHEN state='accepted' THEN 'deleting' ELSE execution_step END WHERE id=p_id;
            ELSIF request.workflow_run_id IS NULL THEN RAISE EXCEPTION 'UNBOUND_RUN';
            ELSIF p_action='wait' THEN
                UPDATE catalog.operations SET execution_step='waiting_deletion' WHERE id=p_id;
            ELSE
                SELECT v.* INTO final FROM catalog.delete_actions a JOIN catalog.delete_observations v ON v.action_id=a.id
                    WHERE a.operation_id=p_id AND a.ordinal=7 ORDER BY v.observed_at DESC,v.admitted_at DESC,v.id DESC LIMIT 1;
                IF final.id IS NULL OR final.observed_at<clock_timestamp()-interval '2 minutes'
                    OR (SELECT count(DISTINCT a.ordinal) FROM catalog.delete_actions a JOIN catalog.delete_observations v ON v.action_id=a.id
                        WHERE a.operation_id=p_id AND a.run_id=p_run)<>7
                    THEN RAISE EXCEPTION 'FRESH_DELETE_PROOF_REQUIRED'; END IF;
                answer:=jsonb_build_object('status','deleted','service_id',request.service_id,'generation',p_generation,
                    'evidence_mode',selected.plan->>'evidence_mode','plan_sha256',selected.plan_sha256,
                    'deletion_observation_id',final.id,'previous_operation_id',selected.previous_operation_id,
                    'provisioning_operation_id',selected.provisioning_operation_id,'verified_steps',7,
                    'retention',selected.plan->>'retention');
                UPDATE catalog.operations SET state='succeeded',execution_step='complete',finished_at=clock_timestamp(),
                    result=answer WHERE id=p_id;
                UPDATE catalog.services SET observed_health='absent',observed_at=final.observed_at WHERE id=request.service_id;
                RETURN jsonb_build_object('state','succeeded','result',answer);
            END IF;
            RETURN jsonb_build_object('state','running','plan_sha256',selected.plan_sha256);
        END $$;
        REVOKE ALL ON FUNCTION catalog.delete_worker_action(uuid,bigint,text,text,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.delete_notice_action(p_action text,p_namespace text,p_id uuid DEFAULT NULL)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        BEGIN
            IF p_namespace IS NULL OR p_namespace !~ '^[A-Za-z0-9._-]{1,128}$' THEN RAISE EXCEPTION 'INVALID_ROUTING'; END IF;
            IF p_action='pending' THEN
                RETURN coalesce((SELECT jsonb_agg(to_jsonb(x)) FROM (SELECT d.operation_id,n.observation_id,
                    d.generation,o.workflow_id,n.run_id,d.workflow_namespace AS namespace,o.state AS operation_state
                    FROM catalog.delete_notifications n JOIN catalog.delete_executions d ON d.operation_id=n.operation_id
                    JOIN catalog.operations o ON o.id=n.operation_id
                    WHERE n.acknowledged_at IS NULL AND d.workflow_namespace=p_namespace
                    ORDER BY d.activated_at,d.operation_id LIMIT 100) x),'[]'::jsonb);
            ELSIF p_action='ack' THEN
                UPDATE catalog.delete_notifications n SET acknowledged_at=clock_timestamp()
                    FROM catalog.delete_executions d WHERE n.observation_id=p_id AND d.operation_id=n.operation_id
                    AND d.workflow_namespace=p_namespace AND n.acknowledged_at IS NULL;
                RETURN jsonb_build_object('acknowledged',FOUND);
            END IF;
            RAISE EXCEPTION 'INVALID_ACTION';
        END $$;
        REVOKE ALL ON FUNCTION catalog.delete_notice_action(text,text,uuid) FROM PUBLIC;
        GRANT USAGE ON SCHEMA catalog TO idp_catalog_delete_worker,idp_catalog_delete_verifier;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_delete_worker,idp_catalog_delete_verifier;
        GRANT EXECUTE ON FUNCTION catalog.delete_worker_action(uuid,bigint,text,text,text,text) TO idp_catalog_delete_worker;
        GRANT EXECUTE ON FUNCTION catalog.admit_delete_step(uuid,uuid,text,jsonb),catalog.delete_notice_action(text,text,uuid)
            TO idp_catalog_delete_verifier;
    """)


def downgrade():
    raise RuntimeError("Deletion plans, tombstones and original histories require a reviewed forward repair")
