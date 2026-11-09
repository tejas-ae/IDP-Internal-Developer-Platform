"""Read-only custody review of a complete, locally unused continuation.

The report grants no retry, new directory, holder retargeting or native authority.
Empty local journals alone do not establish that remote credentials never existed.
"""

import fcntl
import hashlib
import os
import stat
from contextlib import ExitStack, contextmanager
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap import JOURNALS, LOCKS
from platform_core.writer_operator import _private_json
from platform_core.writer_preparation_continuation import RECEIPT, OriginalPreparationContinuation


@contextmanager
def _locked_unused_child(resources, parent_hashes, child_hashes, claim_hash, *, mount_review=None):
    require(
        type(child_hashes) is dict
        and set(child_hashes) == JOURNALS | LOCKS | {RECEIPT}
        and all(
            type(v) is str and len(v) == 64 and set(v) <= set("0123456789abcdef")
            for v in [*child_hashes.values(), claim_hash]
        ),
        "writer_unused_expected_hashes",
    )
    expected = deepcopy(child_hashes)
    with ExitStack() as stack:
        existing = stack.enter_context(
            OriginalPreparationContinuation(resources, parent_hashes, create=False, mount_review=mount_review)
        )
        require(_private_json(existing.claim_path)[1] == claim_hash, "writer_unused_claim_hash")
        held, pins = {}, {}

        def inventory():
            existing.current()
            existing._complete_child()
            require(
                set(p.name for p in existing.directory.iterdir()) == set(expected), "writer_unused_inventory"
            )
            for name, digest in expected.items():
                path = existing.directory / name
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
                with os.fdopen(fd, "rb") as handle:
                    before = os.fstat(handle.fileno())
                    require(before.st_size <= 131072, "writer_unused_file_size")
                    raw = handle.read(131073)
                    after, named = os.fstat(handle.fileno()), path.lstat()
                attrs = (
                    "st_dev",
                    "st_ino",
                    "st_mode",
                    "st_uid",
                    "st_nlink",
                    "st_size",
                    "st_mtime_ns",
                    "st_ctime_ns",
                )
                pin = tuple(getattr(before, k) for k in attrs)
                require(
                    pin == tuple(getattr(after, k) for k in attrs) == tuple(getattr(named, k) for k in attrs)
                    and (name not in pins or pin == pins[name])
                    and stat.S_ISREG(before.st_mode)
                    and before.st_uid == os.getuid()
                    and stat.S_IMODE(before.st_mode) == 0o600
                    and before.st_nlink == 1
                    and len(raw) == before.st_size
                    and hashlib.sha256(raw).hexdigest() == digest,
                    "writer_unused_file_changed",
                )
                pins[name] = pin
                if name in held:
                    opened = os.fstat(held[name])
                    require(
                        (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino)
                        and before.st_size == 0,
                        "writer_unused_lock_changed",
                    )

        inventory()
        for name in sorted(LOCKS):
            fd = os.open(
                existing.directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
            )
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_unused_busy") from None
            held[name] = fd
        inventory()
        values = {name: _private_json(existing.directory / name)[0] for name in JOURNALS}
        for value in values.values():
            require(
                type(value) is dict
                and value.get("binding") == existing.binding
                and type(value.get("schema")) is int,
                "writer_unused_binding",
            )
        empty = {
            "acquisitions.json": "slots",
            "remote-acquisitions.json": "requests",
            "holder-observations.json": "observations",
            "publisher-probes.json": "requests",
        }
        shapes = {
            "acquisitions.json": {"schema", "binding", "targets_sha256", "slots"},
            "remote-acquisitions.json": {
                "schema",
                "binding",
                "targets_sha256",
                "holder_selection_sha256",
                "requests",
            },
            "holder-observations.json": {
                "schema",
                "binding",
                "targets_sha256",
                "holder_selection_sha256",
                "observations",
            },
            "publisher-probes.json": {"schema", "binding", "target_sha256", "requests"},
        }
        for name, key in empty.items():
            value = values[name]
            require(
                set(value) == shapes[name]
                and value["schema"] == 1
                and type(value[key]) is dict
                and not value[key],
                "writer_unused_progress_or_schema",
            )
        targets = values["acquisitions.json"]["targets_sha256"]
        require(
            all(
                values[name]["targets_sha256"] == targets
                for name in ("remote-acquisitions.json", "holder-observations.json")
            ),
            "writer_unused_targets",
        )
        require(
            values["remote-acquisitions.json"]["holder_selection_sha256"]
            == values["holder-observations.json"]["holder_selection_sha256"],
            "writer_unused_holder_scope",
        )
        publisher, runner = values["publisher-fence.json"], values["runner-fence.json"]
        require(
            publisher["schema"] == runner["schema"] == 2
            and publisher.get("component", {}).get("steps") == {}
            and runner.get("state") == "prepared",
            "writer_unused_fence_progress",
        )
        inventory()
        report = {
            "schema": 1,
            "binding_sha256": checksum(existing.binding),
            "child_hashes": expected,
            "claim_sha256": claim_hash,
            "local_progress_absent": True,
            "native_state_verified": False,
            "remote_credentials_absent_proven": False,
            "retry_authorized": False,
        }
        try:
            yield existing, inventory, deepcopy(report)
        finally:
            inventory()


@contextmanager
def review_unused_child(resources, parent_hashes, child_hashes, claim_hash, *, mount_review=None):
    with _locked_unused_child(
        resources, parent_hashes, child_hashes, claim_hash, mount_review=mount_review
    ) as (_, _, report):
        yield deepcopy(report)
