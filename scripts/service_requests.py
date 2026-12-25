"""Carry out web services that developers request in the portal.

list             show what waits and what is in the way
create SERVICE   carry out one request
watch            carry out requests as they come in, one after the other

This runs on the operator's machine with the operator's AWS login. The portal and the API have neither.
Every web service has a load balancer of its own, about $24 a month, so --limit says how many may exist.
"""

import argparse
import asyncio
import json
import os
import subprocess
import time
import traceback
from datetime import UTC, datetime

import aws_release_check as release
import psycopg
import public_routing_fixture as routing
import publisher_check as publisher
from aws_delivery_fixture import wait_ready
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, write_private
from platform_core.config import Settings
from platform_core.local_environment import select_profile
from platform_core.portal_requests import address, begin, key, needs_a_look, on_aws, reserve

FOLDER = PRIVATE / "services"
LIMIT = 3
BEFORE = {
    "completion_source_must_be_published_main": "This checkout is not at the head of main. Pull main first.",
    "wait_for_exact_source_verification_before_completion": "The head of main has not passed Verify platform yet.",
    "rebuild_and_verify_current_create_worker": "The create worker image is older than this checkout. Build it again.",
    "current_release_worker_receipt_required": "The release worker image is older than this checkout. Build it again.",
    "refresh_trusted_runner_before_completion": "The runner image is older than this checkout. Build it again.",
}


class NotYet(RuntimeError):
    """Nothing was started. The same request can be tried again later."""


class Stopped(RuntimeError):
    """The work on a request began and did not finish. A person has to look before anything else happens."""


def say(text):
    print(datetime.now().strftime("%H:%M:%S"), text, flush=True)


class PortalSession(release.Session):
    """The steps that created the first service, with a journal of its own for each further one."""

    def __init__(self, settings, journal):
        super().__init__(settings, journal)
        self.path = self.directory / "journal.json"


def catalog():
    """The catalog of this installation, which also records every Terraform launch."""
    settings = Settings.load(ROOT)
    os.environ.setdefault("OPERATOR_CATALOG_DB", settings.database)
    try:
        return release.select_existing_catalog(settings, settings.database)
    except psycopg.OperationalError:
        # A laptop that wakes up is often faster than its database.
        raise NotYet("The catalog does not answer. Is Docker running?") from None


def ready():
    """The verified commit to build from. Raises NotYet with the reason if a request cannot start now."""
    profile = select_profile(ROOT)
    try:
        identity(config()["account_id"])
    except RuntimeError, subprocess.SubprocessError:
        raise NotYet(f"There is no valid AWS login. Sign in with: aws login --profile {profile}") from None
    try:
        source, _ = release.preflight()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise NotYet(BEFORE.get(str(error), f"Not ready: {str(error).replace('_', ' ')}")) from None
    return source


def connect_publisher(session):
    """The role that may publish images of this service, and the account for GitHub if it is not known yet."""
    publisher.execute("publisher", session.sid, "create")
    known = {row["name"] for row in publisher.api("actions/secrets?per_page=100")["secrets"]}
    missing = [name for name in publisher.SECRETS if name not in known]
    if not missing:
        return
    if len(missing) != len(publisher.SECRETS):
        raise RuntimeError("only_some_publishing_secrets_exist")
    role = aws(
        ["iam", "get-role", "--role-name", "idp-publish-" + session.sid.replace("-", "")],
        name="service-publisher-role",
    )["Role"]["Arn"]
    bucket = json.loads((PRIVATE / "foundation.tfvars.json").read_text())["state_bucket_name"]
    # The workflow proves that this service cannot reach a repository of somebody else.
    other = "idp/services/" + session.journal["denied_service_id"]
    for name, value in zip(publisher.SECRETS, [role, bucket, other], strict=True):
        set_secret(name, value)
        session.journal["secrets"][name] = publisher.api("actions/secrets/" + name)["updated_at"]
        session.save()


def set_secret(name, value):
    result = subprocess.run(
        ["gh", "secret", "set", name, "--repo", publisher.REPO],
        input=value,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError("publishing_secret_was_not_accepted")


def deliver(session):
    """Every step from the reserved request to the recorded result. The catalog checks each of them."""
    say("Preparing the infrastructure and starting its workflow")
    session.start()
    say("Connecting the publisher")
    connect_publisher(session)
    say("Building and publishing the image on GitHub")
    snapshot, publication = session.publish()
    account = json.loads((PRIVATE / "context.json").read_text())["account_id"]
    say("Deploying it with Argo CD")
    session.submit(snapshot, account)
    wait_ready(session.sid, snapshot["publication"]["candidate_commit"])
    say("Creating the load balancer. This is the longest step")
    route, _ = session.route(snapshot)
    source = session.journal["source_commit"]
    expected = {"service_id": session.sid, "generation": 1, "version": "build-" + source[:12]}
    pod = routing.wait_public(
        session.sid, route["target_group_arn"], routing.public_url(route["hostname"]), expected
    )
    if not pod["status"]["containerStatuses"][0]["imageID"].endswith("@" + snapshot["image_digest"]):
        raise RuntimeError("another_image_is_running")
    say("Checking the public address and recording the result")
    observation = session.endpoint_proof()
    result, _ = asyncio.run(session.finish_create())
    if result["deployment_observation_id"] != observation or result["generation"] != 1:
        raise RuntimeError("the_recorded_result_is_another_one")
    return result, publication


def keep(session, result, publication):
    """What a later release or removal of this service has to compare with."""
    folder = session.directory
    write_private(folder / "create-result.json", result)
    for name, statement in {
        "create-operation": "SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s",
        "create-runner": "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s",
    }.items():
        write_private(folder / (name + ".json"), session.query(statement, (session.op,))["value"])
    write_private(folder / "create-ownership.json", session.ownership())
    write_private(folder / "publication.json", publication)
    session.journal["create_verified"] = True
    session.save()


def carry_out(request, source, settings, catalog_identity):
    """Create one web service. What was started is never started again without a person."""
    folder = FOLDER / request["service_id"]
    if folder.exists():
        raise Stopped(f"{request['name']} was started before. Read {folder.relative_to(ROOT)}/journal.json")
    folder.mkdir(parents=True, mode=0o700)
    session = PortalSession(
        settings,
        {
            "fixture": key(request["service_id"]),
            "directory": str(folder),
            "database": settings.database,
            "existing_catalog": catalog_identity,
            "service_id": request["service_id"],
            "operation_id": request["operation_id"],
            "create_operation_id": request["operation_id"],
            # No repository has this name. The publisher has to be refused either way.
            "denied_service_id": request["operation_id"],
            "generation": 1,
            "source_commit": source,
            "create_source_commit": source,
            "git_branch": "delivery-check-" + key(request["service_id"]),
            "runs": [],
            "secrets": {},
            "create_verified": False,
            "release_attempted": False,
            "completed": False,
            "started_at": datetime.now(UTC).isoformat(),
        },
    )
    session.save()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        begin(pool, session.op)
        started = time.monotonic()
        try:
            result, publication = deliver(session)
            keep(session, result, publication)
        except BaseException as error:
            write_private(folder / "failure.log", traceback.format_exc())
            session.journal["stopped"] = {
                "reason": str(error) or type(error).__name__,
                "at": datetime.now(UTC).isoformat(),
            }
            session.save()
            needs_a_look(pool, session.op)
            raise Stopped(
                f"{request['name']} stopped: {str(error).replace('_', ' ') or type(error).__name__}. "
                f"Nothing was removed. Read {folder.relative_to(ROOT)}/failure.log"
            ) from error
    return {
        "service": f"{request['team']}/{request['name']}",
        "seconds": round(time.monotonic() - started, 1),
        "address": address(result),
    }


def next_step(limit, only=None):
    """Carry out the oldest request, or say why nothing happens."""
    settings, catalog_identity = catalog()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        requests, existing = reserve(pool), len(on_aws(pool))
    if only is not None:
        requests = [r for r in requests if only in (r["service_id"], r["name"])]
        if not requests:
            raise NotYet(f"No request with the name or ID {only} is waiting.")
    if not requests:
        return "Nothing is waiting."
    if existing >= limit:
        raise NotYet(
            f"{len(requests)} waiting. {existing} web services exist, and --limit allows {limit}. "
            "Each one costs about $24 a month."
        )
    source = ready()
    request = requests[0]
    say(f"{request['team']}/{request['name']}: starting, from commit {source[:12]}")
    done = carry_out(request, source, settings, catalog_identity)
    return f"{done['service']}: finished after {done['seconds']} seconds. {done['address']}"


def show(limit):
    settings, _ = catalog()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        requests, existing = reserve(pool), len(on_aws(pool))
    for request in requests:
        say(
            f"{request['team']}/{request['name']}  {request['service_id']}  since {request['accepted_at']:%H:%M UTC}"
        )
    say(f"{len(requests)} waiting. {existing} of at most {limit} web services exist.")
    try:
        say(f"A request can start now, from commit {ready()[:12]}.")
    except NotYet as reason:
        say(str(reason))


def watch(limit, pause, wait=time.sleep):
    """Work until somebody stops it. A request that stops halfway ends the watch as well."""
    said = None
    while True:
        try:
            news = next_step(limit)
        except NotYet as reason:
            news = str(reason)
        if news != said:
            say(news)
            said = news
        wait(pause)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["list", "create", "watch"])
    parser.add_argument("service", nargs="?", help="Name or ID of a waiting service")
    parser.add_argument(
        "--limit", type=int, default=LIMIT, help=f"Web services that may exist, {LIMIT} by default"
    )
    parser.add_argument("--pause", type=int, default=10, help="Seconds between two looks")
    args = parser.parse_args()
    if args.command == "list":
        show(args.limit)
    elif args.command == "watch":
        watch(args.limit, max(args.pause, 5))
    else:
        if not args.service:
            parser.error("name the service")
        say(next_step(args.limit, args.service))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Stopped watching.") from None
    except (NotYet, Stopped) as reason:
        raise SystemExit(str(reason)) from None
