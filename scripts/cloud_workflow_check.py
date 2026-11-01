"""Trace a real catalog request through Temporal, a scoped container and one EKS Job."""

import argparse
import asyncio
import hashlib
import json
import os
import socket
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import cloud_request
import cloud_worker_image
import psycopg
import terraform_job_check as jobs
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client, WorkflowHistory
from temporalio.worker import Replayer

from platform_core.admin import initialize, seed_local
from platform_core.catalog import Catalog
from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_foundation import committed, state_snapshot
from platform_core.cloud_system_network import PREFIX
from platform_core.config import Settings
from platform_core.operator_terraform import apply, plan
from platform_core.runner_kube import KubeRunner, ensure_admission_ready
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings, local_docker_network
from platform_dispatcher.main import Dispatcher
from platform_worker.cloud_workflow import AwsServiceRequestWorkflowV1
from platform_worker.workflows import ServiceRequestWorkflowV1

REPORT = ROOT / "evidence/aws-foundations/cloud-workflow-check.json"
JOURNAL = PRIVATE / "cloud-workflow-fixture.json"


def sources():
    folders = ["src", "migrations"]
    files = [p for folder in folders for p in (ROOT / folder).rglob("*.py")]
    files += [
        ROOT / name
        for name in [
            "scripts/cloud_workflow_check.py",
            "scripts/cloud_request.py",
            "scripts/terraform_job_check.py",
            "scripts/operator_terraform.py",
            "scripts/cloud_worker_image.py",
            "deploy/cloud-worker/runtime-lock.json",
        ]
    ]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def eventually(check, seconds=90):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        await asyncio.sleep(0.5)
    raise RuntimeError("cloud_verification_boundary_not_observed")


def require(report, name, condition):
    report["checks"][name] = bool(condition)
    if not condition:
        raise RuntimeError("unproven_" + name)


async def check():
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_cloud_workflow_fixture_first")
    snapshot = sources()
    revision = committed(snapshot)
    worker_image = json.loads((PRIVATE / "cloud-worker-image.json").read_text())
    if worker_image["input_checksums"] != cloud_worker_image.inputs():
        raise RuntimeError("worker_image_source_changed")
    fixture = uuid4().hex[:12]
    directory = PRIVATE / ("workflow-" + fixture)
    directory.mkdir(mode=0o700)
    base = Settings.load(ROOT)
    settings = replace(base, database="idp_cloud_check_" + fixture)
    temporal_name = "idp-temporal-" + fixture
    ns = "idp-cloud-" + fixture
    queue = "cloud-" + fixture
    port, ui_port = free_port(), free_port()
    history = directory / "temporal"
    history.mkdir(mode=0o700)
    journal = {
        "fixture": fixture,
        "database": settings.database,
        "directory": str(directory),
        "temporal_container": temporal_name,
        "namespace": ns,
        "port": port,
        "ui_port": ui_port,
        "workers": [],
        "completed": False,
    }
    write_private(JOURNAL, journal)
    report = {
        "classification": "Real catalog/Temporal/scoped worker/EKS repository integration with worker interruption",
        "source_commit": revision,
        "input_checksums": snapshot,
        "worker_source_commit": worker_image["source_commit"],
        "worker_image_id": worker_image["image_id"],
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "limits": [
            "Catalog request is created through the API database role; browser/device login is covered by the separate catalog checks.",
            "Repository provisioning leaves the application running/waiting_deployment with health unknown; endpoint and release are not established.",
            "The worker process is killed after Job creation; the remote Terraform writer is not deliberately killed.",
            "Development Temporal is isolated locally; remote authenticated hosting and broader capacity remain separate work.",
            "Empty service/operator state histories and private execution histories are retained for final owned teardown.",
        ],
    }

    def query(statement, args=()):
        with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
            return c.execute(statement, args).fetchone()

    def docker(args, label):
        return run(["docker", *args], name="cloud-workflow-" + label)

    def start_worker(index, pause=False):
        name = "idp-cloud-worker-" + fixture + "-" + str(index)
        args = [
            "run",
            "-d",
            "--name",
            name,
            "--network",
            local_docker_network(),
            "--label",
            "Fixture=" + fixture,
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
            "CATALOG_DB": settings.database,
            "CLOUD_TEMPORAL_ADDRESS": temporal_name + ":7233",
            "CLOUD_TEMPORAL_NAMESPACE": ns,
            "CLOUD_TASK_QUEUE": queue,
            "CLOUD_CHECK_PAUSE_AFTER_CREATE": "1" if pause else "0",
        }.items():
            args += ["-e", key + "=" + value]
        docker(args + [worker_image["image_id"]], "worker-start-" + str(index))
        journal["workers"].append(name)
        write_private(JOURNAL, journal)
        return name

    try:
        lock = json.loads((ROOT / "deploy/cloud-worker/runtime-lock.json").read_text())
        docker(
            [
                "run",
                "-d",
                "--name",
                temporal_name,
                "--network",
                local_docker_network(),
                "--label",
                "Fixture=" + fixture,
                "-e",
                "USER=idp-check",
                "-e",
                "HOME=/tmp",
                "--user",
                str(os.getuid()) + ":" + str(os.getgid()),
                "-p",
                f"127.0.0.1:{port}:7233",
                "-p",
                f"127.0.0.1:{ui_port}:8233",
                "--mount",
                "type=bind,source=" + str(history) + ",target=/state",
                lock["temporal_image"],
                "server",
                "start-dev",
                "--ip",
                "0.0.0.0",
                "--ui-ip",
                "0.0.0.0",
                "--namespace",
                ns,
                "--db-filename",
                "/state/history.sqlite",
                "--ui-disable-news-fetch",
            ],
            "temporal-start",
        )
        client = None
        for _ in range(50):
            try:
                client = await Client.connect(f"127.0.0.1:{port}", namespace=ns)
                break
            except Exception:
                await asyncio.sleep(0.5)
        if client is None:
            raise RuntimeError("isolated_temporal_not_ready")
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
                    "name": "cloud-" + fixture,
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        op = str(accepted["operation_id"])
        sid = str(accepted["service_id"])
        journal.update(operation_id=op, service_id=sid)
        write_private(JOURNAL, journal)
        report.update(operation_id=op, service_id=sid)
        request = cloud_request.prepare(settings, op, ns, queue)
        report["runner_image_digest"] = json.loads((PRIVATE / "terraform-runner-image.json").read_text())[
            "image_digest"
        ]
        require(
            report,
            "operator_selected_current_catalog_request",
            request["operation_id"] == op and request["service_id"] == sid,
        )
        first = start_worker(1, True)
        with ConnectionPool(settings.conninfo("dispatcher")) as pool:
            dispatcher = Dispatcher(
                WorkflowCatalog(pool),
                client,
                WorkflowSettings(address=f"127.0.0.1:{port}", namespace=ns, task_queue=queue),
                settings.database,
            )
            require(report, "committed_outbox_delivered", await dispatcher.deliver_once())

        def boundary():
            logs = docker(["logs", first], "worker-first-log")
            return '"boundary": "job_created_before_catalog_uid"' in logs

        await eventually(boundary, 120)
        api = KubeRunner(PREFIX, request["namespace"], Path(request["directory"]))
        original = api.get("job", request["job"]["metadata"]["name"])
        original_uid = original["metadata"]["uid"]
        pending = query("SELECT state,job_uid FROM catalog.runner_selections WHERE operation_id=%s", (op,))
        require(
            report,
            "attempt_committed_before_catalog_uid",
            pending["state"] == "submission_pending" and pending["job_uid"] is None,
        )
        stopped = datetime.now(UTC)
        docker(["kill", "--signal", "KILL", first], "worker-kill")
        require(
            report,
            "remote_job_survives_worker_kill",
            api.get("job", request["job"]["metadata"]["name"])["metadata"]["uid"] == original_uid,
        )
        second = start_worker(2)
        await eventually(
            lambda: (
                query("SELECT state FROM catalog.runner_selections WHERE operation_id=%s", (op,))["state"]
                == "provisioned"
            ),
            120,
        )
        completed = query(
            "SELECT r.job_uid,r.observed_at,o.state,o.execution_step,s.observed_health,o.accepted_at,o.workflow_id,o.workflow_run_id FROM catalog.runner_selections r JOIN catalog.operations o ON o.id=r.operation_id JOIN catalog.services s ON s.id=r.service_id WHERE o.id=%s",
            (op,),
        )
        require(report, "restarted_worker_adopts_original_job_uid", completed["job_uid"] == original_uid)
        actual_jobs = json.loads(
            api.call(
                ["get", "jobs", "-n", request["namespace"], "-o", "json"], "single-runner-inventory"
            ).stdout
        )["items"]
        require(
            report,
            "exactly_one_create_job",
            len(actual_jobs) == 1 and actual_jobs[0]["metadata"]["uid"] == original_uid,
        )
        require(
            report,
            "application_not_reported_healthy_or_complete",
            completed["state"] == "running"
            and completed["execution_step"] == "waiting_deployment"
            and completed["observed_health"] == "unknown",
        )
        result = jobs.result_for(api, request["job"])
        require(
            report,
            "trusted_runner_applied_catalog_bound_plan",
            result["success"]
            and result["service_id"] == sid
            and result["operation_id"] == op
            and result["generation"] == 1,
        )
        repo = aws(
            ["ecr", "describe-repositories", "--repository-names", request["repository"]],
            name="cloud-request-repository",
        )["repositories"][0]
        require(report, "actual_service_repository_exists", repo["repositoryName"] == "idp/services/" + sid)
        probe = "import json,os,shutil;from pathlib import Path;from platform_core.cloud_runner import RunnerApi;a=RunnerApi();print(json.dumps({'nonroot':os.getuid()!=0,'no_aws_cli':shutil.which('aws') is None,'no_operator_module':not Path('/app/src/platform_core/operator_terraform.py').exists(),'no_aws_files':not Path('/root/.aws').exists(),'secrets_denied':a.client.get('/api/v1/namespaces/'+a.namespace+'/secrets').status_code==403,'other_namespace_denied':a.client.get('/apis/batch/v1/namespaces/kube-system/jobs').status_code==403}))"
        isolation = json.loads(docker(["exec", second, "python", "-c", probe], "worker-isolation"))
        report["worker_isolation"] = isolation
        require(report, "worker_uses_scoped_credentials_without_operator_files", all(isolation.values()))
        handle = client.get_workflow_handle(completed["workflow_id"], run_id=completed["workflow_run_id"])
        cloud_history = await handle.fetch_history()
        write_private(directory / "cloud-history.json", cloud_history.to_json())
        await Replayer(workflows=[AwsServiceRequestWorkflowV1]).replay_workflow(cloud_history)
        require(report, "cloud_workflow_history_replays", True)
        old = next((ROOT / ".local").glob("idp_workflow_check_*/completed-history.json"))
        old_history = WorkflowHistory.from_json("recorded-local-check", old.read_text())
        await Replayer(workflows=[ServiceRequestWorkflowV1]).replay_workflow(old_history)
        require(report, "existing_local_v1_history_replays", True)
        report["measurements"] = {
            "accepted_to_repository_recorded_seconds": (
                completed["observed_at"] - completed["accepted_at"]
            ).total_seconds(),
            "worker_kill_to_repository_recorded_seconds": (
                completed["observed_at"] - stopped
            ).total_seconds(),
            "terraform_create_seconds": result["terraform_seconds"],
            "manual_effort_minutes": None,
            "manual_baseline_available": False,
            "application_deployment_seconds": None,
        }
        docker(["stop", "-t", "3", second], "worker-stop")
        await handle.terminate(reason="Owned verification fixture cleanup after repository checkpoint")
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "UPDATE catalog.operations SET state='cancelled',execution_step='complete',finished_at=clock_timestamp(),result='{\"error_code\":\"VERIFICATION_FIXTURE_REMOVED\"}'::jsonb WHERE id=%s",
                (op,),
            )
            c.execute("UPDATE catalog.services SET desired_state='absent' WHERE id=%s", (sid,))
        selected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
        image = json.loads((PRIVATE / "terraform-runner-image.json").read_text())
        approval, raw, backend = jobs.make_plan(request, selected, image, mode="delete", generation=2)
        deleting, objects = jobs.select_operation(api, approval, raw, image, request["fixture"])
        ensure_admission_ready(api, deleting)
        submitted = api.submit(deleting)
        require(
            report,
            "operator_cleanup_job_completes",
            api.observe(deleting, uid=submitted["uid"], seconds=180)["status"] == "complete",
        )
        require(report, "actual_repository_removed", jobs.repository_absent(request["repository"]))
        recovery = ROOT.parent / ".private-recovery/workflows" / fixture
        recovery.mkdir(parents=True, mode=0o700)
        final_state = state_snapshot(backend, recovery, "service-final")
        report["final_service_state"] = final_state
        require(
            report,
            "empty_service_state_backed_up",
            final_state["backup_verified"] and final_state["tracked_resource_count"] == 0,
        )
        owned = api.get("namespace", request["namespace"])
        if owned["metadata"]["uid"] != request["namespace_uid"]:
            raise RuntimeError("cleanup_namespace_owner_changed")
        api.call(
            ["delete", "namespace", request["namespace"], "--wait=true", "--timeout=60s"],
            "request-namespace-delete",
        )
        for item in reversed(objects):
            current = api.get(item["kind"], item["metadata"]["name"])
            if current["metadata"].get("labels", {}).get("fixture") != request["fixture"]:
                raise RuntimeError("cleanup_admission_owner_changed")
            api.call(["delete", item["kind"], item["metadata"]["name"]], "request-policy-delete")
        identity_delete = plan("identity", sid, "delete")
        removed = apply("identity", sid, identity_delete["plan_sha256"])
        require(
            report,
            "managed_identity_removed_with_empty_backed_up_state",
            removed["success"]
            and removed["after_state"]["backup_verified"]
            and removed["after_state"]["tracked_resource_count"] == 0,
        )
        require(report, "namespace_and_jobs_removed", api.get("namespace", request["namespace"]) is None)
        for name in journal["workers"] + [temporal_name]:
            observed = json.loads(docker(["inspect", name], "cleanup-container-owner"))[0]
            if observed["Config"]["Labels"].get("Fixture") != fixture:
                raise RuntimeError("cleanup_container_owner_changed")
            docker(["rm", "-f", name], "container-remove")
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(settings.database)))
        require(report, "owned_local_containers_and_catalog_removed", True)
        request["completed"] = True
        write_private(Path(request["directory"]) / "operator.json", request)
        journal["completed"] = True
        write_private(JOURNAL, journal)
        report["success"] = all(report["checks"].values())
    except Exception as error:
        report.update(
            failure_type=type(error).__name__, failure_step=str(error), reconciliation_required=True
        )
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show(record=None):
    r = json.loads(REPORT.read_text()) if record is None else record
    checks = r.get("checks", {})
    measurements = r.get("measurements", {})
    isolation = r.get("worker_isolation", {})
    return {
        k: r.get(k)
        for k in [
            "source_commit",
            "worker_source_commit",
            "fixture_id",
            "operation_id",
            "service_id",
            "started_at",
            "finished_at",
        ]
    } | {
        "passing_checks": f"{sum(v is True for v in checks.values())}/18",
        "success": r.get("success") is True and len(checks) == 18 and all(v is True for v in checks.values()),
        "worker_isolation": f"{sum(v is True for v in isolation.values())}/6",
        "seconds": {
            key: round(measurements[key], 3)
            for key in [
                "accepted_to_repository_recorded_seconds",
                "worker_kill_to_repository_recorded_seconds",
                "terraform_create_seconds",
            ]
            if measurements.get(key) is not None
        },
        "limits": [
            "Repository only; application deployment and health remain unverified.",
            "Worker killed; remote Terraform writer left running.",
            "API database role; browser login checked separately.",
            "Isolated local Temporal; no manual baseline or speedup claim.",
            "Fixtures removed; empty state and private histories retained.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show"])
    args = parser.parse_args()
    r = asyncio.run(check()) if args.command == "check" else show()
    print(json.dumps({k: v for k, v in r.items() if k != "input_checksums"}, indent=2))
    if not r["success"]:
        raise SystemExit(1)
