"""Inspect an incomplete original preparation without completing or replacing it."""

import fcntl
import hashlib
import os
import stat
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_action import ActionPublicationFence
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import RunnerFence
from platform_core.writer_operator import _private_json

FILES = {"operator.lock", "acquisitions.lock", "publisher-fence.json", "runner-fence.json"}


class _LockedPreparation:
    def __init__(self, resources, directory, hashes, publisher, runner, inventory, report):
        self.resources, self.directory = resources, directory
        self.hashes, self.publisher, self.runner = map(deepcopy, (hashes, publisher, runner))
        self._guard = inventory
        self._scope = checksum([self.hashes, self.publisher, self.runner])
        self.report = deepcopy(report)

    def current(self):
        require(
            checksum([self.hashes, self.publisher, self.runner]) == self._scope,
            "writer_preparation_view_changed",
        )
        self._guard()


@contextmanager
def _locked_preparation(resources, expected_hashes, *, native=True):
    """Read the actual four-file boundary under both existing locks.

    This returns observations, never a bootstrap/session/recovery capability.
    Fresh native reads use the original fence readers and reject changed roles,
    authority, state versions, associations or any unowned policy.
    """
    from platform_core.writer_sources import OriginalWriterResources

    require(type(native) is bool, "writer_preparation_native_mode")
    require(
        isinstance(resources, OriginalWriterResources) and resources.operator is None,
        "writer_preparation_original_resources",
    )
    require(
        isinstance(expected_hashes, dict)
        and set(expected_hashes) == FILES
        and all(
            isinstance(v, str) and len(v) == 64 and set(v) <= set("0123456789abcdef")
            for v in expected_hashes.values()
        ),
        "writer_preparation_expected_inventory",
    )
    resources.current()
    binding = deepcopy(resources.binding)
    expected_hashes = deepcopy(expected_hashes)
    directory = resources.identity.selection.root / ".local/cloud/writer-actions" / checksum(binding)
    require(directory.resolve() == directory, "writer_preparation_original_directory")
    original = directory.lstat()
    require(
        stat.S_ISDIR(original.st_mode)
        and original.st_uid == os.getuid()
        and stat.S_IMODE(original.st_mode) == 0o700,
        "writer_preparation_private_directory",
    )

    active, file_pins, held = [True], {}, {}

    def inventory():
        require(active[0] and resources.operator is None, "writer_preparation_review_closed")
        resources.current()
        info = directory.lstat()
        require(
            (info.st_dev, info.st_ino, info.st_mode, info.st_uid)
            == (original.st_dev, original.st_ino, original.st_mode, original.st_uid)
            and {p.name for p in directory.iterdir()} == FILES,
            "writer_preparation_original_inventory",
        )
        for name in FILES:
            path = directory / name
            info = path.lstat()
            require(
                stat.S_ISREG(info.st_mode)
                and info.st_uid == os.getuid()
                and info.st_nlink == 1
                and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_size <= 131072,
                "writer_preparation_private_file",
            )
            pin = (
                info.st_dev,
                info.st_ino,
                info.st_mode,
                info.st_uid,
                info.st_nlink,
                info.st_size,
                info.st_mtime_ns,
                info.st_ctime_ns,
            )
            require(file_pins.setdefault(name, pin) == pin, "writer_preparation_file_replaced")
            if name in held:
                opened = os.fstat(held[name])
                require(
                    (opened.st_dev, opened.st_ino) == (info.st_dev, info.st_ino),
                    "writer_preparation_original_lock",
                )
            if name.endswith(".lock"):
                require(info.st_size == 0, "writer_preparation_original_lock")
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            with os.fdopen(fd, "rb") as handle:
                opened = os.fstat(handle.fileno())
                require(
                    (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mode)
                    == (info.st_dev, info.st_ino, info.st_size, info.st_mode),
                    "writer_preparation_private_file",
                )
                raw = handle.read(131073)
                named = path.lstat()
                require(
                    (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
                    == (named.st_dev, named.st_ino, named.st_size, named.st_mtime_ns)
                    and len(raw) == opened.st_size,
                    "writer_preparation_private_file",
                )
            require(
                hashlib.sha256(raw).hexdigest() == expected_hashes[name], "writer_preparation_original_hash"
            )

    def no_save(value):
        raise Rejected("writer_preparation_read_only")

    with ExitStack() as stack:
        inventory()
        for name in ("operator.lock", "acquisitions.lock"):
            path = directory / name
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_preparation_busy") from None
            opened, named = os.fstat(fd), path.lstat()
            require(
                (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino) and opened.st_size == 0,
                "writer_preparation_original_lock",
            )
            held[name] = fd
        inventory()
        publisher, _ = _private_json(directory / "publisher-fence.json")
        runner, _ = _private_json(directory / "runner-fence.json")
        require(
            publisher.get("binding") == runner.get("binding") == binding
            and publisher.get("component", {}).get("steps") == {}
            and runner.get("state") == "prepared",
            "writer_preparation_progressed",
        )
        if native:
            caller = resources.call(["sts", "get-caller-identity"])
            require(
                caller.get("Account") == resources.account
                and caller.get("Arn") == resources.identity.context["principal_arn"],
                "writer_preparation_original_caller",
            )
        publication = ActionPublicationFence(
            binding,
            publisher["component"]["target"],
            resources.publisher_api,
            resources.catalog.guard,
            no_save,
            journal=publisher,
        )
        execution = RunnerFence(
            binding,
            runner["target"],
            resources.runner_api,
            resources.catalog.guard,
            no_save,
            state_reader=resources.state.observation,
            association_reader=resources.associations.collect,
            journal=runner,
        )
        if native:
            publication.read()
            execution.read()
        inventory()
        report = {
            "observed_at": datetime.now(UTC).isoformat(),
            "classification": "Read-only original incomplete-preparation review; no recovery capability",
            "original_four_file_inventory_and_hashes_match": True,
            "both_original_locks_held": True,
            "publisher_steps_empty_and_runner_prepared": True,
            "native_role_repository_state_and_association_checks_pass": native,
            "unowned_native_fences_absent": native,
            "new_journals_created": 0,
            "files_cleared_or_reconstructed": 0,
            "normal_reopen_supported": False,
            "recovery_authorized": False,
            "credential_samples_acquired": 0,
            "policy_writes": 0,
            "proofs_admitted": 0,
            "resource_deletions": 0,
            "shared_teardown": False,
        }
        view = _LockedPreparation(resources, directory, expected_hashes, publisher, runner, inventory, report)
        try:
            yield view
        finally:
            active[0] = False


def review_incomplete_preparation(resources, expected_hashes):
    """Observe the locked parent and native authority; grant no recovery capability."""
    with _locked_preparation(resources, expected_hashes) as view:
        view.current()
        return deepcopy(view.report)
