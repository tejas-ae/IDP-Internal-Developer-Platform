"""Complete one actual AWS request, retaining shared infrastructure and original evidence."""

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
from uuid import uuid4

import application_observer_check as observer_fixture
import cloud_request
import cloud_worker_image
import psycopg
import publisher_check as publisher
import terraform_runner_image
from aws_delivery_fixture import run_check as deliver
from cloud_workflow_check import free_port
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client
from temporalio.worker import Replayer

from platform_core.admin import initialize, seed_local
from platform_core.application_delivery import (
    ApplicationApi,
    ApplicationCatalog,
    application_client,
    publish_application,
    publisher_role,
    select_manifest,
)
from platform_core.application_observer import observer_objects
from platform_core.build_admission import BuildCatalog, GithubReader
from platform_core.catalog import Catalog
from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_delivery import CONTROL, application, get, kube
from platform_core.cloud_foundation import committed
from platform_core.cloud_system_network import PREFIX
from platform_core.config import Settings
from platform_core.endpoint_verification import (
    ApplicationObserver,
    EndpointCatalog,
    notify_completions,
    verify_release,
)
from platform_core.git_delivery import DeliveryCatalog, GitStore, publish_desired
from platform_core.portal_requests import reserve
from platform_core.runner_image import selected_receipt
from platform_core.runner_kube import KubeRunner
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings, local_docker_network
from platform_dispatcher.main import Dispatcher
from platform_worker.cloud_workflow import AwsServiceRequestWorkflowV1

REPORT = ROOT / "evidence/continuous-delivery/aws-completion-check.json"


def inputs():
    result = publisher.source_inputs()
    for name in [
        "scripts/aws_completion_check.py",
        "scripts/cloud_request.py",
        "scripts/terraform_job_check.py",
        "scripts/cloud_runner_identity_check.py",
        "scripts/cloud_workflow_check.py",
        "scripts/cloud_worker_image.py",
        "scripts/application_observer_check.py",
        "scripts/terraform_runner_image.py",
        "deploy/cloud-worker/runtime-lock.json",
    ]:
        result[name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    return result


def wait_for(check, seconds=180):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.5)
    raise RuntimeError("aws_completion_boundary_not_observed")


def require_cli_flags(help_text, flags):
    supported = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*(?![\w-])", help_text))
    if set(flags) - supported:
        raise RuntimeError("pinned_temporal_cli_does_not_support_selected_flags")


def preflight(source):
    if publisher.api("git/ref/heads/main")["object"]["sha"] != source:
        raise RuntimeError("completion_source_must_be_published_main")
    runs = publisher.api(
        "actions/workflows/verify.yml/runs?head_sha=" + source + "&status=completed&per_page=100"
    )["workflow_runs"]
    if not any(
        r["head_sha"] == source
        and r["head_branch"] == "main"
        and r["path"] == ".github/workflows/verify.yml"
        and r["conclusion"] == "success"
        for r in runs
    ):
        raise RuntimeError("wait_for_exact_source_verification_before_completion")
    image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
    receipt = selected_receipt(ROOT, image)
    if (
        not receipt.get("image_pushed")
        or receipt.get("repository_removed")
        or receipt["input_checksums"] != terraform_runner_image.inputs()
    ):
        raise RuntimeError("refresh_trusted_runner_before_completion")
    lock = json.loads((ROOT / "deploy/cloud-worker/runtime-lock.json").read_text())
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            lock["temporal_image"],
            "server",
            "start-dev",
            "--help",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError("pinned_temporal_cli_help_unavailable")
    require_cli_flags(result.stdout, ["--headless", "--namespace", "--db-filename", "--ip"])


class CompletionSession:
    def __init__(self, settings, journal):
        self.settings, self.journal = settings, journal
        self.directory = Path(journal["directory"])
        self.sid, self.op = journal["service_id"], journal["operation_id"]
        self.namespace = "complete-" + journal["fixture"]
        self.queue = self.namespace
        self.temporal = "idp-temporal-" + journal["fixture"]
        self.worker = "idp-worker-" + self.namespace
        self.port = journal.get("completion_runtime", {}).get("port") or free_port()
        self.profile = None

    def save(self):
        write_private(publisher.JOURNAL, self.journal)

    def before_dispatch(self):
        """The dispatcher takes any delivery without an owner, so requests from the portal get theirs first."""
        with ConnectionPool(self.settings.conninfo("owner"), min_size=1, max_size=1) as pool:
            reserve(pool)

    def query(self, statement, args=()):
        with psycopg.connect(self.settings.conninfo("owner"), row_factory=dict_row) as c:
            return c.execute(statement, args).fetchone()

    def state(self):
        return self.query(
            "SELECT o.*,s.observed_health FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id WHERE o.id=%s",
            (self.op,),
        )

    def docker(self, args, name):
        return run(["docker", *args], name="aws-completion-" + name)

    async def client(self):
        return await Client.connect("127.0.0.1:" + str(self.port), namespace=self.namespace)

    def start(self):
        image = json.loads((PRIVATE / "cloud-worker-image.json").read_text())
        if image["input_checksums"] != cloud_worker_image.inputs():
            raise RuntimeError("rebuild_compatible_cloud_worker_first")
        history = self.directory / "temporal"
        history.mkdir(mode=0o700)
        self.journal["completion_runtime"] = {
            "namespace": self.namespace,
            "queue": self.queue,
            "port": self.port,
            "containers": [self.temporal],
            "application_objects": [],
            "stopped": False,
        }
        self.save()
        lock = json.loads((ROOT / "deploy/cloud-worker/runtime-lock.json").read_text())
        self.docker(
            [
                "run",
                "-d",
                "--name",
                self.temporal,
                "--network",
                local_docker_network(),
                "--label",
                "Fixture=" + self.journal["fixture"],
                "--user",
                str(os.getuid()) + ":" + str(os.getgid()),
                "-e",
                "HOME=/tmp",
                "-e",
                "USER=idp-check",
                "-p",
                "127.0.0.1:" + str(self.port) + ":7233",
                "--mount",
                "type=bind,source=" + str(history) + ",target=/state",
                lock["temporal_image"],
                "server",
                "start-dev",
                "--ip",
                "0.0.0.0",
                "--namespace",
                self.namespace,
                "--db-filename",
                "/state/history.sqlite",
                "--headless",
            ],
            "temporal-start",
        )

        async def ready():
            for _ in range(60):
                try:
                    await self.client()
                    return
                except Exception:
                    await asyncio.sleep(0.5)
            raise RuntimeError("completion_temporal_not_ready")

        asyncio.run(ready())
        return self.start_runner()

    def start_runner(self):
        image = json.loads((PRIVATE / "cloud-worker-image.json").read_text())
        if image["input_checksums"] != cloud_worker_image.inputs():
            raise RuntimeError("rebuild_compatible_cloud_worker_first")
        request = cloud_request.prepare(self.settings, self.op, self.namespace, self.queue)
        self.journal["completion_runtime"]["request_directory"] = request["directory"]
        self.save()
        args = [
            "run",
            "-d",
            "--name",
            self.worker,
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
            + str(Path(request["material_directory"]) / "runner.json")
            + ",target=/run/idp/runner.json,readonly",
            "--mount",
            "type=bind,source="
            + str(ROOT / ".local/secrets/catalog-cloud-worker-password")
            + ",target=/app/.local/secrets/catalog-cloud-worker-password,readonly",
        ]
        for key, value in {
            "CATALOG_HOST": "postgres",
            "CATALOG_PORT": "5432",
            "CATALOG_DB": self.settings.database,
            "CLOUD_TEMPORAL_ADDRESS": self.temporal + ":7233",
            "CLOUD_TEMPORAL_NAMESPACE": self.namespace,
            "CLOUD_TASK_QUEUE": self.queue,
        }.items():
            args += ["-e", key + "=" + value]
        self.journal["completion_runtime"]["containers"].append(self.worker)
        self.save()
        self.docker(args + [image["image_id"]], "worker-start")
        self.before_dispatch()

        async def dispatch():
            client = await self.client()
            with ConnectionPool(self.settings.conninfo("dispatcher")) as pool:
                sent = await Dispatcher(
                    WorkflowCatalog(pool),
                    client,
                    WorkflowSettings(
                        address="127.0.0.1:" + str(self.port), namespace=self.namespace, task_queue=self.queue
                    ),
                    self.settings.database,
                ).deliver_once()
                if not sent:
                    raise RuntimeError("completion_outbox_not_delivered")

        asyncio.run(dispatch())
        wait_for(
            lambda: (
                (
                    self.query(
                        "SELECT state FROM catalog.runner_selections WHERE operation_id=%s", (self.op,)
                    )
                    or {}
                ).get("state")
                == "provisioned"
            )
        )
        row = self.state()
        if row["state"] != "running" or row["observed_health"] != "unknown" or not row["workflow_run_id"]:
            raise RuntimeError("completion_workflow_not_waiting")
        api = KubeRunner(PREFIX, request["namespace"], self.directory)
        actual = api.get("job", request["job"]["metadata"]["name"])
        recorded = self.query(
            "SELECT job_uid FROM catalog.runner_selections WHERE operation_id=%s", (self.op,)
        )
        if actual["metadata"]["uid"] != recorded["job_uid"]:
            raise RuntimeError("completion_selected_job_identity_mismatch")
        return {
            "workflow_run_id": row["workflow_run_id"],
            "job_uid": recorded["job_uid"],
            "worker_source_commit": image["source_commit"],
            "worker_image_id": image["image_id"],
            "health_before_deployment": row["observed_health"],
        }

    def create(self, value):
        value["metadata"].setdefault("labels", {})["idp.local/observer-fixture"] = self.journal["fixture"]
        entry = {"kind": value["kind"], "name": value["metadata"]["name"]}
        if get(entry["kind"], entry["name"], CONTROL) is not None:
            raise RuntimeError("completion_application_object_name_collision")
        self.journal["completion_runtime"]["application_objects"].append(entry)
        self.save()
        actual = json.loads(
            kube(["create", "-f", "-", "-o", "json"], value=value, name="completion-create").stdout
        )
        entry["uid"] = actual["metadata"]["uid"]
        self.save()
        return actual

    def submit_application(self, snapshot, account):
        anchor = application(snapshot, account)
        anchor["spec"].pop("syncPolicy")
        anchor["metadata"]["annotations"] = {"argocd.argoproj.io/skip-reconcile": "true"}
        actual = self.create(anchor)
        writer = "idp-app-" + self.journal["fixture"]
        self.create(
            {
                "apiVersion": "v1",
                "kind": "ServiceAccount",
                "metadata": {"name": writer, "namespace": CONTROL},
                "automountServiceAccountToken": False,
            }
        )
        for value in publisher_role(self.sid, writer):
            self.create(value)
        observer = "idp-observe-" + self.journal["fixture"]
        for value in observer_objects(self.sid, observer):
            self.create(value)
        profiles = self.directory / "application-profiles"
        profiles.mkdir(mode=0o700)
        writer_profile, _ = observer_fixture.profile(profiles, writer, 1)
        self.profile, _ = observer_fixture.profile(profiles, observer, 2)
        uid, manifest = select_manifest(snapshot, account, actual)
        with psycopg.connect(self.settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.select_application(%s,%s,%s::jsonb)", (self.op, uid, json.dumps(manifest))
            )
        with ConnectionPool(self.settings.conninfo("app_publisher"), min_size=1, max_size=1) as pool:
            with application_client(writer_profile) as client:
                applied = publish_application(
                    ApplicationCatalog(pool), self.op, ApplicationApi(client, self.sid)
                )
        if applied["state"] != "applied":
            raise RuntimeError("completion_application_write_requires_reconciliation")
        self.journal["completion_runtime"]["application_write_id"] = str(applied["id"])
        self.save()

    def complete(self, route, url):
        row = self.state()
        if row["state"] != "running" or row["observed_health"] != "unknown":
            raise RuntimeError("completion_requires_waiting_original_operation")
        write_id = self.journal["completion_runtime"]["application_write_id"]
        with psycopg.connect(self.settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.select_endpoint_verification(%s,%s,'aws_http',%s)",
                (self.op, write_id, url + "/health/ready"),
            )
        start = time.monotonic()
        started_at = datetime.now(UTC).isoformat()
        with ConnectionPool(self.settings.conninfo("endpoint_verifier"), min_size=1, max_size=1) as pool:
            catalog = EndpointCatalog(pool)
            with application_client(self.profile) as client:
                admitted = verify_release(catalog, self.op, ApplicationObserver(client, self.sid))

            async def finish():
                client = await self.client()
                delivered = await notify_completions(catalog, client, self.settings.database, self.namespace)
                handle = client.get_workflow_handle(row["workflow_id"], run_id=row["workflow_run_id"])
                result = await asyncio.wait_for(handle.result(), timeout=40)
                history = await handle.fetch_history()
                write_private(self.directory / "completed-history.json", history.to_json())
                await Replayer(workflows=[AwsServiceRequestWorkflowV1]).replay_workflow(history)
                return delivered, result, len(history.events)

            delivered, result, count = asyncio.run(finish())
        current = self.state()
        if (
            current["state"] != "succeeded"
            or current["result"] != result
            or current["workflow_run_id"] != row["workflow_run_id"]
            or result.get("application_write_id") != write_id
            or result.get("deployment_observation_id") != str(admitted["id"])
            or delivered != 1
        ):
            raise RuntimeError("completion_result_identity_mismatch")
        observation = self.query(
            "SELECT count(*) AS n FROM catalog.endpoint_observations WHERE operation_id=%s", (self.op,)
        )
        if observation["n"] != 1:
            raise RuntimeError("completion_requires_one_recorded_observation")
        output = {
            "success": True,
            "workflow_run_id": row["workflow_run_id"],
            "result": result,
            "application_write_id": write_id,
            "admitted_observation_id": str(admitted["id"]),
            "delivered_notifications": delivered,
            "history_events": count,
            "original_v1_history_replays": True,
            "proof_started_at": started_at,
            "workflow_result_read_at": datetime.now(UTC).isoformat(),
            "proof_start_to_workflow_result_seconds": time.monotonic() - start,
            "accepted_to_result_seconds": (current["finished_at"] - current["accepted_at"]).total_seconds(),
        }
        self.journal["completion_runtime"]["result"] = output
        self.save()
        write_private(self.directory / "workflow-completion.json", output)
        return output

    def cleanup(self):
        runtime = self.journal["completion_runtime"]
        if not runtime.get("result", {}).get("success"):
            raise RuntimeError("preserve_original_completion_runtime_for_reconciliation")
        for name in reversed(runtime["containers"]):
            actual = json.loads(self.docker(["inspect", name], "container-owner"))[0]
            if actual["Config"]["Labels"].get("Fixture") != self.journal["fixture"]:
                raise RuntimeError("completion_container_owner_changed")
            self.docker(["rm", "-f", name], "container-remove")
        for entry in reversed(runtime["application_objects"]):
            actual = get(entry["kind"], entry["name"], CONTROL)
            if actual is None:
                continue
            if (
                actual["metadata"]["uid"] != entry.get("uid")
                or actual["metadata"].get("labels", {}).get("idp.local/observer-fixture")
                != self.journal["fixture"]
            ):
                raise RuntimeError("completion_application_identity_changed")
            kube(
                ["delete", "--raw", observer_fixture.PATHS[entry["kind"]] + entry["name"], "-f", "-"],
                value={"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": {"uid": entry["uid"]}},
                name="completion-identity-delete",
            )
        request_path = Path(runtime["request_directory"]) / "operator.json"
        request = json.loads(request_path.read_text())
        api = KubeRunner(PREFIX, request["namespace"], self.directory)
        actual = api.get("namespace", request["namespace"])
        if actual["metadata"]["uid"] != request["namespace_uid"]:
            raise RuntimeError("completion_runner_namespace_changed")
        kube(
            ["delete", "--raw", "/api/v1/namespaces/" + request["namespace"], "-f", "-"],
            name="runner-namespace-delete",
            value={
                "apiVersion": "v1",
                "kind": "DeleteOptions",
                "preconditions": {"uid": request["namespace_uid"]},
            },
        )
        wait_for(lambda: api.get("namespace", request["namespace"]) is None)
        for item in reversed(request["admission_objects"]):
            value = api.get(item["kind"], item["metadata"]["name"])
            if value["metadata"].get("labels", {}).get("fixture") != request["fixture"]:
                raise RuntimeError("completion_runner_admission_owner_changed")
            resource = (
                "validatingadmissionpolicies"
                if item["kind"] == "ValidatingAdmissionPolicy"
                else "validatingadmissionpolicybindings"
            )
            kube(
                [
                    "delete",
                    "--raw",
                    "/apis/admissionregistration.k8s.io/v1/" + resource + "/" + item["metadata"]["name"],
                    "-f",
                    "-",
                ],
                name="runner-admission-delete",
                value={
                    "apiVersion": "v1",
                    "kind": "DeleteOptions",
                    "preconditions": {"uid": value["metadata"]["uid"]},
                },
            )
        removed = publisher.execute("identity", self.sid, "delete")
        if removed["after_state"]["tracked_resource_count"] != 0:
            raise RuntimeError("completion_runner_identity_not_removed")
        request["runtime_stopped"] = True
        write_private(request_path, request)
        runtime["stopped"] = True
        self.save()


def check():
    if REPORT.exists():
        raise RuntimeError("preserve_original_aws_completion_report")
    if publisher.JOURNAL.exists() and not json.loads(publisher.JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_publisher_fixture_first")
    snapshot = inputs()
    source = committed(snapshot)
    preflight(source)
    inventory = publisher.api("actions/secrets?per_page=100")
    if inventory["total_count"] != len(inventory["secrets"]) or any(
        x["name"] in publisher.SECRETS for x in inventory["secrets"]
    ):
        raise RuntimeError("existing_publication_secrets_require_separate_configuration")
    fixture = uuid4().hex[:12]
    directory = PRIVATE / ("completion-" + fixture)
    directory.mkdir(mode=0o700)
    base = Settings.load(ROOT)
    settings = replace(base, database="idp_complete_check_" + fixture)
    journal = {
        "fixture": fixture,
        "directory": str(directory),
        "database": settings.database,
        "source_commit": source,
        "runs": [],
        "secrets": {},
        "completed": False,
    }
    write_private(publisher.JOURNAL, journal)
    report = {
        "classification": "Actual selected EKS runner, hosted build, pinned AWS GitOps/public endpoint and original Temporal workflow completion",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "success": False,
        "limits": [
            "Operator-launched integration using an isolated local catalog/Temporal and retained AWS foundations; continuously isolated hosting is not established.",
            "Actual create completion is proved before disposable route withdrawal. Later target withdrawal and fixture cleanup do not implement developer release or deletion.",
            "Public sample HTTP carries no credentials; TLS, writer field admission, continuous rotation, restore, actual billing and independent learner reproduction remain open.",
            "Only this disposable fixture is removed. Shared local/AWS services and private histories/state backups remain retained; final shared teardown requires explicit owner approval.",
        ],
    }

    def require(name, condition):
        publisher.require(report, name, condition)

    try:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
        initialize(settings)
        seed_local(settings)
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).create(
                settings.issuer,
                "a7912dd0-4c7d-4261-b61a-d31d737eb29d",
                str(uuid4()),
                {
                    "name": "complete-" + fixture,
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        sid, op, peer = str(accepted["service_id"]), str(accepted["operation_id"]), str(uuid4())
        journal.update(service_id=sid, operation_id=op, denied_service_id=peer)
        write_private(publisher.JOURNAL, journal)
        report.update(service_id=sid, operation_id=op)
        session = CompletionSession(settings, journal)
        report["runner_workflow"] = session.start()
        require(
            "original_cloud_workflow_provisions_exact_selected_job",
            bool(report["runner_workflow"]["job_uid"]),
        )
        publisher.execute("service", peer, "create")
        publisher.execute("publisher", sid, "create")
        role = aws(
            ["iam", "get-role", "--role-name", "idp-publish-" + sid.replace("-", "")],
            name="completion-publisher-role",
        )["Role"]
        trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.select_build_request(%s,%s,%s,%s,clock_timestamp()+interval '20 minutes')",
                (op, source, trust["repository_id"], hashlib.sha256(role["RoleId"].encode()).hexdigest()),
            )
        foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
        for name, value in zip(
            publisher.SECRETS, [role["Arn"], foundation["state_bucket_name"], "idp/services/" + peer]
        ):
            result = subprocess.run(
                ["gh", "secret", "set", name], input=value, capture_output=True, text=True, timeout=60
            )
            if result.returncode:
                raise RuntimeError("completion_publication_secret_setup_failed")
            journal["secrets"][name] = publisher.api("actions/secrets/" + name)["updated_at"]
            write_private(publisher.JOURNAL, journal)

        def bind(run_id):
            with psycopg.connect(settings.conninfo("owner")) as c:
                c.execute("SELECT catalog.bind_build_run(%s,%s,'1')", (op, str(run_id)))

        publication = publisher.dispatch(journal, "main", "publish", on_ack=bind)
        receipt, archive = publisher.artifact(publication, directory)
        require(
            "actual_hosted_publication_succeeds",
            publication["conclusion"] == "success" and receipt["success"],
        )
        journal.update(image_digest=receipt["image_digest"], image_tag=receipt["image_tag"])
        write_private(publisher.JOURNAL, journal)
        report["publication_run"] = {
            "run_id": publication["id"],
            "url": publication["html_url"],
            "archive": archive,
        }
        with ConnectionPool(settings.conninfo("build_verifier"), min_size=1, max_size=1) as pool:
            admitted, proof = BuildCatalog(pool).verify_and_admit(
                op, GithubReader(trust["repository"]), trust
            )
        report["admitted_build_proof"] = proof
        require("actual_build_identity_and_digest_admitted", bool(admitted))
        branch = "delivery-check-" + fixture
        journal.update(git_branch=branch, git_creation_pending=True)
        write_private(publisher.JOURNAL, journal)
        publisher.api("git/refs", "POST", {"ref": "refs/heads/" + branch, "sha": source})
        journal.pop("git_creation_pending")
        journal.update(git_branch_created=True, git_writer_unresolved=True)
        write_private(publisher.JOURNAL, journal)
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute("SELECT catalog.select_git_target(%s,%s)", (op, branch))
        identity = {
            k: subprocess.check_output(["git", "config", "--get", "user." + k], cwd=ROOT, text=True).strip()
            for k in ["name", "email"]
        }
        with ConnectionPool(settings.conninfo("git_publisher"), min_size=1, max_size=1) as pool:
            published = publish_desired(
                DeliveryCatalog(pool), op, GitStore(ROOT / ".local/git-delivery" / op, branch), identity
            )
        journal.update(git_candidate=published["candidate_commit"], git_writer_unresolved=False)
        write_private(publisher.JOURNAL, journal)
        require("actual_pinned_git_publication_recorded", published["state"] == "published")
        report["aws_delivery"] = deliver(
            settings,
            journal,
            publisher.JOURNAL,
            public=True,
            submit_application=session.submit_application,
            on_public_ready=session.complete,
        )
        require("actual_aws_application_and_public_fault_checks", report["aws_delivery"]["success"])
        report["workflow_completion"] = journal["completion_runtime"]["result"]
        require(
            "original_workflow_completes_with_actual_release_proof", report["workflow_completion"]["success"]
        )
        require(
            "terminal_result_remains_historical_after_route_withdrawal",
            session.state()["result"] == report["workflow_completion"]["result"],
        )
        report["cleanup"] = publisher.cleanup(journal, before_catalog_remove=session.cleanup)
        require(
            "owned_runner_runtime_and_scoped_identities_removed", journal["completion_runtime"]["stopped"]
        )
        request_path = Path(journal["completion_runtime"]["request_directory"]) / "operator.json"
        request = json.loads(request_path.read_text())
        request["completed"] = True
        write_private(request_path, request)
        require(
            "owned_registry_publisher_git_and_catalog_removed", report["cleanup"]["isolated_catalog_removed"]
        )
        report["success"] = all(report["checks"].values()) and len(report["checks"]) == 9
    except Exception as error:
        write_private(directory / "failure.log", traceback.format_exc())
        report["failure_type"] = type(error).__name__
        report["failure_step"] = (
            str(error) if isinstance(error, RuntimeError) else "aws_completion_step_failed"
        )
        report["reconciliation_required"] = True
    finally:
        if journal.get("completion_runtime", {}).get("result"):
            report["workflow_completion"] = journal["completion_runtime"]["result"]
        report["finished_at"] = datetime.now(UTC).isoformat()
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show"])
    args = parser.parse_args()
    result = check() if args.command == "check" else json.loads(REPORT.read_text())
    if args.command == "show":
        result = {
            k: result[k]
            for k in [
                "classification",
                "source_commit",
                "fixture_id",
                "service_id",
                "operation_id",
                "started_at",
                "finished_at",
                "checks",
                "workflow_completion",
                "limits",
                "success",
            ]
            if k in result
        }
    print(json.dumps({k: v for k, v in result.items() if k != "input_checksums"}, indent=2))
    raise SystemExit(0 if result["success"] else 1)
