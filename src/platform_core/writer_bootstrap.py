"""Assemble original writer components under one retained local operator lock.

Trusted code supplies fresh selections/readers and existing authenticated APIs.
No CLI accepts an uploaded bundle, creates an action, installs a policy or opens
transport. Missing/partial histories refuse rather than becoming fresh journals.
"""

import fcntl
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
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_auth import HolderTokenVerifier
from platform_core.writer_barriers import WriterBarriers
from platform_core.writer_context import GithubHoldingReader, WriterHoldingContexts
from platform_core.writer_messages import HolderObservationJournal
from platform_core.writer_operator import RetainedWriterSelection, WriterOperatorCatalog, _private_json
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

    def __init__(self, selection, catalog, sources, *, create=False, startup=None):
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
        self.startup = self._original_startup = startup
        if startup is not None:
            require(
                isinstance(startup, HolderStartupBudget)
                and startup.guard == catalog.guard
                and getattr(sources.runner_holder.client, "startup", None) is startup,
                "writer_bootstrap_original_startup",
            )
            startup.match(catalog.binding, sources.runner_holder.selected)

    def __repr__(self):
        return f"OriginalWriterOperator(open={self.fd is not None}, closed={self.closed})"

    def _selection(self):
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
        require(
            self.directory == self.selection.root / ".local/cloud/writer-actions" / checksum(self.binding)
            and self.directory.resolve() == self.directory,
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

    def guard(self, binding):
        self._owned()
        require(binding == self.binding, "writer_bootstrap_original_binding")
        snapshot = self.catalog.guard(deepcopy(binding))
        self._owned()
        return snapshot

    def _inventory(self, *, complete):
        self._owned()
        actual = {p.name for p in self.directory.iterdir()}
        require(actual <= JOURNALS | LOCKS, "writer_bootstrap_unknown_original_file")
        if complete:
            require(actual == JOURNALS | LOCKS, "writer_bootstrap_incomplete_original_history")
        for name in actual:
            self._file((self.directory / name).lstat())
            if name in JOURNALS:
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

    def __enter__(self):
        require(not self.used and not self.closed, "writer_bootstrap_already_used")
        self.used = True
        try:
            if self.startup is not None:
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
            self.directory_identity = self._directory()
            # No parent or directory is created; no restart fallback is available.
            if self.create:
                require(not any(self.directory.iterdir()), "writer_bootstrap_fresh_directory_required")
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
            self.guard(self.binding)
            self.publisher = ActionPublicationFence(
                self.binding,
                s.publisher_selected,
                s.publisher_api,
                self.guard,
                lambda value: self._save("publisher-fence.json", value),
                journal=self._journal("publisher-fence.json"),
            )
            self.runner = RunnerFence(
                self.binding,
                s.runner_selected,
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
            self.acquisitions = WriterAcquisitions(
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
            self.probes = EcrProbeJournal(self.acquisitions, create=self.create)
            self._inventory(complete=True)
            self.guard(self.binding)
            return self
        except BaseException:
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
