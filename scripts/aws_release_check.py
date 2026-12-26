"""Keep one actual AWS service across create and release, with separate immutable reports."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import subprocess
import time
import traceback
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import application_observer_check as observer_fixture
import aws_completion_check as creation
import cloud_worker_image
import httpx
import psycopg
import public_routing_fixture as routing
import publisher_check as publisher
import release_worker_image
import terraform_runner_image
from aws_delivery_fixture import pods_of, wait_ready
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import WorkflowExecutionStatus
from temporalio.worker import Replayer

from platform_core.admin import initialize, seed_local
from platform_core.application_delivery import (
    ApplicationApi,
    ApplicationCatalog,
    application_client,
    publish_until_applied,
    select_manifest,
)
from platform_core.build_admission import BuildCatalog, GithubReader
from platform_core.catalog import Catalog
from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, config, identity, run, write_private
from platform_core.cloud_delivery import APPS, CONTROL, apply, ensure_owned, get
from platform_core.cloud_foundation import committed
from platform_core.cloud_routing import DIRECTORY as ROUTING_DIRECTORY
from platform_core.cloud_routing import application_network, binding, check_identity
from platform_core.cloud_system_network import check_policies
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.endpoint_verification import (
    ApplicationObserver,
    EndpointCatalog,
    EndpointRejected,
    notify_completions,
    verify_release,
)
from platform_core.git_delivery import DeliveryCatalog, GitStore, publish_desired
from platform_core.local_manifests import service_name
from platform_core.operator_terraform import (
    PROFILES,
    catalog_identity,
    environment,
    operator_catalog,
    paths,
    selected,
)
from platform_core.rollout import NotHealthy
from platform_core.runner_image import selected_receipt
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings, local_docker_network
from platform_dispatcher.main import Dispatcher
from platform_worker.release_workflow import AwsServiceReleaseWorkflowV1

JOURNAL = PRIVATE / "aws-release-fixture.json"
EVIDENCE = ROOT / "evidence/service-releases"
CREATE_REPORT = EVIDENCE / "aws-create-check.json"
RECOVERY_REPORT = EVIDENCE / "aws-create-recovery-check.json"
IDENTITY_RECOVERY_REPORT = EVIDENCE / "aws-create-identity-recovery-check.json"
RELEASE_REPORT = EVIDENCE / "aws-release-check.json"
WORKER_REPORT = EVIDENCE / "aws-create-worker-image.json"
V1 = ["src/platform_worker/workflows.py", "src/platform_worker/cloud_workflow.py"]
# The version from before may take its time to end. Only then is the new one alone.
STILL_THERE = "another_image_is_still_running"
# A new version may stumble while it takes over. If it stays like this, it is not healthy.
STUMBLES = {"endpoint_not_ready", "selected_application_not_healthy_at_exact_release"}


def inputs():
    result = creation.inputs()
    for name in [
        *release_worker_image.FILES,
        "scripts/aws_release_check.py",
        "scripts/release_execution_check.py",
        "tests/test_aws_release_fixture.py",
        "tests/test_existing_aws_catalog.py",
        "pyproject.toml",
        "uv.lock",
        *V1,
    ]:
        result[name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    return result


def save(journal):
    write_private(JOURNAL, journal)


def create_report_path():
    return next(
        (p for p in [IDENTITY_RECOVERY_REPORT, RECOVERY_REPORT, CREATE_REPORT] if p.exists()), CREATE_REPORT
    )


def guard(action):
    if action == "resume-create":
        if RECOVERY_REPORT.exists():
            raise RuntimeError("preserve_original_create_recovery_report")
        if not JOURNAL.exists() or not CREATE_REPORT.exists():
            raise RuntimeError("original_unbound_create_required")
        journal = json.loads(JOURNAL.read_text())
        if (
            journal.get("generation") != 1
            or journal.get("create_verified")
            or journal.get("runs")
            or journal.get("secrets")
            or journal.get("dispatch_pending")
            or journal.get("release_attempted")
            or json.loads(CREATE_REPORT.read_text()).get("success")
        ):
            raise RuntimeError("reconcile_original_create_checkpoint")
        return
    report = CREATE_REPORT if action == "create" else RELEASE_REPORT
    if report.exists():
        raise RuntimeError("preserve_original_aws_lifecycle_report")
    if action == "create":
        if JOURNAL.exists():
            raise RuntimeError("reconcile_or_continue_original_aws_service")
        if publisher.JOURNAL.exists() and not json.loads(publisher.JOURNAL.read_text()).get("completed"):
            raise RuntimeError("reconcile_original_publisher_first")
    else:
        if not JOURNAL.exists():
            raise RuntimeError("verified_actual_create_required")
        journal = json.loads(JOURNAL.read_text())
        if (
            not journal.get("create_verified")
            or journal.get("generation") != 1
            or journal.get("release_attempted")
        ):
            raise RuntimeError("continue_original_release_instead_of_creating_another")
        previous = create_report_path()
        if not previous.exists() or not json.loads(previous.read_text()).get("success"):
            raise RuntimeError("verified_actual_create_required")


def preflight():
    snapshot = inputs()
    source = committed(snapshot)
    creation.preflight(source)
    check_policies()
    cloud = json.loads((PRIVATE / "cloud-worker-image.json").read_text())
    smoke = json.loads(WORKER_REPORT.read_text())
    if (
        cloud["input_checksums"] != cloud_worker_image.inputs()
        or not smoke["success"]
        or smoke["image_id"] != cloud["image_id"]
    ):
        raise RuntimeError("rebuild_and_verify_current_create_worker")
    image = json.loads((PRIVATE / "release-worker-image.json").read_text())
    receipt = ROOT / image["receipt_file"]
    if (
        image["input_checksums"] != release_worker_image.inputs()
        or not image["success"]
        or not all(image["checks"].values())
        or json.loads(receipt.read_text()) != {k: v for k, v in image.items() if k != "receipt_file"}
    ):
        raise RuntimeError("current_release_worker_receipt_required")
    identity(config()["account_id"])
    check_identity()
    return source, snapshot


def images():
    if WORKER_REPORT.exists():
        raise RuntimeError("preserve_original_create_worker_smoke")
    check_policies()
    built = cloud_worker_image.build(report_path=EVIDENCE / "aws-create-worker-build.json")
    program = """import json,os,importlib.util
from pathlib import Path
from platform_core.config import CATALOG_REVISION
from platform_worker.cloud import CloudActivities
print(json.dumps({'revision':CATALOG_REVISION,'uid':os.getuid(),'manifest':json.loads(Path('/app/build.json').read_text()),'operator_absent':importlib.util.find_spec('platform_core.cloud_bootstrap') is None,'secrets_empty':not any(Path('/app/.local/secrets').iterdir()),'no_cloud_environment':not any(os.environ.get(k) for k in ['AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_CONTAINER_CREDENTIALS_FULL_URI','AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE'])}))
"""
    observed = json.loads(
        run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=64",
                "--memory=256m",
                "--entrypoint",
                "python",
                built["image_id"],
                "-c",
                program,
            ],
            name="aws-release-create-worker-smoke",
        )
    )
    checks = {
        "required_catalog_revision": observed["revision"] == CATALOG_REVISION,
        "actual_cloud_activity_import": True,
        "nonroot": observed["uid"] == 10000,
        "committed_manifest_matches": observed["manifest"]
        == {"source_commit": built["source_commit"], "input_checksums": built["input_checksums"]},
        "operator_absent": observed["operator_absent"],
        "secrets_empty": observed["secrets_empty"],
        "no_cloud_environment": observed["no_cloud_environment"],
    }
    report = {
        **built,
        "classification": "Actual local create-worker rebuild and offline compatibility checks; no AWS application deployment",
        "catalog_revision": observed["revision"],
        "checks": checks,
        "success": all(checks.values()),
    }
    WORKER_REPORT.write_text(json.dumps(report, indent=2) + "\n")
    if not report["success"]:
        raise RuntimeError("create_worker_smoke_incomplete")
    selected_image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
    prior = selected_receipt(ROOT, selected_image, require_image=False)
    if prior.get("repository_removed"):
        terraform_runner_image.build()
    elif prior["input_checksums"] != terraform_runner_image.inputs() or not prior.get("image_pushed"):
        raise RuntimeError("reconcile_selected_runner_before_another_image")
    print(json.dumps({"create_worker_checks": len(checks), "runner_selected": True, "success": True}))


def proven(verify, patience=60, wait=time.sleep):
    """The proof that this version is online. While it takes over, not every first try succeeds."""
    deadline = time.monotonic() + patience
    while True:
        try:
            return verify()
        except (EndpointRejected, httpx.RequestError) as error:
            reason = str(error)
            if isinstance(error, EndpointRejected) and reason not in STUMBLES | {STILL_THERE}:
                raise
            if time.monotonic() > deadline:
                raise NotHealthy(reason) if reason in STUMBLES else error
            wait(2)


def new_folder(parent, name):
    """A private folder that was not there before. Work that is repeated never mixes with older files."""
    folder, number = parent / name, 1
    while folder.exists():
        number += 1
        folder = parent / f"{name}-{number}"
    folder.mkdir(mode=0o700)
    return folder


class Session(creation.CompletionSession):
    def __init__(self, settings, journal):
        super().__init__(settings, journal)
        self.path = JOURNAL
        if journal.get("completion_runtime"):
            self.port = journal["completion_runtime"]["port"]
            profile = journal["completion_runtime"].get("observer_profile")
            self.profile = Path(profile) if profile else None

    def save(self):
        write_private(self.path, self.journal)

    def ready_path(self):
        """Where this service answers when it is ready. The app of a developer has a path of its own."""
        return self.journal["app"]["health_path"] if self.journal.get("app") else "/health/ready"

    def expected(self):
        """The answer that shows from outside that this version is online."""
        if self.journal.get("app"):
            return {"path": self.ready_path()}
        version = "build-" + self.journal["source_commit"][:12]
        return {"service_id": self.sid, "generation": self.journal["generation"], "version": version}

    def submit(self, snapshot, account):
        if snapshot["generation"] == 1:
            super().submit_application(snapshot, account)
            self.journal["completion_runtime"]["observer_profile"] = str(self.profile)
            self.save()
            return
        anchor = get("application", service_name(self.sid), CONTROL)
        uid, manifest = select_manifest(snapshot, account, anchor)
        with psycopg.connect(self.settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.select_application(%s,%s,%s::jsonb)", (self.op, uid, json.dumps(manifest))
            )
        profiles = new_folder(self.directory, "release-profiles")
        writer, _ = observer_fixture.profile(profiles, "idp-app-" + self.journal["fixture"], 1)
        self.profile, _ = observer_fixture.profile(profiles, "idp-observe-" + self.journal["fixture"], 2)
        with ConnectionPool(self.settings.conninfo("app_publisher"), min_size=1, max_size=1) as pool:
            with application_client(writer) as client:
                outcome = publish_until_applied(
                    ApplicationCatalog(pool), self.op, ApplicationApi(client, self.sid)
                )
        self.journal["completion_runtime"].update(
            application_write_id=str(outcome["id"]), observer_profile=str(self.profile)
        )
        self.save()

    def publish(self):
        built = self.build()
        snapshot = self.write_version()
        return snapshot, built | {"git_commit": self.journal["git_candidate"]}

    def build(self):
        """Let GitHub build and publish the image, and accept it only with the matching proof."""
        source = self.journal["source_commit"]
        trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
        role = aws(
            ["iam", "get-role", "--role-name", "idp-publish-" + self.sid.replace("-", "")],
            name="aws-release-publisher-readback",
        )["Role"]
        with psycopg.connect(self.settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.select_build_request(%s,%s,%s,%s,clock_timestamp()+interval '20 minutes')",
                (
                    self.op,
                    source,
                    trust["repository_id"],
                    hashlib.sha256(role["RoleId"].encode()).hexdigest(),
                ),
            )

        def bind(run_id):
            with psycopg.connect(self.settings.conninfo("owner")) as c:
                c.execute("SELECT catalog.bind_build_run(%s,%s,'1')", (self.op, str(run_id)))

        # The image of a developer's app exists already. Another run built it and saw it answer.
        tested = {"app_run": self.journal["app_run"]} if self.journal.get("app") else {}
        publication = publisher.dispatch(
            self.journal, "main", "publish", on_ack=bind, journal_path=self.path, more=tested
        )
        receipt, archive = publisher.artifact(publication, self.directory)
        if publication["conclusion"] != "success" or not receipt["success"]:
            raise RuntimeError("reconcile_original_hosted_publication")
        with ConnectionPool(self.settings.conninfo("build_verifier"), min_size=1, max_size=1) as pool:
            admitted, proof = BuildCatalog(pool).verify_and_admit(
                self.op, GithubReader(trust["repository"]), trust
            )
        if not admitted:
            raise RuntimeError("actual_build_not_admitted")
        self.journal.update(image_digest=receipt["image_digest"], image_tag=receipt["image_tag"])
        self.save()
        return {
            "run_id": publication["id"],
            "url": publication["html_url"],
            "archive": archive,
            "build_proof": proof,
            "source_commit": source,
            "image_digest": receipt["image_digest"],
        }

    def desired(self):
        """The version that this request has written to Git, from the catalog."""
        with ConnectionPool(self.settings.conninfo("git_publisher"), min_size=1, max_size=1) as pool:
            return DeliveryCatalog(pool).snapshot(self.op)

    def write_version(self):
        """Write the accepted image to Git. After an interruption, this first looks at what arrived there."""
        source, branch = self.journal["source_commit"], self.journal["git_branch"]
        if self.journal["generation"] == 1:
            self.journal["git_creation_pending"] = True
            self.save()
            publisher.api("git/refs", "POST", {"ref": "refs/heads/" + branch, "sha": source})
            self.journal.pop("git_creation_pending")
            self.journal["git_branch_created"] = True
            self.save()
        with psycopg.connect(self.settings.conninfo("owner")) as c:
            c.execute("SELECT catalog.select_git_target(%s,%s)", (self.op, branch))
        self.journal["git_writer_unresolved"] = True
        self.save()
        author = {
            k: subprocess.check_output(["git", "config", "--get", "user." + k], cwd=ROOT, text=True).strip()
            for k in ["name", "email"]
        }
        with ConnectionPool(self.settings.conninfo("git_publisher"), min_size=1, max_size=1) as pool:
            published = publish_desired(
                DeliveryCatalog(pool),
                self.op,
                # One cache for all services. A new one would fetch the whole history again, about 60 MB.
                GitStore(ROOT / ".local/git-delivery/shared", branch),
                author,
            )
            snapshot = DeliveryCatalog(pool).snapshot(self.op)
        if published["state"] != "published":
            raise RuntimeError("reconcile_original_git_publication")
        self.journal.update(git_candidate=published["candidate_commit"], git_writer_unresolved=False)
        self.save()
        return snapshot

    def route(self, snapshot):
        network = json.loads((ROUTING_DIRECTORY / "network.json").read_text())
        variables, _ = selected("routing", self.sid)
        # After an interruption, a part of the route can be there already. It has our label then.
        again = self.journal.get("public_routing_active", False)
        self.journal["public_routing_active"] = True
        self.save()
        created = routing.execute(self.sid, "create")
        directory, _ = paths("routing", self.sid)
        output = json.loads(
            run(
                ["terraform", "-chdir=" + PROFILES["routing"], "output", "-json"],
                env=environment(directory),
                name="aws-release-route-output",
            )
        )
        route = output["route"]["value"]
        write_private(self.directory / "public-route.json", route)
        for value in [
            application_network(self.sid, network, self.journal.get("app", {}).get("internet", False)),
            binding(self.sid, route, network, variables["account_id"]),
        ]:
            if not again and get(value["kind"], value["metadata"]["name"], APPS) is not None:
                raise RuntimeError("route_object_collision")
            ensure_owned(value)
            apply(value)
        self.journal["route_created"] = True
        self.save()
        return route, created

    def ownership(self):
        route = json.loads((self.directory / "public-route.json").read_text())
        app = get("application", service_name(self.sid), CONTROL)
        svc = get("service", service_name(self.sid), APPS)
        deployment = get("deployment", service_name(self.sid), APPS)
        target = get("targetgroupbinding", routing.binding_name(self.sid), APPS)
        repo = aws(
            ["ecr", "describe-repositories", "--repository-names", "idp/services/" + self.sid],
            name="aws-release-repository-readback",
        )["repositories"][0]
        publisher_role = aws(
            ["iam", "get-role", "--role-name", "idp-publish-" + self.sid.replace("-", "")],
            name="aws-release-role-incarnation",
        )["Role"]
        lb = aws(
            ["elbv2", "describe-load-balancers", "--load-balancer-arns", route["load_balancer_arn"]],
            name="aws-release-lb-readback",
        )["LoadBalancers"][0]
        return {
            "application_uid": app["metadata"]["uid"],
            "service_uid": svc["metadata"]["uid"],
            "deployment_uid": deployment["metadata"]["uid"],
            "binding_uid": target["metadata"]["uid"],
            "repository_arn": repo["repositoryArn"],
            "repository_created_at": repo["createdAt"],
            "publisher_role_id": publisher_role["RoleId"],
            "load_balancer_arn": lb["LoadBalancerArn"],
            "target_group_arn": route["target_group_arn"],
            "endpoint": routing.public_url(route["hostname"]) + self.ready_path(),
            "branch": self.journal["git_branch"],
        }

    def observe(self, snapshot, route):
        start = time.monotonic()
        started_at = datetime.now(UTC).isoformat()
        account = json.loads((PRIVATE / "context.json").read_text())["account_id"]
        self.submit(snapshot, account)
        app, deployment = wait_ready(self.sid, snapshot["publication"]["candidate_commit"])
        expected = self.expected()
        pod = routing.wait_public(
            self.sid, route["target_group_arn"], routing.public_url(route["hostname"]), expected
        )
        if not pod["status"]["containerStatuses"][0]["imageID"].endswith("@" + snapshot["image_digest"]):
            raise RuntimeError("running_registry_digest_mismatch")
        if (
            deployment["spec"]["template"]["spec"]["containers"][0]["image"]
            != account
            + ".dkr.ecr.us-east-1.amazonaws.com/idp/services/"
            + self.sid
            + "@"
            + snapshot["image_digest"]
        ):
            raise RuntimeError("deployment_registry_binding_mismatch")
        return {
            "application_uid": app["metadata"]["uid"],
            "pod_uid": pod["metadata"]["uid"],
            "endpoint_response": expected,
            "application_submission_started_at": started_at,
            "submission_to_verified_endpoint_seconds": time.monotonic() - start,
        }

    def endpoint_proof(self, release=False):
        write_id = self.journal["completion_runtime"]["application_write_id"]
        route = json.loads((self.directory / "public-route.json").read_text())
        with psycopg.connect(self.settings.conninfo("owner")) as c:
            if release:
                c.execute("SELECT catalog.select_release_endpoint(%s,%s)", (self.op, write_id))
            else:
                c.execute(
                    "SELECT catalog.select_endpoint_verification(%s,%s,%s,%s)",
                    (
                        self.op,
                        write_id,
                        "aws_app" if self.journal.get("app") else "aws_http",
                        routing.public_url(route["hostname"]) + self.ready_path(),
                    ),
                )
        profiles = new_folder(self.directory, "endpoint-profiles-" + str(self.journal["generation"]))
        self.profile, expires = observer_fixture.profile(
            profiles, "idp-observe-" + self.journal["fixture"], 1
        )
        self.journal["completion_runtime"].update(
            observer_profile=str(self.profile), observer_expires_at=expires
        )
        self.save()
        with ConnectionPool(self.settings.conninfo("endpoint_verifier"), min_size=1, max_size=1) as pool:
            with application_client(self.profile) as client:
                observer, pods = ApplicationObserver(client, self.sid), lambda: pods_of(self.sid)
                admitted = proven(lambda: verify_release(EndpointCatalog(pool), self.op, observer, pods=pods))
        return str(admitted["id"])

    async def finish_create(self):
        row = self.state()
        client = await self.client()
        with ConnectionPool(self.settings.conninfo("endpoint_verifier"), min_size=1, max_size=1) as pool:
            sent = await notify_completions(
                EndpointCatalog(pool), client, self.settings.database, self.namespace
            )
        handle = client.get_workflow_handle(row["workflow_id"], run_id=row["workflow_run_id"])
        result = await asyncio.wait_for(handle.result(), timeout=45)
        history = await handle.fetch_history()
        await Replayer(workflows=[creation.AwsServiceRequestWorkflowV1]).replay_workflow(history)
        write_private(self.directory / "create-history.json", history.to_json())
        if sent != 1 or self.state()["result"] != result:
            raise RuntimeError("create_result_mismatch")
        return result, len(history.events)

    def start_release_worker(self, queue, fault=False, name=None):
        image = json.loads((PRIVATE / "release-worker-image.json").read_text())
        name = name or "idp-release-" + ("fault-" if fault else "recovered-") + self.journal["fixture"]
        self.journal["completion_runtime"]["containers"].append(name)
        self.save()
        args = [
            "run",
            "-d",
            "--name",
            name,
            "--network",
            local_docker_network(),
            "--label",
            "Fixture=" + self.journal["fixture"],
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=128",
            "--memory=1g",
            "--cpus=1",
            "--user",
            str(os.getuid()) + ":" + str(os.getgid()),
            "--tmpfs",
            "/tmp:rw,size=64m,uid=" + str(os.getuid()) + ",gid=" + str(os.getgid()),
            "--mount",
            "type=bind,source="
            + str(ROOT / ".local/secrets/catalog-release-worker-password")
            + ",target=/app/.local/secrets/catalog-release-worker-password,readonly",
        ]
        for k, v in {
            "CATALOG_HOST": "postgres",
            "CATALOG_PORT": "5432",
            "CATALOG_DB": self.settings.database,
            "RELEASE_TEMPORAL_ADDRESS": self.temporal + ":7233",
            "RELEASE_TEMPORAL_NAMESPACE": self.namespace,
            "RELEASE_TASK_QUEUE": queue,
            **({"RELEASE_CHECK_EXIT_AFTER_RESULT": "1"} if fault else {}),
        }.items():
            args += ["-e", k + "=" + v]
        self.docker(args + [image["image_id"]], "release-worker-start")
        return name, image["image_id"]

    async def dispatch_release(self, queue):
        self.before_dispatch()
        client = await self.client()
        with ConnectionPool(self.settings.conninfo("dispatcher")) as pool:
            sent = await Dispatcher(
                WorkflowCatalog(pool),
                client,
                WorkflowSettings("127.0.0.1:" + str(self.port), self.namespace, queue),
                self.settings.database,
            ).deliver_once()
        if not sent:
            raise RuntimeError("original_release_not_dispatched")
        for _ in range(150):
            row = self.state()
            if row["state"] == "running" and row["execution_step"] == "waiting_deployment":
                self.journal["release_run_id"] = row["workflow_run_id"]
                self.save()
                return
            await asyncio.sleep(0.2)
        raise RuntimeError("original_release_not_waiting")

    async def finish_release(self, fault_worker, image_id):
        client = await self.client()
        row = self.state()
        handle = client.get_workflow_handle(row["workflow_id"], run_id=row["workflow_run_id"])
        with ConnectionPool(self.settings.conninfo("endpoint_verifier")) as pool:
            delivered = await notify_completions(
                EndpointCatalog(pool), client, self.settings.database, self.namespace
            )
        for _ in range(180):
            row = self.state()
            if row["state"] == "succeeded":
                break
            await asyncio.sleep(0.2)
        if row["state"] != "succeeded":
            raise RuntimeError("release_result_not_committed")
        for _ in range(80):
            fault = json.loads(self.docker(["inspect", fault_worker], "release-fault-readback"))[0]
            if fault["State"]["Status"] == "exited":
                break
            await asyncio.sleep(0.1)
        if (
            fault["State"]["ExitCode"] != 47
            or (await handle.describe()).status != WorkflowExecutionStatus.RUNNING
        ):
            raise RuntimeError("release_crash_window_not_observed")
        write_private(self.directory / "release-fault-container.json", fault)
        started = time.monotonic()
        replacement, _ = self.start_release_worker(self.journal["release_queue"])
        result = await asyncio.wait_for(handle.result(), timeout=80)
        recovery = time.monotonic() - started
        history = await handle.fetch_history()
        await Replayer(workflows=[AwsServiceReleaseWorkflowV1]).replay_workflow(history)
        write_private(self.directory / "release-history.json", history.to_json())
        recovered = json.loads(self.docker(["inspect", replacement], "release-replacement-readback"))[0]
        write_private(self.directory / "release-replacement-container.json", recovered)
        if (
            result != row["result"]
            or delivered != 1
            or recovered["Image"] != fault["Image"]
            or recovered["Image"] != image_id
        ):
            raise RuntimeError("original_release_recovery_identity_mismatch")
        names = [
            e.activity_task_scheduled_event_attributes.activity_type.name
            for e in history.events
            if e.HasField("activity_task_scheduled_event_attributes")
        ]
        if any("runner" in n or "repository" in n for n in names):
            raise RuntimeError("release_history_contains_provisioning")
        return result, {
            "workflow_run_id": row["workflow_run_id"],
            "history_events": len(history.events),
            "history_replays": True,
            "worker_exit_code": 47,
            "same_worker_image": True,
            "replacement_launch_through_original_result_seconds": recovery,
            "scheduled_activities": names,
        }


def configure_publication(journal):
    inventory = publisher.api("actions/secrets?per_page=100")
    if inventory["total_count"] != len(inventory["secrets"]) or any(
        s["name"] in publisher.SECRETS for s in inventory["secrets"]
    ):
        raise RuntimeError("preserve_existing_publication_configuration")
    publisher.execute("service", journal["denied_service_id"], "create")
    publisher.execute("publisher", journal["service_id"], "create")
    role = aws(
        ["iam", "get-role", "--role-name", "idp-publish-" + journal["service_id"].replace("-", "")],
        name="aws-release-role-setup",
    )["Role"]
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    for name, value in zip(
        publisher.SECRETS,
        [role["Arn"], foundation["state_bucket_name"], "idp/services/" + journal["denied_service_id"]],
    ):
        result = subprocess.run(
            ["gh", "secret", "set", name, "--repo", publisher.REPO],
            input=value,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode:
            raise RuntimeError("publication_configuration_outcome_requires_reconciliation")
        journal["secrets"][name] = publisher.api("actions/secrets/" + name)["updated_at"]
        save(journal)


def publish_report(report, journal, path):
    directory = Path(journal["directory"])
    private = directory / (path.stem + "-full.json")
    write_private(private, report)
    selected_report = {
        **report,
        "private_full_report_sha256": hashlib.sha256(private.read_bytes()).hexdigest(),
        "public_selection": "Full catalog/results and infrastructure connection identities remain private. Public result omits endpoint; ownership is represented by its exact private snapshot hash.",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(selected_report, indent=2) + "\n")


def select_existing_catalog(base, database, *, expected=None):
    if not isinstance(database, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", database):
        raise RuntimeError("invalid_existing_catalog_name")
    settings = replace(base, database=database)
    configured = operator_catalog()
    if any(getattr(settings, key) != getattr(configured, key) for key in ("host", "port", "database")):
        raise RuntimeError("existing_catalog_must_match_operator_admission")
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        observed = catalog_identity(pool, settings)
    if expected is not None and observed != expected:
        raise RuntimeError("original_existing_catalog_identity_changed")
    return settings, observed


def retained_catalog_settings(base, journal, catalog_db=None):
    if "existing_catalog" in journal:
        if not isinstance(journal["existing_catalog"], dict):
            raise RuntimeError("original_existing_catalog_identity_missing")
        if catalog_db is not None and catalog_db != journal["database"]:
            raise RuntimeError("preserve_original_existing_catalog_selection")
        settings, _ = select_existing_catalog(base, journal["database"], expected=journal["existing_catalog"])
        return settings
    if catalog_db is not None:
        raise RuntimeError("cannot_rebind_original_fixture_catalog")
    return replace(base, database=journal["database"])


def prepare_create_catalog(base, settings, journal):
    if "existing_catalog" in journal:
        retained_catalog_settings(base, journal, settings.database)
        return
    with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
    journal["database_created"] = True
    save(journal)
    initialize(settings)
    seed_local(settings)


def check(action, *, catalog_db=None):
    guard(action)
    source, snapshot = preflight()
    resume = action == "resume-create"
    action = "create" if resume else action
    if action == "create" and not resume:
        inventory = publisher.api("actions/secrets?per_page=100")
        if inventory["total_count"] != len(inventory["secrets"]) or any(
            item["name"] in publisher.SECRETS for item in inventory["secrets"]
        ):
            raise RuntimeError("preserve_existing_publication_configuration")
        fixture = uuid4().hex[:12]
        directory = PRIVATE / ("aws-release-" + fixture)
        directory.mkdir(mode=0o700)
        base = Settings.load(ROOT)
        settings = replace(base, database="idp_aws_release_" + fixture)
        existing = None
        if catalog_db is not None:
            settings, existing = select_existing_catalog(base, catalog_db)
        journal = {
            "fixture": fixture,
            "directory": str(directory),
            "database": settings.database,
            "source_commit": source,
            "generation": 1,
            "runs": [],
            "secrets": {},
            "completed": False,
            "git_branch": "delivery-check-" + fixture,
            "create_source_commit": source,
            "create_verified": False,
            "release_attempted": False,
        }
        if existing is not None:
            journal["existing_catalog"] = existing
        save(journal)
    else:
        journal = json.loads(JOURNAL.read_text())
        directory = Path(journal["directory"])
        base = Settings.load(ROOT)
        settings = retained_catalog_settings(base, journal, catalog_db)
        if not resume and source == journal["create_source_commit"]:
            raise RuntimeError("release_requires_a_distinct_verified_source_revision")
        if not resume:
            journal.update(release_attempted=True, release_source_commit=source)
            save(journal)
    path = RECOVERY_REPORT if resume else (CREATE_REPORT if action == "create" else RELEASE_REPORT)
    report = {
        "classification": "Actual AWS "
        + action
        + " with selected EKS provisioning, authenticated hosted publication, pinned Git/Application and public endpoint evidence",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": journal["fixture"],
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": 5 if action == "create" else 12,
        "success": False,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "limits": [
            "Operator-launched integration uses an isolated local catalog/Temporal and retained AWS foundations; continuously isolated hosting is not established.",
            "Only the create provisions infrastructure. Release must reuse ownership and preserve the create result. Developer deletion is a separate pending action.",
            "The public sample uses HTTP without credentials. TLS, field admission, continuous credential rotation, restoration, actual billing, video and independent learner reproduction remain open.",
            "The actual service, route, identities, catalog and original workflow histories are retained for developer deletion. Shared final teardown still requires explicit approval; retained resources continue charging.",
        ],
    }

    def require(k, v):
        report["checks"][k] = bool(v)
        if not v:
            raise RuntimeError(k)

    try:
        if resume:
            session = Session(settings, journal)
            row = session.state()
            counters = session.query(
                "SELECT (SELECT count(*) FROM catalog.runner_selections) AS runners,(SELECT count(*) FROM catalog.build_requests) AS builds,(SELECT coalesce(sum(attempts),0) FROM catalog.outbox) AS attempts"
            )
            runtime = journal["completion_runtime"]
            server = json.loads(session.docker(["inspect", session.temporal], "resume-server-readback"))[0]
            if (
                row["state"] != "accepted"
                or row["workflow_run_id"] is not None
                or counters != {"runners": 0, "builds": 0, "attempts": 0}
                or runtime["containers"] != [session.temporal]
                or runtime["application_objects"]
                or not server["State"]["Running"]
                or server["Config"]["Labels"].get("Fixture") != journal["fixture"]
                or not any(
                    m["Destination"] == "/state" and m["Source"] == str(session.directory / "temporal")
                    for m in server["Mounts"]
                )
                or (PRIVATE / "requests" / session.op).exists()
            ):
                raise RuntimeError("original_unbound_checkpoint_changed")
            journal.setdefault("original_request_source_commit", journal["create_source_commit"])
            journal.update(source_commit=source, create_source_commit=source)
            save(journal)
            report["continuation"] = {
                "original_failed_report": CREATE_REPORT.name,
                "original_failed_report_sha256": hashlib.sha256(CREATE_REPORT.read_bytes()).hexdigest(),
                "original_accepted_request_and_temporal_store_retained": True,
                "workflow_previously_dispatched_or_reset": False,
                "original_request_source_commit": journal["original_request_source_commit"],
            }
            report["runner_workflow"] = session.start_runner()
            require(
                "original_create_runner_job_provisions_service", bool(report["runner_workflow"]["job_uid"])
            )
            configure_publication(journal)
        elif action == "create":
            prepare_create_catalog(base, settings, journal)
            with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
                accepted = Catalog(pool).create(
                    settings.issuer,
                    "a7912dd0-4c7d-4261-b61a-d31d737eb29d",
                    str(uuid4()),
                    {
                        "name": "release-" + journal["fixture"],
                        "team": "demo-team",
                        "template": "python-http",
                        "environment": "dev",
                    },
                )
            journal.update(
                service_id=str(accepted["service_id"]),
                operation_id=str(accepted["operation_id"]),
                create_operation_id=str(accepted["operation_id"]),
                denied_service_id=str(uuid4()),
            )
            save(journal)
            session = Session(settings, journal)
            report["runner_workflow"] = session.start()
            require(
                "original_create_runner_job_provisions_service", bool(report["runner_workflow"]["job_uid"])
            )
            configure_publication(journal)
        else:
            session = Session(settings, journal)
            before = session.ownership()
            prior = session.state()
            require(
                "physical_ownership_and_verified_create_still_match",
                before == json.loads((directory / "create-ownership.json").read_text())
                and prior["state"] == "succeeded"
                and prior["result"] == json.loads((directory / "create-result.json").read_text()),
            )
            with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
                accepted = Catalog(pool).change(
                    settings.issuer,
                    prior["subject"],
                    UUID(journal["service_id"]),
                    str(uuid4()),
                    "release",
                    1,
                    source,
                )
            require(
                "generation_two_request_initially_held",
                accepted["generation"] == 2 and accepted["dispatch_state"] == "held",
            )
            journal.update(operation_id=str(accepted["operation_id"]), generation=2, source_commit=source)
            save(journal)
            session = Session(settings, journal)
            activation = session.query("SELECT catalog.activate_release(%s) AS value", (session.op,))["value"]
            journal["release_queue"] = activation["task_queue"]
            save(journal)
            require(
                "activation_reuses_original_provisioning_and_route",
                activation["provisioning_operation_id"] == journal["create_operation_id"]
                and activation["endpoint"] == before["endpoint"]
                and activation["anchor_uid"] == before["application_uid"]
                and activation["branch"] == before["branch"],
            )
            fault_worker, image_id = session.start_release_worker(activation["task_queue"], True)
            asyncio.run(session.dispatch_release(activation["task_queue"]))
            require("original_release_run_bound_before_publication", bool(journal["release_run_id"]))
        timer = time.monotonic()
        publication_started_at = datetime.now(UTC).isoformat()
        deployment_snapshot, publication = session.publish()
        report["publication"] = publication
        require(
            "actual_hosted_build_admitted_and_git_published",
            bool(publication["run_id"]) and deployment_snapshot["publication"]["state"] == "published",
        )
        if action == "create":
            # Submit the durable Application before exposing its existing Service through the route.
            account = json.loads((PRIVATE / "context.json").read_text())["account_id"]
            session.submit(deployment_snapshot, account)
            wait_ready(session.sid, deployment_snapshot["publication"]["candidate_commit"])
            route, _ = session.route(deployment_snapshot)
            # Avoid selecting a second Application write for the already submitted create.
            started = time.monotonic()
            expected = {"service_id": session.sid, "generation": 1, "version": "build-" + source[:12]}
            pod = routing.wait_public(
                session.sid, route["target_group_arn"], routing.public_url(route["hostname"]), expected
            )
            require(
                "actual_create_public_endpoint_and_registry_digest_match",
                pod["status"]["containerStatuses"][0]["imageID"].endswith(
                    "@" + deployment_snapshot["image_digest"]
                ),
            )
            report["deployment"] = {
                "pod_uid": pod["metadata"]["uid"],
                "endpoint_response": expected,
                "public_wait_seconds": time.monotonic() - started,
            }
            observation_id = session.endpoint_proof()
            result, events = asyncio.run(session.finish_create())
            report["history_events"] = events
            require(
                "original_create_result_matches_actual_observation",
                result["deployment_observation_id"] == observation_id and result["generation"] == 1,
            )
            write_private(directory / "create-result.json", result)
            prior_row = session.query(
                "SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s", (session.op,)
            )["value"]
            write_private(directory / "create-operation.json", prior_row)
            ownership = session.ownership()
            write_private(directory / "create-ownership.json", ownership)
            runner = session.query(
                "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s",
                (session.op,),
            )["value"]
            write_private(directory / "create-runner.json", runner)
            journal["create_verified"] = True
            save(journal)
        else:
            route = json.loads((directory / "public-route.json").read_text())
            report["deployment"] = session.observe(deployment_snapshot, route)
            require(
                "actual_generation_two_endpoint_and_digest_match",
                report["deployment"]["endpoint_response"]["generation"] == 2,
            )
            observation_id = session.endpoint_proof(True)
            result, recovery = asyncio.run(session.finish_release(fault_worker, image_id))
            report["recovery"] = recovery
            require(
                "same_original_release_recovers_after_result_commit_exit",
                result["deployment_observation_id"] == observation_id
                and result["source_commit"] == source
                and recovery["same_worker_image"],
            )
            ownership = session.ownership()
            require("physical_repository_role_application_service_and_route_unchanged", ownership == before)
            require(
                "original_create_and_runner_rows_unchanged",
                session.query(
                    "SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s",
                    (journal["create_operation_id"],),
                )["value"]
                == json.loads((directory / "create-operation.json").read_text())
                and session.query(
                    "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s",
                    (journal["create_operation_id"],),
                )["value"]
                == json.loads((directory / "create-runner.json").read_text()),
            )
            require(
                "release_does_not_select_another_runner",
                session.query("SELECT count(*) AS n FROM catalog.runner_selections")["n"] == 1,
            )
            require(
                "new_source_build_and_git_revision_are_distinct",
                source != journal["create_source_commit"]
                and result["git_commit"]
                != json.loads((directory / "create-result.json").read_text())["git_commit"]
                and result["image_digest"]
                != json.loads((directory / "create-result.json").read_text())["image_digest"],
            )
            write_private(directory / "release-result.json", result)
            journal["release_verified"] = True
            save(journal)
        require(
            "existing_create_v1_workflow_definitions_unchanged",
            all(
                subprocess.check_output(
                    ["git", "show", "b654b8a4b8a0ccffba90baf53ffefd9f5f52c55d:" + n], cwd=ROOT
                )
                == (ROOT / n).read_bytes()
                for n in V1
            ),
        )
        report.update(
            service_id=session.sid,
            operation_id=session.op,
            create_operation_id=journal["create_operation_id"],
            workflow_run_id=session.state()["workflow_run_id"],
            generation=journal["generation"],
            result_summary={k: v for k, v in result.items() if k != "endpoint"},
            publication_started_at=publication_started_at,
            publication_through_result_seconds=time.monotonic() - timer,
            accepted_through_result_seconds=(
                session.state()["finished_at"] - session.state()["accepted_at"]
            ).total_seconds(),
            ownership_snapshot_sha256=hashlib.sha256(
                (directory / "create-ownership.json").read_bytes()
            ).hexdigest(),
            retained_for_developer_deletion=True,
        )
        report["success"] = len(report["checks"]) == report["expected_checks"] and all(
            report["checks"].values()
        )
    except Exception as error:
        write_private(directory / ("failure-" + path.stem + ".log"), traceback.format_exc())
        report.update(failure_type=type(error).__name__, reconciliation_required=True)
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        publish_report(report, journal, path)
    print(
        json.dumps(
            {
                "action": action,
                "fixture_id": journal["fixture"],
                "passing_checks": sum(report["checks"].values()),
                "total_checks": len(report["checks"]),
                "success": report["success"],
                "retained_for_developer_deletion": True,
            }
        )
    )
    return report["success"]


def show():
    report = json.loads(RELEASE_REPORT.read_text())
    previous = json.loads(create_report_path().read_text())
    summary = {
        k: report[k]
        for k in [
            "classification",
            "source_commit",
            "fixture_id",
            "service_id",
            "operation_id",
            "workflow_run_id",
            "started_at",
            "finished_at",
            "generation",
            "result_summary",
            "accepted_through_result_seconds",
            "publication_through_result_seconds",
            "retained_for_developer_deletion",
            "limits",
            "success",
            "failure_type",
        ]
        if k in report
    }
    summary["previous_create"] = {
        k: previous[k]
        for k in ["source_commit", "operation_id", "workflow_run_id", "success"]
        if k in previous
    }
    summary["recovery"] = report.get("recovery", {})
    summary["passing_checks"] = f"{sum(report['checks'].values())}/{report['expected_checks']}"
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["images", "create", "resume-create", "release", "show"])
    parser.add_argument(
        "--catalog-db", help="Use an initialized catalog shared with operator admission, without upgrades"
    )
    args = parser.parse_args()
    action = args.action
    if args.catalog_db is not None and action in {"images", "show"}:
        parser.error("--catalog-db is only valid for create, resume-create or release")
    if action == "images":
        images()
    elif action == "show":
        show()
    else:
        raise SystemExit(0 if check(action, catalog_db=args.catalog_db) else 1)
