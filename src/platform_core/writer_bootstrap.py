"""Assemble original writer components under one retained local operator lock.

Trusted code supplies fresh selections/readers and existing authenticated APIs.
No CLI accepts an uploaded bundle, creates an action, installs a policy or opens
transport. Missing/partial histories refuse rather than becoming fresh journals.
"""

import fcntl
import json
import os
import stat
from copy import deepcopy
from dataclasses import dataclass

from platform_core.deletion_inventory import checksum, require
from platform_core.ecr_probe_journal import EcrProbeJournal
from platform_core.publication_action import ActionPublicationFence
from platform_core.publication_closure import PublicationRunReader
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.runner_drain import RunnerDrainReader
from platform_core.runner_fence import RunnerFence
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_attach import PodStdioHoldingReader, _PinnedFile
from platform_core.writer_auth import HolderTokenVerifier
from platform_core.writer_barriers import WriterBarriers
from platform_core.writer_context import GithubHoldingReader, WriterHoldingContexts
from platform_core.writer_custody_walk import custody_check
from platform_core.writer_messages import HolderObservationJournal
from platform_core.writer_operator import RetainedWriterSelection, WriterOperatorCatalog, _private_json
from platform_core.writer_preparation_continuation import RECEIPT, OriginalPreparationContinuation
from platform_core.writer_remote import RemoteWriterAcquisitions
from platform_core.writer_startup import HolderStartupBudget

JOURNALS = {
    "publisher-fence.json",
    "runner-fence.json",
    "acquisitions.json",
    "remote-acquisitions.json",
    "holder-observations.json",
    "publisher-probes.json",
}
LOCKS = {"operator.lock", "acquisitions.lock"}


@dataclass(frozen=True, repr=False)
class WriterBootstrapSources:
    """Trusted in-memory dependencies, never parsed from a request or private JSON."""

    publisher_selected: dict
    publisher_api: object
    runner_selected: dict
    runner_api: object
    state_reader: object
    association_reader: object
    publisher_holder: GithubHoldingReader
    runner_holder: PodStdioHoldingReader
    publications: PublicationRunReader
    jobs: RunnerDrainReader
    deployment_selection: dict
    deployment_reader: object

    def __repr__(self):
        return "WriterBootstrapSources(trusted_dependencies=12)"

    def scope(self):
        return checksum(
            {
                "publisher": self.publisher_selected,
                "runner": self.runner_selected,
                "publisher_holder": self.publisher_holder.selected,
                "runner_holder": self.runner_holder.selected,
                "deployment": self.deployment_selection,
            }
        )


class OriginalWriterOperator:
    """Single-use assembly; close retains all original records and dispatches.

    create=True initializes only a previously reviewed empty action directory.
    Normal reopening requires every original child and both lock files. It never
    reconstructs a credential object. Use only from trusted serialized bootstrap;
    live API/transport installation remains separate from this composition seam.
    """

    def __init__(
        self, selection, catalog, sources, *, create=False, startup=None, continuation=None, pre_release=None
    ):
        require(
            isinstance(selection, RetainedWriterSelection)
            and isinstance(catalog, WriterOperatorCatalog)
            and isinstance(sources, WriterBootstrapSources)
            and type(create) is bool,
            "writer_bootstrap_trusted_components",
        )
        self.selection, self.catalog, self.sources = selection, catalog, sources
        self.create, self.used, self.closed = create, False, False
        self.fd = self.directory = self.binding = self.directory_identity = None
        self.source_scope = None
        self._receipt = self._original_receipt = None
        self.continuation = self._original_continuation = continuation
        if continuation is not None:
            require(
                isinstance(continuation, OriginalPreparationContinuation) and continuation.create is create,
                "writer_bootstrap_concrete_continuation",
            )
            continuation.match_sources(selection, catalog, sources)
        self.startup = self._original_startup = startup
        if startup is not None:
            require(
                isinstance(startup, HolderStartupBudget)
                and startup.guard == catalog.guard
                and getattr(sources.runner_holder.client, "startup", None) is startup,
                "writer_bootstrap_original_startup",
            )
            startup.match(catalog.binding, sources.runner_holder.selected)
        self.pre_release = self._original_pre_release = pre_release
        self._preparing = False
        if pre_release is not None:
            from platform_core.writer_secret_release import PreparedSecretRelease

            require(type(pre_release) is PreparedSecretRelease, "writer_bootstrap_original_pre_release")
            pre_release._match(self)

    def __repr__(self):
        return f"OriginalWriterOperator(open={self.fd is not None}, closed={self.closed})"

    def _selection(self):
        require(self.pre_release is self._original_pre_release, "writer_bootstrap_pre_release_changed")
        if self.pre_release is not None:
            self.pre_release._match(self)
        require(self.continuation is self._original_continuation, "writer_bootstrap_continuation_changed")
        if self.continuation is not None:
            self.continuation.match_sources(self.selection, self.catalog, self.sources)
        require(self.startup is self._original_startup, "writer_bootstrap_startup_changed")
        if self.startup is not None:
            self.startup.match(self.catalog.binding, self.sources.runner_holder.selected)
            self.startup.limit(60)
        self.selection.current()
        require(self.selection.expected == self.catalog.expected, "writer_bootstrap_original_catalog")
        self.catalog._current()

    @staticmethod
    def _file(info):
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and stat.S_IMODE(info.st_mode) == 0o600,
            "writer_bootstrap_private_file",
        )

    def _directory(self):
        expected = self.selection.root / ".local/cloud/writer-actions" / checksum(self.binding)
        if self.continuation is not None:
            self.continuation.match_sources(self.selection, self.catalog, self.sources)
            expected = self.continuation.directory
        require(
            self.directory == expected and self.directory.resolve() == self.directory,
            "writer_bootstrap_original_directory",
        )
        info = self.directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and (self.directory_identity is None or (info.st_dev, info.st_ino) == self.directory_identity),
            "writer_bootstrap_private_directory",
        )
        return info.st_dev, info.st_ino

    @custody_check
    def _owned(self):
        require(not self.closed and self.fd is not None, "writer_bootstrap_not_open")
        self._directory()
        opened, named = os.fstat(self.fd), (self.directory / "operator.lock").lstat()
        self._file(opened)
        self._file(named)
        require(
            (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino)
            and opened.st_size == named.st_size == 0,
            "writer_bootstrap_lock_changed",
        )
        self._selection()
        require(self.sources.scope() == self.source_scope, "writer_bootstrap_sources_changed")
        require(self._receipt is self._original_receipt, "writer_bootstrap_preparation_changed")
        if self._receipt is not None:
            require(self._receipt.path == self.directory / RECEIPT, "writer_bootstrap_preparation_changed")
            self._receipt.read()

    @custody_check
    def _before_guard(self):
        if self.pre_release is not None:
            self.pre_release._guard(self)
        self._owned()

    def guard(self, binding):
        self._before_guard()
        require(binding == self.binding, "writer_bootstrap_original_binding")
        snapshot = self.catalog.guard(deepcopy(binding))
        self._owned()
        return snapshot

    def _guard_resource_binding(self, binding):
        """Attach the exact resource adapters while an empty operator is ready."""
        if self.pre_release is None:
            return self.guard(binding)
        self.pre_release._binding_guard(self)
        self._owned()
        require(binding == self.binding, "writer_bootstrap_original_binding")
        snapshot = self.catalog.guard(deepcopy(binding))
        self._owned()
        self.pre_release._binding_guard(self)
        return snapshot

    @custody_check
    def _inventory(self, *, complete):
        self._owned()
        actual = {p.name for p in self.directory.iterdir()}
        expected = JOURNALS | LOCKS | ({RECEIPT} if self.continuation is not None else set())
        require(actual <= expected, "writer_bootstrap_unknown_original_file")
        if complete:
            require(actual == expected, "writer_bootstrap_incomplete_original_history")
        for name in actual:
            self._file((self.directory / name).lstat())
            if name == RECEIPT and self.continuation is not None:
                self.continuation.validate_receipt(_private_json(self.directory / name)[0])
            elif name in JOURNALS:
                value, _ = _private_json(self.directory / name)
                require(value.get("binding") == self.binding, "writer_bootstrap_foreign_history")
            else:
                require((self.directory / name).stat().st_size == 0, "writer_bootstrap_lock_changed")

    def _save(self, name, value):
        self.guard(self.binding)
        self._inventory(complete=False)
        require(name in JOURNALS and value.get("binding") == self.binding, "writer_bootstrap_save_scope")
        durable_save(self.directory / name, value)
        saved, _ = _private_json(self.directory / name)
        require(saved == value, "writer_bootstrap_persistence_readback")
        self.guard(self.binding)

    def _journal(self, name):
        if self.create:
            return None
        value, _ = _private_json(self.directory / name)
        return value

    def _save_preparation_receipt(self):
        self.guard(self.binding)
        value = self.continuation.receipt()
        path = self.directory / RECEIPT
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
            handle.flush()
            os.fsync(handle.fileno())
        directory = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        saved, digest = _private_json(path)
        require(saved == value, "writer_bootstrap_preparation_readback")
        self._receipt = self._original_receipt = _PinnedFile(path, digest)
        self.continuation.validate_receipt(value)
        self.guard(self.binding)

    def __enter__(self):
        require(not self.used and not self.closed, "writer_bootstrap_already_used")
        self.used = True
        try:
            if self.pre_release is not None:
                self.pre_release._begin(self)
                self._preparing = True
            elif self.startup is not None:
                self.startup.remaining()
            self._selection()
            observed = self.catalog.inspect()
            require(observed["current_action_observed"], "writer_bootstrap_original_action_required")
            self.binding = deepcopy(self.catalog.binding)
            s = self.sources
            require(
                isinstance(s.publisher_holder, GithubHoldingReader)
                and isinstance(s.runner_holder, PodStdioHoldingReader)
                and isinstance(s.publications, PublicationRunReader)
                and isinstance(s.jobs, RunnerDrainReader)
                and s.publisher_holder.binding == s.runner_holder.binding == self.binding
                and s.publisher_holder.guard == s.runner_holder.guard == self.catalog.guard
                and s.publications.reader is s.publisher_holder.reader
                and callable(s.state_reader)
                and callable(s.association_reader)
                and callable(s.deployment_reader),
                "writer_bootstrap_original_sources",
            )
            self.source_scope = s.scope()
            self.directory = self.selection.root / ".local/cloud/writer-actions" / checksum(self.binding)
            if self.continuation is not None:
                self.continuation.match_sources(self.selection, self.catalog, s)
                if self.create:
                    self.continuation.unprogressed()
                self.directory = self.continuation.directory
            self.directory_identity = self._directory()
            # No parent or directory is created; no restart fallback is available.
            if self.create:
                require(not any(self.directory.iterdir()), "writer_bootstrap_fresh_directory_required")
                if self.continuation is not None:
                    self.continuation.claim_child()
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
            if self.create:
                flags |= os.O_CREAT | os.O_EXCL
            self.fd = os.open(self.directory / "operator.lock", flags, 0o600)
            self._file(os.fstat(self.fd))
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_bootstrap_busy") from None
            self._inventory(complete=not self.create)
            if self.continuation is not None and self.create:
                self._save_preparation_receipt()
            elif self.continuation is not None:
                _, digest = _private_json(self.directory / RECEIPT)
                self._receipt = self._original_receipt = _PinnedFile(self.directory / RECEIPT, digest)
            self.guard(self.binding)
            self.publisher = ActionPublicationFence(
                self.binding,
                s.publisher_selected,
                s.publisher_api,
                self.guard,
                lambda value: self._save("publisher-fence.json", value),
                journal=self._journal("publisher-fence.json"),
            )
            runner_selected = s.runner_selected
            if self.pre_release is not None:
                runner_selected = self.pre_release._runner_selection(self)
            self.runner = RunnerFence(
                self.binding,
                runner_selected,
                s.runner_api,
                self.guard,
                lambda value: self._save("runner-fence.json", value),
                state_reader=s.state_reader,
                association_reader=s.association_reader,
                journal=self._journal("runner-fence.json"),
            )
            publisher = GithubHoldingReader(
                self.binding,
                s.publisher_holder.selected,
                s.publisher_holder.reader,
                self.guard,
                clock=self.catalog.clock,
            )
            runner = PodStdioHoldingReader(
                self.binding,
                s.runner_holder.selected,
                s.runner_holder.client,
                self.guard,
                clock=self.catalog.clock,
            )
            self.contexts = WriterHoldingContexts(publisher, runner)
            self.barriers = WriterBarriers(
                self.binding,
                self.publisher,
                self.runner,
                s.publications,
                s.jobs,
                s.deployment_selection,
                s.deployment_reader,
                runner_holder=runner,
            )
            acquisition_type = WriterAcquisitions
            acquisition_args = ()
            if self.pre_release is not None:
                from platform_core.writer_secret_release import _PreparedAcquisitions

                acquisition_type = _PreparedAcquisitions
                acquisition_args = (self.pre_release,)
            self.acquisitions = acquisition_type(
                *acquisition_args,
                self.directory,
                self.binding,
                self.publisher,
                self.runner,
                self.contexts.contexts,
                self.contexts,
                create=self.create,
                clock=self.catalog.clock,
            )
            self.verifier = HolderTokenVerifier(self.contexts, clock=self.catalog.clock)
            self.remote = RemoteWriterAcquisitions(
                self.acquisitions,
                self.verifier,
                create=self.create,
                clock=self.catalog.clock,
            )
            self.observations = HolderObservationJournal(
                self.acquisitions,
                self.verifier,
                create=self.create,
                clock=self.catalog.clock,
            )
            self.probes = EcrProbeJournal(
                self.acquisitions, create=self.create, initialize_unacquired=self.create
            )
            self._inventory(complete=True)
            self.guard(self.binding)
            if self.pre_release is not None:
                self.pre_release._finish(self)
                self._preparing = False
            return self
        except BaseException:
            self._preparing = False
            if self.pre_release is not None:
                self.pre_release._fail()
            if self._original_startup is not None:
                self._original_startup.fail()
            self.close()
            raise

    def close(self):
        self.closed = True
        if self.fd is not None:
            descriptor, self.fd = self.fd, None
            os.close(descriptor)

    def __exit__(self, *_):
        self.close()
