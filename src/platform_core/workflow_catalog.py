"""Runtime roles call constrained database functions instead of unrestricted writes."""

import json

from psycopg_pool import ConnectionPool

from platform_core.workflow_models import ActivityRef


class WorkflowCatalog:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def check_revision(self, revision: str) -> None:
        with self.pool.connection() as connection:
            row = connection.execute("SELECT version_num FROM catalog.alembic_version").fetchone()
            if row is None or row[0] != revision:
                raise RuntimeError("Run catalog migrations before starting workflow processes")

    def claim(self, token: str, namespace: str, queue: str, seconds: int) -> dict | None:
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.claim_delivery(%s, %s, %s, %s)", (token, namespace, queue, seconds)
            ).fetchone()[0]

    def acknowledge(self, message: dict, run_id: str) -> bool:
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.ack_delivery(%s, %s, %s, %s)",
                (message["operation_id"], message["lease_token"], run_id, message["workflow_namespace"]),
            ).fetchone()[0]

    def reject(self, message: dict, code: str, permanent: bool) -> bool:
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.fail_delivery(%s, %s, %s, %s)",
                (message["operation_id"], message["lease_token"], code, permanent),
            ).fetchone()[0]

    def action(self, ref: ActivityRef, action: str, result: dict | None = None) -> dict:
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.worker_action(%s, %s, %s, %s, %s, %s, %s::jsonb)",
                (
                    ref.operation.operation_id,
                    ref.operation.generation,
                    ref.operation.workflow_id,
                    ref.run_id,
                    ref.namespace,
                    action,
                    json.dumps(result) if result is not None else None,
                ),
            ).fetchone()[0]
