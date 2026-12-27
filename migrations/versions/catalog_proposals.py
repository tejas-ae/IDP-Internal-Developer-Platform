"""A coding agent may propose a change, and a person decides.

A proposal is not a request, and nothing starts because of it. When a writer of the team confirms it, exactly
what was proposed becomes a request in the name of this person, and the proposal says which one. Nobody can
change a proposal. It is confirmed, declined or withdrawn, or it ends by itself after a day.
"""

from alembic import op

revision = "catalog_proposals"
down_revision = "catalog_service_archive"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE catalog.proposals (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            team_id uuid NOT NULL REFERENCES catalog.teams(id),
            -- What shall change. A new service has only a name so far, and that is part of the request.
            service_id uuid REFERENCES catalog.services(id),
            -- The person for whom the agent works, and what the agent calls itself. Nobody has checked its name.
            issuer text NOT NULL,
            subject text NOT NULL,
            agent text NOT NULL CHECK (length(agent) BETWEEN 1 AND 60),
            kind text NOT NULL CHECK (kind IN ('create','release','database')),
            request jsonb NOT NULL,
            digest text NOT NULL CHECK (digest ~ '^[a-f0-9]{64}$'),
            reason text NOT NULL CHECK (length(reason) BETWEEN 3 AND 300),
            proposed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '24 hours',
            decision text CHECK (decision IN ('confirmed','declined','withdrawn','expired')),
            decided_at timestamptz,
            operation_id uuid UNIQUE REFERENCES catalog.operations(id),
            CHECK ((decision IS NULL)=(decided_at IS NULL)),
            CHECK (operation_id IS NULL OR decision='confirmed'),
            CHECK ((service_id IS NULL)=(kind='create'))
        );
        CREATE UNIQUE INDEX one_open_proposal ON catalog.proposals(team_id,issuer,subject,digest)
            WHERE decision IS NULL;
        REVOKE ALL ON catalog.proposals FROM PUBLIC;
        GRANT SELECT ON catalog.proposals TO idp_catalog_api;

        -- A person can switch all of their agents off, at once and without the sign-in server. No row means on:
        -- whoever connects an agent has just agreed to it.
        CREATE TABLE catalog.agent_access (
            issuer text NOT NULL,
            subject text NOT NULL,
            allowed boolean NOT NULL,
            changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (issuer,subject)
        );
        REVOKE ALL ON catalog.agent_access FROM PUBLIC;
        GRANT SELECT ON catalog.agent_access TO idp_catalog_api;

        -- Whoever switches them off does not want to decide about their open proposals any more either.
        CREATE FUNCTION catalog.allow_agents(p_issuer text,p_subject text,p_allowed boolean)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        BEGIN
            -- A proposal that comes in this moment waits, and then finds out.
            PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('proposals',p_issuer,p_subject)::text,0));
            INSERT INTO catalog.agent_access(issuer,subject,allowed) VALUES(p_issuer,p_subject,p_allowed)
                ON CONFLICT (issuer,subject) DO UPDATE SET allowed=excluded.allowed,changed_at=clock_timestamp()
                    WHERE agent_access.allowed<>excluded.allowed;
            IF NOT p_allowed THEN
                UPDATE catalog.proposals SET decision='withdrawn',decided_at=clock_timestamp()
                    WHERE issuer=p_issuer AND subject=p_subject AND decision IS NULL;
            END IF;
            RETURN p_allowed;
        END $$;
        REVOKE ALL ON FUNCTION catalog.allow_agents(text,text,boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.allow_agents(text,text,boolean) TO idp_catalog_api;

        -- Whoever could make the request may have an agent that proposes it. The same proposal twice is one.
        CREATE FUNCTION catalog.propose(p_issuer text,p_subject text,p_agent text,p_team text,p_service uuid,
            p_kind text,p_request jsonb,p_digest text,p_reason text)
        RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE team uuid; may text; made uuid;
        BEGIN
            SELECT t.id,m.role INTO team,may FROM catalog.teams t JOIN catalog.memberships m ON m.team_id=t.id
                WHERE t.slug=p_team AND m.issuer=p_issuer AND m.subject=p_subject;
            IF may IS DISTINCT FROM 'writer' THEN RAISE EXCEPTION 'TEAM_WRITE_REQUIRED'; END IF;
            IF p_service IS NOT NULL AND NOT EXISTS(SELECT 1 FROM catalog.services WHERE id=p_service AND team_id=team)
                THEN RAISE EXCEPTION 'SERVICE_NOT_FOUND'; END IF;
            -- An agent can ask several times at once, and the count below has to be right.
            PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('proposals',p_issuer,p_subject)::text,0));
            IF EXISTS(SELECT 1 FROM catalog.agent_access WHERE issuer=p_issuer AND subject=p_subject AND NOT allowed)
                THEN RAISE EXCEPTION 'AGENTS_SWITCHED_OFF'; END IF;
            UPDATE catalog.proposals SET decision='expired',decided_at=expires_at
                WHERE issuer=p_issuer AND subject=p_subject AND decision IS NULL AND expires_at<=clock_timestamp();
            SELECT id INTO made FROM catalog.proposals WHERE team_id=team AND issuer=p_issuer AND subject=p_subject
                AND digest=p_digest AND decision IS NULL;
            IF made IS NOT NULL THEN RETURN made; END IF;
            -- An agent that has lost its way must not bury the one proposal that matters.
            IF (SELECT count(*) FROM catalog.proposals WHERE issuer=p_issuer AND subject=p_subject
                AND decision IS NULL)>=5 THEN RAISE EXCEPTION 'TOO_MANY_PROPOSALS'; END IF;
            INSERT INTO catalog.proposals(team_id,service_id,issuer,subject,agent,kind,request,digest,reason)
                VALUES(team,p_service,p_issuer,p_subject,p_agent,p_kind,p_request,p_digest,p_reason)
                RETURNING id INTO made;
            RETURN made;
        END $$;
        REVOKE ALL ON FUNCTION catalog.propose(text,text,text,text,uuid,text,jsonb,text,text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.propose(text,text,text,text,uuid,text,jsonb,text,text) TO idp_catalog_api;

        -- Every writer of the team may decide. Only the person for whom the agent works can take it back. The
        -- digest is that of what the person has read. Deciding the same twice changes nothing.
        CREATE FUNCTION catalog.decide_proposal(p_issuer text,p_subject text,p_id uuid,p_decision text,p_digest text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        DECLARE one catalog.proposals; may text;
        BEGIN
            SELECT p.* INTO one FROM catalog.proposals p WHERE p.id=p_id FOR UPDATE;
            SELECT role INTO may FROM catalog.memberships
                WHERE team_id=one.team_id AND issuer=p_issuer AND subject=p_subject;
            IF may IS NULL OR (p_decision='withdrawn' AND (one.issuer,one.subject)<>(p_issuer,p_subject))
                THEN RAISE EXCEPTION 'PROPOSAL_NOT_FOUND'; END IF;
            IF may<>'writer' THEN RAISE EXCEPTION 'TEAM_WRITE_REQUIRED'; END IF;
            IF p_decision IS NULL OR p_decision NOT IN ('confirmed','declined','withdrawn')
                THEN RAISE EXCEPTION 'UNKNOWN_DECISION'; END IF;
            IF one.decision=p_decision THEN RETURN to_jsonb(one); END IF;
            IF one.decision IS NOT NULL OR one.expires_at<=clock_timestamp()
                THEN RAISE EXCEPTION 'PROPOSAL_CLOSED'; END IF;
            IF p_decision='confirmed' AND one.digest IS DISTINCT FROM p_digest
                THEN RAISE EXCEPTION 'PROPOSAL_CHANGED'; END IF;
            UPDATE catalog.proposals SET decision=p_decision,decided_at=clock_timestamp()
                WHERE id=p_id RETURNING * INTO one;
            RETURN to_jsonb(one);
        END $$;
        REVOKE ALL ON FUNCTION catalog.decide_proposal(text,text,uuid,text,text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.decide_proposal(text,text,uuid,text,text) TO idp_catalog_api;

        -- Release exactly this commit of an own app. If its branch has moved on when the work starts, nothing
        -- goes online: the person has read another version.
        CREATE FUNCTION catalog.accept_commit_release(p_issuer text,p_subject text,p_service uuid,p_key text,
            p_generation bigint,p_commit text)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        BEGIN
            IF p_commit IS NULL OR p_commit !~ '^[a-f0-9]{40}$' OR NOT EXISTS(
                SELECT 1 FROM catalog.services WHERE id=p_service AND template='own-app')
                THEN RAISE EXCEPTION 'SERVICE_CHANGE_PROFILE_UNSUPPORTED'; END IF;
            RETURN catalog.accept_service_change(p_issuer,p_subject,p_service,p_key,'release',p_generation,NULL,
                jsonb_build_object('only_commit',p_commit));
        END $$;
        REVOKE ALL ON FUNCTION catalog.accept_commit_release(text,text,uuid,text,bigint,text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.accept_commit_release(text,text,uuid,text,bigint,text) TO idp_catalog_api;

        -- Name the request that came out of a confirmed proposal. Both are saved in one transaction.
        CREATE FUNCTION catalog.fulfil_proposal(p_id uuid,p_operation uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,catalog,pg_temp AS $$
        BEGIN
            UPDATE catalog.proposals p SET operation_id=o.id FROM catalog.operations o
                WHERE p.id=p_id AND p.decision='confirmed' AND p.operation_id IS NULL AND o.id=p_operation
                AND o.team_id=p.team_id AND o.idempotency_key='proposal-'||p.id;
            IF NOT FOUND THEN RAISE EXCEPTION 'PROPOSAL_CLOSED'; END IF;
        END $$;
        REVOKE ALL ON FUNCTION catalog.fulfil_proposal(uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION catalog.fulfil_proposal(uuid,uuid) TO idp_catalog_api;
    """)


def downgrade():
    raise RuntimeError("The proposals say who confirmed what. They require a reviewed forward repair")
