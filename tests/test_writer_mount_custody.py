"""Fixed read-only macOS volume-query protocol; command replies simulated."""

import plistlib
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from platform_core import writer_mount_custody as mount
from platform_core.runner_contract import Rejected


@pytest.mark.parametrize(
    "fault", [None, "device", "df_failure", "df_size", "timeout", "volume_failure", "filesystem"]
)
def test_volume_query_has_fixed_tools_environment_and_private_failures(monkeypatch, fault):
    monkeypatch.setattr(mount.sys, "platform", "darwin")
    calls = []
    directory = Path("/fixed/retained")
    tools = {
        name: SimpleNamespace(path=Path("/fixed/tools") / name, read=lambda: b"")
        for name in ("df", "diskutil")
    }

    def run(args, **kwargs):
        calls.append(args)
        assert kwargs == {
            "env": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
            "capture_output": True,
            "timeout": 5,
            "close_fds": True,
        }
        if len(calls) == 1:
            assert args == ["/fixed/tools/df", "-P", "/fixed/retained"]
            if fault == "timeout":
                raise subprocess.TimeoutExpired(args, 5, output=b"private-output")
            device = "foreign:/private" if fault == "device" else "/dev/disk3s5"
            raw = (
                "Filesystem 512-blocks Used Available Capacity Mounted on\n" + device + " 10 1 9 10% /fixed\n"
            ).encode()
            if fault == "df_size":
                raw = b"x" * 65537
            return SimpleNamespace(returncode=1 if fault == "df_failure" else 0, stdout=raw)
        assert args == ["/fixed/tools/diskutil", "info", "-plist", "/dev/disk3s5"]
        return SimpleNamespace(
            returncode=1 if fault == "volume_failure" else 0,
            stdout=plistlib.dumps(
                {
                    "VolumeUUID": "12345678-1234-1234-1234-123456789abc",
                    "FilesystemType": "hfs" if fault == "filesystem" else "apfs",
                }
            ),
        )

    monkeypatch.setattr(mount.subprocess, "run", run)
    if fault:
        with pytest.raises(Rejected, match="^writer_mount_volume_unavailable$") as caught:
            mount._volume_uuid(directory, tools)
        assert "private" not in str(caught.value)
    else:
        assert mount._volume_uuid(directory, tools) == "12345678-1234-1234-1234-123456789abc"
        assert len(calls) == 2


def test_volume_query_refuses_other_platforms_before_starting_tools(monkeypatch):
    monkeypatch.setattr(mount.sys, "platform", "linux")
    with pytest.raises(Rejected, match="macos_required"):
        mount._volume_uuid(Path("/fixed/retained"), {})
