"""Let one removal run take over the reserved Terraform lock; keep all earlier history."""

from alembic import op

revision = "catalog_state_handoffs"
down_revision = "catalog_operator_launches"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION catalog.claim_state_handoff(p_binding jsonb,p_backend jsonb,p_removal uuid)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE current catalog.state_reservation_journals; saved catalog.state_reservation_journals;
        BEGIN
            IF p_removal IS NULL THEN RAISE EXCEPTION 'STATE_HANDOFF_REMOVAL_REQUIRED'; END IF;
            PERFORM catalog.lock_state_reservation_context(p_binding,p_backend);
            SELECT * INTO current FROM catalog.state_reservation_journals
                WHERE bucket=p_backend->>'bucket' AND state_key=p_backend->>'key'
                ORDER BY revision DESC LIMIT 1;
            IF NOT FOUND OR current.journal->'binding' IS DISTINCT FROM p_binding
                OR current.journal->'selected'->'backend' IS DISTINCT FROM p_backend
                OR current.journal->>'status' NOT IN ('held','claimed')
                THEN RAISE EXCEPTION 'STATE_HANDOFF_LOCK_NOT_HELD'; END IF;
            IF current.journal->>'status'='claimed' THEN
                IF current.journal->>'removal_id' IS DISTINCT FROM p_removal::text
                    THEN RAISE EXCEPTION 'STATE_HANDOFF_ALREADY_CLAIMED'; END IF;
                RETURN to_jsonb(current);
            END IF;
            IF NOT EXISTS(SELECT 1 FROM catalog.delete_observations WHERE action_id=current.action_id)
                THEN RAISE EXCEPTION 'STATE_HANDOFF_WRITERS_NOT_BLOCKED'; END IF;
            -- No transition leaves 'claimed', so this stays the last entry of the lock journal.
            INSERT INTO catalog.state_reservation_journals(
                bucket,state_key,revision,service_id,operation_id,action_id,journal)
                VALUES(current.bucket,current.state_key,current.revision+1,current.service_id,
                    current.operation_id,current.action_id,
                    current.journal||jsonb_build_object('status','claimed','removal_id',p_removal))
                RETURNING * INTO saved;
            RETURN to_jsonb(saved);
        END $$;
        REVOKE ALL ON FUNCTION catalog.claim_state_handoff(jsonb,jsonb,uuid) FROM PUBLIC;

        CREATE OR REPLACE FUNCTION catalog.save_operator_launch(p_expected bigint,p_journal jsonb)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE current catalog.operator_launch_journals; saved catalog.operator_launch_journals;
            claim catalog.state_reservation_journals; v_step text; removal text:=p_journal->>'removal_id';
            v_bucket text:=p_journal->'backend'->>'bucket'; v_key text; status text:=p_journal->>'status';
            profile text:=p_journal->'binding'->>'profile';
        BEGIN
            IF current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'OPERATOR_ADMISSION_READ_COMMITTED_REQUIRED'; END IF;
            v_key:=catalog.operator_launch_key(p_journal->'backend',p_journal->'binding');
            IF jsonb_typeof(p_journal) IS DISTINCT FROM 'object'
                OR p_journal-'schema'-'backend'-'binding'-'attempt'-'command_sha256'-'status'-'pid'-'returncode'
                    -'removal_id'<>'{}'
                OR NOT(p_journal ?& ARRAY['schema','backend','binding','attempt','command_sha256','status','pid','returncode'])
                OR p_journal->'schema' IS DISTINCT FROM '1'::jsonb
                OR p_journal->>'attempt' IS NULL OR p_journal->>'attempt' !~ '^[A-Za-z0-9._-]{1,128}$'
                OR p_journal->>'command_sha256' IS NULL OR p_journal->>'command_sha256' !~ '^[0-9a-f]{64}$'
                OR (p_journal ? 'removal_id' AND removal IS NULL)
                OR status IS NULL OR status NOT IN ('starting','running','completed','failed','abandoned')
                OR (status='abandoned' AND removal IS NULL)
                THEN RAISE EXCEPTION 'INVALID_OPERATOR_LAUNCH'; END IF;
            IF removal IS NOT NULL THEN
                -- The claim is final, so it cannot change after this read.
                SELECT * INTO claim FROM catalog.state_reservation_journals r
                    WHERE r.bucket=v_bucket AND r.state_key=v_key ORDER BY r.revision DESC LIMIT 1;
                IF claim.journal->>'status' IS DISTINCT FROM 'claimed'
                    OR claim.journal->>'removal_id' IS DISTINCT FROM removal
                    OR claim.journal->'selected'->'backend'->'allowed_account_ids'
                        IS DISTINCT FROM p_journal->'backend'->'allowed_account_ids'
                    THEN RAISE EXCEPTION 'OPERATOR_REMOVAL_NOT_CLAIMED'; END IF;
                IF status='starting' THEN
                    -- Lock the request before the state key, in the same order as the lock journal.
                    PERFORM catalog.lock_current_deletion(claim.operation_id);
                    SELECT a.step INTO v_step FROM catalog.delete_actions a
                        WHERE a.operation_id=claim.operation_id AND NOT EXISTS(
                            SELECT 1 FROM catalog.delete_observations v WHERE v.action_id=a.id)
                        ORDER BY a.ordinal LIMIT 1;
                    IF p_journal->'binding'->>'mode'<>'delete' OR NOT coalesce(CASE v_step
                        WHEN 'route_removed' THEN profile='routing'
                        WHEN 'registry_removed' THEN profile='service'
                        WHEN 'identities_removed' THEN profile IN ('publisher','identity') END,false)
                        THEN RAISE EXCEPTION 'OPERATOR_REMOVAL_STEP_MISMATCH'; END IF;
                END IF;
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array(v_bucket,v_key)::text,701284020));
            IF removal IS NULL AND EXISTS(SELECT 1 FROM catalog.state_reservation_journals r
                WHERE r.bucket=v_bucket AND r.state_key=v_key)
                THEN RAISE EXCEPTION 'OPERATOR_STATE_RESERVED'; END IF;
            SELECT * INTO current FROM catalog.operator_launch_journals r
                WHERE r.bucket=v_bucket AND r.state_key=v_key ORDER BY r.revision DESC LIMIT 1;
            IF status='starting' THEN
                -- Only the removal that owns a failed or abandoned launch may plan it again.
                IF p_expected IS NOT NULL OR (current.revision IS NOT NULL
                    AND current.journal->>'status'<>'completed'
                    AND NOT(removal IS NOT NULL AND current.journal->>'status' IN ('failed','abandoned')
                        AND current.journal->>'removal_id' IS NOT DISTINCT FROM removal))
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_RECONCILIATION_REQUIRED'; END IF;
                IF EXISTS(SELECT 1 FROM catalog.operator_launch_journals r WHERE r.bucket=v_bucket
                    AND r.state_key=v_key AND r.journal->>'attempt'=p_journal->>'attempt')
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_ATTEMPT_REUSED'; END IF;
                IF p_journal->'pid' IS DISTINCT FROM 'null'::jsonb OR p_journal->'returncode' IS DISTINCT FROM 'null'::jsonb
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_STARTING'; END IF;
            ELSE
                IF current.revision IS NULL OR p_expected IS DISTINCT FROM current.revision
                    OR (p_journal-'status'-'pid'-'returncode') IS DISTINCT FROM (current.journal-'status'-'pid'-'returncode')
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_REVISION_CONFLICT'; END IF;
                IF status='abandoned' THEN
                    IF current.journal->>'status' NOT IN ('starting','running')
                        OR p_journal->'pid' IS DISTINCT FROM current.journal->'pid'
                        OR p_journal->'returncode' IS DISTINCT FROM 'null'::jsonb
                        THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_TRANSITION_REFUSED'; END IF;
                ELSIF (status='running' AND (current.journal->>'status'<>'starting' OR p_journal->'returncode'<>'null'))
                    OR (status IN ('completed','failed') AND (current.journal->>'status'<>'running'
                        OR p_journal->'pid' IS DISTINCT FROM current.journal->'pid'))
                    OR jsonb_typeof(p_journal->'pid') IS DISTINCT FROM 'number'
                    OR p_journal->>'pid' !~ '^[1-9][0-9]*$'
                    OR (status='completed' AND p_journal->'returncode' IS DISTINCT FROM '0'::jsonb)
                    OR (status='failed' AND (jsonb_typeof(p_journal->'returncode') IS DISTINCT FROM 'number'
                        OR p_journal->>'returncode' !~ '^-?[0-9]+$' OR p_journal->'returncode'='0'))
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_TRANSITION_REFUSED'; END IF;
            END IF;
            INSERT INTO catalog.operator_launch_journals AS r(bucket,state_key,revision,journal)
                VALUES(v_bucket,v_key,coalesce(current.revision,0)+1,p_journal) RETURNING * INTO saved;
            RETURN to_jsonb(saved);
        END $$;
        REVOKE ALL ON FUNCTION catalog.save_operator_launch(bigint,jsonb) FROM PUBLIC;
    """)


def downgrade():
    raise RuntimeError(
        "Restore a reviewed backup; a claimed Terraform lock is never handed back automatically"
    )
