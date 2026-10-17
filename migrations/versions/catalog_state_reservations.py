"""Append owner-only shared reservation journals without changing deletion history."""

from alembic import op

revision = "catalog_state_reservations"
down_revision = "catalog_delete_execution"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.state_reservation_journals (
            bucket text NOT NULL,
            state_key text NOT NULL,
            revision bigint NOT NULL CHECK(revision>0),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            operation_id uuid NOT NULL REFERENCES catalog.delete_executions(operation_id),
            action_id uuid NOT NULL REFERENCES catalog.delete_actions(id),
            journal jsonb NOT NULL CHECK(jsonb_typeof(journal)='object'),
            saved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(bucket,state_key,revision)
        );
        REVOKE ALL ON catalog.state_reservation_journals FROM PUBLIC;
        CREATE TRIGGER immutable_state_reservation_journal BEFORE UPDATE OR DELETE
            ON catalog.state_reservation_journals FOR EACH ROW
            EXECUTE FUNCTION catalog.guard_delete_history();
        CREATE TRIGGER immutable_state_reservation_truncate BEFORE TRUNCATE
            ON catalog.state_reservation_journals FOR EACH STATEMENT
            EXECUTE FUNCTION catalog.guard_delete_history();

        CREATE FUNCTION catalog.lock_state_reservation_context(p_binding jsonb,p_backend jsonb)
        RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE selected catalog.delete_executions; request catalog.operations;
            action catalog.delete_actions; account text; service uuid;
        BEGIN
            IF jsonb_typeof(p_binding) IS DISTINCT FROM 'object'
                OR jsonb_typeof(p_backend) IS DISTINCT FROM 'object'
                OR p_binding->>'evidence_mode' IS DISTINCT FROM 'aws'
                OR p_binding->>'step' IS DISTINCT FROM 'writers_fenced'
                THEN RAISE EXCEPTION 'STATE_RESERVATION_LIVE_ACTION_REQUIRED'; END IF;
            selected:=catalog.lock_current_deletion((p_binding->>'operation_id')::uuid);
            SELECT * INTO request FROM catalog.operations WHERE id=selected.operation_id;
            SELECT * INTO action FROM catalog.delete_actions
                WHERE id=(p_binding->>'action_id')::uuid AND operation_id=selected.operation_id;
            IF action.id IS NULL OR action.ordinal<>1 OR action.step<>'writers_fenced'
                OR request.state<>'running' OR request.workflow_run_id IS DISTINCT FROM action.run_id
                OR selected.plan->>'evidence_mode' IS DISTINCT FROM 'aws'
                OR p_binding IS DISTINCT FROM jsonb_build_object(
                    'operation_id',request.id,'service_id',request.service_id,'generation',request.generation,
                    'plan_sha256',selected.plan_sha256,'action_id',action.id,'step',action.step,
                    'workflow_id',request.workflow_id,'run_id',request.workflow_run_id,
                    'namespace',request.workflow_namespace,'evidence_mode','aws')
                THEN RAISE EXCEPTION 'STATE_RESERVATION_ACTION_CHANGED'; END IF;
            service:=request.service_id;
            account:=p_backend->'allowed_account_ids'->>0;
            IF account IS NULL OR account !~ '^[0-9]{12}$'
                OR p_backend->>'bucket' IS NULL OR p_backend->>'bucket' !~ '^idp-state-[a-z0-9]{12,40}$'
                OR p_backend IS DISTINCT FROM jsonb_build_object(
                    'bucket',p_backend->>'bucket','key','services/'||service::text||'/terraform.tfstate',
                    'region','us-east-1','encrypt',true,'use_lockfile',true,
                    'workspace_key_prefix','workspace-discovery/services/'||service::text,
                    'allowed_account_ids',jsonb_build_array(account))
                THEN RAISE EXCEPTION 'STATE_RESERVATION_BACKEND_CHANGED'; END IF;
            -- A hash collision only adds serialization; the unique index uses the complete physical key.
            PERFORM pg_advisory_xact_lock(hashtextextended(
                jsonb_build_array(p_backend->>'bucket',p_backend->>'key')::text,701284020));
        END $$;
        REVOKE ALL ON FUNCTION catalog.lock_state_reservation_context(jsonb,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.read_state_reservation(p_binding jsonb,p_backend jsonb)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE current catalog.state_reservation_journals;
        BEGIN
            PERFORM catalog.lock_state_reservation_context(p_binding,p_backend);
            SELECT * INTO current FROM catalog.state_reservation_journals
                WHERE bucket=p_backend->>'bucket' AND state_key=p_backend->>'key'
                ORDER BY revision DESC LIMIT 1;
            IF NOT FOUND THEN RETURN NULL; END IF;
            IF current.journal->'binding' IS DISTINCT FROM p_binding
                OR current.journal->'selected'->'backend' IS DISTINCT FROM p_backend
                THEN RAISE EXCEPTION 'STATE_RESERVATION_ALREADY_OWNED'; END IF;
            RETURN to_jsonb(current);
        END $$;
        REVOKE ALL ON FUNCTION catalog.read_state_reservation(jsonb,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.save_state_reservation(p_binding jsonb,p_backend jsonb,
            p_expected bigint,p_journal jsonb)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE current catalog.state_reservation_journals; saved catalog.state_reservation_journals;
            prior_status text; next_status text; first_record boolean;
        BEGIN
            PERFORM catalog.lock_state_reservation_context(p_binding,p_backend);
            IF p_expected IS NULL OR p_expected<0 OR p_expected>=9223372036854775807
                OR jsonb_typeof(p_journal) IS DISTINCT FROM 'object'
                OR p_journal-'schema'-'binding'-'selected'-'status'-'lock'-'lock_receipt'<>'{}'::jsonb
                OR p_journal->'schema' IS DISTINCT FROM '1'::jsonb
                OR p_journal->'binding' IS DISTINCT FROM p_binding
                OR p_journal->'selected'->'backend' IS DISTINCT FROM p_backend
                OR p_journal->'selected'->'service_id' IS DISTINCT FROM p_binding->'service_id'
                OR jsonb_typeof(p_journal->'selected') IS DISTINCT FROM 'object'
                OR jsonb_typeof(p_journal->'lock') IS DISTINCT FROM 'object'
                OR NOT(p_journal ?& ARRAY['schema','binding','selected','status','lock','lock_receipt'])
                THEN RAISE EXCEPTION 'INVALID_STATE_RESERVATION_JOURNAL'; END IF;
            next_status:=p_journal->>'status';
            IF next_status IS NULL OR next_status NOT IN ('prepared','intent','dispatched','held')
                OR (next_status='held' AND jsonb_typeof(p_journal->'lock_receipt') IS DISTINCT FROM 'object')
                OR (next_status<>'held' AND p_journal->'lock_receipt' IS DISTINCT FROM 'null'::jsonb)
                THEN RAISE EXCEPTION 'INVALID_STATE_RESERVATION_STATUS'; END IF;
            SELECT * INTO current FROM catalog.state_reservation_journals
                WHERE bucket=p_backend->>'bucket' AND state_key=p_backend->>'key'
                ORDER BY revision DESC LIMIT 1;
            first_record:=NOT FOUND;
            IF p_expected<>coalesce(current.revision,0)
                THEN RAISE EXCEPTION 'STATE_RESERVATION_REVISION_CONFLICT'; END IF;
            IF first_record THEN
                IF next_status<>'prepared' THEN RAISE EXCEPTION 'STATE_RESERVATION_PREPARED_REQUIRED'; END IF;
            ELSE
                IF (p_journal-'status'-'lock_receipt') IS DISTINCT FROM
                        (current.journal-'status'-'lock_receipt')
                    THEN RAISE EXCEPTION 'IMMUTABLE_STATE_RESERVATION_IDENTITY'; END IF;
                prior_status:=current.journal->>'status';
                IF NOT((prior_status='prepared' AND next_status='intent')
                    OR (prior_status='intent' AND next_status='dispatched')
                    OR (prior_status='dispatched' AND next_status='held')
                    OR (prior_status='held' AND next_status='held'
                        AND current.journal->'lock_receipt'=p_journal->'lock_receipt'))
                    THEN RAISE EXCEPTION 'STATE_RESERVATION_TRANSITION_REFUSED'; END IF;
            END IF;
            INSERT INTO catalog.state_reservation_journals(
                bucket,state_key,revision,service_id,operation_id,action_id,journal)
                VALUES(p_backend->>'bucket',p_backend->>'key',p_expected+1,
                    (p_binding->>'service_id')::uuid,(p_binding->>'operation_id')::uuid,
                    (p_binding->>'action_id')::uuid,p_journal) RETURNING * INTO saved;
            RETURN to_jsonb(saved);
        END $$;
        REVOKE ALL ON FUNCTION catalog.save_state_reservation(jsonb,jsonb,bigint,jsonb) FROM PUBLIC;
    """)


def downgrade():
    raise RuntimeError("Restore a reviewed backup; shared reservation history is never automatically removed")
