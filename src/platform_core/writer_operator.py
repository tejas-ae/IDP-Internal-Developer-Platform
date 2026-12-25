"""Discover the original writer action without creating or advancing one.

The CLI supplies the retained local selection and owner catalog connection.
Readiness is a dated catalog observation, never permission to install barriers.
"""

import hashlib
import json
import os
import re
import stat
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from platform_core.config import CATALOG_REVISION
from platform_core.delete_guard import (
    DeleteGuardCatalog,
    action_binding,
    canonical_uuid,
    fresh,
    validate_snapshot,
)
from platform_core.deletion_inventory import checksum, require, retained_scope
from platform_core.workflow_models import ActivityRef, OperationRef

QUERY = """
WITH chosen AS (SELECT id FROM catalog.services WHERE id=%s),
current_op AS (SELECT o.* FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id
              WHERE s.id=(SELECT id FROM chosen) AND o.generation=s.generation)
SELECT jsonb_build_object(
 'database',current_database(), 'read_only',current_setting('transaction_read_only'),
 'revision',(SELECT version_num FROM catalog.alembic_version),
 'observed_at',clock_timestamp(),
 'service',(SELECT to_jsonb(s) FROM catalog.services s WHERE s.id=(SELECT id FROM chosen)),
 'operations',coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.generation) FROM
   (SELECT * FROM catalog.operations WHERE service_id=(SELECT id FROM chosen) ORDER BY generation LIMIT 4) x),'[]'::jsonb),
 'executions',coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.generation) FROM
   (SELECT * FROM catalog.delete_executions WHERE service_id=(SELECT id FROM chosen) ORDER BY generation LIMIT 2) x),'[]'::jsonb),
 'actions',coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.ordinal) FROM
   (SELECT a.* FROM catalog.delete_actions a JOIN current_op o ON o.id=a.operation_id ORDER BY a.ordinal LIMIT 8) x),'[]'::jsonb),
 'writer_observations',(SELECT count(*) FROM catalog.delete_observations v JOIN catalog.delete_actions a ON a.id=v.action_id
                        JOIN current_op o ON o.id=a.operation_id WHERE a.step='writers_fenced'),
 'outbox',(SELECT to_jsonb(b) FROM catalog.outbox b JOIN current_op o ON o.id=b.operation_id),
 'git_writes',coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.generation) FROM
   (SELECT * FROM catalog.git_publications WHERE service_id=(SELECT id FROM chosen) ORDER BY generation LIMIT 257) x),'[]'::jsonb),
 'application_writes',coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id) FROM
   (SELECT w.*,o.generation FROM catalog.application_writes w JOIN catalog.operations o ON o.id=w.operation_id
    WHERE w.service_id=(SELECT id FROM chosen) ORDER BY w.id LIMIT 257) x),'[]'::jsonb))
"""


def _unique(items):
    value = dict(items)
    require(len(value) == len(items), "writer_operator_duplicate_private_key")
    return value


def _private_json(path):
    require(path.is_absolute() and path.resolve() == path, "writer_operator_original_file_path")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as handle:
        before = os.fstat(handle.fileno())
        require(
            stat.S_ISREG(before.st_mode)
            and before.st_uid == os.getuid()
            and before.st_nlink == 1
            and stat.S_IMODE(before.st_mode) in {0o400, 0o600}
            and 0 < before.st_size <= 2 * 1024 * 1024,
            "writer_operator_private_file",
        )
        raw = handle.read(2 * 1024 * 1024 + 1)
        after = os.fstat(handle.fileno())
    attrs = (
        "st_dev",
        "st_ino",
        "st_mode",
        "st_uid",
        "st_gid",
        "st_nlink",
        "st_size",
        "st_mtime_ns",
        "st_ctime_ns",
    )
    require(
        all(getattr(before, k) == getattr(after, k) for k in attrs) and len(raw) == after.st_size,
        "writer_operator_private_file_changed",
    )
    value = json.loads(raw, object_pairs_hook=_unique)
    require(isinstance(value, dict), "writer_operator_private_record")
    return value, hashlib.sha256(raw).hexdigest()


class RetainedWriterSelection:
    """Select one explicit original preparation; never infer recovery history."""

    def __init__(self, root, *, preparation="recovery"):
        require(preparation in {"initial", "recovery"}, "writer_operator_preparation_kind")
        self.root = Path(root).resolve()
        self.preparation = preparation
        self.expected, self.inputs, self.catalog_identity = self._read()
        self.scope = checksum({"expected": self.expected, "inputs": self.inputs})

    @property
    def preparation_file(self):
        require(self.preparation in {"initial", "recovery"}, "writer_operator_preparation_kind")
        name = "aws-delete-preparation" + ("-recovery" if self.preparation == "recovery" else "")
        return self.root / ".local/cloud" / (name + ".json")

    def _read(self):
        private = self.root / ".local/cloud"
        release, release_hash = _private_json(private / "aws-release-fixture.json")
        retained_scope(release)
        pointer, pointer_hash = _private_json(self.preparation_file)
        directory = Path(pointer["directory"])
        require(
            directory.is_absolute()
            and directory.resolve() == directory
            and directory.is_relative_to(private)
            and directory != private,
            "writer_operator_original_preparation_directory",
        )
        selected, selected_hash = _private_json(directory / "selection.json")
        require(
            selected.get("service_id") == release["service_id"]
            and selected.get("previous_operation_id") == release["operation_id"]
            and selected.get("provisioning_operation_id") == release["create_operation_id"]
            and selected.get("authorizes_removal") is False
            and isinstance(release.get("database"), str)
            and re.fullmatch(r"[a-z][a-z0-9_]{0,62}", release["database"]),
            "writer_operator_original_selection",
        )
        identity = release.get("existing_catalog")
        if "existing_catalog" in release:
            require(
                isinstance(identity, dict)
                and set(identity) == {"host", "port", "database", "oid"}
                and identity["host"] == "127.0.0.1"
                and type(identity["port"]) is int
                and 1 <= identity["port"] <= 65535
                and identity["database"] == release["database"]
                and type(identity["oid"]) is int
                and 0 < identity["oid"] <= 4294967295,
                "writer_operator_existing_catalog_identity",
            )
        else:
            require(release["database"].startswith("idp_"), "writer_operator_original_selection")
        expected = {
            "service_id": release["service_id"],
            "previous_operation_id": release["operation_id"],
            "provisioning_operation_id": release["create_operation_id"],
            "database": release["database"],
        }
        inputs = {
            "retained_release": release_hash,
            "original_preparation": pointer_hash,
            "original_selection": selected_hash,
        }
        # Preserve the historical recovery scope while pinning an explicit initial choice.
        if self.preparation == "initial":
            inputs["preparation_kind"] = checksum({"kind": "initial"})
        return expected, inputs, deepcopy(identity)

    def current(self):
        expected, inputs, identity = self._read()
        require(
            expected == self.expected
            and inputs == self.inputs
            and identity == self.catalog_identity
            and checksum({"expected": expected, "inputs": inputs}) == self.scope,
            "writer_operator_original_selectors_changed",
        )

    def catalog(self, pool, settings):
        """Keep catalog incarnation checks on every later discovery/guard boundary."""
        self.current()
        require(
            Path(settings.root).resolve() == self.root
            and settings.host == "127.0.0.1"
            and settings.database == self.expected["database"],
            "writer_operator_catalog_destination",
        )
        destination = {key: getattr(settings, key) for key in ("host", "port", "database")}

        def check():
            self.current()
            if self.catalog_identity is None:
                return
            require(
                destination == {key: self.catalog_identity[key] for key in destination},
                "writer_operator_catalog_destination",
            )
            with pool.connection() as connection, connection.transaction():
                connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                rows = connection.execute(
                    "SELECT current_database(),current_user,d.oid,a.version_num "
                    "FROM pg_database d CROSS JOIN catalog.alembic_version a "
                    "WHERE d.datname=current_database()"
                ).fetchall()
            require(
                rows
                == [
                    (
                        self.expected["database"],
                        "idp_catalog_owner",
                        self.catalog_identity["oid"],
                        CATALOG_REVISION,
                    )
                ],
                "writer_operator_catalog_incarnation",
            )
            self.current()

        return WriterOperatorCatalog(pool, self.expected, check_selection=check)


class WriterOperatorCatalog:
    """Read one original service in a read-only repeatable snapshot.

    pool belongs to the trusted operator. This object cannot reserve an action,
    activate a plan or restore/create journals. A later guard rechecks the current
    original binding; neither this snapshot nor the returned summary is a lease.
    """

    def __init__(self, pool, expected, *, check_selection, clock=None):
        require(
            isinstance(expected, dict)
            and set(expected)
            == {"service_id", "previous_operation_id", "provisioning_operation_id", "database"}
            and all(
                canonical_uuid(expected[k])
                for k in ("service_id", "previous_operation_id", "provisioning_operation_id")
            )
            and expected["previous_operation_id"] != expected["provisioning_operation_id"]
            and isinstance(expected["database"], str)
            and bool(expected["database"])
            and callable(check_selection),
            "writer_operator_expected_scope",
        )
        self.pool, self.expected, self.check_selection = pool, deepcopy(expected), check_selection
        self.scope = checksum(expected)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.binding = None
        # Held for a whole read or guard. Other callers see the last validated binding
        # instead of a gap while the catalog is being re-read.
        self._observation_lock = RLock()

    def _current(self):
        require(checksum(self.expected) == self.scope, "writer_operator_scope_changed")
        self.check_selection()

    def inspect(self):
        with self._observation_lock:
            try:
                return self._observe_current_action()
            except BaseException:
                self.binding = None
                raise

    def _observe_current_action(self):
        self._current()
        started = self.clock()
        with self.pool.connection() as c, c.transaction():
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            value = c.execute(QUERY, (self.expected["service_id"],)).fetchone()[0]
            require(
                value["database"] == self.expected["database"]
                and value["read_only"] == "on"
                and value["revision"] == CATALOG_REVISION,
                "writer_operator_original_catalog",
            )
            require(
                len(value["operations"]) <= 3
                and len(value["executions"]) <= 1
                and len(value["actions"]) <= 7
                and all(len(value[k]) <= 256 for k in ("git_writes", "application_writes")),
                "writer_operator_inventory_bound",
            )
            status, binding = self._inspect(value)
        self._current()
        now = self.clock()
        require(now >= started, "writer_operator_clock")
        fresh(started.isoformat(), now)
        fresh(value["observed_at"], now)
        self.binding = deepcopy(binding)
        return {
            "classification": "Read-only original catalog bootstrap preflight; no holder or permission proof",
            "observed_at": value["observed_at"],
            "original_scope_sha256": self.scope,
            "status": status,
            "service_generation": value["service"]["generation"],
            "desired_state": value["service"]["desired_state"],
            "current_action_observed": binding is not None,
            "runtime_ready": False,
            "deletion_executions": len(value["executions"]),
            "reserved_actions": len(value["actions"]),
            "catalog_writes": 0,
            "cloud_requests": 0,
            "shared_teardown": False,
        }

    def _inspect(self, value):
        e, service = self.expected, value["service"]
        require(
            isinstance(service, dict)
            and service["id"] == e["service_id"]
            and type(service["generation"]) is int
            and service["generation"] in {2, 3},
            "writer_operator_original_service_changed",
        )
        rows = value["operations"]
        require(
            [r["generation"] for r in rows] == list(range(1, service["generation"] + 1)),
            "writer_operator_operation_history",
        )
        for row, kind, key in [
            (rows[0], "create", "provisioning_operation_id"),
            (rows[1], "release", "previous_operation_id"),
        ]:
            require(
                row["id"] == e[key]
                and row["service_id"] == e["service_id"]
                and row["kind"] == kind
                and row["state"] == "succeeded"
                and row.get("result", {}).get("status") == "verified",
                "writer_operator_previous_result_changed",
            )
        if service["generation"] == 2:
            require(
                service["desired_state"] == "present" and not value["executions"] and not value["actions"],
                "writer_operator_unexpected_deletion_history",
            )
            return "deletion_request_required", None
        request = rows[-1]
        require(
            request["kind"] == "delete"
            and request["service_id"] == e["service_id"]
            and service["desired_state"] == "absent",
            "writer_operator_current_intent_changed",
        )
        if request["state"] not in {"accepted", "running"}:
            return "deletion_not_running", None
        if not value["executions"]:
            require(
                request["state"] == "accepted" and not value["actions"], "writer_operator_execution_missing"
            )
            return "deletion_activation_required", None
        execution = value["executions"][0]
        require(
            execution["operation_id"] == request["id"]
            and execution["service_id"] == e["service_id"]
            and execution["previous_operation_id"] == e["previous_operation_id"]
            and execution["provisioning_operation_id"] == e["provisioning_operation_id"],
            "writer_operator_execution_ancestry",
        )
        if execution["plan"]["evidence_mode"] != "aws":
            return "aws_action_required", None
        if request["state"] != "running" or not request.get("workflow_run_id"):
            require(not value["actions"], "writer_operator_action_without_run")
            return "deletion_workflow_required", None
        if not value["actions"]:
            return "writer_action_required", None
        if len(value["actions"]) > 1 or value["writer_observations"]:
            return "writer_step_already_advanced", None
        ref = ActivityRef(
            OperationRef(request["id"], request["generation"], request["workflow_id"]),
            request["workflow_run_id"],
            request["workflow_namespace"],
        )
        binding = action_binding(execution, value["actions"][0], ref)
        require(binding["step"] == "writers_fenced", "writer_operator_first_action")
        box = value["outbox"]
        require(
            isinstance(box, dict)
            and box["operation_id"] == request["id"]
            and box["workflow_type"] == "AwsServiceDeleteWorkflowV1"
            and box["dispatch_state"] == "ready"
            and box["workflow_namespace"] == execution["workflow_namespace"]
            and box["task_queue"] == execution["task_queue"],
            "writer_operator_original_dispatch",
        )
        validate_snapshot(
            binding,
            {
                "complete": True,
                "binding": binding,
                "observed_at": value["observed_at"],
                "execution": execution,
                "action": value["actions"][0],
                "operation": request,
                "service": service,
                "predecessors": [],
                "git_writes": value["git_writes"],
                "application_writes": value["application_writes"],
            },
            self.clock(),
        )
        return "current_action_observed", binding

    def guard(self, binding):
        """Trusted bootstrap callback for later controllers; recheck the original catalog."""
        with self._observation_lock:
            self._current()
            require(
                self.binding is not None and binding == self.binding,
                "writer_operator_original_binding_required",
            )
            original = deepcopy(self.binding)
            self.inspect()
            require(self.binding == original, "writer_operator_original_binding_required")
            snapshot = DeleteGuardCatalog(self.pool).snapshot(deepcopy(binding))
            self.inspect()
            require(self.binding == original, "writer_operator_original_binding_required")
            return snapshot
