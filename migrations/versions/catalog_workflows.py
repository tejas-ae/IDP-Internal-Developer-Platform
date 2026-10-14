"""Bind workflow runs, fence worker actions, and lease committed handoffs."""

from alembic import op

revision = "catalog_workflows"
down_revision = "catalog_api_permissions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE catalog.operations
            ADD COLUMN execution_step text NOT NULL DEFAULT 'accepted'
                CHECK (execution_step IN ('accepted', 'preparing', 'waiting_deployment', 'verifying_endpoint', 'complete')),
            ADD COLUMN workflow_run_id text,
            ADD COLUMN workflow_namespace text,
            ADD CHECK ((workflow_run_id IS NULL) = (workflow_namespace IS NULL));
        ALTER TABLE catalog.outbox
            ADD COLUMN lease_token uuid,
            ADD COLUMN lease_expires_at timestamptz,
            ADD COLUMN retry_after timestamptz NOT NULL DEFAULT now(),
            ADD COLUMN last_error_code text,
            ADD COLUMN quarantined_at timestamptz,
            ADD COLUMN workflow_namespace text,
            ADD COLUMN task_queue text,
            ADD COLUMN workflow_type text NOT NULL DEFAULT 'ServiceRequestWorkflowV1';
        CREATE TABLE catalog.prepared_requests (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            service_id uuid NOT NULL,
            generation bigint NOT NULL,
            request_hash text NOT NULL,
            request jsonb NOT NULL,
            prepared_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE TABLE catalog.deployment_targets (
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL CHECK (generation > 0),
            endpoint text NOT NULL,
            PRIMARY KEY (service_id, generation)
        );
        CREATE INDEX pending_delivery ON catalog.outbox (retry_after, created_at)
            WHERE delivered_at IS NULL AND quarantined_at IS NULL;

        CREATE FUNCTION catalog.guard_operation_history() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, catalog AS $$
        BEGIN
            IF ROW(NEW.id, NEW.service_id, NEW.team_id, NEW.issuer, NEW.subject,
                   NEW.idempotency_key, NEW.request_hash, NEW.request, NEW.kind,
                   NEW.generation, NEW.workflow_id, NEW.accepted_at)
               IS DISTINCT FROM ROW(OLD.id, OLD.service_id, OLD.team_id, OLD.issuer, OLD.subject,
                   OLD.idempotency_key, OLD.request_hash, OLD.request, OLD.kind,
                   OLD.generation, OLD.workflow_id, OLD.accepted_at) THEN
                RAISE EXCEPTION 'IMMUTABLE_OPERATION';
            END IF;
            IF OLD.workflow_run_id IS NOT NULL AND
               ROW(NEW.workflow_run_id, NEW.workflow_namespace) IS DISTINCT FROM
               ROW(OLD.workflow_run_id, OLD.workflow_namespace) THEN
                RAISE EXCEPTION 'STALE_RUN';
            END IF;
            IF OLD.state IN ('succeeded', 'failed', 'cancelled') AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'IMMUTABLE_RESULT';
            END IF;
            IF OLD.state = 'accepted' AND NEW.state NOT IN ('accepted', 'running', 'failed', 'cancelled') THEN
                RAISE EXCEPTION 'INVALID_TRANSITION';
            END IF;
            IF OLD.state = 'running' AND NEW.state NOT IN ('running', 'succeeded', 'failed', 'cancelled') THEN
                RAISE EXCEPTION 'INVALID_TRANSITION';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER guard_operation_history BEFORE UPDATE ON catalog.operations
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_operation_history();

        CREATE FUNCTION catalog.claim_delivery(p_token uuid, p_namespace text, p_queue text, p_seconds integer)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, catalog AS $$
        DECLARE selected uuid; answer jsonb;
        BEGIN
            IF p_token IS NULL OR p_seconds IS NULL OR p_seconds NOT BETWEEN 1 AND 60
               OR p_namespace IS NULL OR p_namespace !~ '^[A-Za-z0-9._-]{1,128}$'
               OR p_queue IS NULL OR p_queue !~ '^[A-Za-z0-9._-]{1,128}$' THEN
                RAISE EXCEPTION 'INVALID_ROUTING'; END IF;
            SELECT operation_id INTO selected FROM catalog.outbox
            WHERE delivered_at IS NULL AND quarantined_at IS NULL AND retry_after <= now()
                AND (lease_expires_at IS NULL OR lease_expires_at <= now())
                AND (workflow_namespace IS NULL OR workflow_namespace = p_namespace)
                AND (task_queue IS NULL OR task_queue = p_queue)
            ORDER BY created_at, operation_id FOR UPDATE SKIP LOCKED LIMIT 1;
            IF selected IS NULL THEN RETURN NULL; END IF;
            UPDATE catalog.outbox SET lease_token = p_token,
                lease_expires_at = clock_timestamp() + make_interval(secs => p_seconds),
                attempts = attempts + 1,
                workflow_namespace = coalesce(workflow_namespace, p_namespace),
                task_queue = coalesce(task_queue, p_queue)
            WHERE operation_id = selected;
            SELECT jsonb_build_object(
                'operation_id', o.id, 'service_id', o.service_id, 'generation', o.generation,
                'workflow_id', o.workflow_id, 'workflow_run_id', o.workflow_run_id,
                'workflow_namespace', b.workflow_namespace, 'task_queue', b.task_queue,
                'workflow_type', b.workflow_type, 'state', o.state,
                'service_generation', s.generation, 'desired_state', s.desired_state,
                'lease_token', b.lease_token, 'attempts', b.attempts
            ) INTO answer FROM catalog.operations o JOIN catalog.services s ON s.id = o.service_id
                JOIN catalog.outbox b ON b.operation_id = o.id WHERE o.id = selected;
            RETURN answer;
        END $$;

        CREATE FUNCTION catalog.ack_delivery(p_id uuid, p_token uuid, p_run text, p_namespace text)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, catalog AS $$
        DECLARE current_operation catalog.operations; delivery catalog.outbox;
        BEGIN
            SELECT * INTO delivery FROM catalog.outbox WHERE operation_id = p_id FOR UPDATE;
            IF p_token IS NULL OR delivery.lease_token IS DISTINCT FROM p_token OR delivery.delivered_at IS NOT NULL THEN
                RETURN false;
            END IF;
            SELECT * INTO current_operation FROM catalog.operations WHERE id = p_id FOR UPDATE;
            IF p_namespace IS NULL OR p_run IS NULL OR delivery.workflow_namespace IS DISTINCT FROM p_namespace OR length(p_run) = 0 OR
               (current_operation.workflow_run_id IS NOT NULL AND
                ROW(current_operation.workflow_run_id, current_operation.workflow_namespace)
                IS DISTINCT FROM ROW(p_run, p_namespace)) THEN RAISE EXCEPTION 'STALE_RUN'; END IF;
            UPDATE catalog.operations SET workflow_run_id = p_run, workflow_namespace = p_namespace
                WHERE id = p_id;
            UPDATE catalog.outbox SET delivered_at = clock_timestamp(), lease_token = NULL,
                lease_expires_at = NULL, last_error_code = NULL WHERE operation_id = p_id;
            RETURN true;
        END $$;

        CREATE FUNCTION catalog.fail_delivery(p_id uuid, p_token uuid, p_code text, p_permanent boolean)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, catalog AS $$
        BEGIN
            IF p_code IS NULL OR p_code !~ '^[A-Z_]{1,64}$' THEN RAISE EXCEPTION 'INVALID_ERROR_CODE'; END IF;
            UPDATE catalog.outbox SET lease_token = NULL, lease_expires_at = NULL, last_error_code = p_code,
                retry_after = clock_timestamp() + make_interval(secs => least(30, power(2, least(attempts, 4)))::integer),
                quarantined_at = CASE WHEN p_permanent THEN clock_timestamp() ELSE NULL END
            WHERE operation_id = p_id AND lease_token = p_token AND delivered_at IS NULL;
            RETURN FOUND;
        END $$;

        CREATE FUNCTION catalog.worker_action(p_id uuid, p_generation bigint, p_workflow text,
            p_run text, p_namespace text, p_action text, p_result jsonb)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, catalog AS $$
        DECLARE operation catalog.operations; service catalog.services; target text;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id = s.id
                WHERE o.id = p_id FOR UPDATE OF s;
            SELECT * INTO operation FROM catalog.operations WHERE id = p_id FOR UPDATE;
            IF operation.id IS NULL THEN RAISE EXCEPTION 'UNKNOWN_OPERATION'; END IF;
            IF p_generation IS NULL OR p_workflow IS NULL OR p_run IS NULL OR p_namespace IS NULL
               OR operation.generation <> p_generation OR operation.workflow_id <> p_workflow
               OR length(p_run) = 0 OR length(p_namespace) = 0 THEN RAISE EXCEPTION 'STALE_OPERATION'; END IF;
            IF operation.workflow_run_id IS NOT NULL AND
               ROW(operation.workflow_run_id, operation.workflow_namespace) IS DISTINCT FROM ROW(p_run, p_namespace)
               THEN RAISE EXCEPTION 'STALE_RUN'; END IF;
            IF p_action <> 'begin' AND operation.workflow_run_id IS NULL THEN RAISE EXCEPTION 'UNBOUND_RUN'; END IF;
            IF operation.state IN ('succeeded', 'failed', 'cancelled') THEN
                RETURN jsonb_build_object('state', operation.state, 'result', operation.result);
            END IF;
            IF p_action = 'fail' THEN
                IF p_result IS NULL OR p_result->>'error_code' IS NULL OR
                   p_result->>'error_code' !~ '^[A-Z_]{1,64}$' THEN RAISE EXCEPTION 'INVALID_ERROR_CODE'; END IF;
                UPDATE catalog.operations SET state = 'failed', execution_step = 'complete',
                    finished_at = clock_timestamp(), result = p_result WHERE id = p_id;
                RETURN jsonb_build_object('state', 'failed', 'result', p_result);
            END IF;
            IF service.generation <> p_generation OR service.desired_state <> 'present' THEN
                RAISE EXCEPTION 'STALE_OPERATION';
            END IF;
            IF p_action = 'begin' THEN
                UPDATE catalog.operations SET state = 'running', execution_step =
                    CASE WHEN state = 'accepted' THEN 'preparing' ELSE execution_step END,
                    workflow_run_id = p_run, workflow_namespace = p_namespace WHERE id = p_id;
                RETURN jsonb_build_object('state', 'running');
            ELSIF p_action = 'prepare' THEN
                INSERT INTO catalog.prepared_requests (operation_id, service_id, generation, request_hash, request)
                    VALUES (p_id, service.id, p_generation, operation.request_hash, operation.request)
                    ON CONFLICT (operation_id) DO NOTHING;
                IF EXISTS (SELECT 1 FROM catalog.prepared_requests WHERE operation_id = p_id AND
                    ROW(service_id, generation, request_hash, request) IS DISTINCT FROM
                    ROW(service.id, p_generation, operation.request_hash, operation.request)) THEN
                    RAISE EXCEPTION 'PREPARATION_CONFLICT'; END IF;
                RETURN jsonb_build_object('state', 'prepared', 'receipt_id', p_id);
            ELSIF p_action = 'wait' THEN
                UPDATE catalog.operations SET execution_step = 'waiting_deployment'
                    WHERE id = p_id AND execution_step = 'preparing';
                RETURN jsonb_build_object('state', 'running');
            ELSIF p_action = 'target' THEN
                SELECT endpoint INTO target FROM catalog.deployment_targets
                    WHERE service_id = service.id AND generation = p_generation;
                UPDATE catalog.operations SET execution_step = 'verifying_endpoint' WHERE id = p_id;
                RETURN jsonb_build_object('state', 'running', 'endpoint', target, 'service_id', service.id);
            ELSIF p_action = 'complete' THEN
                SELECT endpoint INTO target FROM catalog.deployment_targets
                    WHERE service_id = service.id AND generation = p_generation;
                IF target IS NULL OR p_result->>'endpoint' IS DISTINCT FROM target
                    OR p_result->>'status' IS DISTINCT FROM 'verified'
                    OR p_result->>'service_id' IS DISTINCT FROM service.id::text
                    OR p_result->>'generation' IS DISTINCT FROM p_generation::text THEN
                    RAISE EXCEPTION 'INVALID_OBSERVATION';
                END IF;
                UPDATE catalog.operations SET state = 'succeeded', execution_step = 'complete',
                    finished_at = clock_timestamp(), result = p_result WHERE id = p_id;
                UPDATE catalog.services SET observed_health = 'healthy', observed_at = clock_timestamp()
                    WHERE id = service.id;
                RETURN jsonb_build_object('state', 'succeeded', 'result', p_result);
            END IF;
            RAISE EXCEPTION 'INVALID_ACTION';
        END $$;

        REVOKE ALL ON FUNCTION catalog.guard_operation_history() FROM PUBLIC;
        REVOKE ALL ON FUNCTION catalog.claim_delivery(uuid, text, text, integer) FROM PUBLIC;
        REVOKE ALL ON FUNCTION catalog.ack_delivery(uuid, uuid, text, text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION catalog.fail_delivery(uuid, uuid, text, boolean) FROM PUBLIC;
        REVOKE ALL ON FUNCTION catalog.worker_action(uuid, bigint, text, text, text, text, jsonb) FROM PUBLIC;
        GRANT USAGE ON SCHEMA catalog TO idp_catalog_dispatcher, idp_catalog_worker;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_dispatcher, idp_catalog_worker;
        GRANT EXECUTE ON FUNCTION catalog.claim_delivery(uuid, text, text, integer),
            catalog.ack_delivery(uuid, uuid, text, text), catalog.fail_delivery(uuid, uuid, text, boolean)
            TO idp_catalog_dispatcher;
        GRANT EXECUTE ON FUNCTION catalog.worker_action(uuid, bigint, text, text, text, text, jsonb)
            TO idp_catalog_worker;
        GRANT SELECT (operation_id, delivered_at, attempts, last_error_code, quarantined_at)
            ON catalog.outbox TO idp_catalog_api;
    """)


def downgrade():
    raise RuntimeError("Workflow history and run bindings require a reviewed forward repair")
