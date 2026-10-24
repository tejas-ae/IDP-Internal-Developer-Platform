"""Run one reviewed holder; no listener, policy action or automatic reconnect.

The private input selects a holder and a pinned operator endpoint. It cannot
create an operator controller, import an acquisition journal or admit proof.
"""

import argparse
import json
import os
import stat
import sys
from copy import deepcopy

from writer_probe_credentials import publisher_session, runner_session

from platform_core.delete_guard import validate_binding
from platform_core.deletion_inventory import require
from platform_core.writer_exchange import BODY_LIMIT
from platform_core.writer_mailbox import MailboxPlan, S3MailboxSocket, private_mailbox
from platform_core.writer_messages import _hash
from platform_core.writer_remote import HeldWriterAcquisitions, _body
from platform_core.writer_runtime import HolderRuntime
from platform_core.writer_session import writer_role
from platform_core.writer_stdio import StdioSocket
from platform_core.writer_tokens import GithubPurposeToken, PodPurposeToken


def private_profile(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as handle:
        before = os.fstat(handle.fileno())
        require(
            stat.S_ISREG(before.st_mode)
            and before.st_uid in {0, os.getuid()}
            and before.st_nlink == 1
            and stat.S_IMODE(before.st_mode) in {0o400, 0o440, 0o600}
            and 0 < before.st_size <= BODY_LIMIT,
            "writer_holder_private_profile",
        )
        raw = handle.read(BODY_LIMIT + 1)
        after = os.fstat(handle.fileno())
    attributes = (
        "st_dev",
        "st_ino",
        "st_mode",
        "st_uid",
        "st_gid",
        "st_nlink",
        "st_size",
        "st_mtime_ns",
        "st_ctime_ns",
    )
    require(
        all(getattr(before, key) == getattr(after, key) for key in attributes) and len(raw) == after.st_size,
        "writer_holder_profile_changed",
    )
    return _body(raw)


def build_holder(profile, ca_pem, *, clock=None, connected_socket=None):
    require(
        isinstance(profile, dict)
        and set(profile) - {"userspace_proxy"}
        == {
            "schema",
            "binding",
            "holder_selection_sha256",
            "kind",
            "account",
            "role",
            "context",
            "check_run_id",
            "endpoint",
            "lifetime_seconds",
        }
        and type(profile["schema"]) is int
        and profile["schema"] == 1
        and isinstance(profile["kind"], str)
        and profile["kind"] in {"publisher", "runner"}
        and _hash(profile["holder_selection_sha256"]),
        "writer_holder_profile_shape",
    )
    p = deepcopy(profile)
    binding, kind = p["binding"], p["kind"]
    validate_binding(binding)
    require(
        binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
        "writer_holder_original_action",
    )
    require(
        isinstance(p["role"], dict) and set(p["role"]) == {"name", "arn", "id"}, "writer_holder_original_role"
    )
    role = writer_role(binding["service_id"], p["account"], kind, p["role"])
    if kind == "publisher":
        tokens = GithubPurposeToken(binding, p["context"], p["check_run_id"], clock=clock)

        def collect(begin, previous):
            return publisher_session(
                binding["service_id"], p["account"], role, p["context"], begin, previous=previous, clock=clock
            )
    else:
        require(p["check_run_id"] is None, "writer_holder_runner_check_run")
        tokens = PodPurposeToken(binding, p["context"], clock=clock)

        def collect(begin, previous):
            return runner_session(
                binding["service_id"], p["account"], role, p["context"], begin, previous=previous, clock=clock
            )

    holder = HeldWriterAcquisitions(binding, p["holder_selection_sha256"], kind, collect, clock=clock)
    return HolderRuntime(
        holder,
        p["endpoint"],
        ca_pem,
        tokens,
        seconds=p["lifetime_seconds"],
        userspace_proxy=p.get("userspace_proxy"),
        connected_socket=connected_socket,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, help="Original reviewed private canonical JSON")
    parser.add_argument("--ca", required=True, help="Reviewed private-CA PEM; no system-root fallback")
    parser.add_argument(
        "--check", action="store_true", help="Validate inputs without connecting, tokens or AWS calls"
    )
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument(
        "--stdio", action="store_true", help="Carry pinned TLS over reviewed binary stdin/stdout streams"
    )
    transport.add_argument(
        "--mailbox", help="Private presigned publisher transport file; never paste URLs into logs"
    )
    args = parser.parse_args(argv)
    try:
        profile = private_profile(args.profile)
        with open(args.ca, encoding="ascii") as handle:
            ca = handle.read(65537)
        require(0 < len(ca) <= 65536, "writer_holder_ca_size")
        runtime = build_holder(profile, ca)
        mailbox = None
        if args.mailbox:
            require(
                profile["kind"] == "publisher"
                and profile["endpoint"]["address"] == "127.0.0.1"
                and profile.get("userspace_proxy") is None
                and profile["lifetime_seconds"] <= 900,
                "writer_holder_mailbox_profile",
            )
            mailbox = MailboxPlan(private_mailbox(args.mailbox), profile["binding"], "holder")
        if args.stdio:
            require(
                profile["endpoint"]["address"] == "127.0.0.1" and profile.get("userspace_proxy") is None,
                "writer_holder_stdio_loopback_profile",
            )
        if args.check:
            result = {"configuration_validated": True, "external_calls": False}
        elif mailbox is not None:
            with S3MailboxSocket(mailbox, seconds=profile["lifetime_seconds"]) as stream:
                runtime = build_holder(profile, ca, connected_socket=stream.connection)
                result = runtime.run()
        elif args.stdio:
            with StdioSocket(
                sys.stdin.fileno(), sys.stdout.fileno(), side="holder", seconds=profile["lifetime_seconds"]
            ) as stream:
                runtime = build_holder(profile, ca, connected_socket=stream.connection)
                result = runtime.run()
        else:
            result = runtime.run()
        print(json.dumps(result, sort_keys=True), file=sys.stderr if args.stdio else sys.stdout)
        return 0
    except Exception:
        print(
            "Holder stopped; preserve original histories and do not reconnect automatically.", file=sys.stderr
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
