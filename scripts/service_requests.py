"""Create, release and delete what developers request in the portal.

list              show what waits and what is in the way
create SERVICE    carry out one request for a new service, or continue it once its app is deployed
release SERVICE   carry out one release, or continue it after an interruption
delete SERVICE    carry out one deletion, or continue it after an interruption
watch             carry out all of them as they come in, one after the other, and release every push where
                  a team has switched that on

This runs on the operator's machine with the operator's AWS login. The portal and the API have neither.
--budget is what all services together may cost a month. --kinds says what the watch creates on its own.
Nothing is deleted without a request for exactly that service.
"""

import argparse
import asyncio
import contextlib
import json
import os
import subprocess
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

import aws_delete_prepare as preparation
import aws_release_check as release
import own_app_build as own_app
import psycopg
import public_routing_fixture as routing
import publisher_check as publisher
import service_removal as removal
from aws_delivery_fixture import pods_of, told_about, wait_ready
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client

from platform_core import database_access
from platform_core.app_database import secret_name
from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, write_private
from platform_core.config import Settings
from platform_core.endpoint_verification import EndpointCatalog, notify_completions
from platform_core.local_environment import select_profile
from platform_core.operator_process import launch_lock
from platform_core.own_app import newest_commit
from platform_core.portal_requests import (
    address,
    automatic,
    begin,
    begin_build,
    begin_deletion,
    begin_release,
    close_release,
    deletions,
    forget_database,
    key,
    needs_a_look,
    on_aws,
    release_push,
    releases,
    reserve,
    return_release,
    stopped_creations,
    unused_databases,
    wait_again,
    write_down,
)
from platform_core.rollout import NotHealthy, why
from platform_core.runner_contract import Rejected
from platform_core.template_delivery import StillFull, apply, plan
from platform_core.templates import OWN_APP, WEB, check_inputs, load_templates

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


# What the developer reads in the portal about a release that was closed. The details stay with the operator.
CLOSED = "It stopped before the new version was written to Git."
REASONS = {
    "reconcile_original_hosted_publication": "The build on GitHub failed.",
    "publication_artifact_missing_or_ambiguous": "The build on GitHub failed.",
    "this_commit_is_not_the_newest_one": "Only the newest version of main can be built. The request named another one.",
}


FILES = "{}: its bucket still holds files. It is deleted when it is empty."
# What the developer and their agent read about a request that waits. The portal adds since when.
BY_HAND = (
    "This kind of service does not start by itself here. "
    'Whoever runs the platform starts it with "service_requests.py {} {}".'
)
HALFWAY = "The work on it began and stopped. Whoever runs the platform has to look at it."
ELSEWHERE = "This installation did not create the service, so it does not change it either."
TOO_MUCH = (
    "It would go above the limit for all services together. It starts when there is room for it, "
    "or when somebody raises the limit."
)
ITS_TURN = "Another request comes first. They are carried out one after the other."
NOTHING_STARTS = "Nothing can start right now. {}"
NO_DATABASE = "The database could not be reached, so nothing was changed. Try again in a few minutes."


class NotYet(RuntimeError):
    """Nothing was started. The same request can be tried again later."""


class NotReady(NotYet):
    """Nothing can be started at all right now, whatever somebody has asked for."""


class Stopped(RuntimeError):
    """The work on a request began and did not finish. A person has to look before anything else happens."""


def say(text):
    print(datetime.now().strftime("%H:%M:%S"), text, flush=True)


class PortalSession(release.Session):
    """The steps that created and released the first service, with a journal for each further one."""

    def __init__(self, settings, journal, path=None):
        super().__init__(settings, journal)
        self.path = path or self.directory / "journal.json"
        self.releasing = None

    def release_worker(self):
        """One worker serves every release of this service. It runs only while there is something to do."""
        image = json.loads((PRIVATE / "release-worker-image.json").read_text())["image_id"]
        name = f"idp-release-{self.journal['fixture']}-{image.removeprefix('sha256:')[:8]}"
        if removal.docker("start", name).returncode:
            self.start_release_worker(self.journal["release_queue"], name=name)
        self.releasing = name

    def rest(self):
        if self.releasing:
            removal.docker("stop", "-t", "5", self.releasing)

    def publishing(self):
        """The image of an own app exists already. The other job on GitHub has built and tested it."""
        done = (
            "Publishing the tested image" if self.journal.get("app") else "Building and publishing the image"
        )
        return done + " on GitHub"

    def reuse(self):
        """Take the image of an earlier version. It was built and tested then, and it is still in the registry."""
        first = self.query("SELECT catalog.reuse_build(%s) AS value", (self.op,))["value"]
        self.journal.update(image_digest=first["image_digest"], image_tag=first["image_tag"])
        if own := self.journal.get("app"):
            self.journal.update(app=own | {"commit": first["app"]["commit"]}, app_run=first["app"]["run_id"])
        self.save()

    def write_version(self):
        """Whatever the new version finds in its environment has to be there before it starts."""
        wanted = self.query("SELECT catalog.open_app_database(%s) AS value", (self.op,))["value"]
        if wanted:
            say("Giving the app a user and a database of its own")
            database_access.connect(wanted["service_id"], self.op, wanted["database_id"])
        return super().write_version()

    def unhealthy(self, code):
        """Why the new version does not work, for its developer. Not knowing it does not stop the way back."""
        pods, told, mine = [], [], str(self.journal["generation"])
        with contextlib.suppress(RuntimeError, ValueError, subprocess.SubprocessError):
            pods = [
                pod
                for pod in pods_of(self.sid)
                if pod["metadata"].get("annotations", {}).get("idp.local/generation") == mine
            ]
            told = told_about(pods)
        memory = self.journal.get("app", {}).get("memory", "96")
        return why(pods, told, self.ready_path(), memory, outside=code.startswith("public_route"))

    async def finish_version(self):
        """Tell the waiting workflow about the proof. What the catalog then records is the result."""
        client = await self.client()
        with ConnectionPool(self.settings.conninfo("endpoint_verifier"), min_size=1, max_size=1) as pool:
            await notify_completions(EndpointCatalog(pool), client, self.settings.database, self.namespace)
        for _ in range(160):
            row = self.state()
            if row["state"] == "succeeded":
                return row["result"]
            await asyncio.sleep(0.5)
        raise RuntimeError("release_result_not_committed")

    async def dismiss(self):
        """Let the workflow of a closed release read that it is closed, so that it ends."""
        row = self.state()
        if row["workflow_run_id"]:
            client = await self.client()
            handle = client.get_workflow_handle(row["workflow_id"], run_id=row["workflow_run_id"])
            await handle.signal("deployment_ready")
            await asyncio.wait_for(handle.result(), timeout=30)


def catalog():
    """The catalog of this installation, which also records every Terraform launch."""
    settings = Settings.load(ROOT)
    os.environ.setdefault("OPERATOR_CATALOG_DB", settings.database)
    try:
        return release.select_existing_catalog(settings, settings.database)
    except psycopg.OperationalError:
        # A laptop that wakes up is often faster than its database.
        raise NotReady("The catalog does not answer. Is Docker running?") from None


def signed_in():
    """Every kind of service needs a valid AWS login."""
    profile = select_profile(ROOT)
    try:
        identity(config()["account_id"])
    except RuntimeError, subprocess.SubprocessError:
        raise NotReady(f"There is no valid AWS login. Sign in with: aws login --profile {profile}") from None


def ready():
    """The verified commit that a web service is built from. Raises NotYet with the reason if there is none."""
    signed_in()
    try:
        source, _ = release.preflight()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise NotReady(BEFORE.get(str(error), f"Not ready: {str(error).replace('_', ' ')}")) from None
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


def newest_source(session, wait=time.sleep):
    """GitHub builds from the head of main, which can move while the infrastructure is prepared.

    The catalog fixes the commit right before the build, and then it can never be changed. So this is the
    last moment to look. A new head has to pass its checks first, which usually takes seconds.
    """
    for _ in range(60):
        head = publisher.api("git/ref/heads/main")["object"]["sha"]
        if head == session.journal["source_commit"]:
            return
        try:
            release.creation.preflight(head)
        except RuntimeError as error:
            if str(error) not in {
                "completion_source_must_be_published_main",
                "wait_for_exact_source_verification_before_completion",
            }:
                raise
            wait(10)
            continue
        say(f"main moved on. Building from commit {head[:12]} instead")
        session.journal.update(source_commit=head, create_source_commit=head)
        session.save()
        return
    raise RuntimeError("the_new_head_of_main_did_not_pass_its_checks_in_time")


# What was known about the branch of an own app, and when. Once a minute is often enough to ask GitHub.
SEEN = {}


def held_up(request, settings):
    """Why the watch leaves an own app alone for now, or None. The requests behind it do not wait for it."""
    if request["template"] != OWN_APP:
        return None
    operation, inputs = request["operation_id"], request["inputs"]
    asked, reason = SEEN.get(operation, (-60, None))
    if time.monotonic() - asked < 60:
        return reason
    commit = newest_commit(inputs["repository"], inputs["branch"])
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        last = own_app.last_build(pool, operation)
    if commit is None:
        reason = f"nobody can read branch {inputs['branch']} of {inputs['repository']} without signing in"
    elif last and last["reason"] and last["commit"] == commit:
        reason = "the build failed. The next commit is tried"
    elif own_app.paused(operation, commit):
        reason = "its last build gave no result. It is tried again within an hour"
    else:
        reason = None
    SEEN[operation] = (time.monotonic(), reason)
    return reason


def tested(request, inputs, settings):
    """The newest commit of an app, built on GitHub and seen to answer. Nothing exists in the cloud before that."""
    try:
        inputs = check_inputs(load_templates(ROOT)[OWN_APP], inputs)
        commit = newest_commit(inputs["repository"], inputs["branch"])
    except (Rejected, subprocess.SubprocessError) as error:
        raise NotYet(f"{name(request)}: {error}") from None
    if commit is None:
        raise NotYet(
            f"{name(request)}: nobody can read branch {inputs['branch']} of {inputs['repository']} "
            "without signing in."
        )
    # Somebody has read exactly one version and said yes to it. A later push is not part of that.
    confirmed = request.get("only_commit")
    if confirmed and commit != confirmed:
        raise own_app.NotAccepted(
            f"Commit {confirmed[:12]} was confirmed, but the branch is at {commit[:12]} by now."
        )
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        last = own_app.last_build(pool, request["operation_id"])
        if own_app.still_there(last, commit):
            run = last["run_id"]
        else:
            say(f"{name(request)}: building commit {commit[:12]} of {inputs['repository']} on GitHub")
            if not begin_build(pool, request["operation_id"]):
                raise NotYet(f"{name(request)} was cancelled.")
            try:
                run = own_app.build(pool, request, inputs, commit)
            except own_app.NotAccepted:
                raise
            except own_app.PROBLEMS as error:
                raise NotYet(f"{name(request)}: {str(error).replace('_', ' ') or 'no answer'}.") from error
            finally:
                wait_again(pool, request["operation_id"])
    say(f"{name(request)}: commit {commit[:12]} answered in its test run")
    return {"app": inputs | {"commit": commit}, "app_run": run}


def deliver(session):
    """Every step from the reserved request to the recorded result. The catalog checks each of them.

    Once the app is deployed, a creation that stops can be continued. What there is can be recognized then.
    """
    say("Preparing the infrastructure and starting its workflow")
    session.start()
    say("Connecting the publisher")
    connect_publisher(session)
    newest_source(session)
    say(session.publishing())
    snapshot, _ = session.publish()
    account = json.loads((PRIVATE / "context.json").read_text())["account_id"]
    say("Deploying it with Argo CD")
    session.submit(snapshot, account)
    return put_online(session, snapshot)


def put_online(session, snapshot):
    """From the deployed app to the recorded result. Each step looks at what is there, so all can be repeated."""
    wait_ready(session.sid, snapshot["publication"]["candidate_commit"])
    say("Creating the load balancer. This is the longest step")
    route, _ = session.route(snapshot)
    pod = routing.wait_public(
        session.sid, route["target_group_arn"], routing.public_url(route["hostname"]), session.expected()
    )
    if not pod["status"]["containerStatuses"][0]["imageID"].endswith("@" + snapshot["image_digest"]):
        raise RuntimeError("another_image_is_running")
    say("Checking the public address and recording the result")
    observation = session.endpoint_proof()
    result, _ = asyncio.run(session.finish_create())
    if result["deployment_observation_id"] != observation or result["generation"] != 1:
        raise RuntimeError("the_recorded_result_is_another_one")
    return result


def keep(session, result):
    """What a later release or removal of this service has to compare with."""
    folder = session.directory
    write_private(folder / "create-result.json", result)
    for name, statement in {
        "create-operation": "SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s",
        "create-runner": "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s",
        "publication": "SELECT to_jsonb(b)||jsonb_build_object('build_proof',r.proof,'image_digest',"
        "r.image_digest,'git_commit',g.candidate_commit) AS value FROM catalog.build_requests b "
        "JOIN catalog.build_results r USING(operation_id) JOIN catalog.git_publications g "
        "USING(operation_id) WHERE operation_id=%s",
    }.items():
        write_private(folder / (name + ".json"), session.query(statement, (session.op,))["value"])
    write_private(folder / "create-ownership.json", session.ownership())
    session.journal["create_verified"] = True
    session.save()


def web_service(request, folder, source, settings, catalog_identity, app):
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
            # Only an app of a developer: what was asked for, its commit and the run that tested it.
            **app,
        },
    )
    session.save()
    try:
        with launch_lock(folder):
            result = deliver(session)
            keep(session, result)
    except BaseException as error:
        session.journal["stopped"] = {
            "reason": str(error) or type(error).__name__,
            "at": datetime.now(UTC).isoformat(),
        }
        session.save()
        raise
    return address(result)


def nothing_was_created(request):
    """The first plan is the first step that reaches AWS. Without one, no part of the service can exist."""
    plan_of_its_role = PRIVATE / "operator/identity" / request["service_id"] / "review.json"
    return not plan_of_its_role.exists()


def put_aside(request, folder, settings):
    """Keep the records of an attempt that created nothing. After that the request waits like a new one."""
    try:
        lock = launch_lock(folder)
    except Rejected:
        raise NotYet(f"Another program is working on {request['name']} right now.") from None
    with lock:
        path, at = folder / "journal.json", f"{datetime.now(UTC):%Y%m%d-%H%M%S}"
        journal = json.loads(path.read_text()) if path.exists() else {}
        for container in journal.get("completion_runtime", {}).get("containers", []):
            # The next attempt needs this name. If it is taken nevertheless, that attempt says so.
            removal.docker("stop", container)
            removal.docker("rename", container, f"{container}-stopped-{at}")
        kept = PRIVATE / "stopped" / f"{request['service_id']}-{at}"
        kept.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        folder.rename(kept)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        wait_again(pool, request["operation_id"])
    say(f"{name(request)}: nothing was created before it stopped. It begins again, {kept.name} is kept")


def continue_creation(request, settings):
    """Finish the creation of a web service that stopped after its app was deployed.

    Before that, a second run could build or create something twice. Such a creation needs a closer look.
    """
    folder = FOLDER / request["service_id"]
    path = folder / "journal.json"
    journal = json.loads(path.read_text()) if path.exists() else {}
    if journal.get("create_verified"):
        raise NotYet(f"{request['name']} was created already.")
    if "application_write_id" not in journal.get("completion_runtime", {}):
        raise Stopped(
            f"{request['name']} stopped before its app was deployed, so it cannot be continued. "
            f"Look into {folder.relative_to(ROOT)}"
        )
    signed_in()
    started = time.monotonic()
    try:
        lock = launch_lock(folder)
    except Rejected:
        raise NotYet(f"Another program is working on {request['name']} right now.") from None
    say(f"{name(request)}: continuing")
    with lock, ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        begin_release(pool, request["operation_id"])
        session = PortalSession(settings, journal, path)
        try:
            # Its workflow server and its worker may be off since then.
            wake(journal)
            removal.docker("start", *journal["completion_runtime"]["containers"])
            known = session.state()
            result = (
                known["result"] if known["state"] == "succeeded" else put_online(session, session.desired())
            )
            keep(session, result)
        except BaseException as error:
            write_private(folder / "failure.log", traceback.format_exc())
            needs_a_look(pool, request["operation_id"])
            raise Stopped(
                f"{request['name']} stopped again: {str(error).replace('_', ' ') or type(error).__name__}. "
                f"Read {folder.relative_to(ROOT)}/failure.log. When the reason is gone, "
                f"service_requests.py create {request['name']} continues"
            ) from error
    return f"{name(request)}: finished after {time.monotonic() - started:.0f} more seconds. {address(result)}"


def from_template(request):
    """Create anything else with Terraform. A plan with more or less than the template lists is refused."""
    say("Writing the plan")
    review = plan(request["service_id"])
    say(f"Applying exactly this plan: {len(review['changes'])} resources")
    result = apply(request["service_id"], review["plan_sha256"])
    return ", ".join(f"{output['label']}: {output['value']}" for output in result["outputs"])


def carry_out(request, folder, source, settings, catalog_identity, app):
    """Create one service, show in the portal that it started and, if it comes to that, that it stopped."""
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        # From here on, the developer can no longer cancel the request.
        if not begin(pool, request["operation_id"]):
            raise NotYet(f"{name(request)} was cancelled.")
        folder.mkdir(parents=True, mode=0o700)
        started = time.monotonic()
        try:
            if request["template"] in WEB:
                outcome = web_service(request, folder, source, settings, catalog_identity, app)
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


def is_first(service_id):
    """The first service of the installation has its records in a place of its own."""
    return release.JOURNAL.exists() and json.loads(release.JOURNAL.read_text())["service_id"] == service_id


def is_ours(request):
    """Only what this installation created, and has the records of, can be deleted here."""
    service_id = request["service_id"]
    if request["template"] not in WEB:
        return (PRIVATE / "operator/template" / service_id / "last-result.json").exists()
    return (FOLDER / service_id / "journal.json").exists() or is_first(service_id)


def wake(journal):
    """The workflow server of a service stays off after a restart of Docker."""
    runtime = journal["completion_runtime"]
    if removal.docker("start", runtime["containers"][0]).returncode:
        raise RuntimeError("the_workflow_server_of_this_service_is_missing")

    async def answers():
        try:
            await Client.connect("127.0.0.1:" + str(runtime["port"]), namespace=runtime["namespace"])
        except RuntimeError, OSError:
            return False
        return True

    removal.wait_for(lambda: asyncio.run(answers()), "the_workflow_server_does_not_answer")


def settle(service_id, settings):
    """Let the journal of a service describe the version that the catalog has recorded last.

    Called after every release, and before every change in case the program was stopped in between.
    """
    path = release.JOURNAL if is_first(service_id) else FOLDER / service_id / "journal.json"
    journal = json.loads(path.read_text())
    with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
        running = c.execute(
            "SELECT id::text,generation,result FROM catalog.operations WHERE service_id=%s "
            "AND kind IN ('create','release') AND state='succeeded' ORDER BY generation DESC LIMIT 1",
            (service_id,),
        ).fetchone()
    if running["id"] == journal["operation_id"]:
        return journal
    folder, file = Path(journal["directory"]), f"release-{running['generation']}-result.json"
    work = json.loads((folder / f"release-{running['generation']}.json").read_text())
    write_private(folder / file, running["result"])
    runs = {"runs": journal["runs"] + work["runs"]}
    journal |= work | runs | {"release_verified": True, "result_file": file}
    write_private(path, journal)
    return journal


def release_session(request, settings):
    """The work on a release has a journal of its own, and a later attempt continues with it."""
    journal = settle(request["service_id"], settings)
    path = Path(journal["directory"]) / f"release-{request['generation']}.json"
    if path.exists():
        return PortalSession(settings, json.loads(path.read_text()), path)
    changes = {
        "operation_id": request["operation_id"],
        "generation": request["generation"],
        "runs": [],
        "release_verified": False,
        "release_started_at": datetime.now(UTC).isoformat(),
    }
    session = PortalSession(settings, journal | changes, path)
    session.save()
    return session


def new_version(session, request, source):
    """Every step from the accepted release to its recorded result. The address stays the same.

    An earlier version takes the same way. Only its image exists already.
    """
    say("Checking that the service is still the one from the records")
    wake(session.journal)
    if session.ownership() != json.loads((session.directory / "create-ownership.json").read_text()):
        raise RuntimeError("the_service_does_not_match_its_records")
    chosen = session.query("SELECT catalog.activate_release(%s,%s) AS value", (session.op, source))["value"]
    session.journal.update(source_commit=chosen["source_commit"], release_queue=chosen["task_queue"])
    session.save()
    session.release_worker()
    if session.state()["state"] == "accepted":
        asyncio.run(session.dispatch_release(chosen["task_queue"]))
    if request["written"]:
        pass
    elif request["version_of"]:
        session.reuse()
    else:
        say(session.publishing())
        session.build()
    # From here on, a stop can only be continued. Every step looks first at what is already there.
    say("Writing the new version to Git")
    snapshot = session.write_version()
    say("Replacing the running version with Argo CD")
    session.observe(snapshot, json.loads((session.directory / "public-route.json").read_text()))
    say("Checking the public address and recording the result")
    session.endpoint_proof(True)
    asyncio.run(session.finish_version())


def give_up(pool, session, code):
    """The new version runs and is not healthy: close its release, and ask for the last good one."""
    reason = session.unhealthy(code)
    if not return_release(pool, session.op, reason):
        return None
    with contextlib.suppress(Exception):
        asyncio.run(session.dismiss())
    return reason


def bring_back(request, reason, settings):
    """Both requests are on record: the one that failed, and the one for the way back. Carry out the second."""
    say(f"{name(request)}: the new version is not healthy. {reason} Bringing back the last good one")
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        [back] = [r for r in releases(pool) if r["service_id"] == request["service_id"]]
    return release_service(back, settings)


# When something that was left in a database could not be taken away. It is tried again after a while.
LEFT = {}


def tidy(settings, service_id=None):
    """Lock the users that no version of an app needs any more, and remove their Secrets and rules.

    The data stays in the database. Each part is on record until it is done, so nothing is forgotten.
    """
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        for row in unused_databases(pool, service_id):
            if row["lock_user"]:
                say("Locking a user in a database that its app does not use any more")
                database_access.lock(row["service_id"], row["database_id"])
            database_access.remove("secret", secret_name(row["operation_id"]))
            if row["close_way"]:
                database_access.remove("networkpolicy", database_access.rule_name(row["service_id"]))
            forget_database(pool, row["operation_id"])


def take_away_what_is_left(settings):
    """Nobody waits for this, so a problem here stops nothing else."""
    if time.monotonic() - LEFT.get("tried", -300) < 300:
        return
    try:
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
            if not unused_databases(pool):
                return
        LEFT["tried"] = time.monotonic()
        signed_in()
        tidy(settings)
        del LEFT["tried"]
    except (RuntimeError, OSError, subprocess.SubprocessError, psycopg.Error) as error:
        why_not = str(error).replace("_", " ") or type(error).__name__
        say(f"A user in a database could not be locked yet: {why_not}. It is tried again in five minutes")


def told(error):
    """What the developer reads about a release that ended before it changed anything."""
    if isinstance(error, own_app.NotAccepted):
        return str(error)
    if isinstance(error, database_access.NoAnswer):
        return NO_DATABASE
    return REASONS.get(str(error), CLOSED)


def about(request, own, source):
    """What this release does, in words for the log."""
    if request["changes_database"]:
        return "the running version, " + (
            "with a database" if request["database"] else "without its database"
        )
    if request["version_of"]:
        return "an earlier version"
    return f"the newest commit of {own['repository']}" if own else f"commit {(source or '')[:12]}"


def release_service(request, settings):
    """Bring the newest checked version online, or an earlier one that was asked for.

    If that fails early, the version from before just stays. If the new version is started and is not
    healthy, the last good one comes back.
    """
    if not is_ours(request):
        raise Stopped(f"{request['name']} was not created by this installation, so nothing is released.")
    fresh, earlier = request["execution_step"] == "accepted", request["version_of"]
    # The program itself asked for this one, because the version after it was not healthy.
    returning = request["trigger"] == "return"
    # An earlier version is not built again, so GitHub has no part in it.
    source = ready() if fresh and not earlier else signed_in()
    session = release_session(request, settings)
    log = session.directory / f"release-{request['generation']}-failure.log"
    started = time.monotonic()
    try:
        lock = launch_lock(session.directory)
    except Rejected:
        raise NotYet(f"Another program is working on {request['name']} right now.") from None
    own = session.journal.get("app")
    what = about(request, own, source)
    say(f"{name(request)}: releasing {what}" if fresh else f"{name(request)}: releasing, continuing")
    unhealthy = None
    with lock, ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        begin_release(pool, session.op)
        try:
            if not fresh and not request["written"] and not earlier:
                raise RuntimeError("it_was_interrupted_before_anything_was_changed")
            if source and request["source_commit"] not in (None, source):
                raise RuntimeError("this_commit_is_not_the_newest_one")
            if own and not request["written"] and not earlier:
                session.journal.update(tested(request, {k: own[k] for k in own if k != "commit"}, settings))
                session.save()
                begin_release(pool, session.op)
            new_version(session, request, source)
        except BaseException as error:
            write_private(log, traceback.format_exc())
            what = str(error).replace("_", " ") or type(error).__name__
            if session.state()["state"] == "succeeded":
                # Only the last answer was late. The catalog has the result.
                pass
            elif (
                isinstance(error, NotHealthy)
                and not returning
                and (unhealthy := give_up(pool, session, str(error)))
            ):
                # Both requests are on record now. The second one follows below.
                pass
            elif close_release(pool, session.op, told(error)):
                with contextlib.suppress(Exception):
                    asyncio.run(session.dismiss())
                raise Stopped(
                    f"{request['name']} was not released: {what.rstrip('.')}. The version from before keeps "
                    f"running, and a new release can be requested. Read {log.relative_to(ROOT)}"
                ) from error
            else:
                needs_a_look(pool, session.op)
                state = (
                    "The last good version is not back yet" if returning else "Its version is already in Git"
                )
                raise Stopped(
                    f"Releasing {request['name']} stopped: {what}. {state}. Read "
                    f"{log.relative_to(ROOT)}. When the reason is gone, "
                    f"service_requests.py release {request['name']} continues"
                ) from error
        finally:
            session.rest()
        if not unhealthy:
            settle(session.sid, settings)
            result = session.state()["result"]
    if unhealthy:
        return bring_back(request, unhealthy, settings)
    if own:
        take_away_what_is_left(settings)
    now = "back online" if earlier else "online"
    if request["changes_database"]:
        now = "online with its database" if request["database"] else "online without a database"
    return (
        f"{name(request)}: version {result.get('app_commit', result['source_commit'])[:12]} is {now} "
        f"after {time.monotonic() - started:.0f} seconds. {address(result)}"
    )


# When the branch of a service was looked at last. Once a minute is often enough to ask GitHub.
LOOKED = {}


def pushed(settings):
    """Ask for the release of a new commit where a team wants every push online. True if there is one.

    The branch is compared with what was built last. So nothing gets lost while this program is off, and
    after several pushes only the newest commit is built.
    """
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        for service in automatic(pool):
            sid, commit = service["service_id"], None
            if not is_ours(service) or time.monotonic() - LOOKED.get(sid, -60) < 60:
                continue
            LOOKED[sid] = time.monotonic()
            # Without an answer the other services go on. The next look is in a minute.
            with contextlib.suppress(subprocess.SubprocessError):
                commit = newest_commit(service["repository"], service["branch"])
            known = (None, service["built_commit"], service["seen_commit"])
            if commit not in known and release_push(pool, sid, commit):
                say(f"{name(service)}: commit {commit[:12]} was pushed to {service['branch']}")
                return True
    return False


def stop_helpers(service):
    """The workflow server and the workers of a removed service have nothing to do any more. They stay, but
    they stop. The service is gone by now, whatever Docker says about them.
    """
    helpers = service.journal.get("completion_runtime", {}).get("containers", [])
    with contextlib.suppress(subprocess.SubprocessError, OSError):
        removal.docker("stop", "-t", "5", *helpers, removal.worker_name(service.id))


def remove(request, settings):
    """The removal in its fixed order. Each part continues where an earlier run ended."""
    if request["template"] not in WEB:
        say("Writing the plan of the removal")
        review = plan(request["service_id"])
        say(f"Applying exactly this plan: {len(review['changes'])} resources")
        apply(request["service_id"], review["plan_sha256"])
        return
    records = None if is_first(request["service_id"]) else request["service_id"]
    # Once started, a removal keeps its plan and the inventory that belongs to it.
    if not request["activated"]:
        settle(request["service_id"], settings)
        say("Saving backups and checking that everything belongs to this service")
        if not preparation.prepare(service=records, fresh=True):
            raise RuntimeError("the_backup_before_the_removal_is_incomplete")
    service = removal.RetainedService(records)
    with launch_lock(service.folder):
        removal.operator(service.account)
        wake(service.journal)
        checksum = removal.start(service, None)["plan_sha256"]
        removal.start(service, checksum)
        say("Blocking both writers and proving it. This is the longest step")
        removal.block(service, checksum)
        say("Deleting its resources in order")
        removal.remove(service, checksum)
        # The app is gone, so nobody misses its user. Its data stays with the database.
        tidy(settings, request["service_id"])
        say("Looking for anything that is left")
        removal.verify(service, checksum)
        stop_helpers(service)


# When a bucket was found full. Its deletion waits, and once a minute is often enough to look again.
FULL = {}


def still_full(request):
    return time.monotonic() - FULL.get(request["operation_id"], -60) < 60


def delete(request, settings):
    """Delete one service. Only a deletion that was requested for exactly this service gets here."""
    if not is_ours(request):
        raise Stopped(f"{request['name']} was not created by this installation, so nothing is deleted.")
    started = time.monotonic()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        begin_deletion(pool, request["operation_id"])
        try:
            remove(request, settings)
        except StillFull:
            FULL[request["operation_id"]] = time.monotonic()
            wait_again(pool, request["operation_id"])
            raise NotYet(FILES.format(name(request))) from None
        except BaseException as error:
            folder = PRIVATE / "service-removal" / request["service_id"]
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            write_private(folder / "failure.log", traceback.format_exc())
            needs_a_look(pool, request["operation_id"])
            raise Stopped(
                f"Deleting {request['name']} stopped: {str(error).replace('_', ' ') or type(error).__name__}. "
                f"Read {folder.relative_to(ROOT)}/failure.log. When the reason is gone, "
                f"service_requests.py delete {request['name']} continues"
            ) from error
    return (
        f"{request['team']}/{request['name']}: deleted after {time.monotonic() - started:.0f} seconds. "
        "Its history and its backups are still there"
    )


def look(settings):
    """What waits with its monthly cost, what the existing services cost, and which of them shall change.

    A deletion makes room, so it comes before a release.
    """
    templates = load_templates(ROOT)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        requests, existing = reserve(pool), on_aws(pool)
        changes = [r | {"kind": "deletion"} for r in deletions(pool)]
        changes += [r | {"kind": "release"} for r in releases(pool)]

    def dollars(row):
        template = templates.get(row["template"])
        if template is None:
            raise NotYet(f"This version has no template called {row['template']}, so its cost is unknown.")
        return template.price(row["inputs"])

    return [r | {"dollars": dollars(r)} for r in requests], sum(map(dollars, existing)), changes


def name(request):
    return f"{request['team']}/{request['name']}"


def why_they_wait(requests, changes, spent, budget, kinds, settings):
    """One sentence for each request that has to wait, and the IDs of those that are free to start."""
    said, free = {}, []
    for request in changes:
        operation, command = request["operation_id"], request["kind"].replace("deletion", "delete")
        if request["execution_step"] != "accepted":
            continue
        if not is_ours(request):
            said[operation] = ELSEWHERE
        elif request["template"] not in kinds:
            said[operation] = BY_HAND.format(command, request["name"])
        elif still_full(request):
            said[operation] = FILES.format("Deleting waits")
        else:
            free.append(operation)
    for request in requests:
        operation = request["operation_id"]
        if (FOLDER / request["service_id"]).exists():
            said[operation] = HALFWAY
        elif request["template"] not in kinds:
            said[operation] = BY_HAND.format("create", request["name"])
        elif reason := held_up(request, settings):
            said[operation] = reason[0].upper() + reason[1:] + "."
        elif spent + request["dollars"] > budget:
            said[operation] = TOO_MUCH
        else:
            free.append(operation)
    return said, free


def tell(budget, kinds, pause, nothing=None):
    """Write down what the watch takes by itself and why each request waits. The portal shows exactly this.

    It is good until the next look. If something can start now, the work on it takes longer than that.
    """
    settings, _ = catalog()
    requests, spent, changes = look(settings)
    waits, free = why_they_wait(requests, changes, spent, budget, kinds, settings)
    if nothing:
        waits |= dict.fromkeys(free, NOTHING_STARTS.format(nothing))
    else:
        waits |= dict.fromkeys(free[1:], ITS_TURN)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        write_down(pool, kinds, waits, 3600 if free and not nothing else pause + 120)


def next_step(budget, kinds, only=None):
    """Carry out the oldest request that fits, or say why nothing happens. Existing services go first."""
    settings, catalog_identity = catalog()
    if only is None:
        take_away_what_is_left(settings)
    requests, spent, changes = look(settings)
    changes = [
        r
        for r in changes
        if only is None and r["execution_step"] == "accepted" and r["template"] in kinds and is_ours(r)
    ]
    # Whatever else is said below, the owner of a full bucket has to hear about it too.
    waits = [r for r in changes if still_full(r)]
    files = "".join(" " + FILES.format(name(r)) for r in waits)
    changes = [r for r in changes if r not in waits]
    if changes and changes[0]["kind"] == "release":
        return release_service(changes[0], settings)
    if changes:
        signed_in()
        say(f"{name(changes[0])}: deleting")
        return delete(changes[0], settings)
    if only is None and OWN_APP in kinds and pushed(settings):
        return next_step(budget, kinds)
    if only is not None:
        chosen = [r for r in requests if only in (r["service_id"], r["name"])]
        if not chosen:
            with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
                stopped = [r for r in stopped_creations(pool) if only in (r["service_id"], r["name"])]
            if stopped:
                return continue_creation(stopped[0], settings)
            raise NotYet(f"No request with the name or ID {only} is waiting.")
    else:
        # A request that stopped halfway belongs to a person. The others go on.
        requests = [r for r in requests if not (FOLDER / r["service_id"]).exists()]
        chosen = [r for r in requests if r["template"] in kinds]
        if requests and not chosen:
            raise NotYet(
                f"{', '.join(map(name, requests))}: waiting for a person. "
                f"On its own the watch creates only {', '.join(kinds)}.{files}"
            )
        # A person who names a request wants another try. The watch waits until there is something new.
        held = [(r, reason) for r in chosen if (reason := held_up(r, settings))]
        chosen = [r for r in chosen if r not in [r for r, _ in held]]
        if held and not chosen:
            raise NotYet(" ".join(f"{name(r)}: {reason}." for r, reason in held) + files)
    if not chosen and files:
        raise NotYet(files.strip())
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
    # What was started is never started again. A person can only continue it, unless it created nothing.
    if folder.exists():
        if only is None or request["template"] not in WEB:
            raise Stopped(f"{request['name']} was started before. Look into {folder.relative_to(ROOT)}")
        if not nothing_was_created(request):
            return continue_creation(request, settings)
        put_aside(request, folder, settings)
    source, app = None, {}
    if request["template"] in WEB:
        source = ready()
    else:
        signed_in()
    if request["template"] == OWN_APP:
        try:
            SEEN.pop(request["operation_id"], None)
            app = tested(request | {"generation": 1}, request["inputs"], settings)
        except own_app.NotAccepted as error:
            raise NotYet(f"{name(request)} was not built: {error} The next commit is tried.") from None
    version = f" from commit {source[:12]}" if source else ""
    if app:
        version = f", commit {app['app']['commit'][:12]} of {app['app']['repository']}"
    say(f"{name(request)}: starting, {request['template']}{version}")
    return f"{name(request)}: {carry_out(request, folder, source, settings, catalog_identity, app)}"


def release_named(only):
    """Carry out or continue the release of one service that a person names."""
    settings, _ = catalog()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        found = [r for r in releases(pool) if only in (r["service_id"], r["name"])]
    if not found:
        raise NotYet(f"Nobody asked for a release of {only}, or it is finished.")
    return release_service(found[0], settings)


def delete_named(only):
    """Carry out or continue the deletion of one service that a person names."""
    settings, _ = catalog()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        found = [r for r in deletions(pool) if only in (r["service_id"], r["name"])]
    if not found:
        raise NotYet(f"Nobody asked for the deletion of {only}, or it is finished.")
    signed_in()
    return delete(found[0], settings)


def show(budget, kinds):
    settings, _ = catalog()
    requests, spent, changes = look(settings)
    for request in changes:
        say(
            f"{name(request)}  {request['service_id']}  {request['template']}  {request['kind']}, "
            + request["execution_step"].replace("_", " ")
            + ("" if is_ours(request) else ", not created here")
        )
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
    """Work until somebody stops it. A request that stops halfway waits for a person, the others go on."""
    said = None
    while True:
        nothing = None
        try:
            tell(budget, kinds, pause)
            news = next_step(budget, kinds)
        except NotReady as reason:
            news = nothing = str(reason)
        except (NotYet, Stopped) as reason:
            news = str(reason)
        except Exception as error:
            # A laptop that wakes up can miss its database or network at any point. What was started then
            # waits for a person, like everything else that stops. The next requests go on.
            write_private(PRIVATE / "watch-failure.log", traceback.format_exc())
            news = (
                f"Something unexpected happened: {type(error).__name__}. Read .local/cloud/watch-failure.log"
            )
        if nothing:
            # Without a catalog there is nobody to tell either.
            with contextlib.suppress(NotReady, psycopg.Error):
                tell(budget, kinds, pause, nothing)
        if news != said:
            say(news)
            said = news
        wait(pause)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["list", "create", "release", "delete", "watch"])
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
        default=list(WEB),
        choices=list(load_templates(ROOT)),
        help="What the watch creates without a person, only the two web services by default",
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
        named = {"release": release_named, "delete": delete_named}.get(args.command)
        say(named(args.service) if named else next_step(args.budget, args.kinds, args.service))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Stopped watching.") from None
    except (NotYet, Stopped) as reason:
        raise SystemExit(str(reason)) from None
