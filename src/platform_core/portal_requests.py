"""Find what developers requested in the portal, and keep the requests apart.

A dispatcher takes the oldest delivery that belongs to nobody yet. Without a reservation, the dispatcher
of one service could therefore start the request of another one.
"""

import json

from psycopg.rows import dict_row

WAITING = """
    SELECT o.id::text AS operation_id, s.id::text AS service_id, s.name, t.slug AS team, o.accepted_at
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.outbox b ON b.operation_id = o.id
    WHERE o.kind = 'create' AND o.state = 'accepted' AND s.desired_state = 'present'
        AND s.template = 'python-http' AND b.dispatch_state = 'ready'
        AND b.workflow_type IN ('ServiceRequestWorkflowV1', 'AwsServiceRequestWorkflowV1')
        AND b.attempts = 0 AND b.delivered_at IS NULL AND b.quarantined_at IS NULL
        AND (b.workflow_namespace IS NULL OR b.workflow_namespace = 'complete-' || left(replace(s.id::text, '-', ''), 12))
    ORDER BY o.accepted_at, o.id
"""
DELETIONS = """
    SELECT o.id::text AS operation_id, s.id::text AS service_id, s.name, t.slug AS team, o.accepted_at,
           o.state, o.execution_step,
           EXISTS(SELECT 1 FROM catalog.delete_executions e WHERE e.operation_id = o.id) AS activated
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.outbox b ON b.operation_id = o.id
    WHERE o.kind = 'delete' AND o.state IN ('accepted', 'running') AND s.desired_state = 'absent'
        AND b.workflow_type = 'AwsServiceDeleteWorkflowV1' AND b.quarantined_at IS NULL
    ORDER BY o.accepted_at, o.id
"""
ON_AWS = """
    SELECT s.id::text FROM catalog.services s
    WHERE s.desired_state = 'present' AND EXISTS (
        SELECT 1 FROM catalog.operations o JOIN catalog.outbox b ON b.operation_id = o.id
        WHERE o.service_id = s.id AND b.workflow_type LIKE 'AwsService%' AND b.attempts > 0)
"""


def key(service_id: str) -> str:
    """The short name that containers, branches and accounts of this service share."""
    return service_id.replace("-", "")[:12]


def namespace(service_id: str) -> str:
    return "complete-" + key(service_id)


def waiting(pool) -> list[dict]:
    """Requests that nobody has started, oldest first."""
    with pool.connection() as connection, connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(WAITING).fetchall()


def deletions(pool) -> list[dict]:
    """Every deletion that is not finished. Nobody has started one whose step is still `accepted`."""
    with pool.connection() as connection, connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(DELETIONS).fetchall()


def reserve(pool) -> list[dict]:
    """Give every waiting request its own workflow namespace. Doing it again changes nothing."""
    found = waiting(pool)
    with pool.connection() as connection:
        for request in found:
            own = namespace(request["service_id"])
            connection.execute(
                "SELECT catalog.route_cloud_request(%s,%s,%s)", (request["operation_id"], own, own)
            )
    return found


def on_aws(pool) -> list[str]:
    """The web services that exist on AWS or are being created right now."""
    with pool.connection() as connection:
        return [row[0] for row in connection.execute(ON_AWS).fetchall()]


def _show(pool, operation_id, step, states):
    with pool.connection() as connection:
        connection.execute(
            "UPDATE catalog.operations SET execution_step = %s WHERE id = %s AND state = ANY(%s)",
            (step, operation_id, states),
        )


def begin(pool, operation_id: str) -> None:
    """Show in the portal that the work has started. The workflow takes over from here."""
    _show(pool, operation_id, "preparing", ["accepted"])


def begin_deletion(pool, operation_id: str) -> None:
    """The same for a deletion, also when it continues after an interruption."""
    _show(pool, operation_id, "preparing", ["accepted"])
    _show(pool, operation_id, "waiting_deletion", ["running"])


def needs_a_look(pool, operation_id: str) -> None:
    """Show in the portal that the work stopped and a person has to look at it."""
    _show(pool, operation_id, "reconciliation_required", ["accepted", "running"])


def address(result) -> str | None:
    """The public address of a finished web service, without the path of its health check."""
    endpoint = (result if isinstance(result, dict) else json.loads(result or "{}")).get("endpoint")
    return endpoint.removesuffix("/health/ready") if isinstance(endpoint, str) else None
