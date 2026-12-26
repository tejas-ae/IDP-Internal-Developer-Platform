"""Developers may bring their own code: remember which build passed, and publish only that image.

The code comes from a repository of the developer. GitHub builds it and starts it once, without any access
to the cloud. The operator's program records the outcome here. A build that failed keeps its reason, so
the developer can read it. A build that passed names the image, and from then on no other image of this
request is accepted.

An app of somebody else does not answer with our service ID and version. Its proof is therefore the image
that Argo CD reports for the running Pod, together with an answer at the path that the developer named.
"""

from alembic import op

revision = "catalog_own_apps"
down_revision = "catalog_portal_releases"
branch_labels = None
depends_on = None

APP = "catalog.app_version"


def upgrade():
    op.execute("""
        CREATE TABLE catalog.app_builds (
            operation_id uuid NOT NULL REFERENCES catalog.operations(id),
            run_id text NOT NULL UNIQUE CHECK (run_id ~ '^[1-9][0-9]{0,19}$'),
            repository text NOT NULL CHECK (repository ~ '^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$'),
            app_commit text NOT NULL CHECK (app_commit ~ '^[a-f0-9]{40}$'),
            source_commit text NOT NULL CHECK (source_commit ~ '^[a-f0-9]{40}$'),
            image_config_digest text CHECK (image_config_digest ~ '^sha256:[a-f0-9]{64}$'),
            reason text CHECK (length(reason) BETWEEN 3 AND 300),
            built_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (operation_id,run_id),
            -- Either there is an image that answered, or a reason why there is none.
            CHECK ((image_config_digest IS NULL)<>(reason IS NULL))
        );
        CREATE FUNCTION catalog.guard_app_build() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'IMMUTABLE_APP_BUILD'; END $$;
        REVOKE ALL ON FUNCTION catalog.guard_app_build() FROM PUBLIC;
        CREATE TRIGGER immutable_app_build BEFORE UPDATE OR DELETE ON catalog.app_builds
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_app_build();
        -- The portal shows the last build and why it failed.
        GRANT SELECT (operation_id,app_commit,reason,built_at) ON catalog.app_builds TO idp_catalog_api;

        -- What the developer asked for. NULL for every other kind of service.
        CREATE FUNCTION catalog.own_app(p_service uuid) RETURNS jsonb
        LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT o.request->'inputs' FROM catalog.services s
                JOIN catalog.operations o ON o.service_id=s.id AND o.kind='create'
                WHERE s.id=p_service AND s.template='own-app'
        $$;
        REVOKE ALL ON FUNCTION catalog.own_app(uuid) FROM PUBLIC;

        -- The version of an own app that this request publishes. An empty object for everything else, so
        -- the snapshots of the other services stay exactly as they were.
        CREATE FUNCTION catalog.app_version(p_id uuid) RETURNS jsonb
        LANGUAGE sql STABLE SET search_path=pg_catalog,catalog,pg_temp AS $$
            SELECT coalesce((SELECT jsonb_build_object('app',jsonb_build_object(
                    'repository',a.repository,'commit',a.app_commit,'run_id',a.run_id,
                    'image_config_digest',a.image_config_digest,
                    'health_path',catalog.own_app(o.service_id)->>'health_path',
                    'memory',catalog.own_app(o.service_id)->>'memory'))
                FROM catalog.app_builds a JOIN catalog.operations o ON o.id=a.operation_id
                WHERE a.operation_id=p_id AND a.reason IS NULL ORDER BY a.built_at DESC LIMIT 1),'{}'::jsonb)
        $$;
        REVOKE ALL ON FUNCTION catalog.app_version(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.record_app_build(p_id uuid,p_run text,p_commit text,p_source text,
            p_image text,p_reason text)
        RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE service catalog.services; request catalog.operations; saved catalog.app_builds; wanted jsonb;
        BEGIN
            SELECT s.* INTO service FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id
                WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO request FROM catalog.operations WHERE id=p_id FOR UPDATE;
            wanted:=catalog.own_app(service.id);
            SELECT * INTO saved FROM catalog.app_builds WHERE run_id=p_run;
            IF FOUND THEN
                IF ROW(saved.operation_id,saved.app_commit,saved.source_commit,saved.image_config_digest,saved.reason)
                    IS DISTINCT FROM ROW(p_id,p_commit,p_source,p_image,p_reason)
                    THEN RAISE EXCEPTION 'IMMUTABLE_APP_BUILD'; END IF;
                RETURN;
            END IF;
            IF wanted IS NULL OR request.kind NOT IN ('create','release') OR request.state<>'accepted'
                OR request.generation<>service.generation OR service.desired_state<>'present'
                THEN RAISE EXCEPTION 'NOT_AN_OPEN_APP_REQUEST'; END IF;
            -- Once an image is being published, the choice is made.
            IF EXISTS(SELECT 1 FROM catalog.build_requests WHERE operation_id=p_id)
                THEN RAISE EXCEPTION 'APP_VERSION_ALREADY_CHOSEN'; END IF;
            INSERT INTO catalog.app_builds(operation_id,run_id,repository,app_commit,source_commit,
                image_config_digest,reason)
                VALUES(p_id,p_run,wanted->>'repository',p_commit,p_source,p_image,p_reason);
        END $$;
        REVOKE ALL ON FUNCTION catalog.record_app_build(uuid,text,text,text,text,text) FROM PUBLIC;

        ALTER TABLE catalog.endpoint_selections DROP CONSTRAINT endpoint_selections_profile_check;
        ALTER TABLE catalog.endpoint_selections ADD CONSTRAINT endpoint_selections_profile_check
            CHECK (profile IN ('aws_http','aws_app','local_fixture'));
        ALTER TABLE catalog.operations DROP CONSTRAINT operations_execution_step_check;
        ALTER TABLE catalog.operations ADD CONSTRAINT operations_execution_step_check CHECK (
            execution_step IN ('accepted','building','preparing','waiting_runner_approval','provisioning',
                'reconciliation_required','waiting_deployment','verifying_endpoint','deleting',
                'waiting_deletion','complete'));
    """)
    # Everything else in these functions stays as it was reviewed.
    connection = op.get_bind()

    def change(name, changes):
        definition = connection.exec_driver_sql(
            "SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            f"WHERE n.nspname='catalog' AND p.proname='{name}' ORDER BY p.pronargs DESC LIMIT 1"
        ).scalar_one()
        for old, new in changes:
            if definition.count(old) != 1:
                raise RuntimeError(f"catalog.{name} is not the reviewed version")
            definition = definition.replace(old, new)
        connection.exec_driver_sql(definition.replace("%", "%%") if "%" in definition else definition)

    # An own app takes the same way as the web service that comes with the platform.
    change(
        "hold_terraform_request",
        [("s.template<>'python-http'", "s.template NOT IN ('python-http','own-app')")],
    )
    # Its version is a commit of its own repository. A commit of the platform would mean something else.
    # And a request that nobody has started can be cancelled. An app that never builds would wait forever.
    change(
        "accept_service_change",
        [
            (
                "IF service.desired_state<>'present' THEN RAISE EXCEPTION 'SERVICE_ALREADY_ABSENT'; END IF;",
                "IF service.desired_state<>'present' THEN RAISE EXCEPTION 'SERVICE_ALREADY_ABSENT'; END IF;\n"
                "            IF p_source IS NOT NULL AND service.template='own-app'\n"
                "                THEN RAISE EXCEPTION 'SERVICE_CHANGE_PROFILE_UNSUPPORTED'; END IF;",
            ),
            (
                "IF current_operation.id IS NULL OR current_operation.state<>'succeeded'",
                "IF p_kind='delete' AND current_operation.kind='create' AND current_operation.state='accepted'\n"
                "                AND current_operation.execution_step='accepted' AND EXISTS(SELECT 1 FROM catalog.outbox\n"
                "                    WHERE operation_id=current_operation.id AND attempts=0 AND delivered_at IS NULL) THEN\n"
                "                UPDATE catalog.operations SET state='cancelled',execution_step='complete',\n"
                "                    finished_at=clock_timestamp(),result=jsonb_build_object('status','refused',\n"
                "                        'reason','Cancelled before anything was created.') WHERE id=current_operation.id;\n"
                "                UPDATE catalog.outbox SET dispatch_state='held' WHERE operation_id=current_operation.id;\n"
                "                UPDATE catalog.services SET desired_state='absent',observed_health='absent',\n"
                "                    observed_at=clock_timestamp() WHERE id=p_service;\n"
                "                RETURN jsonb_build_object('operation_id',current_operation.id,'service_id',p_service,\n"
                "                    'kind','create','generation',current_operation.generation,'state','cancelled',\n"
                "                    'accepted_at',current_operation.accepted_at,'replayed',false,'dispatch_state','held');\n"
                "            END IF;\n"
                "            IF current_operation.id IS NULL OR current_operation.state<>'succeeded'",
            ),
        ],
    )
    # Whoever builds, publishes, writes to Git or proves a version sees which commit of the app it is.
    change(
        "build_snapshot", [("'admitted_proof',r.proof)", f"'admitted_proof',r.proof)||{APP}(b.operation_id)")]
    )
    change(
        "git_snapshot", [("'publication',to_jsonb(g))", f"'publication',to_jsonb(g))||{APP}(b.operation_id)")]
    )
    change("endpoint_snapshot", [("'manifest',a.manifest)", f"'manifest',a.manifest)||{APP}(o.id)")])
    change(
        "select_build_request",
        [
            (
                "SELECT * INTO request FROM catalog.operations WHERE id=p_id;",
                "SELECT * INTO request FROM catalog.operations WHERE id=p_id;\n"
                "            IF catalog.own_app(request.service_id) IS NOT NULL AND NOT catalog.app_version(p_id) ? 'app'\n"
                "                THEN RAISE EXCEPTION 'TESTED_APP_REQUIRED'; END IF;",
            )
        ],
    )
    change(
        "admit_build_result",
        [
            (
                "DECLARE selected catalog.build_requests;",
                "DECLARE app jsonb; selected catalog.build_requests;",
            ),
            (
                "IF p_proof IS NULL OR jsonb_typeof(p_proof) IS DISTINCT FROM 'object'",
                f"app:={APP}(p_id)->'app';\n"
                "            IF app IS NOT NULL THEN keys:=keys||ARRAY['app_repository','app_commit','app_run_id']; END IF;\n"
                "            IF p_proof IS NULL OR jsonb_typeof(p_proof) IS DISTINCT FROM 'object'",
            ),
            (
                "OR p_proof->>'artifact_id' !~ '^[1-9][0-9]{0,19}$'",
                "OR p_proof->>'artifact_id' !~ '^[1-9][0-9]{0,19}$'\n"
                "                OR (app IS NOT NULL AND ROW(p_proof->>'app_repository',p_proof->>'app_commit',\n"
                "                        p_proof->>'app_run_id',p_proof->>'image_config_digest')\n"
                "                    IS DISTINCT FROM ROW(app->>'repository',app->>'commit',app->>'run_id',\n"
                "                        app->>'image_config_digest'))",
            ),
        ],
    )
    change(
        "select_endpoint_verification",
        [
            ("DECLARE request catalog.operations;", "DECLARE app jsonb; request catalog.operations;"),
            (
                "SELECT workflow_type INTO selected_type FROM catalog.outbox WHERE operation_id=p_id;",
                "SELECT workflow_type INTO selected_type FROM catalog.outbox WHERE operation_id=p_id;\n"
                "            app:=catalog.own_app(request.service_id);",
            ),
            (
                "(p_profile='aws_http' AND",
                "(p_profile='aws_app' AND selected_type='AwsServiceRequestWorkflowV1' AND app IS NOT NULL\n"
                "                         AND p_endpoint ~ '^http://[a-z0-9-]+\\.(us-east-1\\.elb|elb\\.us-east-1)\\.amazonaws\\.com/'\n"
                "                         AND regexp_replace(p_endpoint,'^http://[^/]+','')=app->>'health_path')\n"
                "                     OR (p_profile='aws_http' AND app IS NULL AND",
            ),
        ],
    )
    change(
        "admit_endpoint_observation",
        [
            (
                "IF p_proof IS NULL OR p_proof-'application_resource_version'",
                "IF selected ? 'app' THEN\n"
                "                expected:=(expected-'ready'-'version')||jsonb_build_object(\n"
                "                    'app_repository',selected#>>'{app,repository}','app_commit',selected#>>'{app,commit}',\n"
                "                    'images',jsonb_build_array(selected->>'image_digest'),\n"
                "                    'answer',jsonb_build_object('path',selected#>>'{app,health_path}','status',200));\n"
                "            END IF;\n"
                "            IF p_proof IS NULL OR p_proof-'application_resource_version'",
            )
        ],
    )
    named = "||jsonb_strip_nulls(jsonb_build_object('app_repository',proof.proof->>'app_repository','app_commit',proof.proof->>'app_commit'))"
    change(
        "worker_action",
        [
            (
                "'git_commit',proof.proof->>'git_commit','application_write_id',proof.proof->>'application_write_id')",
                "'git_commit',proof.proof->>'git_commit','application_write_id',proof.proof->>'application_write_id')"
                + named,
            )
        ],
    )
    change(
        "release_worker_action",
        [
            (
                "'application_write_id',proof.proof->>'application_write_id')",
                "'application_write_id',proof.proof->>'application_write_id')" + named,
            )
        ],
    )
    # A release keeps the kind of proof that its service began with.
    kind = "(SELECT e.profile FROM catalog.endpoint_selections e WHERE e.operation_id=selected.previous_operation_id)"
    change(
        "select_release_endpoint",
        [
            ("ROW(p_write,'aws_http'::text,selected.endpoint)", f"ROW(p_write,{kind},selected.endpoint)"),
            (
                "VALUES(p_id,p_write,'aws_http',selected.endpoint)",
                f"VALUES(p_id,p_write,{kind},selected.endpoint)",
            ),
        ],
    )
    change(
        "activate_release",
        [
            (
                "endpoint.profile IS DISTINCT FROM 'aws_http'",
                "coalesce(endpoint.profile,'') NOT IN ('aws_http','aws_app')",
            )
        ],
    )
    change("activate_deletion", [("profile='aws_http'", "profile IN ('aws_http','aws_app')")])


def downgrade():
    raise RuntimeError("Builds of own apps and what they published require a reviewed forward repair")
