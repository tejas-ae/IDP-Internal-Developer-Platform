"""Pin a local, retained AWS catalog without adding a write surface."""

import hashlib
import json
import re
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
            if binding["schema"] == 2:
                return cls.initialized(settings, binding_path, raw, binding, private)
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

    @classmethod
    def initialized(cls, settings, binding_path, raw, binding, private):
        sources = (
            (private / "cloud/catalog-initialization.json", "initialization_sha256"),
            (private / "cloud/catalog-initialization-selection.json", "initialization_selection_sha256"),
            (private / "cloud/context.json", "context_sha256"),
            (private / "cloud/aws-release-fixture.json", "journal_sha256"),
        )
        if any(not path.resolve().is_relative_to(private) for path, _ in sources):
            raise ValueError("Private initialization sources required")
        initialization, selection, context, journal = (
            checked_json(path, binding[field]) for path, field in sources
        )
        observed = journal["existing_catalog"]
        database = journal["database"]
        account = context["account_id"]
        if not (
            binding["kind"] == "initialized_cloud_catalog"
            and settings.host in {"127.0.0.1", "localhost", "::1"}
            and isinstance(database, str)
            and re.fullmatch(r"[a-z][a-z0-9_]{0,62}", database)
            and database != settings.database
            and database == binding["database"] == selection["database"] == observed["database"]
            and observed["host"] == settings.host
            and type(observed["port"]) is int
            and observed["port"] == settings.port
            and type(binding["database_oid"]) is int
            and binding["database_oid"] > 0
            and type(observed["oid"]) is int
            and observed["oid"] == binding["database_oid"]
            and isinstance(binding["database_owner"], str)
            and bool(binding["database_owner"])
            and initialization["success"] is True
            and initialization["revision"] == CATALOG_REVISION
            and initialization["fresh_database_only"] is True
            and initialization["expected_physical_server_verified"] is True
            and initialization["old_database_connected_or_modified"] is False
            and initialization["runtime_role_logins_verified"] == 12
            and initialization["counts"]["services"] == initialization["counts"]["operations"] == 0
            and isinstance(initialization["source_hashes"], dict)
            and initialization["source_hashes"] == selection["source_hashes"]
            and bool(initialization["source_hashes"])
            and re.fullmatch(r"[a-f0-9]{64}", selection["physical_identity_sha256"])
            and isinstance(account, str)
            and re.fullmatch(r"[0-9]{12}", account)
            and context["region"] == "us-east-1"
            and isinstance(context["principal_arn"], str)
            and context["principal_arn"].startswith("arn:aws:iam::" + account + ":user/")
            and journal["create_verified"] is True
            and journal["release_verified"] is True
            and type(journal["generation"]) is int
            and journal["generation"] == 2
            and re.fullmatch(r"[a-f0-9]{40}", journal["create_source_commit"])
            and re.fullmatch(r"[a-f0-9]{40}", journal["release_source_commit"])
        ):
            raise ValueError("Initialized catalog selection differs from its original records")
        return cls(
            replace(settings, database=database),
            ((binding_path, hashlib.sha256(raw).hexdigest()),)
            + tuple((path, binding[field]) for path, field in sources),
            binding["database_oid"],
            binding["database_owner"],
        )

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
        "recorded_steps",
    }
    return {key: value for key, value in operation.items() if key in fields}
