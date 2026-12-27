"""Find what developers requested in the portal, and keep the requests apart.

A dispatcher takes the oldest delivery that belongs to nobody yet. Without a reservation, the dispatcher
of one service could therefore start the request of another one.
"""

import json

from psycopg.errors import RaiseException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from platform_core.endpoint_verification import base_address
from platform_core.templates import WEB

WAITING = """
    SELECT o.id::text AS operation_id, s.id::text AS service_id, s.name, t.slug AS team, o.accepted_at,
           s.template, coalesce(o.request->'inputs', '{}'::jsonb) AS inputs, o.request->>'database' AS database
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.outbox b ON b.operation_id = o.id
    WHERE o.kind = 'create' AND o.state = 'accepted' AND s.desired_state = 'present'
        AND b.attempts = 0 AND b.delivered_at IS NULL AND b.quarantined_at IS NULL
        AND (b.workflow_type = 'TerraformServiceV1' OR (
            s.template IN ('python-http', 'own-app') AND b.dispatch_state = 'ready'
            AND b.workflow_type IN ('ServiceRequestWorkflowV1', 'AwsServiceRequestWorkflowV1')
            AND (b.workflow_namespace IS NULL
                OR b.workflow_namespace = 'complete-' || left(replace(s.id::text, '-', ''), 12))))
    ORDER BY o.accepted_at, o.id
"""
STOPPED = """
    SELECT o.id::text AS operation_id, s.id::text AS service_id, s.name, t.slug AS team, s.template
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = s.team_id
    WHERE o.kind = 'create' AND o.state IN ('running', 'succeeded') AND s.desired_state = 'present'
        AND s.template IN ('python-http', 'own-app')
    ORDER BY o.accepted_at, o.id
"""
RELEASES = """
    SELECT o.id::text AS operation_id, s.id::text AS service_id, s.name, t.slug AS team, o.accepted_at,
           s.template, o.generation, o.state, o.execution_step, o.request->>'source_commit' AS source_commit,
           o.request->>'version_of' AS version_of, o.request->>'trigger' AS trigger,
           o.request->>'only_commit' AS only_commit, o.request ? 'database' AS changes_database,
           catalog.database_of(o.id)#>>'{database,service_id}' AS database,
           EXISTS(SELECT 1 FROM catalog.git_publications g WHERE g.operation_id = o.id) AS written
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.outbox b ON b.operation_id = o.id
    WHERE o.kind = 'release' AND o.state IN ('accepted', 'running') AND s.desired_state = 'present'
        AND b.workflow_type = 'AwsServiceReleaseWorkflowV1' AND b.quarantined_at IS NULL
    ORDER BY o.accepted_at, o.id
"""
# Own apps that release every push, as long as nothing else is going on with them.
AUTOMATIC = """
    SELECT s.id::text AS service_id, s.name, t.slug AS team, s.template, app->>'repository' AS repository,
           app->>'branch' AS branch, a.seen_commit, catalog.last_built(s.id) AS built_commit
    FROM catalog.automatic_releases a
    JOIN catalog.services s ON s.id = a.service_id
    JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.operations o ON o.service_id = s.id AND o.generation = s.generation
    CROSS JOIN LATERAL catalog.own_app(s.id) AS app
    WHERE a.enabled AND s.desired_state = 'present' AND o.kind IN ('create', 'release')
        AND (o.state = 'succeeded' OR (o.state = 'failed' AND o.kind = 'release'))
    ORDER BY s.created_at, s.id
"""
DELETIONS = """
    SELECT o.id::text AS operation_id, s.id::text AS service_id, s.name, t.slug AS team, o.accepted_at,
           s.template, o.state, o.execution_step,
           EXISTS(SELECT 1 FROM catalog.delete_executions e WHERE e.operation_id = o.id) AS activated
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = s.team_id
    JOIN catalog.outbox b ON b.operation_id = o.id
    WHERE o.kind = 'delete' AND o.state IN ('accepted', 'running') AND s.desired_state = 'absent'
        AND b.workflow_type IN ('AwsServiceDeleteWorkflowV1', 'TerraformServiceV1') AND b.quarantined_at IS NULL
    ORDER BY o.accepted_at, o.id
"""
ON_AWS = """
    SELECT s.id::text AS service_id, s.template, coalesce((SELECT o.request->'inputs' FROM catalog.operations o
        WHERE o.service_id = s.id AND o.kind = 'create'), '{}'::jsonb) AS inputs
    FROM catalog.services s
    WHERE EXISTS (
        SELECT 1 FROM catalog.operations o JOIN catalog.outbox b ON b.operation_id = o.id
        WHERE o.service_id = s.id AND b.attempts > 0
            AND (b.workflow_type LIKE 'AwsService%' OR b.workflow_type = 'TerraformServiceV1'))
    AND NOT EXISTS (
        SELECT 1 FROM catalog.operations o
        WHERE o.service_id = s.id AND o.kind = 'delete' AND o.state = 'succeeded')
"""


def key(service_id: str) -> str:
    """The short name that containers, branches and accounts of this service share."""
    return service_id.replace("-", "")[:12]


def namespace(service_id: str) -> str:
    return "complete-" + key(service_id)


def _rows(pool, query) -> list[dict]:
    with pool.connection() as connection, connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(query).fetchall()


def waiting(pool) -> list[dict]:
    """Requests that nobody has started, oldest first."""
    return _rows(pool, WAITING)


def write_down(pool, kinds: list[str], waits: dict[str, str], seconds: int) -> None:
    """What the program that takes requests says about them, for the portal and for agents. Only the newest word counts."""
    with pool.connection() as connection:
        connection.execute(
            """INSERT INTO catalog.watch (kinds, waits, good_until)
               VALUES (%s, %s, clock_timestamp() + make_interval(secs => %s))
               ON CONFLICT (only_one) DO UPDATE SET kinds = excluded.kinds, waits = excluded.waits,
                   looked_at = clock_timestamp(), good_until = excluded.good_until""",
            (list(kinds), Jsonb(waits), seconds),
        )


def stopped_creations(pool) -> list[dict]:
    """Web services whose creation was started. Whether it can be continued is in the operator's records."""
    return _rows(pool, STOPPED)


def deletions(pool) -> list[dict]:
    """Every deletion that is not finished. Nobody has started one whose step is still `accepted`."""
    return _rows(pool, DELETIONS)


def releases(pool) -> list[dict]:
    """Every release that is not finished. `written` says that its new version is already in Git."""
    return _rows(pool, RELEASES)


def automatic(pool) -> list[dict]:
    """Own apps whose next push is released by itself, with the last commit that was looked at."""
    return _rows(pool, AUTOMATIC)


def release_push(pool, service_id: str, commit: str) -> dict | None:
    """Ask for the release of a push, in the name of whoever switched that on. None if it is not possible.

    Then it is not new, or somebody asked for something else a moment ago. The next look finds out.
    """
    try:
        with pool.connection() as connection:
            return connection.execute("SELECT catalog.release_push(%s,%s)", (service_id, commit)).fetchone()[
                0
            ]
    except RaiseException:
        return None


def unused_databases(pool, service_id: str | None = None) -> list[dict]:
    """What was made for apps in their databases and no version needs any more.

    Named by its service, also what a deleted app has left. Its own deletion asks for that.
    """
    with pool.connection() as connection, connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(
            "SELECT operation_id::text, service_id::text, database_id::text, lock_user, close_way "
            "FROM catalog.unused_app_databases(%s)",
            (service_id,),
        ).fetchall()


def forget_database(pool, operation_id: str) -> None:
    """The user is locked, and its Secret and its rule are gone. There is nothing left to do."""
    with pool.connection() as connection:
        connection.execute(
            "UPDATE catalog.app_databases SET closed_at = clock_timestamp() "
            "WHERE operation_id = %s AND closed_at IS NULL",
            (operation_id,),
        )


def return_release(pool, operation_id: str, reason: str) -> bool:
    """Close a release whose version is not healthy and ask for the last good one. False if a person is needed."""
    try:
        with pool.connection() as connection:
            connection.execute("SELECT catalog.return_release(%s,%s)", (operation_id, reason))
    except RaiseException:
        return False
    return True


def reserve(pool) -> list[dict]:
    """Give every waiting web service its own workflow namespace. Doing it again changes nothing.

    The other kinds of services have no dispatcher, so nobody can take their requests by mistake.
    """
    found = waiting(pool)
    with pool.connection() as connection:
        for request in found:
            if request["template"] not in WEB:
                continue
            own = namespace(request["service_id"])
            connection.execute(
                "SELECT catalog.route_cloud_request(%s,%s,%s)", (request["operation_id"], own, own)
            )
    return found


def on_aws(pool) -> list[dict]:
    """What exists on AWS or is being created right now. A removal counts only when it is finished."""
    return _rows(pool, ON_AWS)


def _show(pool, operation_id, step, states) -> bool:
    with pool.connection() as connection:
        changed = connection.execute(
            "UPDATE catalog.operations SET execution_step = %s WHERE id = %s AND state = ANY(%s)",
            (step, operation_id, states),
        )
        return changed.rowcount == 1


def begin(pool, operation_id: str) -> bool:
    """Show in the portal that the work has started, and take the request. False if it was cancelled."""
    return _show(pool, operation_id, "preparing", ["accepted"])


def begin_build(pool, operation_id: str) -> bool:
    """Show in the portal that the app of a developer is being built and tested. Nothing was created yet."""
    return _show(pool, operation_id, "building", ["accepted"])


def wait_again(pool, operation_id: str) -> None:
    """The build is over. Whatever comes next begins like a new request."""
    _show(pool, operation_id, "accepted", ["accepted"])


def begin_deletion(pool, operation_id: str) -> None:
    """The same for a deletion, also when it continues after an interruption."""
    _show(pool, operation_id, "preparing", ["accepted"])
    _show(pool, operation_id, "waiting_deletion", ["running"])


def begin_release(pool, operation_id: str) -> None:
    """The same for a release."""
    _show(pool, operation_id, "preparing", ["accepted"])
    _show(pool, operation_id, "waiting_deployment", ["running"])


def close_release(pool, operation_id: str, reason: str) -> bool:
    """End a release that has changed nothing yet, so the running version stays. False once it is in Git."""
    try:
        with pool.connection() as connection:
            connection.execute("SELECT catalog.close_release(%s,%s)", (operation_id, reason))
    except RaiseException as error:
        if error.diag.message_primary != "RELEASE_ALREADY_WRITTEN":
            raise
        return False
    return True


def needs_a_look(pool, operation_id: str) -> None:
    """Show in the portal that the work stopped and a person has to look at it."""
    _show(pool, operation_id, "reconciliation_required", ["accepted", "running"])


def address(result) -> str | None:
    """The public address of a finished web service, without the path of its health check."""
    endpoint = (result if isinstance(result, dict) else json.loads(result or "{}")).get("endpoint")
    return base_address(endpoint) if isinstance(endpoint, str) else None
