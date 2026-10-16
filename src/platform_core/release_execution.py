"""Release-only catalog authority; no runner submission or cloud client."""

import json

from platform_core.workflow_catalog import WorkflowCatalog


class ReleaseCatalog(WorkflowCatalog):
    def action(self, ref, action, result=None):
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.release_worker_action(%s,%s,%s,%s,%s,%s,%s::jsonb)",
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
