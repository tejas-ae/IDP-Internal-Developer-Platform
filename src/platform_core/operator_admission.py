"""Durable admission for cooperating operator Terraform launches in one catalog.

There is no timeout, clearing or PID-based recovery. An uncertain launch or failed
apply remains blocked. Only the removal run that claimed a service's reserved lock can
close its own interrupted launch and plan again. Native Terraform locking stays enabled
independently.
"""

from copy import deepcopy

from psycopg.types.json import Jsonb

from platform_core.deletion_inventory import checksum, require


class OperatorAdmission:
    def __init__(self, pool, backend, binding, attempt, command, *, removal=None):
        self.pool, self.revision, self.poisoned = pool, None, False
        self.journal = {
            "schema": 1,
            "backend": deepcopy(backend),
            "binding": deepcopy(binding),
            "attempt": attempt,
            "command_sha256": checksum(command),
            "status": "starting",
            "pid": None,
            "returncode": None,
            **({} if removal is None else {"removal_id": removal}),
        }
        self._save(self.journal)

    @classmethod
    def reopen(cls, pool, backend, removal):
        """Return this removal's unfinished launch for the service state key, or None."""
        with pool.connection() as c, c.transaction():
            row = c.execute(
                "SELECT revision,journal FROM catalog.operator_launch_journals "
                "WHERE bucket=%s AND state_key=%s ORDER BY revision DESC LIMIT 1",
                (backend["bucket"], backend["key"]),
            ).fetchone()
        if row is None or row[1]["status"] not in {"starting", "running"}:
            return None
        require(row[1].get("removal_id") == removal, "operator_admission_reconciliation_required")
        launch = cls.__new__(cls)
        launch.pool, launch.poisoned = pool, False
        launch.revision, launch.journal = row
        return launch

    def _save(self, journal):
        require(not self.poisoned, "operator_admission_reconciliation_required")
        self.poisoned = True
        with self.pool.connection() as c, c.transaction():
            row = c.execute(
                "SELECT catalog.save_operator_launch(%s,%s)", (self.revision, Jsonb(journal))
            ).fetchone()[0]
        require(row["journal"] == journal, "operator_admission_reply_changed")
        require(
            type(row["revision"]) is int
            and row["revision"] > 0
            and (self.revision is None or row["revision"] == self.revision + 1),
            "operator_admission_revision_changed",
        )
        self.revision, self.journal, self.poisoned = row["revision"], deepcopy(journal), False

    def running(self, pid):
        require(self.journal["status"] == "starting", "operator_admission_not_starting")
        require(type(pid) is int and pid > 0, "operator_admission_pid")
        self._save({**self.journal, "status": "running", "pid": pid})

    def finish(self, returncode):
        require(self.journal["status"] == "running", "operator_admission_not_running")
        require(type(returncode) is int, "operator_admission_exit_required")
        self._save(
            {
                **self.journal,
                "status": "completed" if returncode == 0 else "failed",
                "returncode": returncode,
            }
        )

    def abandon(self):
        """The launch has ended, or never began, and nobody saw its result."""
        self._save({**self.journal, "status": "abandoned"})
