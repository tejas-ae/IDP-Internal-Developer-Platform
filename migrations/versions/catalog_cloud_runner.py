"""Route cloud requests separately and durably fence selected Job submissions."""

from alembic import op

revision = "catalog_cloud_runner"
down_revision = "catalog_workflows"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE catalog.operations DROP CONSTRAINT operations_execution_step_check;
        ALTER TABLE catalog.operations ADD CHECK (execution_step IN
            ('accepted','preparing','waiting_runner_approval','provisioning',
             'reconciliation_required','waiting_deployment','verifying_endpoint','complete'));

        CREATE TABLE catalog.runner_selections (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL,
            job jsonb NOT NULL,
            job_sha256 text NOT NULL CHECK (job_sha256 ~ '^[a-f0-9]{64}$'),
            approval_sha256 text NOT NULL CHECK (approval_sha256 ~ '^[a-f0-9]{64}$'),
            expires_at timestamptz NOT NULL,
            state text NOT NULL DEFAULT 'selected' CHECK
                (state IN ('selected','submission_pending','submitted','provisioned','reconciliation_required')),
            job_uid text,
            submitted_at timestamptz,
            observed_at timestamptz,
            UNIQUE (service_id, generation)
        );

        ALTER FUNCTION catalog.worker_action(uuid,bigint,text,text,text,text,jsonb)
            RENAME TO worker_action_impl;
        REVOKE ALL ON FUNCTION catalog.worker_action_impl(uuid,bigint,text,text,text,text,jsonb)
            FROM PUBLIC, idp_catalog_worker;

        CREATE FUNCTION catalog.worker_action(p_id uuid,p_generation bigint,p_workflow text,
            p_run text,p_namespace text,p_action text,p_result jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected_type text;
        BEGIN
            SELECT workflow_type INTO selected_type FROM catalog.outbox WHERE operation_id=p_id;
            IF (session_user='idp_catalog_worker' AND selected_type IS DISTINCT FROM 'ServiceRequestWorkflowV1')
                OR (session_user='idp_catalog_cloud_worker' AND selected_type IS DISTINCT FROM 'AwsServiceRequestWorkflowV1')
                THEN RAISE EXCEPTION 'WRONG_EXECUTION_PROFILE'; END IF;
            RETURN catalog.worker_action_impl(p_id,p_generation,p_workflow,p_run,p_namespace,p_action,p_result);
        END $$;
        REVOKE ALL ON FUNCTION catalog.worker_action(uuid,bigint,text,text,text,text,jsonb) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.worker_action(uuid,bigint,text,text,text,text,jsonb)
            TO idp_catalog_worker,idp_catalog_cloud_worker;
        GRANT USAGE ON SCHEMA catalog TO idp_catalog_cloud_worker;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_cloud_worker;

        CREATE FUNCTION catalog.route_cloud_request(p_id uuid,p_namespace text,p_queue text)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE request catalog.operations; delivery catalog.outbox;
        BEGIN
            PERFORM 1 FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id AND s.generation=o.generation AND s.desired_state='present' FOR UPDATE OF s;
            IF NOT FOUND THEN RAISE EXCEPTION 'STALE_OPERATION'; END IF;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            SELECT * INTO delivery FROM catalog.outbox WHERE operation_id=p_id FOR UPDATE;
            IF request.kind<>'create' OR request.state<>'accepted' OR request.workflow_run_id IS NOT NULL
                OR delivery.attempts<>0 OR delivery.delivered_at IS NOT NULL
                OR p_namespace !~ '^[A-Za-z0-9._-]{1,128}$' OR p_queue !~ '^[A-Za-z0-9._-]{1,128}$'
                THEN RAISE EXCEPTION 'CLOUD_ROUTE_ALREADY_BOUND'; END IF;
            UPDATE catalog.outbox SET workflow_type='AwsServiceRequestWorkflowV1',
                workflow_namespace=p_namespace,task_queue=p_queue WHERE operation_id=p_id;
        END $$;
        REVOKE ALL ON FUNCTION catalog.route_cloud_request(uuid,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.select_runner_job(p_id uuid,p_job jsonb,p_job_sha text,p_approval_sha text,p_expires timestamptz)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE request catalog.operations; service catalog.services; existing catalog.runner_selections;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF request.id IS NULL OR request.generation<>service.generation OR service.desired_state<>'present'
                OR request.state NOT IN ('accepted','running') OR request.kind<>'create'
                OR NOT EXISTS (SELECT 1 FROM catalog.outbox WHERE operation_id=p_id AND workflow_type='AwsServiceRequestWorkflowV1')
                THEN RAISE EXCEPTION 'STALE_OPERATION'; END IF;
            IF p_job->>'kind' IS DISTINCT FROM 'Job' OR p_job#>>'{metadata,namespace}' IS DISTINCT FROM
                ('idp-run-'||replace(service.id::text,'-','')) OR p_job#>>'{metadata,name}' IS DISTINCT FROM
                ('run-'||replace(p_id::text,'-','')) OR p_expires<=clock_timestamp()
                OR p_job_sha !~ '^[a-f0-9]{64}$' OR p_approval_sha !~ '^[a-f0-9]{64}$'
                THEN RAISE EXCEPTION 'INVALID_RUNNER_SELECTION'; END IF;
            SELECT * INTO existing FROM catalog.runner_selections WHERE operation_id=p_id FOR UPDATE;
            IF existing.operation_id IS NOT NULL THEN
                IF ROW(existing.job,existing.job_sha256,existing.approval_sha256,existing.expires_at)
                    IS DISTINCT FROM ROW(p_job,p_job_sha,p_approval_sha,p_expires)
                    THEN RAISE EXCEPTION 'IMMUTABLE_RUNNER_SELECTION'; END IF;
                RETURN;
            END IF;
            INSERT INTO catalog.runner_selections(operation_id,service_id,generation,job,job_sha256,approval_sha256,expires_at)
                VALUES(p_id,service.id,request.generation,p_job,p_job_sha,p_approval_sha,p_expires);
        END $$;
        REVOKE ALL ON FUNCTION catalog.select_runner_job(uuid,jsonb,text,text,timestamptz) FROM PUBLIC;

        CREATE FUNCTION catalog.cloud_runner_action(p_id uuid,p_generation bigint,p_workflow text,
            p_run text,p_namespace text,p_action text,p_result jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE guard jsonb; selected catalog.runner_selections; first_attempt boolean:=false;
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM catalog.outbox WHERE operation_id=p_id AND workflow_type='AwsServiceRequestWorkflowV1')
                THEN RAISE EXCEPTION 'WRONG_EXECUTION_PROFILE'; END IF;
            guard:=catalog.worker_action(p_id,p_generation,p_workflow,p_run,p_namespace,'prepare',NULL);
            IF guard->>'state' IS DISTINCT FROM 'prepared' THEN RAISE EXCEPTION 'CLOUD_OPERATION_ENDED'; END IF;
            SELECT * INTO selected FROM catalog.runner_selections WHERE operation_id=p_id FOR UPDATE;
            IF selected.operation_id IS NULL THEN
                UPDATE catalog.operations SET execution_step='waiting_runner_approval' WHERE id=p_id;
                RETURN jsonb_build_object('state','waiting_approval');
            END IF;
            IF p_action='start' AND selected.state='selected' THEN
                IF selected.expires_at<=clock_timestamp() THEN RAISE EXCEPTION 'RUNNER_APPROVAL_EXPIRED'; END IF;
                UPDATE catalog.runner_selections SET state='submission_pending',submitted_at=clock_timestamp()
                    WHERE operation_id=p_id RETURNING * INTO selected;
                UPDATE catalog.operations SET execution_step='provisioning' WHERE id=p_id;
                first_attempt:=true;
            ELSIF p_action='uid' THEN
                IF selected.state NOT IN ('submission_pending','submitted','provisioned') OR p_result->>'job_uid' IS NULL
                    OR (selected.job_uid IS NOT NULL AND selected.job_uid IS DISTINCT FROM p_result->>'job_uid')
                    THEN RAISE EXCEPTION 'RUNNER_UID_CONFLICT'; END IF;
                IF selected.state<>'provisioned' THEN
                    UPDATE catalog.runner_selections SET job_uid=p_result->>'job_uid',state='submitted'
                        WHERE operation_id=p_id RETURNING * INTO selected;
                END IF;
            ELSIF p_action='complete' THEN
                IF selected.job_uid IS NULL OR selected.job_uid IS DISTINCT FROM p_result->>'job_uid'
                    OR selected.state NOT IN ('submitted','provisioned') THEN RAISE EXCEPTION 'RUNNER_UID_CONFLICT'; END IF;
                UPDATE catalog.runner_selections SET state='provisioned',observed_at=clock_timestamp()
                    WHERE operation_id=p_id RETURNING * INTO selected;
                UPDATE catalog.operations SET execution_step='waiting_deployment' WHERE id=p_id;
            ELSIF p_action='reconcile' THEN
                UPDATE catalog.runner_selections SET state='reconciliation_required' WHERE operation_id=p_id
                    RETURNING * INTO selected;
                UPDATE catalog.operations SET execution_step='reconciliation_required' WHERE id=p_id;
            ELSIF p_action NOT IN ('snapshot','fence','start') THEN RAISE EXCEPTION 'INVALID_ACTION';
            END IF;
            RETURN jsonb_build_object('state',selected.state,'job',selected.job,'job_sha256',selected.job_sha256,
                'approval_sha256',selected.approval_sha256,'job_uid',selected.job_uid,'service_id',selected.service_id,
                'generation',selected.generation,'first_attempt',first_attempt);
        END $$;
        REVOKE ALL ON FUNCTION catalog.cloud_runner_action(uuid,bigint,text,text,text,text,jsonb) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.cloud_runner_action(uuid,bigint,text,text,text,text,jsonb)
            TO idp_catalog_cloud_worker;
    """)


def downgrade():
    raise RuntimeError("Cloud approval and submission history require a reviewed forward repair")
