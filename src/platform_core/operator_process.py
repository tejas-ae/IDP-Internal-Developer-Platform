"""Record durable launch intent before starting an operator-owned writer.

The caller holds the existing operator operation lock. Uncertain launches remain
blocked for explicit reconciliation; this journal never kills or relaunches work.
It complements Terraform backend locking and does not replace it.
"""

import fcntl
import json
import os
import re
import subprocess
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import UUID, Rejected


def process_record(directory):
    path = Path(directory) / "process.json"
    try:
        record = json.loads(path.read_text())
        require(isinstance(record, dict), "original_operator_writer_requires_reconciliation")
        return record
    except FileNotFoundError:
        return None
    except ValueError, OSError:
        raise Rejected("original_operator_writer_requires_reconciliation") from None


def launch_lock(directory):
    """Take the lock that every process of the last launch in this directory shares.

    The launched program inherits the open file, and so do the programs it starts. The kernel
    drops the lock when the last of them ends, also after a crash or a restart of the machine.
    """
    handle = os.fdopen(os.open(Path(directory) / "launch.lock", os.O_RDWR | os.O_CREAT, 0o600), "r+b")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise Rejected("original_operator_writer_is_still_running") from None
    return handle


def no_unresolved_writer(directory):
    record = process_record(directory)
    if record is None:
        return
    require(
        isinstance(record, dict)
        and (
            (record.get("status") == "stopped" and type(record.get("returncode")) is int)
            # Written only after the launch lock was free, for a removal that may plan again.
            or (record.get("status") == "lost" and record.get("schema") == 2)
        ),
        "original_operator_writer_requires_reconciliation",
    )
    if "schema" in record:
        require(
            type(record["schema"]) is int
            and record["schema"] == 2
            and (record["status"] == "lost" or (type(record.get("pid")) is int and record["pid"] > 0))
            and isinstance(record.get("binding"), dict)
            and isinstance(record.get("attempt"), str)
            and bool(record["attempt"]),
            "original_operator_writer_requires_reconciliation",
        )


class OperatorWriter:
    """One launch under the caller's operation lock, with no automatic recovery.

    A durable starting record survives a crash before the child's PID is saved.
    A stopped record is written only after wait() observes this original child.
    Neither a PID probe nor elapsed time is evidence that an uncertain writer ended.
    """

    def __init__(self, directory, attempt, binding):
        self.directory = Path(directory)
        self.path = self.directory / "process.json"
        require(
            isinstance(attempt, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", attempt),
            "operator_writer_attempt",
        )
        require(
            isinstance(binding, dict)
            and set(binding)
            == {"profile", "service_id", "mode", "source_commit", "plan_sha256", "selection_sha256"}
            and binding["mode"] in {"create", "delete"}
            and isinstance(binding["profile"], str)
            and binding["profile"]
            in {
                "identity",
                "recovery",
                "publisher",
                "oidc",
                "service",
                "routing-controller",
                "routing",
                "template",
            }
            and (
                binding["service_id"] is None
                if binding["profile"] in {"oidc", "routing-controller"}
                else isinstance(binding["service_id"], str) and re.fullmatch(UUID, binding["service_id"])
            )
            and all(
                isinstance(binding.get(k), str) and re.fullmatch(pattern, binding[k])
                for k, pattern in (
                    ("source_commit", r"[0-9a-f]{40}"),
                    ("plan_sha256", r"[0-9a-f]{64}"),
                    ("selection_sha256", r"[0-9a-f]{64}"),
                )
            ),
            "operator_writer_binding",
        )
        self.attempt, self.binding = attempt, deepcopy(binding)
        self.child, self.current = None, None

    def _save(self, record):
        if self.current is not None:
            require(process_record(self.directory) == self.current, "operator_writer_journal_changed")
        durable_save(self.path, record)
        # Do not advance memory until the file and parent directory are synced.
        self.current = deepcopy(record)

    def start(self, command, **kwargs):
        require(self.child is None and self.current is None, "operator_writer_already_started")
        require(
            isinstance(command, list)
            and bool(command)
            and all(isinstance(part, str) and part and "\x00" not in part for part in command),
            "operator_writer_command",
        )
        no_unresolved_writer(self.directory)
        old = process_record(self.directory)
        require(not old or old.get("attempt") != self.attempt, "operator_writer_attempt_reused")
        self._save(
            {
                "schema": 2,
                "status": "starting",
                "pid": None,
                "attempt": self.attempt,
                "binding": self.binding,
                "command_sha256": checksum(command),
                "started_at": datetime.now(UTC).isoformat(),
            }
        )
        self.child = subprocess.Popen(command, **kwargs)
        self._save({**self.current, "status": "running", "pid": self.child.pid})
        return self.child

    def wait(self):
        require(self.child is not None and self.current is not None, "operator_writer_not_started")
        require(self.current["status"] == "running", "operator_writer_not_running")
        code = self.child.wait()
        require(type(code) is int, "operator_writer_exit_unobserved")
        self._save(
            {
                **self.current,
                "status": "stopped",
                "returncode": code,
                "finished_at": datetime.now(UTC).isoformat(),
            }
        )
        return code
