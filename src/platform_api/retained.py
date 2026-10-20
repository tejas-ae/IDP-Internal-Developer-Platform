"""Pin a local, retained AWS catalog without adding a write surface."""

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_core.catalog import Catalog
from platform_core.catalog_maintenance import selected_databases
from platform_core.config import CATALOG_REVISION, Settings


class RetainedUnavailable(RuntimeError):
    pass


def checked_json(path: Path, expected: str) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise RetainedUnavailable("Retained catalog binding changed")
    return json.loads(raw)


def readonly(connection):
    connection.read_only = True


@dataclass(frozen=True)
class RetainedBinding:
    settings: Settings
    files: tuple[tuple[Path, str], ...]
    database_oid: int
    database_owner: str

    @classmethod
    def load(cls, settings: Settings, path: str):
        try:
            binding_path = Path(path).resolve()
            private = (settings.root / ".local").resolve()
            if not binding_path.is_relative_to(private):
                raise ValueError("Private binding required")
            raw = binding_path.read_bytes()
            binding = json.loads(raw)
            if binding["schema"] != 1:
                raise ValueError("Unsupported binding")
            selection_path = private / "catalog-cutover/current.json"
            journal_path = private / "cloud/aws-release-fixture.json"
            selection = checked_json(selection_path, binding["selection_sha256"])
            journal = checked_json(journal_path, binding["journal_sha256"])
            report_path = (settings.root / selection["report"]).resolve()
            if not report_path.is_relative_to(private):
                raise ValueError("Private receipt required")
            report = checked_json(report_path, binding["report_sha256"])
            database = selected_databases(settings, journal)["aws"]
            if not (
                selection["report_sha256"] == binding["report_sha256"]
                and report["success"] is True
                and report["target_revision"] == CATALOG_REVISION
                and report["canonical_catalog"] == database == binding["database"]
                and selection["source_commit"] == report["source_commit"]
                and selection["workers"] == report["workers"]
                and isinstance(binding["database_oid"], int)
                and isinstance(binding["database_owner"], str)
            ):
                raise ValueError("Receipt does not select this catalog")
            return cls(
                replace(settings, database=database),
                (
                    (binding_path, hashlib.sha256(raw).hexdigest()),
                    (selection_path, binding["selection_sha256"]),
                    (journal_path, binding["journal_sha256"]),
                    (report_path, binding["report_sha256"]),
                ),
                binding["database_oid"],
                binding["database_owner"],
            )
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            raise RetainedUnavailable("Retained catalog binding unavailable") from error

    def check(self):
        try:
            for path, digest in self.files:
                checked_json(path, digest)
        except (OSError, ValueError, TypeError) as error:
            raise RetainedUnavailable("Retained catalog binding unavailable") from error


class RetainedCatalog:
    def __init__(self, binding: RetainedBinding):
        self.binding = binding
        self.pool = ConnectionPool(
            binding.settings.conninfo(),
            min_size=1,
            max_size=4,
            timeout=5,
            kwargs={"row_factory": dict_row},
            configure=readonly,
            check=ConnectionPool.check_connection,
            open=False,
        )
        self.catalog = Catalog(self.pool)

    def check(self):
        self.binding.check()
        with self.pool.connection() as connection:
            row = connection.execute(
                """SELECT d.oid, pg_get_userbyid(d.datdba) AS owner,
                   (SELECT version_num FROM catalog.alembic_version) AS revision,
                   current_setting('transaction_read_only') AS readonly
                   FROM pg_database d WHERE datname=current_database()"""
            ).fetchone()
            if not row or (row["oid"], row["owner"], row["revision"], row["readonly"]) != (
                self.binding.database_oid,
                self.binding.database_owner,
                CATALOG_REVISION,
                "on",
            ):
                raise RetainedUnavailable("Retained catalog identity changed")
        return self.catalog


def safe_operation(operation: dict) -> dict:
    fields = {
        "id",
        "service_id",
        "kind",
        "generation",
        "state",
        "accepted_at",
        "finished_at",
        "workflow_id",
        "workflow_run_id",
        "execution_step",
        "delivery_attempts",
        "delivery_error",
        "dispatch_state",
        "delivery_status",
        "requested_source_commit",
    }
    return {key: value for key, value in operation.items() if key in fields}
