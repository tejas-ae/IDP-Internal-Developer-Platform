"""Serialize operator launches with deletion reservations; preserve all old history."""

from alembic import op

revision = "catalog_operator_launches"
down_revision = "catalog_state_reservations"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.operator_launch_journals (
            bucket text NOT NULL,
            state_key text NOT NULL,
            revision bigint NOT NULL CHECK(revision>0),
            journal jsonb NOT NULL CHECK(jsonb_typeof(journal)='object'),
            saved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(bucket,state_key,revision)
        );
        REVOKE ALL ON catalog.operator_launch_journals FROM PUBLIC;
        CREATE TRIGGER immutable_operator_launch BEFORE UPDATE OR DELETE
            ON catalog.operator_launch_journals FOR EACH ROW
            EXECUTE FUNCTION catalog.guard_delete_history();
        CREATE TRIGGER immutable_operator_launch_truncate BEFORE TRUNCATE
            ON catalog.operator_launch_journals FOR EACH STATEMENT
            EXECUTE FUNCTION catalog.guard_delete_history();

        CREATE FUNCTION catalog.operator_launch_key(p_backend jsonb,p_binding jsonb)
        RETURNS text LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE profile text:=p_binding->>'profile'; service text:=p_binding->>'service_id';
            account text:=p_backend->'allowed_account_ids'->>0; state_key text; prefix text;
        BEGIN
            IF jsonb_typeof(p_backend) IS DISTINCT FROM 'object'
                OR jsonb_typeof(p_binding) IS DISTINCT FROM 'object'
                OR p_binding-'profile'-'service_id'-'mode'-'source_commit'-'plan_sha256'-'selection_sha256'<>'{}'
                OR NOT(p_binding ?& ARRAY['profile','service_id','mode','source_commit','plan_sha256','selection_sha256'])
                OR profile IS NULL OR profile NOT IN ('identity','recovery','publisher','oidc','service','routing-controller','routing')
                OR p_binding->>'mode' IS NULL OR p_binding->>'mode' NOT IN ('create','delete')
                OR p_binding->>'source_commit' IS NULL OR p_binding->>'source_commit' !~ '^[0-9a-f]{40}$'
                OR p_binding->>'plan_sha256' IS NULL OR p_binding->>'plan_sha256' !~ '^[0-9a-f]{64}$'
                OR p_binding->>'selection_sha256' IS NULL OR p_binding->>'selection_sha256' !~ '^[0-9a-f]{64}$'
                OR account IS NULL OR account !~ '^[0-9]{12}$'
                OR p_backend->>'bucket' IS NULL OR p_backend->>'bucket' !~ '^idp-state-[a-z0-9]{12,40}$'
                THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_SELECTION'; END IF;
            IF profile IN ('oidc','routing-controller') THEN
                IF p_binding->'service_id' IS DISTINCT FROM 'null'::jsonb
                    OR p_binding->>'mode'<>'create'
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_SHARED_SCOPE'; END IF;
                state_key:='operator/'||profile||'/terraform.tfstate';
                prefix:='operator-discovery/'||profile;
            ELSE
                IF service IS NULL OR service !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                    THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_SERVICE'; END IF;
                state_key:='operator/'||profile||'/services/'||service||'/terraform.tfstate';
                prefix:='operator-discovery/'||profile||'/'||service;
                IF profile='service' THEN
                    state_key:='services/'||service||'/terraform.tfstate';
                    prefix:='workspace-discovery/services/'||service;
                END IF;
            END IF;
            IF p_backend IS DISTINCT FROM jsonb_build_object(
                'bucket',p_backend->>'bucket','key',state_key,'region','us-east-1','encrypt',true,
                'use_lockfile',true,'workspace_key_prefix',prefix,'allowed_account_ids',jsonb_build_array(account))
                THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_BACKEND'; END IF;
            -- All service-specific profiles compete on the service's physical state key.
            RETURN CASE WHEN service IS NULL THEN state_key ELSE 'services/'||service||'/terraform.tfstate' END;
        END $$;
        REVOKE ALL ON FUNCTION catalog.operator_launch_key(jsonb,jsonb) FROM PUBLIC;

        CREATE FUNCTION catalog.save_operator_launch(p_expected bigint,p_journal jsonb)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE current catalog.operator_launch_journals; saved catalog.operator_launch_journals;
            v_bucket text:=p_journal->'backend'->>'bucket'; v_key text; status text:=p_journal->>'status';
        BEGIN
            IF current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'OPERATOR_ADMISSION_READ_COMMITTED_REQUIRED'; END IF;
            v_key:=catalog.operator_launch_key(p_journal->'backend',p_journal->'binding');
            IF jsonb_typeof(p_journal) IS DISTINCT FROM 'object'
                OR p_journal-'schema'-'backend'-'binding'-'attempt'-'command_sha256'-'status'-'pid'-'returncode'<>'{}'
                OR NOT(p_journal ?& ARRAY['schema','backend','binding','attempt','command_sha256','status','pid','returncode'])
                OR p_journal->'schema' IS DISTINCT FROM '1'::jsonb
                OR p_journal->>'attempt' IS NULL OR p_journal->>'attempt' !~ '^[A-Za-z0-9._-]{1,128}$'
                OR p_journal->>'command_sha256' IS NULL OR p_journal->>'command_sha256' !~ '^[0-9a-f]{64}$'
                OR status IS NULL OR status NOT IN ('starting','running','completed','failed')
                THEN RAISE EXCEPTION 'INVALID_OPERATOR_LAUNCH'; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array(v_bucket,v_key)::text,701284020));
            IF EXISTS(SELECT 1 FROM catalog.state_reservation_journals r
                WHERE r.bucket=v_bucket AND r.state_key=v_key)
                THEN RAISE EXCEPTION 'OPERATOR_STATE_RESERVED'; END IF;
            SELECT * INTO current FROM catalog.operator_launch_journals r
                WHERE r.bucket=v_bucket AND r.state_key=v_key ORDER BY r.revision DESC LIMIT 1;
            IF status='starting' THEN
                IF p_expected IS NOT NULL OR (current.revision IS NOT NULL AND current.journal->>'status'<>'completed')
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
                IF (status='running' AND (current.journal->>'status'<>'starting' OR p_journal->'returncode'<>'null'))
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

        CREATE FUNCTION catalog.guard_reservation_operator_launch()
        RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE current catalog.operator_launch_journals;
        BEGIN
            IF current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'OPERATOR_ADMISSION_READ_COMMITTED_REQUIRED'; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array(NEW.bucket,NEW.state_key)::text,701284020));
            SELECT * INTO current FROM catalog.operator_launch_journals
                WHERE bucket=NEW.bucket AND state_key=NEW.state_key ORDER BY revision DESC LIMIT 1;
            IF FOUND AND current.journal->>'status'<>'completed'
                THEN RAISE EXCEPTION 'OPERATOR_LAUNCH_RECONCILIATION_REQUIRED'; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_reservation_operator_launch() FROM PUBLIC;
        CREATE TRIGGER reservation_operator_launch_guard BEFORE INSERT ON catalog.state_reservation_journals
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_reservation_operator_launch();
    """)


def downgrade():
    raise RuntimeError("Restore a reviewed backup; operator launch history is never automatically removed")
