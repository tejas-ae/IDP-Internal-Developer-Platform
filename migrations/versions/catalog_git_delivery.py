"""Keep unresolved Git writers fenced across process and connection loss."""

from alembic import op

revision = "catalog_git_delivery"
down_revision = "catalog_build_results"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE catalog.deployment_outbox DROP CONSTRAINT deployment_outbox_state_check;
        ALTER TABLE catalog.deployment_outbox ADD CHECK (state IN ('pending','writing','published','conflicted'));
        CREATE TABLE catalog.git_targets (
            operation_id uuid PRIMARY KEY REFERENCES catalog.build_results(operation_id),
            branch text NOT NULL CHECK (branch='delivery-development' OR branch ~ '^delivery-check-[a-f0-9]{12}$'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE TABLE catalog.git_publications (
            operation_id uuid PRIMARY KEY REFERENCES catalog.git_targets(operation_id),
            service_id uuid NOT NULL REFERENCES catalog.services(id),
            generation bigint NOT NULL,
            branch text NOT NULL,
            expected_commit text NOT NULL CHECK (expected_commit ~ '^[a-f0-9]{40}$'),
            candidate_commit text NOT NULL CHECK (candidate_commit ~ '^[a-f0-9]{40}$'),
            bundle_sha256 text NOT NULL CHECK (bundle_sha256 ~ '^[a-f0-9]{64}$'),
            state text NOT NULL DEFAULT 'writing' CHECK (state IN ('writing','published','conflicted')),
            observed_head text CHECK (observed_head ~ '^[a-f0-9]{40}$'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            resolved_at timestamptz,
            CHECK (expected_commit<>candidate_commit),
            CHECK ((state='writing')=(resolved_at IS NULL)),
            UNIQUE(service_id,generation)
        );
        CREATE UNIQUE INDEX one_unresolved_git_writer ON catalog.git_publications(service_id) WHERE state='writing';

        CREATE FUNCTION catalog.select_git_target(p_id uuid,p_branch text)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE existing text;
        BEGIN
            PERFORM catalog.lock_current_build(p_id);
            IF NOT EXISTS (SELECT 1 FROM catalog.build_results WHERE operation_id=p_id)
                THEN RAISE EXCEPTION 'BUILD_NOT_ADMITTED'; END IF;
            SELECT branch INTO existing FROM catalog.git_targets WHERE operation_id=p_id FOR UPDATE;
            IF existing IS NOT NULL AND existing IS DISTINCT FROM p_branch THEN RAISE EXCEPTION 'IMMUTABLE_GIT_TARGET'; END IF;
            INSERT INTO catalog.git_targets(operation_id,branch) VALUES(p_id,p_branch) ON CONFLICT DO NOTHING;
        END $$;
        REVOKE ALL ON FUNCTION catalog.select_git_target(uuid,text) FROM PUBLIC;

        CREATE FUNCTION catalog.git_snapshot(p_id uuid)
        RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
            SELECT jsonb_build_object('operation_id',b.operation_id,'service_id',b.service_id,'generation',b.generation,
                'source_commit',b.source_commit,'image_digest',r.image_digest,'branch',t.branch,
                'publication',to_jsonb(g)) FROM catalog.build_requests b
            JOIN catalog.build_results r ON r.operation_id=b.operation_id
            JOIN catalog.git_targets t ON t.operation_id=b.operation_id
            LEFT JOIN catalog.git_publications g ON g.operation_id=b.operation_id WHERE b.operation_id=p_id
        $$;
        REVOKE ALL ON FUNCTION catalog.git_snapshot(uuid) FROM PUBLIC;

        CREATE FUNCTION catalog.reserve_git_publication(p_id uuid,p_expected text,p_candidate text,p_bundle text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE selected catalog.build_requests; existing catalog.git_publications; target text;
        BEGIN
            selected:=catalog.lock_current_build(p_id);
            SELECT * INTO existing FROM catalog.git_publications WHERE operation_id=p_id FOR UPDATE;
            IF existing.operation_id IS NOT NULL THEN
                IF ROW(existing.expected_commit,existing.candidate_commit,existing.bundle_sha256)
                    IS DISTINCT FROM ROW(p_expected,p_candidate,p_bundle) THEN RAISE EXCEPTION 'IMMUTABLE_GIT_PUBLICATION'; END IF;
                RETURN to_jsonb(existing);
            END IF;
            SELECT branch INTO target FROM catalog.git_targets WHERE operation_id=p_id;
            IF target IS NULL THEN RAISE EXCEPTION 'GIT_TARGET_UNAVAILABLE'; END IF;
            INSERT INTO catalog.git_publications(operation_id,service_id,generation,branch,expected_commit,candidate_commit,bundle_sha256)
                VALUES(p_id,selected.service_id,selected.generation,target,p_expected,p_candidate,p_bundle)
                RETURNING * INTO existing;
            UPDATE catalog.deployment_outbox SET state='writing' WHERE operation_id=p_id;
            RETURN to_jsonb(existing);
        END $$;
        REVOKE ALL ON FUNCTION catalog.reserve_git_publication(uuid,text,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.resolve_git_publication(p_id uuid,p_candidate text,p_head text,p_state text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        DECLARE existing catalog.git_publications;
        BEGIN
            PERFORM 1 FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id WHERE o.id=p_id FOR UPDATE OF s;
            SELECT * INTO existing FROM catalog.git_publications WHERE operation_id=p_id FOR UPDATE;
            IF existing.operation_id IS NULL OR existing.candidate_commit IS DISTINCT FROM p_candidate
                OR p_head IS NULL OR p_head !~ '^[a-f0-9]{40}$' OR p_state IS NULL OR p_state NOT IN ('published','conflicted')
                OR (p_state='conflicted' AND p_head IN (existing.expected_commit,existing.candidate_commit))
                THEN RAISE EXCEPTION 'INVALID_GIT_RESOLUTION'; END IF;
            IF existing.state<>'writing' THEN
                IF existing.state<>p_state THEN RAISE EXCEPTION 'GIT_RESOLUTION_CONFLICT'; END IF;
                RETURN to_jsonb(existing);
            END IF;
            UPDATE catalog.git_publications SET state=p_state,observed_head=p_head,resolved_at=clock_timestamp()
                WHERE operation_id=p_id RETURNING * INTO existing;
            UPDATE catalog.deployment_outbox SET state=p_state WHERE operation_id=p_id;
            RETURN to_jsonb(existing);
        END $$;
        REVOKE ALL ON FUNCTION catalog.resolve_git_publication(uuid,text,text,text) FROM PUBLIC;

        CREATE FUNCTION catalog.guard_service_git_writer() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        BEGIN
            IF (TG_OP='DELETE' OR ROW(NEW.generation,NEW.desired_state) IS DISTINCT FROM ROW(OLD.generation,OLD.desired_state))
                AND EXISTS(SELECT 1 FROM catalog.git_publications WHERE service_id=OLD.id AND state='writing')
                THEN RAISE EXCEPTION 'GIT_WRITER_UNRESOLVED'; END IF;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_service_git_writer() FROM PUBLIC;
        CREATE TRIGGER unresolved_service_git_writer BEFORE UPDATE OR DELETE ON catalog.services
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_service_git_writer();
        CREATE FUNCTION catalog.guard_operation_git_writer() RETURNS trigger LANGUAGE plpgsql
            SECURITY DEFINER SET search_path=pg_catalog,catalog AS $$
        BEGIN
            IF NEW.state IN ('succeeded','failed','cancelled') AND NEW.state IS DISTINCT FROM OLD.state
                AND EXISTS(SELECT 1 FROM catalog.git_publications WHERE operation_id=OLD.id AND state='writing')
                THEN RAISE EXCEPTION 'GIT_WRITER_UNRESOLVED'; END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION catalog.guard_operation_git_writer() FROM PUBLIC;
        CREATE TRIGGER unresolved_operation_git_writer BEFORE UPDATE ON catalog.operations
            FOR EACH ROW EXECUTE FUNCTION catalog.guard_operation_git_writer();

        GRANT USAGE ON SCHEMA catalog TO idp_catalog_git_publisher;
        GRANT SELECT ON catalog.alembic_version TO idp_catalog_git_publisher;
        GRANT EXECUTE ON FUNCTION catalog.git_snapshot(uuid),catalog.reserve_git_publication(uuid,text,text,text),
            catalog.resolve_git_publication(uuid,text,text,text) TO idp_catalog_git_publisher;
    """)


def downgrade():
    raise RuntimeError("Git writer history requires a reviewed forward repair")
