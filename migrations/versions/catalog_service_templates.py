"""Accept every reviewed template. Terraform templates wait for an operator and record what was found."""

from alembic import op

revision = "catalog_service_templates"
down_revision = "catalog_state_handoffs"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE catalog.services DROP CONSTRAINT services_template_check;
        ALTER TABLE catalog.services ADD CONSTRAINT services_template_check
            CHECK (template ~ '^[a-z][a-z0-9-]{1,39}$');

        -- The API can only add the operation. The database decides that it has to wait.
        CREATE FUNCTION catalog.hold_terraform_request() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        BEGIN
            IF EXISTS(SELECT 1 FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id
                WHERE o.id=NEW.operation_id AND s.template<>'python-http') THEN
                NEW.workflow_type:='TerraformServiceV1';
                NEW.dispatch_state:='held';
            END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.hold_terraform_request() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.hold_terraform_request() TO idp_catalog_api;
        CREATE TRIGGER hold_terraform_request BEFORE INSERT ON catalog.outbox
            FOR EACH ROW EXECUTE FUNCTION catalog.hold_terraform_request();

        CREATE TABLE catalog.terraform_executions (
            operation_id uuid PRIMARY KEY REFERENCES catalog.operations(id),
            template_sha256 text NOT NULL CHECK (template_sha256 ~ '^[a-f0-9]{64}$'),
            plan_sha256 text NOT NULL CHECK (plan_sha256 ~ '^[a-f0-9]{64}$'),
            source_commit text NOT NULL CHECK (source_commit ~ '^[a-f0-9]{40}$'),
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            result jsonb,
            finished_at timestamptz,
            CHECK ((result IS NULL) = (finished_at IS NULL))
        );
        REVOKE ALL ON catalog.terraform_executions FROM PUBLIC;

        CREATE FUNCTION catalog.terraform_operation(p_id uuid)
        RETURNS catalog.operations LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; operation catalog.operations;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO operation FROM catalog.operations WHERE id=p_id FOR UPDATE;
            IF operation.id IS NULL OR operation.kind NOT IN ('create','delete')
                OR NOT EXISTS(SELECT 1 FROM catalog.outbox WHERE operation_id=p_id
                    AND workflow_type='TerraformServiceV1')
                THEN RAISE EXCEPTION 'NOT_A_TERRAFORM_REQUEST'; END IF;
            IF service.generation<>operation.generation OR service.desired_state IS DISTINCT FROM
                (CASE WHEN operation.kind='delete' THEN 'absent' ELSE 'present' END)
                THEN RAISE EXCEPTION 'STALE_OPERATION'; END IF;
            RETURN operation;
        END $$;
        REVOKE ALL ON FUNCTION catalog.terraform_operation(uuid) FROM PUBLIC;

        -- Approving a plan. After a stopped apply, the same request may continue with a new plan.
        CREATE FUNCTION catalog.begin_terraform(p_id uuid,p_template text,p_plan text,p_source text)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE operation catalog.operations:=catalog.terraform_operation(p_id);
        BEGIN
            IF operation.state NOT IN ('accepted','running') THEN RAISE EXCEPTION 'REQUEST_ALREADY_FINISHED'; END IF;
            INSERT INTO catalog.terraform_executions(operation_id,template_sha256,plan_sha256,source_commit)
                VALUES(p_id,p_template,p_plan,p_source)
                ON CONFLICT(operation_id) DO UPDATE SET template_sha256=excluded.template_sha256,
                    plan_sha256=excluded.plan_sha256,source_commit=excluded.source_commit;
            UPDATE catalog.operations SET state='running',execution_step='provisioning' WHERE id=p_id;
            UPDATE catalog.outbox SET dispatch_state='ready',
                delivered_at=coalesce(delivered_at,clock_timestamp()),attempts=attempts+1 WHERE operation_id=p_id;
            RETURN jsonb_build_object('state','running');
        END $$;
        REVOKE ALL ON FUNCTION catalog.begin_terraform(uuid,text,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.finish_terraform(p_id uuid,p_plan text,p_result jsonb)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE operation catalog.operations; execution catalog.terraform_executions; saved jsonb;
        BEGIN
            SELECT * INTO execution FROM catalog.terraform_executions WHERE operation_id=p_id FOR UPDATE;
            IF execution.operation_id IS NULL OR execution.plan_sha256 IS DISTINCT FROM p_plan
                THEN RAISE EXCEPTION 'ANOTHER_PLAN_WAS_APPROVED'; END IF;
            -- The same answer may arrive twice. A different one may not.
            IF execution.result IS NOT NULL THEN
                IF execution.result IS DISTINCT FROM p_result THEN RAISE EXCEPTION 'IMMUTABLE_RESULT'; END IF;
                RETURN (SELECT o.result FROM catalog.operations o WHERE o.id=p_id);
            END IF;
            operation:=catalog.terraform_operation(p_id);
            IF operation.state<>'running' THEN RAISE EXCEPTION 'REQUEST_NOT_RUNNING'; END IF;
            IF jsonb_typeof(p_result) IS DISTINCT FROM 'object'
                OR p_result-'status'-'resources'-'outputs'<>'{}'
                OR jsonb_typeof(p_result->'resources') IS DISTINCT FROM 'number'
                OR jsonb_typeof(p_result->'outputs') IS DISTINCT FROM 'array'
                OR NOT (CASE WHEN operation.kind='create'
                    THEN p_result->>'status'='verified' AND (p_result->>'resources')::int>0
                    ELSE p_result->>'status'='absent' AND (p_result->>'resources')::int=0
                        AND p_result->'outputs'='[]'::jsonb END)
                THEN RAISE EXCEPTION 'INVALID_OBSERVATION'; END IF;
            UPDATE catalog.terraform_executions SET result=p_result,finished_at=clock_timestamp()
                WHERE operation_id=p_id;
            saved:=p_result||jsonb_build_object('service_id',operation.service_id,
                'generation',operation.generation,'source_commit',execution.source_commit,
                'template_sha256',execution.template_sha256,'plan_sha256',execution.plan_sha256);
            UPDATE catalog.operations SET state='succeeded',execution_step='complete',
                finished_at=clock_timestamp(),result=saved WHERE id=p_id;
            UPDATE catalog.services SET observed_at=clock_timestamp(),
                observed_health=CASE WHEN operation.kind='create' THEN 'healthy' ELSE 'absent' END
                WHERE id=operation.service_id;
            RETURN saved;
        END $$;
        REVOKE ALL ON FUNCTION catalog.finish_terraform(uuid,text,jsonb) FROM PUBLIC;

        -- Saying no is only possible while nothing was started.
        CREATE FUNCTION catalog.refuse_terraform(p_id uuid,p_reason text)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE operation catalog.operations:=catalog.terraform_operation(p_id); answer jsonb;
        BEGIN
            IF operation.kind<>'create' OR operation.state<>'accepted'
                THEN RAISE EXCEPTION 'REQUEST_ALREADY_STARTED'; END IF;
            IF p_reason IS NULL OR length(btrim(p_reason)) NOT BETWEEN 3 AND 300
                THEN RAISE EXCEPTION 'REASON_REQUIRED'; END IF;
            answer:=jsonb_build_object('status','refused','reason',btrim(p_reason));
            UPDATE catalog.operations SET state='cancelled',execution_step='complete',
                finished_at=clock_timestamp(),result=answer WHERE id=p_id;
            UPDATE catalog.services SET desired_state='absent',observed_health='absent',
                observed_at=clock_timestamp() WHERE id=operation.service_id;
            RETURN answer;
        END $$;
        REVOKE ALL ON FUNCTION catalog.refuse_terraform(uuid,text) FROM PUBLIC;
    """)
    # Three functions learn the new kind and stay the same otherwise.
    connection = op.get_bind()
    for name, changes in {
        "accept_service_change": [
            (
                "workflow_type IN ('AwsServiceRequestWorkflowV1','AwsServiceReleaseWorkflowV1')",
                "(workflow_type IN ('AwsServiceRequestWorkflowV1','AwsServiceReleaseWorkflowV1')"
                " OR (workflow_type='TerraformServiceV1' AND p_kind='delete'))",
            )
        ],
        "operator_launch_key": [
            ("'routing-controller','routing')", "'routing-controller','routing','template')"),
            ("IF profile='service' THEN", "IF profile IN ('service','template') THEN"),
        ],
        "save_operator_launch": [
            (
                "OR (status='abandoned' AND removal IS NULL)",
                "OR (status='abandoned' AND removal IS NULL AND profile<>'template')",
            ),
            (
                "            PERFORM pg_advisory_xact_lock(hashtextextended(",
                """            -- A template starts only with the plan that was approved for its open request.
            IF profile='template' AND status='starting' AND NOT EXISTS(
                SELECT 1 FROM catalog.terraform_executions e
                    JOIN catalog.operations o ON o.id=e.operation_id AND o.state='running'
                    JOIN catalog.services s ON s.id=o.service_id AND s.generation=o.generation
                    WHERE s.id::text=p_journal->'binding'->>'service_id'
                        AND o.kind=p_journal->'binding'->>'mode'
                        AND e.plan_sha256=p_journal->'binding'->>'plan_sha256' AND e.result IS NULL)
                THEN RAISE EXCEPTION 'OPERATOR_TEMPLATE_PLAN_NOT_APPROVED'; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(""",
            ),
            (
                "AND current.journal->>'removal_id' IS NOT DISTINCT FROM removal))",
                "AND current.journal->>'removal_id' IS NOT DISTINCT FROM removal)"
                " AND NOT(profile='template' AND current.journal->>'status' IN ('failed','abandoned')))",
            ),
        ],
    }.items():
        definition = connection.exec_driver_sql(
            "SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            f"WHERE n.nspname='catalog' AND p.proname='{name}'"
        ).scalar_one()
        for old, new in changes:
            if definition.count(old) != 1:
                raise RuntimeError(f"catalog.{name} is not the reviewed version")
            definition = definition.replace(old, new)
        connection.exec_driver_sql(definition.replace("%", "%%") if "%" in definition else definition)


def downgrade():
    raise RuntimeError("Accepted templates and their results require a reviewed forward repair")
