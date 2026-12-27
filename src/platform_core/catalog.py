"""Persist acceptance and the workflow handoff in the same transaction."""

import json
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from psycopg.errors import RaiseException, UniqueViolation
from psycopg_pool import ConnectionPool

from platform_core.operation_evidence import recorded_steps

# What a developer calls the version. For an own app this is a commit of its own repository. A release of
# the platform's web service learns its commit when the work starts.
VERSION = """coalesce(build.app_commit, o.request->>'source_commit', (SELECT e.source_commit
    FROM catalog.release_executions e WHERE e.operation_id = o.id)) AS requested_source_commit"""
# The last build of an own app. It has a reason only if it failed. An earlier version was built long ago.
LAST_BUILD = """LEFT JOIN LATERAL (SELECT a.app_commit, a.reason, a.reason IS NULL AS passed FROM catalog.app_builds a
    WHERE a.operation_id = coalesce((o.request->>'version_of')::uuid, o.id)
    ORDER BY a.built_at DESC LIMIT 1) build ON true"""
# What started a release: a push, or the platform itself, because the version after this one was not healthy.
STARTED_BY = """o.request->>'trigger' AS trigger, o.request->>'version_of' AS version_of,
    o.request->>'because' AS because,
    (SELECT p.agent FROM catalog.proposals p WHERE p.operation_id = o.id) AS proposed_by"""
# What the program that takes requests says about one that waits. After `good_until`, nobody is looking any more.
# NULL if no such program has ever run here, as in local development. Then nobody knows, and nobody says so.
WAITS = """CASE WHEN o.state = 'accepted' AND o.execution_step = 'accepted' THEN (SELECT jsonb_build_object(
        'by_itself', s.template = ANY (w.kinds), 'because', w.waits->>(o.id::text),
        'watched', w.good_until > clock_timestamp(), 'looked_at', w.looked_at) FROM catalog.watch w) END AS waits"""
# The database that an app uses, and the apps that use a database. NULL for every other kind of service.
DATABASE = """CASE WHEN s.template = 'own-app' THEN (SELECT jsonb_build_object('id', d.id, 'name', d.name)
        FROM catalog.services d WHERE d.id::text = (SELECT c.request->>'database' FROM catalog.operations c
            WHERE c.service_id = s.id AND c.request ? 'database' AND c.state = 'succeeded'
            ORDER BY c.generation DESC LIMIT 1)) END AS database,
    CASE WHEN s.template = 'postgres-database' THEN (SELECT coalesce(jsonb_agg(
        jsonb_build_object('id', a.service_id, 'name', a.name) ORDER BY a.name), '[]'::jsonb)
        FROM catalog.apps_using(s.id) a) END AS used_by"""
# What a request does with the database of its app: connect it to this one, or end its use (then the name is
# missing). A request that says nothing about it keeps what was there.
CHOICE = """o.request ? 'database' AS changes_database,
    (SELECT d.name FROM catalog.services d WHERE d.id::text = o.request->>'database') AS chosen_database"""
# Whether every push of an own app is released. NULL for every other kind of service.
EVERY_PUSH = """CASE WHEN s.template = 'own-app' THEN coalesce((SELECT a.enabled FROM catalog.automatic_releases a
    WHERE a.service_id = s.id), false) END AS every_push"""
# Where the code of an own app comes from. NULL for every other kind of service.
SOURCE = """CASE WHEN s.template = 'own-app' THEN (SELECT jsonb_build_object(
        'repository', first.request#>>'{inputs,repository}', 'branch', first.request#>>'{inputs,branch}')
    FROM catalog.operations first WHERE first.service_id = s.id AND first.kind = 'create') END AS source"""

# When a service began to cost something, and when that ended: from the moment in which the work on AWS began
# until its removal was proven. A request that nobody has started costs nothing, and neither does one that
# only ran in local development. The operator's program counts the same way before it starts another one.
PAID = """SELECT s.id AS service_id, t.slug AS team, s.name, s.template,
        coalesce(o.request->'inputs', '{}'::jsonb) AS inputs, coalesce(b.delivered_at, o.accepted_at) AS since,
        (SELECT d.finished_at FROM catalog.operations d
            WHERE d.service_id = s.id AND d.kind = 'delete' AND d.state = 'succeeded') AS until
    FROM catalog.services s JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.memberships m ON m.team_id = s.team_id
    JOIN catalog.operations o ON o.service_id = s.id AND o.kind = 'create'
    JOIN catalog.outbox b ON b.operation_id = o.id
    WHERE m.issuer = %s AND m.subject = %s AND b.attempts > 0
        AND (b.workflow_type LIKE 'AwsService%%' OR b.workflow_type = 'TerraformServiceV1')
    ORDER BY since DESC, s.id LIMIT 1000"""

# What agents have proposed for the teams of this user. `yours` says that the agent works for this user.
PROPOSALS = """SELECT p.id, t.slug AS team, p.service_id, s.name AS service, p.agent, p.kind, p.request,
        p.digest, p.reason, p.proposed_at, p.expires_at, p.decided_at, p.operation_id,
        (p.issuer = m.issuer AND p.subject = m.subject) AS yours,
        coalesce(p.decision, CASE WHEN p.expires_at <= clock_timestamp() THEN 'expired' ELSE 'open' END) AS state,
        (SELECT d.name FROM catalog.services d WHERE d.id::text = p.request->>'database') AS database,
        (SELECT v.generation FROM catalog.operations v WHERE v.id::text = p.request->>'version_of') AS version
    FROM catalog.proposals p JOIN catalog.teams t ON t.id = p.team_id
    JOIN catalog.memberships m ON m.team_id = p.team_id
    LEFT JOIN catalog.services s ON s.id = p.service_id
    WHERE m.issuer = %s AND m.subject = %s"""


class Forbidden(Exception):
    pass


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


CONFLICTS = {
    "REQUEST_KEY_CONFLICT": "This request key was already used with different inputs",
    "SERVICE_GENERATION_CONFLICT": "Service generation changed; inspect it before a new request",
    "SERVICE_ALREADY_ABSENT": "Service removal was already requested",
    "SERVICE_CHANGE_NOT_READY": "The current service operation must succeed before another change",
    "SERVICE_CHANGE_PROFILE_UNSUPPORTED": "This kind of service does not support that change",
    "DATABASE_NOT_AVAILABLE": "Choose a PostgreSQL database of the same team that is ready",
    "DATABASE_UNCHANGED": "This is what the app uses already",
    "SERVICE_STILL_EXISTS": "Only a deleted or cancelled service can go into the archive",
    "PROPOSAL_CLOSED": "This proposal is not open any more",
    "PROPOSAL_CHANGED": "This is not the proposal that you have read. Load it again",
    "TOO_MANY_PROPOSALS": "Five proposals are waiting for a decision already",
    "AGENTS_SWITCHED_OFF": "The person you work for has switched agents off",
    "VERSION_NOT_AVAILABLE": "Only a version that was online before and is not online now can come back",
    "GIT_WRITER_UNRESOLVED": "Reconcile the pending Git write before changing the service",
    "APPLICATION_WRITER_UNRESOLVED": "Reconcile the pending Application write before changing the service",
}


@contextmanager
def explained():
    """The catalog refuses a change with a code. The API answers with what it means."""
    try:
        yield
    except RaiseException as error:
        code = error.diag.message_primary
        if code in {"SERVICE_NOT_FOUND", "PROPOSAL_NOT_FOUND"}:
            raise NotFound() from error
        if code == "TEAM_WRITE_REQUIRED":
            raise Forbidden() from error
        if code == "DATABASE_IN_USE":
            apps = error.diag.message_detail.split(", ")
            use = "uses" if len(apps) == 1 else "use"
            raise Conflict(f"{' and '.join(apps)} {use} this database. Disconnect it there first") from error
        if code in CONFLICTS:
            raise Conflict(CONFLICTS[code]) from error
        raise


def digest(value) -> str:
    """The checksum of a request, whatever the order of its fields is."""
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def went_back(result) -> bool:
    """Whether this version was not healthy, so that the platform brought the one from before back."""
    return isinstance(result, dict) and result.get("status") == "returned"


class Catalog:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def teams(self, issuer: str, subject: str) -> list[dict]:
        with self.pool.connection() as connection:
            return connection.execute(
                """SELECT t.slug, m.role FROM catalog.teams t
                   JOIN catalog.memberships m ON m.team_id = t.id
                   WHERE m.issuer = %s AND m.subject = %s ORDER BY t.slug""",
                (issuer, subject),
            ).fetchall()

    def known(self, issuer: str, subject: str, key: str) -> bool:
        """Whether a request with this key was accepted before."""
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT EXISTS(SELECT 1 FROM catalog.operations "
                "WHERE issuer = %s AND subject = %s AND idempotency_key = %s) AS known",
                (issuer, subject, key),
            ).fetchone()["known"]

    def create(self, issuer: str, subject: str, key: str, request: dict) -> dict:
        with explained(), self.pool.connection() as connection:
            return self._create(connection, issuer, subject, key, request)

    @staticmethod
    def _create(connection, issuer: str, subject: str, key: str, request: dict) -> dict:
        canonical = json.dumps(request, sort_keys=True, separators=(",", ":"))
        fingerprint = digest(request)
        with connection.transaction():
            membership = connection.execute(
                """SELECT t.id, m.role FROM catalog.teams t
                   JOIN catalog.memberships m ON m.team_id = t.id
                   WHERE t.slug = %s AND m.issuer = %s AND m.subject = %s""",
                (request["team"], issuer, subject),
            ).fetchone()
            if membership is None or membership["role"] != "writer":
                raise Forbidden()

            # Serialize retries even before a service row exists. Hash collisions only add waiting.
            connection.execute(
                """SELECT pg_advisory_xact_lock(hashtextextended(
                   jsonb_build_array(%s::uuid,%s::text,%s::text,%s::text)::text,0))""",
                (membership["id"], issuer, subject, key),
            )
            previous = connection.execute(
                """SELECT id AS operation_id, service_id, state, accepted_at, request_hash
                   FROM catalog.operations
                   WHERE team_id = %s AND issuer = %s AND subject = %s AND idempotency_key = %s""",
                (membership["id"], issuer, subject, key),
            ).fetchone()
            if previous:
                if previous.pop("request_hash") != fingerprint:
                    raise Conflict("This request key was already used with different inputs")
                return {**previous, "replayed": True}

            service_id, operation_id = uuid4(), uuid4()
            try:
                connection.execute(
                    """INSERT INTO catalog.services
                       (id, team_id, name, template, environment)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (
                        service_id,
                        membership["id"],
                        request["name"],
                        request["template"],
                        request["environment"],
                    ),
                )
            except UniqueViolation as error:
                raise Conflict(
                    "That service name is already reserved in this team and environment"
                ) from error
            operation = connection.execute(
                """INSERT INTO catalog.operations
                   (id, service_id, team_id, issuer, subject, idempotency_key, request_hash,
                    request, workflow_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                   RETURNING id AS operation_id, service_id, state, accepted_at""",
                (
                    operation_id,
                    service_id,
                    membership["id"],
                    issuer,
                    subject,
                    key,
                    fingerprint,
                    canonical,
                    f"service-{service_id}-generation-1",
                ),
            ).fetchone()
            connection.execute("INSERT INTO catalog.outbox (operation_id) VALUES (%s)", (operation_id,))
            return {**operation, "replayed": False}

    def change(
        self,
        issuer: str,
        subject: str,
        service_id: UUID,
        key: str,
        kind: str,
        expected_generation: int,
        source_commit: str | None = None,
    ) -> dict:
        with explained(), self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.accept_service_change(%s,%s,%s,%s,%s,%s,%s) AS accepted",
                (issuer, subject, service_id, key, kind, expected_generation, source_commit),
            ).fetchone()["accepted"]

    def earlier_version(
        self, issuer: str, subject: str, service_id: UUID, key: str, expected_generation: int, version: UUID
    ) -> dict:
        """Ask for a version that was online before, by the request that brought it online then."""
        with explained(), self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.accept_earlier_version(%s,%s,%s,%s,%s,%s) AS accepted",
                (issuer, subject, service_id, key, expected_generation, version),
            ).fetchone()["accepted"]

    def use_database(
        self,
        issuer: str,
        subject: str,
        service_id: UUID,
        key: str,
        expected_generation: int,
        database: UUID | None,
    ) -> dict:
        """Release the running version once more, connected to this database or to none."""
        with explained(), self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.accept_database_change(%s,%s,%s,%s,%s,%s) AS accepted",
                (issuer, subject, service_id, key, expected_generation, database),
            ).fetchone()["accepted"]

    def agents_allowed(self, issuer: str, subject: str) -> bool:
        """Whether this person lets agents work. They do until they switch it off."""
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT NOT EXISTS(SELECT 1 FROM catalog.agent_access WHERE issuer = %s AND subject = %s "
                "AND NOT allowed) AS allowed",
                (issuer, subject),
            ).fetchone()["allowed"]

    def allow_agents(self, issuer: str, subject: str, allowed: bool) -> bool:
        """Let agents work for this person, or stop all of them and take back what they have proposed."""
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.allow_agents(%s,%s,%s) AS allowed", (issuer, subject, allowed)
            ).fetchone()["allowed"]

    def propose(
        self,
        issuer: str,
        subject: str,
        agent: str,
        kind: str,
        team: str,
        request: dict,
        reason: str,
        service_id: UUID | None = None,
    ) -> dict:
        """Write down what an agent wants to change. Nothing starts because of it."""
        content = {"kind": kind, "team": team, "service": str(service_id or ""), "request": request}
        with explained(), self.pool.connection() as connection:
            made = connection.execute(
                "SELECT catalog.propose(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s) AS id",
                (
                    issuer,
                    subject,
                    agent,
                    team,
                    service_id,
                    kind,
                    json.dumps(request),
                    digest(content),
                    reason,
                ),
            ).fetchone()["id"]
            # Only now is it certain that this user belongs to the team and may know its names.
            if (
                kind == "create"
                and connection.execute(
                    "SELECT EXISTS(SELECT 1 FROM catalog.services s JOIN catalog.teams t ON t.id = s.team_id "
                    "WHERE t.slug = %s AND s.name = %s AND s.environment = %s) AS taken",
                    (team, request["name"], request["environment"]),
                ).fetchone()["taken"]
            ):
                raise Conflict("That service name is already reserved in this team and environment")
        return self.proposal(issuer, subject, made)

    def proposals(self, issuer: str, subject: str, limit: int = 50) -> list[dict]:
        """The open ones first, then the newest."""
        with self.pool.connection() as connection:
            return connection.execute(
                PROPOSALS + " ORDER BY (p.decision IS NULL AND p.expires_at > clock_timestamp()) DESC, "
                "p.proposed_at DESC, p.id LIMIT %s",
                (issuer, subject, limit),
            ).fetchall()

    def proposal(self, issuer: str, subject: str, proposal: UUID) -> dict:
        with self.pool.connection() as connection:
            row = connection.execute(PROPOSALS + " AND p.id = %s", (issuer, subject, proposal)).fetchone()
        if row is None:
            raise NotFound()
        return row

    def confirm(self, issuer: str, subject: str, proposal: UUID, read: str) -> dict:
        """Make the request that was proposed, in the name of whoever says yes. A second yes changes nothing.

        `read` is the checksum of what this person has seen. The decision and the request are saved together:
        if the request is refused, the proposal stays open.
        """
        who, key = (issuer, subject), f"proposal-{proposal}"
        with explained(), self.pool.connection() as connection, connection.transaction():
            one = connection.execute(
                "SELECT catalog.decide_proposal(%s,%s,%s,'confirmed',%s) AS one", (*who, proposal, read)
            ).fetchone()["one"]
            if one["operation_id"]:
                return connection.execute(
                    "SELECT id AS operation_id, service_id, state, accepted_at, true AS replayed "
                    "FROM catalog.operations WHERE id = %s",
                    (one["operation_id"],),
                ).fetchone()
            request, service = one["request"], one["service_id"]
            if one["kind"] == "create":
                made = self._create(connection, *who, key, request)
            else:
                asked = (*who, service, key, request["expected_generation"])
                if one["kind"] == "database":
                    call, values = (
                        "accept_database_change(%s,%s,%s,%s,%s,%s::uuid)",
                        (*asked, request["database"]),
                    )
                elif request.get("version_of"):
                    call, values = (
                        "accept_earlier_version(%s,%s,%s,%s,%s,%s::uuid)",
                        (*asked, request["version_of"]),
                    )
                elif request.get("commit"):
                    call, values = "accept_commit_release(%s,%s,%s,%s,%s,%s)", (*asked, request["commit"])
                else:
                    call = "accept_service_change(%s,%s,%s,%s,'release',%s,NULL)"
                    values = asked
                made = connection.execute(f"SELECT catalog.{call} AS made", values).fetchone()["made"]
            connection.execute("SELECT catalog.fulfil_proposal(%s,%s)", (proposal, made["operation_id"]))
            return made

    def turn_down(self, issuer: str, subject: str, proposal: UUID, decision: str) -> dict:
        """A person declines a proposal, or an agent withdraws its own."""
        with explained(), self.pool.connection() as connection:
            connection.execute(
                "SELECT catalog.decide_proposal(%s,%s,%s,%s,NULL)", (issuer, subject, proposal, decision)
            )
        return self.proposal(issuer, subject, proposal)

    def release_every_push(self, issuer: str, subject: str, service_id: UUID, enabled: bool) -> dict:
        with explained(), self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.release_every_push(%s,%s,%s,%s) AS saved",
                (issuer, subject, service_id, enabled),
            ).fetchone()["saved"]

    def archive(self, issuer: str, subject: str, services: list[UUID], archived: bool) -> int:
        """Take deleted services out of the lists, or bring them back. The answer is how many were moved."""
        with explained(), self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.archive_services(%s,%s,%s,%s) AS moved", (issuer, subject, services, archived)
            ).fetchone()["moved"]

    def services(
        self, issuer: str, subject: str, limit: int, offset: int, archived: bool = False
    ) -> list[dict]:
        """The services of the user's teams without those in the archive, or only those."""
        with self.pool.connection() as connection:
            rows = connection.execute(
                f"""SELECT s.id, t.slug AS team, s.name, s.template, s.environment,
                          s.desired_state, s.generation, s.observed_health, s.observed_at, s.created_at,
                          {SOURCE}, {EVERY_PUSH}, {DATABASE}, build.reason AS operation_build_error,
                          build.passed AS operation_tested, o.id AS operation_id, o.kind AS operation_kind,
                          o.request->>'trigger' AS operation_trigger,
                          o.request->>'version_of' AS operation_version_of,
                          o.state AS operation_state, o.execution_step AS operation_step,
                          o.accepted_at AS operation_accepted_at, o.finished_at AS operation_finished_at,
                          o.workflow_run_id AS operation_run, o.result AS operation_result,
                          CASE WHEN b.quarantined_at IS NOT NULL THEN 'quarantined'
                               WHEN b.dispatch_state = 'held' THEN 'held'
                               WHEN b.delivered_at IS NOT NULL THEN 'delivered'
                               ELSE 'pending' END AS operation_delivery, a.archived_at
                   FROM catalog.services s JOIN catalog.teams t ON t.id = s.team_id
                   JOIN catalog.memberships m ON m.team_id = s.team_id
                   LEFT JOIN catalog.operations o ON o.service_id = s.id AND o.generation = s.generation
                   LEFT JOIN catalog.outbox b ON b.operation_id = o.id
                   LEFT JOIN catalog.archived_services a ON a.service_id = s.id
                   {LAST_BUILD}
                   WHERE m.issuer = %s AND m.subject = %s AND (a.service_id IS NOT NULL) = %s
                   ORDER BY s.created_at, s.id LIMIT %s OFFSET %s""",
                (issuer, subject, archived, limit, offset),
            ).fetchall()
        for row in rows:
            # The list says which steps are recorded. The result itself belongs to the single request.
            run, result = row.pop("operation_run"), row.pop("operation_result")
            row["operation_recorded_steps"] = recorded_steps(
                row["operation_kind"],
                row["operation_state"],
                run,
                result,
                bool(row.pop("operation_tested")),
            )
        return rows

    def paid(self, issuer: str, subject: str) -> list[dict]:
        """Every service that costs something or did so, with its settings and since when. The newest one first."""
        with self.pool.connection() as connection:
            return connection.execute(PAID, (issuer, subject)).fetchall()

    def starts(self, kinds) -> dict[str, str | None]:
        """How a request for each kind starts here: `by itself`, `by hand`, or `not now` while nobody is looking."""
        with self.pool.connection() as connection:
            row = connection.execute(
                "SELECT kinds, good_until > clock_timestamp() AS watched FROM catalog.watch"
            ).fetchone()
        if row is None:
            return dict.fromkeys(kinds)
        soon = "by itself" if row["watched"] else "not now"
        return {kind: soon if kind in row["kinds"] else "by hand" for kind in kinds}

    def service(self, issuer: str, subject: str, service_id: UUID) -> dict:
        with self.pool.connection() as connection:
            row = connection.execute(
                f"""SELECT s.id, t.slug AS team, s.name, s.template, s.environment,
                          s.desired_state, s.generation, s.observed_health, s.observed_at, s.created_at,
                          {SOURCE}, {EVERY_PUSH}, {DATABASE}, build.reason AS operation_build_error,
                          build.passed AS operation_tested, o.id AS operation_id, o.kind AS operation_kind,
                          o.request->>'trigger' AS operation_trigger,
                          o.request->>'version_of' AS operation_version_of,
                          o.state AS operation_state, o.execution_step AS operation_step, a.archived_at
                   FROM catalog.services s JOIN catalog.teams t ON t.id = s.team_id
                   JOIN catalog.memberships m ON m.team_id = s.team_id
                   JOIN catalog.operations o ON o.service_id = s.id AND o.generation = s.generation
                   LEFT JOIN catalog.archived_services a ON a.service_id = s.id
                   {LAST_BUILD}
                   WHERE s.id = %s AND m.issuer = %s AND m.subject = %s""",
                (service_id, issuer, subject),
            ).fetchone()
            if row is None:
                raise NotFound()
            row.pop("operation_tested")
            return row

    def operation(self, issuer: str, subject: str, operation_id: UUID) -> dict:
        with self.pool.connection() as connection:
            row = connection.execute(
                f"""SELECT o.id, o.service_id, o.kind, o.generation, o.state, o.accepted_at,
                          o.finished_at, o.result, o.workflow_id, o.workflow_run_id,
                          o.execution_step, b.attempts AS delivery_attempts, b.last_error_code AS delivery_error,
                          b.dispatch_state, {VERSION}, {SOURCE}, {STARTED_BY}, {CHOICE}, {WAITS},
                          build.reason AS build_error,
                          build.passed AS tested,
                          CASE WHEN b.quarantined_at IS NOT NULL THEN 'quarantined'
                               WHEN b.dispatch_state = 'held' THEN 'held'
                               WHEN b.delivered_at IS NOT NULL THEN 'delivered' ELSE 'pending' END AS delivery_status
                   FROM catalog.operations o JOIN catalog.outbox b ON b.operation_id = o.id
                   JOIN catalog.services s ON s.id = o.service_id
                   JOIN catalog.memberships m ON m.team_id = o.team_id
                   {LAST_BUILD}
                   WHERE o.id = %s AND m.issuer = %s AND m.subject = %s""",
                (operation_id, issuer, subject),
            ).fetchone()
            if row is None:
                raise NotFound()
            steps = recorded_steps(
                row["kind"], row["state"], row["workflow_run_id"], row["result"], bool(row.pop("tested"))
            )
            return row | {"recorded_steps": steps, "went_back": went_back(row["result"])}

    def service_operations(
        self, issuer: str, subject: str, service_id: UUID, limit: int, before_generation: int | None
    ) -> dict:
        with self.pool.connection() as connection:
            # One statement preserves the visibility check even for an empty page.
            rows = connection.execute(
                f"""SELECT history.* FROM catalog.services s
                   JOIN catalog.memberships m ON m.team_id = s.team_id
                   LEFT JOIN LATERAL (
                     SELECT o.id, o.service_id, o.kind, o.generation, o.state, o.accepted_at,
                            o.finished_at, o.workflow_id, o.workflow_run_id, o.execution_step,
                            b.attempts AS delivery_attempts, b.last_error_code AS delivery_error,
                            b.dispatch_state, o.result, {VERSION}, {STARTED_BY}, {CHOICE}, {WAITS},
                            build.reason AS build_error,
                            build.passed AS tested,
                            CASE WHEN b.quarantined_at IS NOT NULL THEN 'quarantined'
                                 WHEN b.dispatch_state = 'held' THEN 'held'
                                 WHEN b.delivered_at IS NOT NULL THEN 'delivered'
                                 ELSE 'pending' END AS delivery_status
                     FROM catalog.operations o JOIN catalog.outbox b ON b.operation_id = o.id
                     {LAST_BUILD}
                     WHERE o.service_id = s.id AND o.team_id = s.team_id
                       AND (%s::bigint IS NULL OR o.generation < %s)
                     ORDER BY o.generation DESC LIMIT %s
                   ) history ON true
                   WHERE s.id = %s AND m.issuer = %s AND m.subject = %s
                   ORDER BY history.generation DESC""",
                (before_generation, before_generation, limit + 1, service_id, issuer, subject),
            ).fetchall()
            if not rows:
                raise NotFound()
            rows = [row for row in rows if row["id"] is not None]
            for row in rows:
                result = row.pop("result")
                row["recorded_steps"] = recorded_steps(
                    row["kind"], row["state"], row["workflow_run_id"], result, bool(row.pop("tested"))
                )
                row["went_back"] = went_back(result)
            items = rows[:limit]
            return {
                "service_id": str(service_id),
                "items": items,
                "next_before_generation": items[-1]["generation"] if len(rows) > limit else None,
                "observed_at": datetime.now(UTC),
                "coverage": "operation_snapshots",
            }
