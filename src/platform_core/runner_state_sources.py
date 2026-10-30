"""Read only the current service object through the retained operator identity."""

import os
import stat
import tempfile
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_state_probe import state_scope, summarize_state
from platform_core.state_reservation import MAX_OBJECT_BYTES
from platform_core.writer_sources import OriginalWriterResources


class OriginalRunnerStateReader:
    def __init__(self, resources):
        require(
            isinstance(resources, OriginalWriterResources) and resources.selected is not None,
            "runner_state_source_original_resources",
        )
        resources.current()
        self.resources = resources
        self._original = resources
        self.selection = resources.selected_sha256
        self.scope = state_scope(
            resources.binding["service_id"], resources.account, resources.backend["bucket"]
        )
        self.scope_sha = checksum(self.scope)

    def __call__(self, scope, budget):
        r = self.resources
        require(
            r is self._original
            and self.selection == r.selected_sha256 == checksum(r.selected)
            and scope == self.scope
            and checksum(self.scope) == self.scope_sha,
            "runner_state_source_selection_changed",
        )
        r.current()
        budget.remaining()
        started = r.catalog.clock().isoformat()
        with tempfile.TemporaryDirectory(prefix="idp-operator-state-read-") as directory:
            path = Path(directory) / "object"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            metadata = r._execute(
                [
                    "s3api",
                    "get-object",
                    "--bucket",
                    scope["bucket"],
                    "--key",
                    scope["key"],
                    "--expected-bucket-owner",
                    scope["account"],
                    "--range",
                    scope["range"],
                    str(path),
                ]
            )
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                before = os.fstat(handle.fileno())
                require(
                    stat.S_ISREG(before.st_mode)
                    and before.st_uid == os.getuid()
                    and before.st_nlink == 1
                    and stat.S_IMODE(before.st_mode) == 0o600
                    and 0 < before.st_size <= MAX_OBJECT_BYTES,
                    "runner_state_source_private_object",
                )
                raw = handle.read(MAX_OBJECT_BYTES + 1)
                after = os.fstat(handle.fileno())
                require(
                    all(
                        getattr(before, k) == getattr(after, k)
                        for k in ["st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns"]
                    ),
                    "runner_state_source_changed_body",
                )
            pin = summarize_state(raw, metadata, scope, r.binding["service_id"])
        budget.remaining()
        require(
            self.resources is self._original
            and scope == self.scope
            and checksum(self.scope) == self.scope_sha
            and self.selection == r.selected_sha256 == checksum(r.selected),
            "runner_state_source_changed_during_read",
        )
        r.current()
        return {
            "scope": scope,
            "object": pin,
            "started_at": started,
            "observed_at": r.catalog.clock().isoformat(),
        }
