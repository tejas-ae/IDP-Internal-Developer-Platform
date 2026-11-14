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


class _RetainedParent:
    """A derived canonical ancestor, held under its original file lock."""

    def __init__(self, directory, digest):
        self.directory = directory
        self.pinned = _PinnedFile(directory / "delivery.json", digest)
        self.record, _ = _private_json(self.pinned.path)
        self.record_sha = checksum(self.record)
        self.original = (directory, self.pinned, self.record_sha)
        self.fd = self.identity = None

    def open(self):
        info = self.directory.lstat()
        self.identity = info.st_dev, info.st_ino
        self.fd = os.open(
            self.directory / "delivery.lock",
            os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
        )
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Rejected("publisher_recovery_parent_busy") from None

    def guard(self, creation):
        require(
            (self.directory, self.pinned, self.record_sha) == self.original and self.fd is not None,
            "publisher_recovery_parent_components_changed",
        )
        info = self.directory.lstat()
        require(
            self.directory.resolve() == self.directory
            and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and (info.st_dev, info.st_ino) == self.identity
            and {p.name for p in self.directory.iterdir()} == {"delivery.lock", "delivery.json"},
            "publisher_recovery_parent_directory_changed",
        )
        opened, named = os.fstat(self.fd), (self.directory / "delivery.lock").lstat()
        for value in (opened, named):
            creation._file(value)
            require(value.st_size == 0, "publisher_recovery_parent_lock_changed")
        require(
            (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino),
            "publisher_recovery_parent_lock_changed",
        )
        self.pinned.read()
        require(checksum(self.record) == self.record_sha, "publisher_recovery_parent_selection_changed")

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class RecoveredPublisherDelivery(PublisherDelivery):
    """A separately reviewed attempt, never an automatic normal-path fallback."""

    def __init__(
        self, *args, original_creation, parent_sha256, recovery_chain=(), writer_preparation=None, **kwargs
    ):
        from platform_core.writer_preparation_continuation import OriginalPreparationContinuation

        super().__init__(*args, **kwargs)
        require(
            isinstance(original_creation, HolderCreationJournal)
            and original_creation.selection is self.selection
            and original_creation.plan.catalog is self.catalog
            and original_creation.fd is not None,
            "publisher_recovery_original_creation",
        )
        self.creation = original_creation
        self.writer_preparation = self._original_writer_preparation = writer_preparation
        if writer_preparation is not None:
            require(
                isinstance(writer_preparation, OriginalPreparationContinuation),
                "publisher_recovery_concrete_preparation",
            )
            writer_preparation.match(self.selection, self.catalog, original_creation.binding)
            self.scope["writer_preparation_scope"] = writer_preparation.scope
        self.parent_directory = (
            self.selection.root / ".local/cloud/writer-delivery" / checksum(original_creation.binding)
        )
        self.parent = _PinnedFile(self.parent_directory / "delivery.json", parent_sha256)
        self._original_parent = (self.creation, self.parent_directory, self.parent)
        self.parent_fd = self.parent_identity = None
        self.parent_record, _ = _private_json(self.parent.path)
        self.parent_scope = checksum(self.parent_record)
        require(
            isinstance(recovery_chain, tuple)
            and len(recovery_chain) <= 8
            and all(
                isinstance(v, str) and len(v) == 64 and set(v) <= set("0123456789abcdef")
                for v in recovery_chain
            )
            and len(set((parent_sha256, *recovery_chain))) == len(recovery_chain) + 1,
            "publisher_recovery_chain_selection",
        )
        binding_hash = checksum(original_creation.binding)
        extra = []
        for index, digest in enumerate(recovery_chain):
            directory = (
                self.selection.root / ".local/cloud/writer-delivery-recovery" / binding_hash
                if index == 0
                else self.selection.root
                / ".local/cloud/writer-delivery-continuations"
                / binding_hash
                / recovery_chain[index - 1]
            )
            extra.append(_RetainedParent(directory, digest))
        self.extra = tuple(extra)
        self.recovery_chain = recovery_chain
        self._original_chain = (self.extra, recovery_chain)
        self.scope["recovery_parent_sha256"] = recovery_chain[-1] if recovery_chain else self.parent.digest
        self.scope_hash = checksum(self.scope)

    def _parent_guard(self):
        require(
            self.writer_preparation is self._original_writer_preparation,
            "publisher_recovery_preparation_changed",
        )
        if self.writer_preparation is not None:
            self.writer_preparation.match(self.selection, self.catalog, self.creation.binding)
            require(
                self.scope.get("writer_preparation_scope") == self.writer_preparation.scope,
                "publisher_recovery_preparation_changed",
            )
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
        require(
            (self.extra, self.recovery_chain) == self._original_chain,
            "publisher_recovery_chain_selection_changed",
        )
        for parent in self.extra:
            parent.guard(self.creation)

    def _directory_path(self, binding):
        self._parent_guard()
        require(binding == self.creation.binding, "publisher_recovery_original_binding")
        if self.recovery_chain:
            return (
                self.selection.root
                / ".local/cloud/writer-delivery-continuations"
                / checksum(binding)
                / self.recovery_chain[-1]
            )
        return self.selection.root / ".local/cloud/writer-delivery-recovery" / checksum(binding)

    def _source(self):
        super()._source()
        self._parent_guard()
        from platform_core.writer_context import REPOSITORY

        for row in (self.parent_record, *(parent.record for parent in self.extra)):
            rid = row["steps"]["dispatch"]["response"]["workflow_run_id"]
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
            all(
                run != row["steps"]["dispatch"]["response"]["workflow_run_id"]
                for row in (self.parent_record, *(parent.record for parent in self.extra))
            ),
            "publisher_recovery_original_run_reply_reused",
        )

    def _creation_gate(self):
        require(
            self.writer_preparation is self._original_writer_preparation,
            "publisher_recovery_preparation_changed",
        )
        if self.writer_preparation is not None:
            self.writer_preparation.match(self.selection, self.catalog, self.creation.binding)
            self.writer_preparation.unprogressed()

    def prepare_grant(self, *, seconds=900):
        self._creation_gate()
        return super().prepare_grant(seconds=seconds)

    def install_secret(self):
        self._creation_gate()
        return super().install_secret()

    def dispatch(self):
        self._creation_gate()
        return super().dispatch()

    def _historical_preparation_scope(self, value):
        from platform_core.writer_unused_successor import UnusedPreparationSuccessor

        preparation = self.writer_preparation
        require(preparation is not None, "publisher_recovery_historical_preparation_required")
        preparation.current()
        expected = {preparation.scope}
        if isinstance(preparation, UnusedPreparationSuccessor):
            expected.add(preparation.retained_preparation.scope)
        from platform_core.writer_startup_successor import StartupPreparationSuccessor

        if isinstance(preparation, StartupPreparationSuccessor):
            expected.add(preparation.retained_preparation.retained_preparation.scope)
        from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor

        if type(preparation) is UnstartedPreparationSuccessor:
            expected.add(preparation.retained_preparation.retained_preparation.retained_preparation.scope)
        from platform_core.writer_prepared_recovery import PreparedStartupRecovery

        if type(preparation) is PreparedStartupRecovery:
            ancestor = preparation.retained_preparation.retained_preparation
            expected.add(ancestor.retained_preparation.scope)
            expected.add(ancestor.retained_preparation.retained_preparation.scope)
        from platform_core.writer_observed_recovery import ObservedStartupRecovery

        if type(preparation) is ObservedStartupRecovery:
            ancestor = preparation
            for _ in range(5):
                ancestor = ancestor.retained_preparation
                expected.add(ancestor.scope)
        from platform_core.writer_binding_successor import BindingPreparationSuccessor

        if type(preparation) is BindingPreparationSuccessor:
            ancestor = preparation
            for _ in range(6):
                ancestor = ancestor.retained_preparation
                expected.add(ancestor.scope)
        require(type(value) is str and value in expected, "publisher_recovery_historical_preparation_scope")

    def _unstarted_original(self, record, plan):
        return record["slots"]["secret"] is None

    def _prepare_parents(self):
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
        for parent in self.extra:
            parent.open()
        self._parent_guard()
        previous = None
        rows = (self.parent_record, *(parent.record for parent in self.extra))
        for index, row in enumerate(rows):
            historical = FetchGrant(
                _canonical(row["grant"]), clock=lambda: _stamp(row["grant"]["created_at"])
            )
            expected_keys = {"bucket", "owner", "source", "endpoint", "ca_pem"}
            if previous is not None:
                expected_keys.add("recovery_parent_sha256")
            if "writer_preparation_scope" in row["scope"]:
                self._historical_preparation_scope(row["scope"]["writer_preparation_scope"])
                expected_keys.add("writer_preparation_scope")
            require(
                set(row) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
                and type(row.get("schema")) is int
                and row["schema"] == 1
                and set(row["scope"]) == expected_keys
                and (previous is None or row["scope"]["recovery_parent_sha256"] == previous)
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
            previous = self.parent.digest if index == 0 else self.recovery_chain[index - 1]
        require(
            len({row["nonce"] for row in rows}) == len(rows)
            and len({row["steps"]["dispatch"]["response"]["workflow_run_id"] for row in rows}) == len(rows),
            "publisher_recovery_duplicate_history",
        )
        if self.create:
            record = self.creation._read()
            plan = self.creation.active_plan()
            require(
                self._unstarted_original(record, plan)
                and record["slots"]["pod"] is not None
                and record["slots"]["pod"]["acknowledged"] is not None
                and plan.selected is not None
                and plan.selected["pod"]["uid"] == record["slots"]["pod"]["acknowledged"]["uid"],
                "publisher_recovery_unstarted_original_required",
            )
            if self.writer_preparation is not None:
                self.writer_preparation.unprogressed()
            else:
                operator = (
                    self.selection.root / ".local/cloud/writer-actions" / checksum(self.creation.binding)
                )
                require(
                    (not operator.exists() and not operator.is_symlink())
                    or (operator.resolve() == operator and operator.is_dir() and not any(operator.iterdir())),
                    "publisher_recovery_operator_history_exists",
                )

    def inspect_parents(self):
        """Run the same creation gates and native parent reads without a child write."""
        require(self.create and not self.used and not self.closed, "publisher_recovery_inspection_once")
        self.used = True
        try:
            self._prepare_parents()
            self._source()
            rows = (self.parent_record, *(parent.record for parent in self.extra))
            return {
                "parents": [
                    {"sha256": digest, "run_id": row["steps"]["dispatch"]["response"]["workflow_run_id"]}
                    for digest, row in zip((self.parent.digest, *self.recovery_chain), rows, strict=True)
                ],
                "directory": self._directory_path(self.creation.binding),
            }
        finally:
            self.close()

    def inspect_retained_parents(self):
        """Observe failed ancestry before a replacement holder exists.

        Existing-only mode opens the original parent locks, not a delivery child.
        It grants no creation gate and cannot reconstruct or dispatch a grant.
        """
        require(not self.create and not self.used and not self.closed, "publisher_recovery_retained_only")
        self.used = True
        try:
            self.selection.current()
            require(self.selection.expected == self.catalog.expected, "publisher_delivery_original_catalog")
            require(
                self.catalog.inspect()["current_action_observed"],
                "publisher_delivery_original_action_required",
            )
            self._prepare_parents()
            self._source()
            rows = (self.parent_record, *(parent.record for parent in self.extra))
            return {
                "parents": [
                    {"sha256": digest, "run_id": row["steps"]["dispatch"]["response"]["workflow_run_id"]}
                    for digest, row in zip((self.parent.digest, *self.recovery_chain), rows, strict=True)
                ],
                "creation_authorized": False,
            }
        finally:
            self.close()

    def __enter__(self):
        try:
            self._prepare_parents()
            return super().__enter__()
        except BaseException:
            self.close()
            raise

    def close(self):
        super().close()
        for parent in reversed(self.extra):
            parent.close()
        if self.parent_fd is not None:
            os.close(self.parent_fd)
            self.parent_fd = None
