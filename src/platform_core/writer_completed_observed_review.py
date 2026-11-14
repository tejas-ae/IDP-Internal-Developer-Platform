"""Exact read-only custody of the completed, unused observed-recovery child."""

import fcntl
import hashlib
import os
import stat
from contextlib import ExitStack, contextmanager
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap import JOURNALS, LOCKS
from platform_core.writer_observed_recovery import ObservedStartupRecovery
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import ATTRS, _hash, _journals
from platform_core.writer_preparation_continuation import RECEIPT

FILES = JOURNALS | LOCKS | {RECEIPT}


class _HistoricalCompletedObserved(ObservedStartupRecovery):
    def __init__(self, *args, **kwargs):
        self._inventory_check = self._original_inventory_check = None
        super().__init__(*args, **kwargs)

    def __enter__(self):
        raise Rejected("writer_observed_completed_review_context_required")

    def current(self):
        require(
            self._inventory_check is self._original_inventory_check,
            "writer_observed_completed_custody_changed",
        )
        if self._inventory_check is None:
            super().current()
        else:
            # The installed inventory callback starts with the full base check.
            # Run that ancestry walk once, then check every retained file/lock.
            self._inventory_check()


@contextmanager
def _locked_completed_observed(
    *ancestry,
    observed_hashes,
    observed_claim_hash,
    prepared_hashes,
    prepared_claim_hash,
    completed_hashes,
    completed_claim_hash,
    mount_review=None,
):
    require(
        type(observed_hashes) is dict
        and set(observed_hashes) == FILES
        and all(_hash(v) for v in [*observed_hashes.values(), observed_claim_hash]),
        "writer_observed_completed_expected_hashes",
    )
    expected = deepcopy(observed_hashes)
    with ExitStack() as stack:
        historical = _HistoricalCompletedObserved(
            *ancestry,
            create=False,
            prepared_hashes=prepared_hashes,
            prepared_claim_hash=prepared_claim_hash,
            completed_hashes=completed_hashes,
            completed_claim_hash=completed_claim_hash,
            mount_review=mount_review,
        )
        # Open existing metadata only. The public subclass entry point is
        # deliberately unavailable, and the normal complete-child gate is kept.
        ObservedStartupRecovery.__enter__(historical)
        stack.callback(historical.close)
        require(_private_json(historical.claim_path)[1] == observed_claim_hash, "writer_observed_claim_hash")
        directory = historical.directory
        original = directory.lstat()
        require(
            directory.resolve() == directory
            and stat.S_ISDIR(original.st_mode)
            and original.st_uid == os.getuid()
            and stat.S_IMODE(original.st_mode) == 0o700,
            "writer_observed_completed_directory",
        )
        held, pins = {}, {}

        def inventory():
            # Bypass only this subclass's extra callback to avoid recursion.
            # All original scope, claim and ancestor checks still run.
            ObservedStartupRecovery.current(historical)
            info = directory.lstat()
            require(
                directory.resolve() == directory
                and (info.st_dev, info.st_ino, info.st_mode, info.st_uid)
                == (original.st_dev, original.st_ino, original.st_mode, original.st_uid)
                and {p.name for p in directory.iterdir()} == FILES,
                "writer_observed_completed_inventory_changed",
            )
            for name, digest in expected.items():
                path = directory / name
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
                with os.fdopen(fd, "rb") as handle:
                    before = os.fstat(handle.fileno())
                    require(
                        stat.S_ISREG(before.st_mode)
                        and before.st_uid == os.getuid()
                        and stat.S_IMODE(before.st_mode) == 0o600
                        and before.st_nlink == 1
                        and before.st_size <= 131072,
                        "writer_observed_completed_private_file",
                    )
                    raw = handle.read(131073)
                    after, named = os.fstat(handle.fileno()), path.lstat()
                pin = tuple(getattr(before, k) for k in ATTRS)
                require(
                    pin == tuple(getattr(after, k) for k in ATTRS) == tuple(getattr(named, k) for k in ATTRS)
                    and pins.setdefault(name, pin) == pin
                    and len(raw) == before.st_size
                    and hashlib.sha256(raw).hexdigest() == digest,
                    "writer_observed_completed_file_changed",
                )
                if name in LOCKS:
                    require(before.st_size == 0, "writer_observed_completed_lock_changed")
                if name in held:
                    opened = os.fstat(held[name])
                    require(
                        (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                        "writer_observed_completed_lock_changed",
                    )

        inventory()
        for name in sorted(LOCKS):
            fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_observed_completed_busy") from None
            held[name] = fd
        inventory()
        values = {name: _private_json(directory / name)[0] for name in JOURNALS}
        _journals(values, historical.binding, historical.retained_preparation)
        probe = values["publisher-probes.json"]
        require(
            type(probe) is dict
            and set(probe) == {"schema", "binding", "target_sha256", "requests"}
            and type(probe["schema"]) is int
            and probe["schema"] == 1
            and probe["binding"] == historical.binding
            and probe["target_sha256"] == checksum(values["publisher-fence.json"]["component"]["target"])
            and type(probe["requests"]) is dict
            and probe["requests"] == {},
            "writer_observed_completed_probe_progress_or_schema",
        )
        historical._inventory_check = historical._original_inventory_check = inventory
        historical.current()
        report = {
            "schema": 1,
            "binding_sha256": checksum(historical.binding),
            "historical_scope_sha256": historical.scope,
            "observed_hashes": expected,
            "observed_claim_sha256": observed_claim_hash,
            "existing_preparation_locks": 13,
            "local_progress_absent": True,
            "authenticated_native_read_performed": False,
            "remote_credentials_absent_proven": False,
            "retry_authorized": False,
            "new_journals_created": 0,
        }
        try:
            yield historical, deepcopy(report)
        finally:
            inventory()


@contextmanager
def review_completed_observed_preparation(*args, **kwargs):
    with _locked_completed_observed(*args, **kwargs) as (_, report):
        yield deepcopy(report)
