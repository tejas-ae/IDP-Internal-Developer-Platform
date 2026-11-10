"""Read-only custody of the exact eight-file successor startup-stop boundary.

Missing probe history stays missing. This returns observations, never an
operator, continuation, creation gate, remote-absence proof or retry authority.
"""

import fcntl
import hashlib
import json
import os
import stat
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from datetime import datetime

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import runner_policy
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_bootstrap import JOURNALS, LOCKS
from platform_core.writer_operator import _private_json
from platform_core.writer_preparation_continuation import RECEIPT, _runner_identity
from platform_core.writer_unused_review import _locked_unused_child
from platform_core.writer_unused_successor import UnusedPreparationSuccessor

FILES = (JOURNALS | LOCKS | {RECEIPT}) - {"publisher-probes.json"}
ATTRS = ("st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")


def _hash(value):
    return type(value) is str and len(value) == 64 and set(value) <= set("0123456789abcdef")


def _receipt(value, expected, now):
    require(
        type(value) is dict
        and set(value) == set(expected) | {"created_at"}
        and type(value["schema"]) is int
        and {k: v for k, v in value.items() if k != "created_at"} == expected,
        "writer_partial_receipt_changed",
    )
    try:
        created = datetime.fromisoformat(value["created_at"])
        require(created.tzinfo is not None and created <= now, "writer_partial_receipt_time")
    except ValueError, TypeError:
        raise Rejected("writer_partial_receipt_time") from None
    return created


def _journals(values, binding, ancestor):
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
    }
    for name, empty in (
        ("acquisitions.json", "slots"),
        ("remote-acquisitions.json", "requests"),
        ("holder-observations.json", "observations"),
    ):
        v = values[name]
        require(
            type(v) is dict
            and set(v) == shapes[name]
            and type(v["schema"]) is int
            and v["schema"] == 1
            and v["binding"] == binding
            and type(v[empty]) is dict
            and not v[empty]
            and _hash(v["targets_sha256"]),
            "writer_partial_progress_or_schema",
        )
    targets = values["acquisitions.json"]["targets_sha256"]
    require(
        all(values[n]["targets_sha256"] == targets for n in shapes)
        and _hash(values["remote-acquisitions.json"]["holder_selection_sha256"])
        and values["remote-acquisitions.json"]["holder_selection_sha256"]
        == values["holder-observations.json"]["holder_selection_sha256"],
        "writer_partial_targets_or_holder_scope",
    )
    publisher, runner = values["publisher-fence.json"], values["runner-fence.json"]
    require(
        publisher == ancestor._view.publisher
        and type(publisher["schema"]) is int
        and type(publisher["component"]["schema"]) is int,
        "writer_partial_publisher_changed",
    )
    require(
        type(runner) is dict
        and set(runner) == {"schema", "binding", "target", "target_sha256", "policy_sha256", "state"}
        and type(runner["schema"]) is int
        and runner["schema"] == 2
        and runner["binding"] == binding
        and runner["state"] == "prepared"
        and runner["target_sha256"] == checksum(runner["target"])
        and runner["policy_sha256"] == checksum(runner_policy())
        and checksum(_runner_identity(runner["target"]))
        == checksum(_runner_identity(ancestor._view.runner["target"])),
        "writer_partial_runner_changed",
    )


class _HistoricalPartialPreparation(UnusedPreparationSuccessor):
    """Existing-only ancestry view, never a normal partial-operator reopen."""

    def __enter__(self):
        raise Rejected("writer_partial_review_context_required")

    def current(self):
        require(
            self._retained_preparation is self._original_retained_preparation,
            "writer_partial_ancestor_changed",
        )
        super().current()


@contextmanager
def _locked_partial_successor(
    resources,
    parent_hashes,
    child_hashes,
    child_claim_hash,
    partial_hashes,
    partial_claim_hash,
    *,
    mount_review=None,
):
    require(
        type(partial_hashes) is dict
        and set(partial_hashes) == FILES
        and all(_hash(v) for v in [*partial_hashes.values(), partial_claim_hash]),
        "writer_partial_expected_hashes",
    )
    expected_hashes = deepcopy(partial_hashes)
    with ExitStack() as stack:
        ancestor, ancestor_current, ancestry = stack.enter_context(
            _locked_unused_child(
                resources, parent_hashes, child_hashes, child_claim_hash, mount_review=mount_review
            )
        )
        # Constructor derives the historical path/scope only. Never enter this
        # capability: its normal existing-child gate must still reject eight files.
        shape = _HistoricalPartialPreparation(
            resources,
            parent_hashes,
            child_hashes,
            child_claim_hash,
            create=False,
            mount_review=mount_review,
        )
        directory = shape.directory
        require(directory.resolve() == directory, "writer_partial_directory")
        original = directory.lstat()
        require(
            stat.S_ISDIR(original.st_mode)
            and original.st_uid == os.getuid()
            and stat.S_IMODE(original.st_mode) == 0o700,
            "writer_partial_directory",
        )
        claim_pin = _PinnedFile(shape.claim_path, partial_claim_hash)
        claim, claim_digest = _private_json(shape.claim_path)
        require(
            claim_digest == partial_claim_hash
            and type(claim) is dict
            and set(claim) == {"schema", "receipt", "directory_identity"}
            and type(claim["schema"]) is int
            and claim["schema"] == 1
            and type(claim["directory_identity"]) is list
            and len(claim["directory_identity"]) == 2
            and all(type(v) is int and v >= 0 for v in claim["directory_identity"])
            and claim["directory_identity"] == [original.st_dev, original.st_ino]
            and claim_pin.read() == json.dumps(claim, sort_keys=True, separators=(",", ":")).encode(),
            "writer_partial_claim_changed",
        )
        expected_receipt = {
            "schema": 1,
            "binding": deepcopy(shape.binding),
            "scope_sha256": shape.scope,
            "parent": str(shape.parent),
            "parent_hashes": deepcopy(shape.hashes),
            "directory": str(directory),
        }
        claimed_at = _receipt(claim["receipt"], expected_receipt, resources.catalog.clock())
        held, pins = {}, {}

        def inventory():
            ancestor_current()
            info = directory.lstat()
            require(
                directory.resolve() == directory
                and (info.st_dev, info.st_ino, info.st_mode, info.st_uid)
                == (original.st_dev, original.st_ino, original.st_mode, original.st_uid)
                and set(p.name for p in directory.iterdir()) == FILES,
                "writer_partial_inventory_changed",
            )
            claim_pin.read()
            require(
                shape.claim_path.resolve() == shape.claim_path
                and tuple(getattr(shape.claim_path.lstat(), k) for k in ATTRS)
                == tuple(claim_pin.identity[i] for i in (0, 1, 2, 3, 5, 6, 7, 8)),
                "writer_partial_claim_changed",
            )
            for name, digest in expected_hashes.items():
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
                        "writer_partial_private_file",
                    )
                    raw = handle.read(131073)
                    after, named = os.fstat(handle.fileno()), path.lstat()
                pin = tuple(getattr(before, k) for k in ATTRS)
                require(
                    pin == tuple(getattr(after, k) for k in ATTRS) == tuple(getattr(named, k) for k in ATTRS)
                    and pins.setdefault(name, pin) == pin
                    and len(raw) == before.st_size
                    and hashlib.sha256(raw).hexdigest() == digest,
                    "writer_partial_file_changed",
                )
                if name in LOCKS:
                    require(before.st_size == 0, "writer_partial_lock_changed")
                if name in held:
                    opened = os.fstat(held[name])
                    require(
                        (opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                        "writer_partial_lock_changed",
                    )

        inventory()
        for name in sorted(LOCKS):
            fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_partial_busy") from None
            held[name] = fd
        inventory()
        values = {n: _private_json(directory / n)[0] for n in JOURNALS - {"publisher-probes.json"}}
        _journals(values, shape.binding, ancestor)
        receipt, _ = _private_json(directory / RECEIPT)
        require(
            _receipt(receipt, expected_receipt, resources.catalog.clock()) >= claimed_at,
            "writer_partial_receipt_order",
        )
        inventory()
        report = {
            "schema": 1,
            "binding_sha256": checksum(shape.binding),
            "historical_scope_sha256": shape.scope,
            "ancestor_review_sha256": checksum(ancestry),
            "partial_hashes": expected_hashes,
            "partial_claim_sha256": partial_claim_hash,
            "missing_journal": "publisher-probes.json",
            "local_progress_absent": True,
            "native_state_verified": False,
            "remote_credentials_absent_proven": False,
            "normal_reopen_supported": False,
            "retry_authorized": False,
            "new_journals_created": 0,
        }
        # Open only a historical, existing-only view under the locks already
        # held above. Its inherited complete-child gate remains unchanged.
        shape.used = True
        shape._view = ancestor._view
        shape._retained_preparation = shape._original_retained_preparation = ancestor
        shape._custody_check = shape._original_custody_check = inventory
        try:
            shape._load_claim()
            shape.current()
            yield shape, deepcopy(report)
        finally:
            try:
                inventory()
            finally:
                shape.close()


@contextmanager
def review_partial_successor(
    resources,
    parent_hashes,
    child_hashes,
    child_claim_hash,
    partial_hashes,
    partial_claim_hash,
    *,
    mount_review=None,
):
    with _locked_partial_successor(
        resources,
        parent_hashes,
        child_hashes,
        child_claim_hash,
        partial_hashes,
        partial_claim_hash,
        mount_review=mount_review,
    ) as (_, report):
        yield deepcopy(report)
