"""Reserve one service's native Terraform S3 lock without clearing uncertain writes.

This internal component has no live entrypoint, release or removal operation.
It excludes only cooperating lock-enabled writers, not bypassing administrators,
previously accepted cloud requests, other state roots or remote effects in flight.
"""

import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from platform_core.delete_guard import canonical_uuid, fresh, validate_binding, validate_snapshot
from platform_core.deletion_inventory import checksum, require, state_resources
from platform_core.runner_contract import Rejected

MAX_OBJECT_BYTES = 10_000_000


def _scope(backend, service_id):
    require(isinstance(backend, dict), "state_reservation_backend")
    accounts = backend.get("allowed_account_ids")
    require(
        canonical_uuid(service_id)
        and isinstance(accounts, list)
        and len(accounts) == 1
        and isinstance(accounts[0], str)
        and re.fullmatch(r"[0-9]{12}", accounts[0])
        and backend
        == {
            "bucket": backend.get("bucket"),
            "key": f"services/{service_id}/terraform.tfstate",
            "region": "us-east-1",
            "encrypt": True,
            "use_lockfile": True,
            "workspace_key_prefix": f"workspace-discovery/services/{service_id}",
            "allowed_account_ids": accounts,
        }
        and type(backend["encrypt"]) is bool
        and type(backend["use_lockfile"]) is bool
        and isinstance(backend["bucket"], str)
        and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", backend["bucket"]),
        "state_reservation_backend",
    )
    return accounts[0]


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "state_reservation_duplicate_json_key")
        result[key] = value
    return result


def _constant(_):
    raise Rejected("state_reservation_non_finite_json")


def _object(value):
    require(
        isinstance(value, dict)
        and set(value) == {"body", "version_id", "etag"}
        and isinstance(value["body"], bytes)
        and 0 < len(value["body"]) <= MAX_OBJECT_BYTES
        and isinstance(value["version_id"], str)
        and 0 < len(value["version_id"]) <= 1024
        and value["version_id"] != "null"
        and isinstance(value["etag"], str)
        and re.fullmatch(r'"[0-9a-f]{32}(?:-[1-9][0-9]*)?"', value["etag"]),
        "state_reservation_versioned_object_required",
    )
    try:
        parsed = json.loads(value["body"], object_pairs_hook=_pairs, parse_constant=_constant)
        require(isinstance(parsed, dict), "state_reservation_json_object")
        # Non-finite values are never accepted as JSON state or lock fields.
        json.dumps(parsed, allow_nan=False)
    except UnicodeError, ValueError:
        raise Rejected("state_reservation_invalid_json") from None
    return parsed, {
        "version_id": value["version_id"],
        "etag": value["etag"],
        "raw_sha256": hashlib.sha256(value["body"]).hexdigest(),
        "content_sha256": checksum(parsed),
    }


def _window(read):
    require(
        isinstance(read, dict)
        and set(read)
        == {"backend_sha256", "started_at", "observed_at", "state", "lock_before", "lock_after"},
        "state_reservation_incomplete_read",
    )
    now = datetime.now(UTC)
    fresh(read["started_at"], now)
    fresh(read["observed_at"], now)
    require(
        datetime.fromisoformat(read["started_at"]) <= datetime.fromisoformat(read["observed_at"]),
        "state_reservation_read_order",
    )
    require(read["lock_before"] == read["lock_after"], "state_reservation_lock_changed_during_read")


def state_target(read, backend, service_id):
    """Select current versioned state while the native lock is absent.

    The trusted collector must GET the current objects, never an old version.
    Selection is not a reservation; conditional lock creation happens separately.
    """
    account = _scope(backend, service_id)
    _window(read)
    require(read["backend_sha256"] == checksum(backend), "state_reservation_read_backend")
    require(read["lock_before"] is None, "state_reservation_preexisting_lock")
    state, pin = _object(read["state"])
    repository = state_resources(state, "service")["aws_ecr_repository.service"]
    name = "idp/services/" + service_id
    require(
        state.get("terraform_version") == "1.15.8"
        and isinstance(state["lineage"], str)
        and canonical_uuid(state["lineage"])
        and state["serial"] >= 0
        and repository.get("id") == repository.get("name") == name
        and repository.get("arn") == f"arn:aws:ecr:us-east-1:{account}:repository/{name}"
        and repository.get("image_tag_mutability") == "IMMUTABLE"
        and repository.get("force_delete") is False
        and repository.get("encryption_configuration")
        in ([{"encryption_type": "AES256", "kms_key": ""}], [{"encryption_type": "AES256", "kms_key": None}])
        and repository.get("tags") == {"Project": "idp", "ServiceId": service_id, "ManagedBy": "terraform"},
        "state_reservation_service_state_scope",
    )
    return {
        "service_id": service_id,
        "backend": deepcopy(backend),
        "state": {**pin, "lineage": state["lineage"], "serial": state["serial"]},
        "selected_at": read["observed_at"],
    }


class StateReservation:
    """Caller serializes this action and supplies durable storage and fresh guards.

    On restart load the original target/journal; never mint another lock identity.
    A missing object after dispatch remains unresolved, regardless of elapsed time.
    No context manager or finally block automatically releases a lock.
    """

    def __init__(self, binding, selected, api, guard, save, *, journal=None):
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.api, self.guard, self.save = api, guard, save
        self.poisoned = False
        self._guard()
        _scope(selected["backend"], binding["service_id"])
        require(
            set(selected) == {"service_id", "backend", "state", "selected_at"}
            and selected["service_id"] == binding["service_id"]
            and isinstance(selected["state"], dict)
            and set(selected["state"])
            == {"version_id", "etag", "raw_sha256", "content_sha256", "lineage", "serial"}
            and all(
                isinstance(selected["state"][k], str) and re.fullmatch(r"[0-9a-f]{64}", selected["state"][k])
                for k in ("raw_sha256", "content_sha256")
            )
            and isinstance(selected["state"]["version_id"], str)
            and 0 < len(selected["state"]["version_id"]) <= 1024
            and selected["state"]["version_id"] != "null"
            and isinstance(selected["state"]["etag"], str)
            and re.fullmatch(r'"[0-9a-f]{32}(?:-[1-9][0-9]*)?"', selected["state"]["etag"])
            and canonical_uuid(selected["state"]["lineage"])
            and type(selected["state"]["serial"]) is int
            and selected["state"]["serial"] >= 0,
            "state_reservation_selection",
        )
        self.journal = None
        if journal is None:
            fresh(selected["selected_at"], datetime.now(UTC))
            journal = {
                "schema": 1,
                "binding": binding,
                "selected": selected,
                "status": "prepared",
                "lock": {
                    "ID": str(uuid4()),
                    "Operation": "idp-state-reservation",
                    "Info": checksum(binding),
                    "Who": "idp-deletion-operator",
                    "Version": "idp-state-reservation/1",
                    "Created": datetime.now(UTC).isoformat(),
                    "Path": selected["backend"]["bucket"] + "/" + selected["backend"]["key"],
                },
                "lock_receipt": None,
            }
            self._persist(journal)
        require(
            isinstance(journal, dict)
            and set(journal) == {"schema", "binding", "selected", "status", "lock", "lock_receipt"}
            and type(journal["schema"]) is int
            and journal["schema"] == 1
            and journal["binding"] == binding
            and journal["selected"] == selected
            and journal["status"] in {"prepared", "intent", "dispatched", "held"},
            "state_reservation_journal_changed",
        )
        lock = journal["lock"]
        require(
            isinstance(lock, dict)
            and set(lock) == {"ID", "Operation", "Info", "Who", "Version", "Created", "Path"}
            and canonical_uuid(lock["ID"])
            and lock["Operation"] == "idp-state-reservation"
            and lock["Info"] == checksum(binding)
            and lock["Who"] == "idp-deletion-operator"
            and lock["Version"] == "idp-state-reservation/1"
            and lock["Path"] == selected["backend"]["bucket"] + "/" + selected["backend"]["key"],
            "state_reservation_lock_identity",
        )
        try:
            require(datetime.fromisoformat(lock["Created"]).tzinfo is not None, "state_reservation_lock_time")
        except TypeError, ValueError:
            raise Rejected("state_reservation_lock_time") from None
        require(
            (journal["status"] == "held") == (journal["lock_receipt"] is not None),
            "state_reservation_lock_receipt",
        )
        self.journal = deepcopy(journal)

    def _guard(self):
        require(not self.poisoned, "state_reservation_persistence_uncertain_restart_required")
        validate_binding(self.binding)
        require(
            self.binding["evidence_mode"] == "aws" and self.binding["step"] == "writers_fenced",
            "state_reservation_live_action_required",
        )
        validate_snapshot(self.binding, self.guard(deepcopy(self.binding)))

    def _persist(self, record):
        self.poisoned = True
        self.save(deepcopy(record))
        self.journal = deepcopy(record)
        self.poisoned = False

    def _transition(self, status, receipt=None):
        self._persist({**self.journal, "status": status, "lock_receipt": receipt})

    def read(self):
        self._guard()
        current = self.api.read()
        _window(current)
        require(
            current["backend_sha256"] == checksum(self.selected["backend"]),
            "state_reservation_read_backend",
        )
        state, pin = _object(current["state"])
        require(
            {**pin, "lineage": state.get("lineage"), "serial": state.get("serial")} == self.selected["state"],
            "state_reservation_current_state_changed",
        )
        receipt = None
        if current["lock_before"] is not None:
            lock, receipt = _object(current["lock_before"])
            require(
                self.journal["status"] in {"dispatched", "held"} and lock == self.journal["lock"],
                "state_reservation_foreign_lock",
            )
            if self.journal["status"] == "held":
                require(receipt == self.journal["lock_receipt"], "state_reservation_lock_replaced")
        else:
            require(self.journal["status"] != "held", "state_reservation_held_lock_disappeared")
        self._guard()
        _window(current)
        return receipt

    def reconcile(self):
        require(self.journal["status"] in {"dispatched", "held"}, "state_reservation_not_dispatched")
        receipt = self.read()
        if receipt is None:
            return False
        self._transition("held", receipt)
        return True

    def acquire(self):
        if self.journal["status"] in {"dispatched", "held"}:
            return self.reconcile()
        self.read()
        if self.journal["status"] == "prepared":
            self._transition("intent")
        self.read()
        self._transition("dispatched")
        # Re-read current action, state and both lock observations after persistence.
        if self.read() is not None:
            return self.reconcile()
        self.api.create(deepcopy(self.journal["lock"]))
        return self.reconcile()


class AwsStateReservationApi:
    """Exact current-object GETs and one conditional lock PUT, never DELETE.

    Each CLI invocation permits one SDK attempt; write errors stay uncertain.
    No live entrypoint constructs this adapter yet. The caller owns authorization,
    action serialization and private durable journals; no grants are added here.
    """

    def __init__(self, backend, service_id):
        self.account = _scope(backend, service_id)
        self.backend = deepcopy(backend)

    def _call(self, args):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("AWS_ENDPOINT_URL", "TF_VAR_", "TF_CLI_ARGS", "TF_LOG"))
        }
        env.update(AWS_MAX_ATTEMPTS="1", AWS_RETRY_MODE="standard", AWS_PAGER="")
        response = subprocess.run(
            [
                "aws",
                "--region",
                "us-east-1",
                "--endpoint-url",
                "https://s3.us-east-1.amazonaws.com",
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
                "s3api",
                *args,
                "--expected-bucket-owner",
                self.account,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            env=env,
        )
        if response.returncode:
            if args[0] == "get-object" and re.search(
                r"An error occurred \(NoSuchKey\) when calling the GetObject operation", response.stderr
            ):
                return None
            raise Rejected("state_reservation_aws_request_failed")
        try:
            result = json.loads(response.stdout)
        except ValueError:
            raise Rejected("state_reservation_aws_response_invalid") from None
        require(isinstance(result, dict), "state_reservation_aws_response_invalid")
        return result

    def _get(self, key, directory):
        path = Path(directory) / "object"
        result = self._call(["get-object", "--bucket", self.backend["bucket"], "--key", key, str(path)])
        if result is None:
            return None
        require(
            result.get("ServerSideEncryption") == "AES256"
            and result.get("DeleteMarker", False) is False
            and type(result.get("ContentLength")) is int
            and 0 < result["ContentLength"] <= MAX_OBJECT_BYTES,
            "state_reservation_object_metadata",
        )
        body = path.read_bytes()
        require(len(body) == result["ContentLength"], "state_reservation_object_length")
        path.unlink()
        value = {"body": body, "version_id": result.get("VersionId"), "etag": result.get("ETag")}
        _object(value)
        return value

    def read(self):
        started = datetime.now(UTC).isoformat()
        with tempfile.TemporaryDirectory(prefix="idp-state-read-") as directory:
            lock_before = self._get(self.backend["key"] + ".tflock", directory)
            state = self._get(self.backend["key"], directory)
            lock_after = self._get(self.backend["key"] + ".tflock", directory)
        return {
            "backend_sha256": checksum(self.backend),
            "started_at": started,
            "observed_at": datetime.now(UTC).isoformat(),
            "state": state,
            "lock_before": lock_before,
            "lock_after": lock_after,
        }

    def create(self, lock):
        require(
            isinstance(lock, dict)
            and lock.get("Path") == self.backend["bucket"] + "/" + self.backend["key"]
            and canonical_uuid(lock.get("ID"))
            and lock.get("Operation") == "idp-state-reservation",
            "state_reservation_wire_lock_scope",
        )
        body = json.dumps(lock, sort_keys=True, separators=(",", ":")).encode()
        with tempfile.TemporaryDirectory(prefix="idp-state-lock-") as directory:
            path = Path(directory) / "lock.json"
            path.write_bytes(body)
            path.chmod(0o600)
            self._call(
                [
                    "put-object",
                    "--bucket",
                    self.backend["bucket"],
                    "--key",
                    self.backend["key"] + ".tflock",
                    "--if-none-match",
                    "*",
                    "--body",
                    str(path),
                    "--content-type",
                    "application/json",
                    "--server-side-encryption",
                    "AES256",
                    "--checksum-sha256",
                    base64.b64encode(hashlib.sha256(body).digest()).decode(),
                ]
            )
