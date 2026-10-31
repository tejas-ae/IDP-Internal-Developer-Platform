"""One explicit new bootstrap attempt after an acknowledged, failed pre-profile run.

The parent stays locked and unchanged. This grants no execution permission and
does not recover a session, resend an old request or replace an uncertain reply.
"""

import fcntl
import json
import os
import stat

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_delivery import PublisherDelivery
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import _stamp
from platform_core.writer_operator import _private_json
from platform_core.writer_profile_fetch import FetchGrant


class RecoveredPublisherDelivery(PublisherDelivery):
    """A separately reviewed attempt, never an automatic normal-path fallback."""

    def __init__(self, *args, original_creation, parent_sha256, **kwargs):
        super().__init__(*args, **kwargs)
        require(
            isinstance(original_creation, HolderCreationJournal)
            and original_creation.selection is self.selection
            and original_creation.plan.catalog is self.catalog
            and original_creation.fd is not None,
            "publisher_recovery_original_creation",
        )
        self.creation = original_creation
        self.parent_directory = (
            self.selection.root / ".local/cloud/writer-delivery" / checksum(original_creation.binding)
        )
        self.parent = _PinnedFile(self.parent_directory / "delivery.json", parent_sha256)
        self._original_parent = (self.creation, self.parent_directory, self.parent)
        self.parent_fd = self.parent_identity = None
        self.parent_record, _ = _private_json(self.parent.path)
        self.parent_scope = checksum(self.parent_record)
        self.scope["recovery_parent_sha256"] = self.parent.digest
        self.scope_hash = checksum(self.scope)

    def _parent_guard(self):
        require(
            (self.creation, self.parent_directory, self.parent) == self._original_parent,
            "publisher_recovery_parent_components_changed",
        )
        self.creation._guard()
        require(self.parent_fd is not None, "publisher_recovery_parent_lock_required")
        info = self.parent_directory.lstat()
        require(
            self.parent_directory.resolve() == self.parent_directory
            and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and (info.st_dev, info.st_ino) == self.parent_identity
            and {p.name for p in self.parent_directory.iterdir()} == {"delivery.lock", "delivery.json"},
            "publisher_recovery_parent_directory_changed",
        )
        opened, named = os.fstat(self.parent_fd), (self.parent_directory / "delivery.lock").lstat()
        for value in (opened, named):
            self.creation._file(value)
            require(value.st_size == 0, "publisher_recovery_parent_lock_changed")
        require(
            (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino),
            "publisher_recovery_parent_lock_changed",
        )
        self.parent.read()
        require(
            checksum(self.parent_record) == self.parent_scope, "publisher_recovery_parent_selection_changed"
        )

    def _directory_path(self, binding):
        self._parent_guard()
        require(binding == self.creation.binding, "publisher_recovery_original_binding")
        return self.selection.root / ".local/cloud/writer-delivery-recovery" / checksum(binding)

    def _source(self):
        super()._source()
        self._parent_guard()
        row = self.parent_record
        rid = row["steps"]["dispatch"]["response"]["workflow_run_id"]
        from platform_core.writer_context import REPOSITORY

        run = json.loads(
            self.github._run(
                [
                    "api",
                    "--method",
                    "GET",
                    f"repos/{REPOSITORY}/actions/runs/{rid}",
                    "--hostname",
                    "github.com",
                ]
            )
        )
        require(
            run.get("id") == rid
            and run.get("run_attempt") == 1
            and run.get("status") == "completed"
            and run.get("conclusion") == "failure"
            and run.get("head_sha") == row["scope"]["source"]
            and run.get("head_branch") == "main"
            and run.get("event") == "workflow_dispatch"
            and run.get("path") == ".github/workflows/writer-probes.yml",
            "publisher_recovery_original_run_not_failed",
        )
        self._parent_guard()

    def _validate_run_id(self, run):
        super()._validate_run_id(run)
        require(
            run != self.parent_record["steps"]["dispatch"]["response"]["workflow_run_id"],
            "publisher_recovery_original_run_reply_reused",
        )

    def __enter__(self):
        try:
            info = self.parent_directory.lstat()
            self.parent_identity = info.st_dev, info.st_ino
            self.parent_fd = os.open(
                self.parent_directory / "delivery.lock",
                os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
            )
            try:
                fcntl.flock(self.parent_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("publisher_recovery_parent_busy") from None
            self._parent_guard()
            row = self.parent_record
            historical = FetchGrant(
                _canonical(row["grant"]), clock=lambda: _stamp(row["grant"]["created_at"])
            )
            require(
                set(row) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
                and type(row.get("schema")) is int
                and row["schema"] == 1
                and set(row["scope"]) == {"bucket", "owner", "source", "endpoint", "ca_pem"}
                and row.get("binding") == self.creation.binding
                and set(row.get("steps", {})) == {"secret", "dispatch"}
                and all(row["steps"][k].get("state") == "checked" for k in ("secret", "dispatch"))
                and row["steps"]["secret"].get("response") == {"acknowledged": True}
                and type(row["steps"]["dispatch"].get("response", {}).get("workflow_run_id")) is int
                and row["steps"]["dispatch"]["response"]["workflow_run_id"] > 0
                and row["scope"]["bucket"] == self.scope["bucket"]
                and row["scope"]["owner"] == self.scope["owner"]
                and isinstance(row.get("grant"), dict)
                and historical.expires < self.catalog.clock()
                and historical["binding_sha256"] == checksum(self.creation.binding)
                and historical["nonce"] == row["nonce"],
                "publisher_recovery_failed_preprofile_parent_required",
            )
            if self.create:
                record = self.creation._read()
                plan = self.creation.active_plan()
                require(
                    record["slots"]["secret"] is None
                    and record["slots"]["pod"] is not None
                    and record["slots"]["pod"]["acknowledged"] is not None
                    and plan.selected is not None
                    and plan.selected["pod"]["uid"] == record["slots"]["pod"]["acknowledged"]["uid"],
                    "publisher_recovery_unstarted_original_required",
                )
                operator = (
                    self.selection.root / ".local/cloud/writer-actions" / checksum(self.creation.binding)
                )
                require(
                    (not operator.exists() and not operator.is_symlink())
                    or (operator.resolve() == operator and operator.is_dir() and not any(operator.iterdir())),
                    "publisher_recovery_operator_history_exists",
                )
            return super().__enter__()
        except BaseException:
            self.close()
            raise

    def close(self):
        super().close()
        if self.parent_fd is not None:
            os.close(self.parent_fd)
            self.parent_fd = None
