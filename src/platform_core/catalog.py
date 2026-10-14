"""Persist acceptance and the workflow handoff in the same transaction."""

import json
from hashlib import sha256
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool


class Forbidden(Exception):
    pass


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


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

    def create(self, issuer: str, subject: str, key: str, request: dict) -> dict:
        canonical = json.dumps(request, sort_keys=True, separators=(",", ":"))
        fingerprint = sha256(canonical.encode()).hexdigest()
        lock_input = json.dumps([issuer, subject, request["team"], key])
        lock_id = int.from_bytes(sha256(lock_input.encode()).digest()[:8], "big", signed=True)
        with self.pool.connection() as connection, connection.transaction():
            membership = connection.execute(
                """SELECT t.id, m.role FROM catalog.teams t
                   JOIN catalog.memberships m ON m.team_id = t.id
                   WHERE t.slug = %s AND m.issuer = %s AND m.subject = %s""",
                (request["team"], issuer, subject),
            ).fetchone()
            if membership is None or membership["role"] != "writer":
                raise Forbidden()

            # Serialize retries even before a service row exists. Hash collisions only add waiting.
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))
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

    def services(self, issuer: str, subject: str, limit: int, offset: int) -> list[dict]:
        with self.pool.connection() as connection:
            return connection.execute(
                """SELECT s.id, t.slug AS team, s.name, s.template, s.environment,
                          s.desired_state, s.generation, s.observed_health, s.observed_at, s.created_at
                   FROM catalog.services s JOIN catalog.teams t ON t.id = s.team_id
                   JOIN catalog.memberships m ON m.team_id = s.team_id
                   WHERE m.issuer = %s AND m.subject = %s
                   ORDER BY s.created_at, s.id LIMIT %s OFFSET %s""",
                (issuer, subject, limit, offset),
            ).fetchall()

    def service(self, issuer: str, subject: str, service_id: UUID) -> dict:
        with self.pool.connection() as connection:
            row = connection.execute(
                """SELECT s.id, t.slug AS team, s.name, s.template, s.environment,
                          s.desired_state, s.generation, s.observed_health, s.observed_at, s.created_at,
                          o.id AS operation_id, o.state AS operation_state, o.execution_step AS operation_step
                   FROM catalog.services s JOIN catalog.teams t ON t.id = s.team_id
                   JOIN catalog.memberships m ON m.team_id = s.team_id
                   JOIN catalog.operations o ON o.service_id = s.id AND o.generation = s.generation
                   WHERE s.id = %s AND m.issuer = %s AND m.subject = %s""",
                (service_id, issuer, subject),
            ).fetchone()
            if row is None:
                raise NotFound()
            return row

    def operation(self, issuer: str, subject: str, operation_id: UUID) -> dict:
        with self.pool.connection() as connection:
            row = connection.execute(
                """SELECT o.id, o.service_id, o.kind, o.generation, o.state, o.accepted_at,
                          o.finished_at, o.result, o.workflow_id, o.workflow_run_id,
                          o.execution_step, b.attempts AS delivery_attempts, b.last_error_code AS delivery_error,
                          CASE WHEN b.quarantined_at IS NOT NULL THEN 'quarantined'
                               WHEN b.delivered_at IS NOT NULL THEN 'delivered' ELSE 'pending' END AS delivery_status
                   FROM catalog.operations o JOIN catalog.outbox b ON b.operation_id = o.id
                   JOIN catalog.memberships m ON m.team_id = o.team_id
                   WHERE o.id = %s AND m.issuer = %s AND m.subject = %s""",
                (operation_id, issuer, subject),
            ).fetchone()
            if row is None:
                raise NotFound()
            return row
