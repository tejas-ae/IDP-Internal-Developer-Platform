"""Accept later service intent atomically while keeping execution explicitly held."""

from alembic import op

revision = "catalog_lifecycle_requests"
down_revision = "catalog_endpoint_proof"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE catalog.outbox ADD COLUMN dispatch_state text NOT NULL DEFAULT 'ready'
            CHECK (dispatch_state IN ('ready','held'));
        GRANT SELECT (dispatch_state) ON catalog.outbox TO idp_catalog_api;

        CREATE FUNCTION catalog.accept_service_change(p_issuer text,p_subject text,p_service uuid,
            p_key text,p_kind text,p_generation bigint,p_source text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE membership record; service catalog.services; previous catalog.operations;
            current_operation catalog.operations; accepted catalog.operations;
            payload jsonb; fingerprint text; new_id uuid:=gen_random_uuid();
        BEGIN
            IF p_kind IS NULL OR p_kind NOT IN ('release','delete') OR p_generation IS NULL
                OR p_generation<1 OR p_generation>=9223372036854775807
                OR p_key IS NULL OR length(p_key) NOT BETWEEN 8 AND 128 OR p_key !~ '^[A-Za-z0-9._:-]+$'
                OR (p_kind='release' AND (p_source IS NULL OR p_source !~ '^[a-f0-9]{40}$'))
                OR (p_kind='delete' AND p_source IS NOT NULL)
                THEN RAISE EXCEPTION 'INVALID_SERVICE_CHANGE'; END IF;

            SELECT s.team_id,m.role INTO membership FROM catalog.services s
                JOIN catalog.memberships m ON m.team_id=s.team_id
                WHERE s.id=p_service AND m.issuer=p_issuer AND m.subject=p_subject FOR SHARE OF m;
            IF NOT FOUND THEN RAISE EXCEPTION 'SERVICE_NOT_FOUND'; END IF;
            IF membership.role<>'writer' THEN RAISE EXCEPTION 'TEAM_WRITE_REQUIRED'; END IF;
            -- Match create's key lock before taking the service lock, including cross-action retries.
            PERFORM pg_advisory_xact_lock(hashtextextended(
                jsonb_build_array(membership.team_id,p_issuer,p_subject,p_key)::text,0));
            payload:=jsonb_build_object('kind',p_kind,'service_id',p_service,
                'expected_generation',p_generation,'source_commit',p_source);
            fingerprint:=encode(sha256(convert_to(payload::text,'UTF8')),'hex');
            SELECT * INTO previous FROM catalog.operations WHERE team_id=membership.team_id
                AND issuer=p_issuer AND subject=p_subject AND idempotency_key=p_key;
            IF FOUND THEN
                IF previous.request_hash<>fingerprint THEN RAISE EXCEPTION 'REQUEST_KEY_CONFLICT'; END IF;
                RETURN jsonb_build_object('operation_id',previous.id,'service_id',previous.service_id,
                    'kind',previous.kind,'generation',previous.generation,'state',previous.state,
                    'accepted_at',previous.accepted_at,'replayed',true,'dispatch_state',
                    (SELECT dispatch_state FROM catalog.outbox WHERE operation_id=previous.id));
            END IF;

            SELECT * INTO service FROM catalog.services WHERE id=p_service FOR UPDATE;
            IF service.generation<>p_generation THEN RAISE EXCEPTION 'SERVICE_GENERATION_CONFLICT'; END IF;
            IF service.desired_state<>'present' THEN RAISE EXCEPTION 'SERVICE_ALREADY_ABSENT'; END IF;
            SELECT * INTO current_operation FROM catalog.operations
                WHERE service_id=p_service AND generation=service.generation FOR UPDATE;
            IF current_operation.id IS NULL OR current_operation.state<>'succeeded'
                OR current_operation.kind NOT IN ('create','release')
                THEN RAISE EXCEPTION 'SERVICE_CHANGE_NOT_READY'; END IF;
            IF NOT EXISTS(SELECT 1 FROM catalog.outbox WHERE operation_id=current_operation.id
                AND workflow_type IN ('AwsServiceRequestWorkflowV1','AwsServiceReleaseWorkflowV1'))
                THEN RAISE EXCEPTION 'SERVICE_CHANGE_PROFILE_UNSUPPORTED'; END IF;

            -- Existing unresolved Git/Application writer triggers remain authoritative here.
            UPDATE catalog.services SET generation=generation+1,
                desired_state=CASE WHEN p_kind='delete' THEN 'absent' ELSE 'present' END,
                observed_health='unknown',observed_at=NULL WHERE id=p_service;
            INSERT INTO catalog.operations(id,service_id,team_id,issuer,subject,idempotency_key,
                request_hash,request,kind,generation,workflow_id)
                VALUES(new_id,p_service,service.team_id,p_issuer,p_subject,p_key,fingerprint,payload,
                    p_kind,service.generation+1,'service-'||p_service||'-generation-'||(service.generation+1))
                RETURNING * INTO accepted;
            INSERT INTO catalog.outbox(operation_id,workflow_type,dispatch_state)
                VALUES(new_id,CASE WHEN p_kind='release' THEN 'AwsServiceReleaseWorkflowV1'
                    ELSE 'AwsServiceDeleteWorkflowV1' END,'held');
            RETURN jsonb_build_object('operation_id',accepted.id,'service_id',accepted.service_id,
                'kind',accepted.kind,'generation',accepted.generation,'state',accepted.state,
                'accepted_at',accepted.accepted_at,'replayed',false,'dispatch_state','held');
        END $$;
        REVOKE ALL ON FUNCTION catalog.accept_service_change(text,text,uuid,text,text,bigint,text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.accept_service_change(text,text,uuid,text,text,bigint,text)
            TO idp_catalog_api;

        CREATE OR REPLACE FUNCTION catalog.claim_delivery(p_token uuid,p_namespace text,p_queue text,p_seconds integer)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected uuid; answer jsonb;
        BEGIN
            IF p_token IS NULL OR p_seconds IS NULL OR p_seconds NOT BETWEEN 1 AND 60
               OR p_namespace IS NULL OR p_namespace !~ '^[A-Za-z0-9._-]{1,128}$'
               OR p_queue IS NULL OR p_queue !~ '^[A-Za-z0-9._-]{1,128}$' THEN
                RAISE EXCEPTION 'INVALID_ROUTING'; END IF;
            SELECT operation_id INTO selected FROM catalog.outbox
            WHERE dispatch_state='ready' AND delivered_at IS NULL AND quarantined_at IS NULL AND retry_after<=now()
                AND (lease_expires_at IS NULL OR lease_expires_at<=now())
                AND (workflow_namespace IS NULL OR workflow_namespace=p_namespace)
                AND (task_queue IS NULL OR task_queue=p_queue)
            ORDER BY created_at,operation_id FOR UPDATE SKIP LOCKED LIMIT 1;
            IF selected IS NULL THEN RETURN NULL; END IF;
            UPDATE catalog.outbox SET lease_token=p_token,
                lease_expires_at=clock_timestamp()+make_interval(secs=>p_seconds),attempts=attempts+1,
                workflow_namespace=coalesce(workflow_namespace,p_namespace),task_queue=coalesce(task_queue,p_queue)
                WHERE operation_id=selected;
            SELECT jsonb_build_object(
                'operation_id',o.id,'service_id',o.service_id,'generation',o.generation,
                'workflow_id',o.workflow_id,'workflow_run_id',o.workflow_run_id,
                'workflow_namespace',b.workflow_namespace,'task_queue',b.task_queue,
                'workflow_type',b.workflow_type,'state',o.state,
                'service_generation',s.generation,'desired_state',s.desired_state,
                'lease_token',b.lease_token,'attempts',b.attempts
            ) INTO answer FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id
                JOIN catalog.outbox b ON b.operation_id=o.id WHERE o.id=selected;
            RETURN answer;
        END $$;
    """)


def downgrade():
    raise RuntimeError("Lifecycle intent and prior results require a reviewed forward repair")
