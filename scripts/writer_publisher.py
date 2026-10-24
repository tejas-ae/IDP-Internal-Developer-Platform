"""Fetch one private job-bound profile, then run the existing publisher holder once."""

import argparse
import json
import os
import sys

from writer_holder import build_holder

from platform_core.deletion_inventory import require
from platform_core.writer_mailbox import S3MailboxSocket
from platform_core.writer_profile_fetch import FetchGrant, HostedExecution, PublisherProfileFetcher


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate private grant and native metadata without external calls",
    )
    args = parser.parse_args(argv)
    try:
        raw = os.environ.pop("IDP_HOLDER_FETCH_GRANT", "")
        grant = FetchGrant(raw.encode("ascii"))
        del raw
        execution = HostedExecution(
            os.environ.pop("IDP_HOLDER_BINDING", ""),
            os.environ.pop("IDP_HOLDER_NONCE", ""),
            os.environ.pop("IDP_HOLDER_SECRET_NAME", ""),
        )
        fetcher = PublisherProfileFetcher(grant, execution)
        if args.check:
            result = {"configuration_validated": True, "external_calls": False}
        else:
            bundle = fetcher.fetch(build_holder)
            remaining = min(
                bundle.profile["lifetime_seconds"], int((bundle.expires - grant.clock()).total_seconds())
            )
            require(remaining > 30, "publisher_profile_runtime_window")
            profile = dict(bundle.profile, lifetime_seconds=remaining)
            with S3MailboxSocket(bundle.mailbox, seconds=remaining) as stream:
                runtime = build_holder(profile, bundle.ca, connected_socket=stream.connection)
                completed = runtime.run()
            require(type(completed.get("commands_completed")) is int, "publisher_holder_result")
            result = {
                "commands_completed": completed["commands_completed"],
                "permission_denial_verified": False,
            }
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:
        print("Publisher stopped; preserve original histories. No automatic reconnect.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
