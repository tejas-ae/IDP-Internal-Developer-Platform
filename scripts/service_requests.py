"""Carry out what developers request in the portal.

list             show what waits and what is in the way
create SERVICE   carry out one request
watch            carry out requests as they come in, one after the other

This runs on the operator's machine with the operator's AWS login. The portal and the API have neither.
--budget is what all services together may cost a month. --kinds says what the watch creates on its own.
Nothing is ever removed here.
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
from platform_core.template_delivery import apply, plan
from platform_core.templates import APPLICATION, load_templates

FOLDER = PRIVATE / "services"
# Three web services, or the same money for something else.
BUDGET = 75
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


def signed_in():
    """Every kind of service needs a valid AWS login."""
    profile = select_profile(ROOT)
    try:
        identity(config()["account_id"])
    except RuntimeError, subprocess.SubprocessError:
        raise NotYet(f"There is no valid AWS login. Sign in with: aws login --profile {profile}") from None


def ready():
    """The verified commit that a web service is built from. Raises NotYet with the reason if there is none."""
    signed_in()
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


def web_service(request, folder, source, settings, catalog_identity):
    """Build, deploy and check a web service. Its journal is what a later release or removal starts from."""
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
    try:
        result, publication = deliver(session)
        keep(session, result, publication)
    except BaseException as error:
        session.journal["stopped"] = {
            "reason": str(error) or type(error).__name__,
            "at": datetime.now(UTC).isoformat(),
        }
        session.save()
        raise
    return address(result)


def from_template(request):
    """Create anything else with Terraform. A plan with more or less than the template lists is refused."""
    say("Writing the plan")
    review = plan(request["service_id"])
    say(f"Applying exactly this plan: {len(review['changes'])} resources")
    result = apply(request["service_id"], review["plan_sha256"])
    return ", ".join(f"{output['label']}: {output['value']}" for output in result["outputs"])


def carry_out(request, folder, source, settings, catalog_identity):
    """Create one service, show in the portal that it started and, if it comes to that, that it stopped."""
    folder.mkdir(parents=True, mode=0o700)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        begin(pool, request["operation_id"])
        started = time.monotonic()
        try:
            if request["template"] == APPLICATION:
                outcome = web_service(request, folder, source, settings, catalog_identity)
            else:
                outcome = from_template(request)
        except BaseException as error:
            write_private(folder / "failure.log", traceback.format_exc())
            needs_a_look(pool, request["operation_id"])
            raise Stopped(
                f"{request['name']} stopped: {str(error).replace('_', ' ') or type(error).__name__}. "
                f"Nothing was removed. Read {folder.relative_to(ROOT)}/failure.log"
            ) from error
    return f"finished after {time.monotonic() - started:.0f} seconds. {outcome}"


def look(settings):
    """The waiting requests with what each would cost a month, and what the existing services cost."""
    templates = load_templates(ROOT)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        requests, existing = reserve(pool), on_aws(pool)

    def dollars(row):
        template = templates.get(row["template"])
        if template is None:
            raise NotYet(f"This version has no template called {row['template']}, so its cost is unknown.")
        return template.price(row["inputs"])

    return [r | {"dollars": dollars(r)} for r in requests], sum(map(dollars, existing))


def name(request):
    return f"{request['team']}/{request['name']}"


def next_step(budget, kinds, only=None):
    """Carry out the oldest request that fits, or say why nothing happens."""
    settings, catalog_identity = catalog()
    requests, spent = look(settings)
    if only is not None:
        chosen = [r for r in requests if only in (r["service_id"], r["name"])]
        if not chosen:
            raise NotYet(f"No request with the name or ID {only} is waiting.")
    else:
        chosen = [r for r in requests if r["template"] in kinds]
        if requests and not chosen:
            raise NotYet(
                f"{', '.join(map(name, requests))}: waiting for a person. "
                f"On its own the watch creates only {', '.join(kinds)}."
            )
    if not chosen:
        return "Nothing is waiting."
    # Something small may pass a request that is too large for the rest of the budget.
    request = next((r for r in chosen if spent + r["dollars"] <= budget), None)
    if request is None:
        raise NotYet(
            f"{', '.join(map(name, chosen))}: waiting. The existing services cost about ${spent:.0f} a month, "
            f"and --budget allows ${budget:.0f}."
        )
    folder = FOLDER / request["service_id"]
    # What was started is never started again without a person.
    if folder.exists():
        raise Stopped(f"{request['name']} was started before. Look into {folder.relative_to(ROOT)}")
    source = None
    if request["template"] == APPLICATION:
        source = ready()
    else:
        signed_in()
    say(
        f"{name(request)}: starting, {request['template']}"
        + (f" from commit {source[:12]}" if source else "")
    )
    return f"{name(request)}: {carry_out(request, folder, source, settings, catalog_identity)}"


def show(budget, kinds):
    settings, _ = catalog()
    requests, spent = look(settings)
    for request in requests:
        say(
            f"{name(request)}  {request['service_id']}  {request['template']}  "
            f"about ${request['dollars']:.0f} a month  since {request['accepted_at']:%H:%M UTC}"
            + ("" if request["template"] in kinds else "  waits for a person")
        )
    say(f"{len(requests)} waiting. The existing services cost about ${spent:.0f} of ${budget:.0f} a month.")
    try:
        say(f"A web service can start now, from commit {ready()[:12]}.")
    except NotYet as reason:
        say(str(reason))


def watch(budget, kinds, pause, wait=time.sleep):
    """Work until somebody stops it. A request that stops halfway ends the watch as well."""
    said = None
    while True:
        try:
            news = next_step(budget, kinds)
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
        "--budget",
        type=float,
        default=BUDGET,
        help=f"Dollars a month for all services together, {BUDGET} by default",
    )
    parser.add_argument(
        "--kinds",
        nargs="+",
        default=[APPLICATION],
        choices=list(load_templates(ROOT)),
        help="What the watch creates without a person, only the web service by default",
    )
    parser.add_argument("--pause", type=int, default=10, help="Seconds between two looks")
    args = parser.parse_args()
    if args.command == "list":
        show(args.budget, args.kinds)
    elif args.command == "watch":
        watch(args.budget, args.kinds, max(args.pause, 5))
    else:
        if not args.service:
            parser.error("name the service")
        say(next_step(args.budget, args.kinds, args.service))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Stopped watching.") from None
    except (NotYet, Stopped) as reason:
        raise SystemExit(str(reason)) from None
