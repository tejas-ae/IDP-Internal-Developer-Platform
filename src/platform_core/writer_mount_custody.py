"""Explicit append-only custody evidence for one owner-confirmed Mac restart.

This cannot edit a claim, create a successor, prove historical volume identity
or authorize native execution. Only an existing-only parent may consume it.
"""

import hashlib
import os
import plistlib
import re
import stat
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_operator import _private_json


def _tools(hashes):
    require(set(hashes) == {"df", "diskutil"}, "writer_mount_tool_scope")
    return {
        name: _PinnedFile(Path(path), hashes[name], executable=True)
        for name, path in (("df", "/bin/df"), ("diskutil", "/usr/sbin/diskutil"))
    }


def _volume_uuid(directory, tools):
    require(sys.platform == "darwin", "writer_mount_macos_required")
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    try:
        for tool in tools.values():
            tool.read()
        reply = subprocess.run(
            [str(tools["df"].path), "-P", str(directory)],
            env=env,
            capture_output=True,
            timeout=5,
            close_fds=True,
        )
        require(reply.returncode == 0 and len(reply.stdout) <= 65536, "writer_mount_device_read")
        device = reply.stdout.decode("utf-8").splitlines()[-1].split()[0]
        require(re.fullmatch(r"/dev/disk[0-9]+s[0-9]+(?:s[0-9]+)?", device), "writer_mount_fixed_device")
        reply = subprocess.run(
            [str(tools["diskutil"].path), "info", "-plist", device],
            env=env,
            capture_output=True,
            timeout=5,
            close_fds=True,
        )
        require(reply.returncode == 0 and len(reply.stdout) <= 131072, "writer_mount_volume_read")
        value = plistlib.loads(reply.stdout)
        require(value.get("FilesystemType") == "apfs", "writer_mount_apfs_required")
        return value["VolumeUUID"]
    except Exception:
        # No raw command, output or volume identifiers enter an exception.
        from platform_core.runner_contract import Rejected

        raise Rejected("writer_mount_volume_unavailable") from None


class ReviewedMountCustody:
    """Pin one reviewed proposal and its current mount for this process lifetime.

    UUID observation occurs once on entry, before startup. Every later check
    pins the observed device/inode and original file identities/bytes. A further
    remount refuses; no device number is rewritten into the historical claim.
    """

    def __init__(self, path, digest):
        from platform_core.writer_bootstrap import JOURNALS, LOCKS

        self.proposal = _PinnedFile(path, digest)
        self.value = deepcopy(_private_json(path)[0])
        v = self.value
        require(
            type(v) is dict
            and set(v)
            == {
                "schema",
                "binding_sha256",
                "directory",
                "claim_path",
                "claim_sha256",
                "child_hashes",
                "recorded_identity",
                "reviewed_identity",
                "volume_uuid",
                "tool_sha256",
                "owner_context",
            }
            and type(v["schema"]) is int
            and v["schema"] == 1
            and v["owner_context"] == "Mac restarted; folder unchanged"
            and type(v["child_hashes"]) is dict
            and set(v["child_hashes"]) == JOURNALS | LOCKS | {"preparation.json"}
            and all(
                type(s) is str and re.fullmatch("[a-f0-9]{64}", s)
                for s in [v["binding_sha256"], v["claim_sha256"], *v["child_hashes"].values()]
            )
            and type(v["volume_uuid"]) is str
            and re.fullmatch(r"[A-Fa-f0-9]{8}(?:-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}", v["volume_uuid"]),
            "writer_mount_review_schema",
        )
        for name in ("recorded_identity", "reviewed_identity"):
            require(
                type(v[name]) is list
                and len(v[name]) == 2
                and all(type(n) is int and n >= 0 for n in v[name]),
                "writer_mount_identity_schema",
            )
        require(
            v["recorded_identity"][0] != v["reviewed_identity"][0]
            and v["recorded_identity"][1] == v["reviewed_identity"][1],
            "writer_mount_only_device_change",
        )
        self.directory, self.claim_path = Path(v["directory"]), Path(v["claim_path"])
        require(
            self.directory.is_absolute()
            and self.directory.resolve() == self.directory
            and self.claim_path == self.directory.with_name(self.directory.name + ".claim.json"),
            "writer_mount_original_paths",
        )
        self.scope = self._scope = checksum(v)
        self.tools = self._original_tools = _tools(v["tool_sha256"])
        self._tool_pins = {name: (tool, tool.path, tool.digest) for name, tool in self.tools.items()}
        self._claim = _PinnedFile(self.claim_path, v["claim_sha256"])
        self._pins = {}
        self.current()
        require(_volume_uuid(self.directory, self.tools) == v["volume_uuid"], "writer_mount_reviewed_volume")
        self.current()

    def __repr__(self):
        return "ReviewedMountCustody(original_claim_unchanged=True, execution_approval=False)"

    def current(self):
        require(self.scope == self._scope == checksum(self.value), "writer_mount_review_changed")
        self.proposal.read()
        require(self.tools is self._original_tools, "writer_mount_tools_changed")
        require(set(self.tools) == set(self._tool_pins), "writer_mount_tools_changed")
        for name, (tool, path, digest) in self._tool_pins.items():
            require(
                self.tools[name] is tool
                and tool.path == path
                and tool.digest == digest == self.value["tool_sha256"][name],
                "writer_mount_tools_changed",
            )
            tool.read()
        v = self.value
        self._claim.read()
        claim = _private_json(self.claim_path)[0]
        require(
            claim["directory_identity"] == v["recorded_identity"]
            and claim["receipt"]["directory"] == str(self.directory)
            and checksum(claim["receipt"]["binding"]) == v["binding_sha256"],
            "writer_mount_claim_changed",
        )
        info = self.directory.lstat()
        require(
            self.directory.resolve() == self.directory
            and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and [info.st_dev, info.st_ino] == v["reviewed_identity"],
            "writer_mount_directory_changed",
        )
        require(
            {p.name for p in self.directory.iterdir()} == set(v["child_hashes"]), "writer_mount_inventory"
        )
        for name, digest in v["child_hashes"].items():
            path = self.directory / name
            require(path.resolve() == path, "writer_mount_file_path")
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            with os.fdopen(fd, "rb") as handle:
                before = os.fstat(handle.fileno())
                require(
                    stat.S_ISREG(before.st_mode)
                    and before.st_uid == os.getuid()
                    and before.st_nlink == 1
                    and stat.S_IMODE(before.st_mode) == 0o600
                    and before.st_size <= 131072,
                    "writer_mount_private_file",
                )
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
                and (name not in self._pins or pin == self._pins[name])
                and len(raw) == before.st_size
                and hashlib.sha256(raw).hexdigest() == digest,
                "writer_mount_file_changed",
            )
            self._pins[name] = pin

    def match(self, directory, claim_path, claim_value, digest):
        self.current()
        require(
            directory == self.directory
            and claim_path == self.claim_path
            and digest == self.value["claim_sha256"]
            and claim_value == _private_json(self.claim_path)[0],
            "writer_mount_original_claim_required",
        )
