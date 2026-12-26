"""Remove one web service, in five commands.

    start    show the removal plan; with its checksum, start the recorded removal
    block    prove that both writers are blocked, then take over the Terraform lock
    remove   delete the service's resources, one recorded step at a time
    verify   look for leftovers and finish the removal
    show     print the steps and how long each one took

Every command after the first review names the plan's checksum. Each one can be run again after an
interruption and continues from the recorded state. Shared infrastructure is never touched.

--service names one that a developer requested in the portal. Without it, this is the first service of
the installation.
"""

import argparse
import asyncio
import json
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import aws_delete_prepare as preparation
import aws_release_check as release
import delete_worker_image
import psycopg
import publisher_check as publisher
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client
from terraform_job_check import pin_operation

from platform_core.build_admission import GithubReader
from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.cloud_delivery import get
from platform_core.cloud_foundation import state_snapshot
from platform_core.cloud_system_network import PREFIX
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.delete_execution import DeleteVerifier, deletion_plan, notify_deletions
from platform_core.delete_guard import DeleteGuardCatalog, action_binding
from platform_core.deletion_inventory import closed_builds, require
from platform_core.git_delivery import GitStore
from platform_core.local_environment import select_profile
from platform_core.operator_process import launch_lock
from platform_core.operator_terraform import operator, selected
from platform_core.portal_requests import on_aws, reserve
from platform_core.publication_closure import PublicationRunReader
from platform_core.publication_fence import durable_save
from platform_core.removal_audit import RemovalAudit
from platform_core.runner_drain import RunnerDrainReader
from platform_core.runner_kube import KubeRunner
from platform_core.service_removal import (
    Cluster,
    RemovalCatalog,
    Roots,
    ServiceRemoval,
    saved_route,
    step_proof,
)
from platform_core.state_handoff import AwsStateHandoffApi, claim, release_lock
from platform_core.templates import WEB
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings, local_docker_network
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_core.writer_barriers import WriterBarriers
from platform_core.writer_check import (
    CheckJobs,
    CheckRun,
    KubectlReader,
    Parts,
    Registry,
    deployment_selection,
    open_publisher_block,
    open_runner_block,
    open_state_lock,
    operator_call,
    published_images,
    run_check,
    saved,
    writer_proof,
)
from platform_core.writer_readers import DeploymentWriterReader
from platform_core.writer_samples import stamp
from platform_dispatcher.main import Dispatcher

WAIT_SECONDS = 90


class RetainedService:
    """The private records of the service: how it was created, and what the preparation found."""

    def __init__(self, service_id=None):
        select_profile(ROOT)
        self.journal, self.prepared = preparation.saved_preparation(service_id)
        self.id = self.journal["service_id"]
        self.selection = json.loads((self.prepared / "selection.json").read_text())
        require(
            self.selection["service_id"] == self.id
            and self.selection["previous_operation_id"] == self.journal["operation_id"],
            "removal_preparation_belongs_to_another_release",
        )
        os.environ.setdefault("OPERATOR_CATALOG_DB", self.journal["database"])
        self.settings = release.retained_catalog_settings(Settings.load(ROOT), self.journal)
        # Terraform launches are recorded in the same catalog as the removal.
        os.environ["OPERATOR_CATALOG_DB"] = self.settings.database
        foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
        self.account, self.bucket = foundation["account_id"], foundation["state_bucket_name"]
        self.folder = PRIVATE / "service-removal" / self.id
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def request(self):
        """The newest removal request of this service, or None."""
        with psycopg.connect(self.settings.conninfo("owner"), row_factory=dict_row) as c:
            return c.execute(
                "SELECT o.id::text AS operation_id,o.generation,o.state,o.workflow_id,o.workflow_run_id,"
                "o.workflow_namespace,to_jsonb(e) AS execution FROM catalog.operations o "
                "LEFT JOIN catalog.delete_executions e ON e.operation_id=o.id "
                "WHERE o.service_id=%s AND o.kind='delete' ORDER BY o.generation DESC LIMIT 1",
                (self.id,),
            ).fetchone()

    def started(self, approved):
        """The running request, but only for the exact plan that was reviewed."""
        request = self.request()
        require(
            request is not None
            and request["execution"] is not None
            and request["execution"]["plan_sha256"] == approved,
            "removal_was_not_started_with_this_plan",
        )
        require(request["state"] == "running", "removal_is_not_running")
        return request

    @contextmanager
    def catalog(self, request):
        with (
            ConnectionPool(self.settings.conninfo("owner"), min_size=1, max_size=4) as owner,
            ConnectionPool(self.settings.conninfo("delete_verifier"), min_size=1, max_size=1) as verifier,
        ):
            yield (
                owner,
                RemovalCatalog(owner, verifier, request["operation_id"], request["execution"]["plan_sha256"]),
            )

    async def temporal(self, namespace):
        address = "127.0.0.1:" + str(self.journal["completion_runtime"]["port"])
        return address, await Client.connect(address, namespace=namespace)


def wait_for(condition, reason):
    end = time.monotonic() + WAIT_SECONDS
    while not (value := condition()):
        require(time.monotonic() < end, reason)
        time.sleep(1)
    return value


# start: everything here is local. The developer has already asked for the removal in the portal.


def start(service, approved):
    request = service.request()
    require(request is not None, "ask_for_the_removal_in_the_portal_first")
    plan = deletion_plan(
        service.id,
        request["generation"],
        service.selection["previous_operation_id"],
        service.selection["provisioning_operation_id"],
        service.selection["original_ownership"],
    )
    with psycopg.connect(service.settings.conninfo("owner")) as c:
        checksum = c.execute(
            "SELECT encode(sha256(convert_to(%s::jsonb::text,'UTF8')),'hex')", (json.dumps(plan),)
        ).fetchone()[0]
        if approved is None:
            return {"started": False, "plan_sha256": checksum, "plan": plan}
        require(approved == checksum, "removal_plan_is_not_the_reviewed_one")
        execution = c.execute(
            "SELECT catalog.activate_deletion(%s,%s::jsonb)", (request["operation_id"], json.dumps(plan))
        ).fetchone()[0]
    start_worker(service, execution)
    asyncio.run(dispatch(service, execution))
    wait_for(lambda: service.request()["state"] == "running", "removal_workflow_did_not_start")
    return {"started": True, "plan_sha256": checksum}


def docker(*arguments):
    return subprocess.run(["docker", *arguments], capture_output=True, text=True, timeout=60, check=False)


def worker_name(service_id):
    return "idp-delete-" + service_id.replace("-", "")[:12]


def start_worker(service, execution):
    """Run the worker that finishes the request in the catalog. It has no cloud credentials."""
    image = json.loads((PRIVATE / "delete-worker-image.json").read_text())
    require(image["input_checksums"] == delete_worker_image.inputs(), "rebuild_the_delete_worker_image")
    name = worker_name(service.id)
    found = docker("inspect", name)
    if found.returncode == 0:
        current = json.loads(found.stdout)[0]
        require(current["Image"] == image["image_id"], "removal_worker_uses_another_image")
        require(
            current["State"]["Running"] or docker("start", name).returncode == 0, "removal_worker_is_stopped"
        )
        return
    user = f"{os.getuid()}:{os.getgid()}"
    secret = "catalog-delete-worker-password"
    values = {
        "CATALOG_HOST": "postgres",
        "CATALOG_PORT": "5432",
        "CATALOG_DB": service.settings.database,
        "DELETE_TEMPORAL_ADDRESS": service.journal["completion_runtime"]["containers"][0] + ":7233",
        "DELETE_TEMPORAL_NAMESPACE": execution["workflow_namespace"],
        "DELETE_TASK_QUEUE": execution["task_queue"],
    }
    result = docker(
        *("run", "-d", "--pull=never", "--name", name, "--network", local_docker_network()),
        *("--label", "idp.local/removal-plan=" + execution["plan_sha256"], "--restart=no"),
        *("--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges"),
        *("--pids-limit=128", "--memory=1g", "--cpus=1", "--user", user),
        *("--tmpfs", f"/tmp:rw,size=64m,uid={os.getuid()},gid={os.getgid()}", "--mount"),
        f"type=bind,source={ROOT / '.local/secrets' / secret},target=/app/.local/secrets/{secret},readonly",
        *(part for key, value in values.items() for part in ("-e", key + "=" + value)),
        image["image_id"],
    )
    require(result.returncode == 0, "removal_worker_did_not_start")


async def dispatch(service, execution):
    """Deliver only this request. Its queue name holds the service id. A second delivery finds nothing."""
    address, client = await service.temporal(execution["workflow_namespace"])
    with ConnectionPool(service.settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        # A dispatcher takes any delivery without an owner. Requests from the portal get theirs first.
        reserve(pool)
    with ConnectionPool(service.settings.conninfo("dispatcher"), min_size=1, max_size=1) as pool:
        catalog = WorkflowCatalog(pool)
        catalog.check_revision(CATALOG_REVISION)
        settings = WorkflowSettings(address, execution["workflow_namespace"], execution["task_queue"], 15)
        await Dispatcher(catalog, client, settings, service.settings.database).deliver_once()


# block: the writer check, its proof and the lock handoff.


def lock_scope(service, request, catalog):
    """The first step's identity, which also owns the reserved Terraform lock."""
    action, recorded = catalog.reserve("writers_fenced")
    ref = ActivityRef(
        OperationRef(request["operation_id"], request["generation"], request["workflow_id"]),
        request["workflow_run_id"],
        request["workflow_namespace"],
    )
    _, backend = selected("service", service.id)
    return action, recorded, action_binding(request["execution"], action, ref), backend


def check_selection(service, path, repository_id):
    """Choose the check's id and source once. A restart then finds the same GitHub run."""
    chosen = saved(path)
    if chosen is None:
        chosen = {
            "check_id": str(uuid4()),
            "service_id": service.id,
            "image_digest": service.journal["image_digest"],
            "source_commit": publisher.api("git/ref/heads/main")["object"]["sha"],
            "repository_id": repository_id,
        }
        durable_save(path, chosen)
    return chosen


def writer_parts(service, pool, binding, backend, attempt):
    """Connect the writer check to AWS, the cluster and GitHub."""
    folder = service.folder / "writer-check"
    request = json.loads(
        (Path(service.journal["completion_runtime"]["request_directory"]) / "operator.json").read_text()
    )
    image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
    trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    # Both policy controllers compare their guard, so they have to share one object.
    guard = DeleteGuardCatalog(pool).snapshot
    reader = KubectlReader(PREFIX)
    selection = deployment_selection(guard(binding), reader)
    fences = (
        open_publisher_block(binding, guard, operator_call, service.account, folder / "publisher.json"),
        open_runner_block(
            binding, guard, operator_call, service.account, service.bucket, folder / "runner.json"
        ),
    )

    def observe(known):
        return WriterBarriers(
            binding,
            *fences,
            PublicationRunReader(GithubReader(trust["repository"]), trust["repository_id"]),
            RunnerDrainReader(reader),
            selection,
            DeploymentWriterReader(binding, selection, reader, guard).collect,
            check_jobs=known,
        ).observe()

    with pool.connection() as c:
        closed = closed_builds(c, service.id)
    return Parts(
        lock=open_state_lock(pool, binding, backend, guard),
        publisher=fences[0],
        runner=fences[1],
        jobs=CheckJobs(
            binding,
            KubeRunner(PREFIX, request["namespace"], folder / "kubectl"),
            image["repository_uri"] + "@" + image["image_digest"],
            image["source_commit"],
            service.account,
            service.bucket,
            folder,
            attempt,
            lambda client, parameters: pin_operation(client, parameters, request["fixture"]),
        ),
        run=CheckRun(
            publisher.api,
            lambda run: publisher.artifact(run, folder, "writer-check")[0],
            check_selection(
                service, folder / f"attempt-{attempt}" / "selection.json", trust["repository_id"]
            ),
            folder / f"attempt-{attempt}" / "dispatch.json",
        ),
        registry=Registry(operator_call, service.id, closed),
        published=lambda: published_images(pool, service.id),
        observe=observe,
    )


def block(service, approved, attempt=1):
    request = service.started(approved)
    with service.catalog(request) as (pool, catalog):
        action, recorded, binding, backend = lock_scope(service, request, catalog)
        if not recorded:
            evidence = run_check(writer_parts(service, pool, binding, backend, attempt))
            durable_save(service.folder / "writers_fenced.json", evidence)
            catalog.admit(action, writer_proof(evidence))
        path = service.folder / "removal.json"
        if saved(path) is None:
            durable_save(path, {"removal_id": str(uuid4())})
        claim(pool, binding, backend, saved(path)["removal_id"])
    return {"writers_blocked": True, "lock_claimed": True}


# remove: the five deleting steps.


def own_secrets(service, pool):
    """The publishing secrets only name the account, so every web service uses the same ones.

    They go with the last service. Until then, removing them would stop the others from publishing.
    """
    others = (row for row in on_aws(pool) if row["template"] in WEB)
    return {} if any(row["service_id"] != service.id for row in others) else service.journal["secrets"]


def removal(service, pool, catalog, binding, backend):
    evidence, chosen = saved(service.folder / "writers_fenced.json"), saved(service.folder / "removal.json")
    require(evidence is not None and chosen is not None, "block_the_writers_first")
    identity = chosen["removal_id"]
    # The same id returns the same claim. Any other id is refused here, before anything is deleted.
    held = claim(pool, binding, backend, identity)
    return ServiceRemoval(
        selection=service.selection,
        images=evidence["images"],
        route=saved_route(service.prepared),
        secrets=own_secrets(service, pool),
        prepared=service.prepared,
        folder=service.folder,
        catalog=catalog,
        cluster=Cluster(),
        aws=operator_call,
        git=GitStore(service.folder / "git", service.selection["original_ownership"]["branch"]),
        github=publisher.api,
        roots=Roots(pool, service.id, identity, service.folder),
        release_lock=lambda: release_lock(AwsStateHandoffApi(backend, service.id), held),
    )


def remove(service, approved):
    request = service.started(approved)
    with service.catalog(request) as (pool, catalog):
        _, _, binding, backend = lock_scope(service, request, catalog)
        removal(service, pool, catalog, binding, backend).run()
    return {"removed": True, "next": "verify"}


# verify: a separate look at everything, then the end of the recorded workflow.


def state_now(service, root):
    _, backend = selected(root, service.id)
    state = state_snapshot(backend, service.folder, "audit-" + root)
    require(state["state_present"] and state["backup_verified"], "removal_state_is_missing_" + root)
    versions = json.loads((service.folder / f"audit-{root}-versions.json").read_text())["versions"]
    locks = operator_call(
        ["s3api", "list-objects-v2", "--bucket", backend["bucket"], "--prefix", backend["key"] + ".tflock"]
    )
    return {
        "tracked_resources": state["tracked_resource_count"],
        "versions": [row["VersionId"] for row in versions],
        "locked": bool(locks.get("Contents")),
    }


def catalog_now(service):
    with psycopg.connect(service.settings.conninfo("owner")) as c:
        return preparation.catalog_rows(c)


def audit(service):
    return RemovalAudit(
        service.selection,
        service.prepared,
        aws=operator_call,
        github=publisher.api,
        state=lambda root: state_now(service, root),
        catalog=lambda: catalog_now(service),
        read=get,
    )


async def finish(service, namespace):
    """Tell the waiting workflow that the last proof is there. It reads the catalog, not this message."""
    _, client = await service.temporal(namespace)
    with ConnectionPool(service.settings.conninfo("delete_verifier"), min_size=1, max_size=1) as pool:
        await notify_deletions(DeleteVerifier(pool), client, service.settings.database, namespace)


def verify(service, approved):
    request = service.started(approved)
    with service.catalog(request) as (_, catalog):
        action, _ = catalog.reserve("absence_verified")
        observed_at = stamp()
        facts, checks = audit(service).run()
        # Keep the findings even when they show a leftover. The proof is then refused.
        write_private(service.folder / "audit.json", {"observed_at": observed_at, **facts})
        catalog.admit(action, step_proof(service.folder, "absence_verified", observed_at, facts, checks))
    asyncio.run(finish(service, request["workflow_namespace"]))
    wait_for(lambda: service.request()["state"] == "succeeded", "removal_workflow_did_not_finish")
    return {"verified": True, "state": "succeeded"}


def show(service):
    request = service.request()
    require(request is not None, "no_removal_was_requested")
    with psycopg.connect(service.settings.conninfo("owner"), row_factory=dict_row) as c:
        steps = c.execute(
            "SELECT a.step,a.reserved_at::text,min(v.admitted_at)::text AS recorded_at,"
            "round(extract(epoch FROM min(v.admitted_at)-a.reserved_at))::integer AS seconds "
            "FROM catalog.delete_actions a LEFT JOIN catalog.delete_observations v ON v.action_id=a.id "
            "WHERE a.operation_id=%s GROUP BY a.id ORDER BY a.ordinal",
            (request["operation_id"],),
        ).fetchall()
    execution = request["execution"]
    return {
        "state": request["state"],
        "plan_sha256": execution["plan_sha256"] if execution else None,
        "steps": steps,
    }


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["start", "block", "remove", "verify", "show"])
    parser.add_argument("--plan-sha256", help="checksum of the plan that start printed")
    parser.add_argument("--attempt", type=int, default=1, help="block only: a new pair of writer sessions")
    parser.add_argument("--service", help="ID of a service that was requested in the portal")
    args = parser.parse_args()
    if args.command in {"block", "remove", "verify"} and not args.plan_sha256:
        parser.error(args.command + " needs --plan-sha256")
    service = RetainedService(args.service)
    if args.command == "show":
        result = show(service)
    else:
        # One command at a time, also from a second terminal.
        with launch_lock(service.folder):
            if args.command == "start":
                result = start(service, args.plan_sha256)
            else:
                operator(service.account)
                options = {"attempt": args.attempt} if args.command == "block" else {}
                result = {"block": block, "remove": remove, "verify": verify}[args.command](
                    service, args.plan_sha256, **options
                )
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
