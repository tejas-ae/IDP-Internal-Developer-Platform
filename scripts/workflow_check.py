"""Record real workflow recovery using isolated catalogs and a local HTTP fixture."""

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg_pool import ConnectionPool
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowFailureError
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.worker import Replayer

from platform_core.admin import initialize, seed_local
from platform_core.config import Settings
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings
from platform_core.workflow_models import WORKFLOW_TYPE, OperationRef
from platform_dispatcher.main import Dispatcher
from platform_worker.workflows import ServiceRequestWorkflowV1

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.catalog_check import cli, committed_inputs, login, source_checksums, wait_ready  # noqa: E402


def free_port() -> int:
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        return available.getsockname()[1]


async def eventually(check, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        await asyncio.sleep(0.1)
    raise RuntimeError("Verification condition did not arrive; inspect the private process logs")


class EndpointFixture:
    def __init__(self, service_id, generation=1):
        self.ready = False
        self.payload = {"service_id": service_id, "generation": generation, "status": "ready"}
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if fixture.ready else 503)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(fixture.payload).encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/health/ready"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


async def verify():
    base = Settings.load(ROOT)
    name = "idp_workflow_check_" + uuid4().hex
    settings = replace(base, database=name)
    private = ROOT / ".local" / name
    private.mkdir(mode=0o700)
    input_checksums = source_checksums()
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "environment": "local",
        "input_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_state": "committed" if committed_inputs(input_checksums) else "working-tree",
        "input_checksums": input_checksums,
        "outcome": "running",
        "checks": {},
        "measurements": {},
        "sample_count": 1,
        "manual_effort_minutes": None,
        "manual_effort_note": "Active human effort was not timed.",
        "service_provisioning_seconds": None,
        "deployment_time_seconds": None,
        "scope_note": "Local HTTP identity fixture and orchestration recovery; no Kubernetes, Terraform, or AWS provisioning.",
        "temporal_cli_version": subprocess.check_output(["temporal", "--version"], text=True).strip(),
    }
    output = ROOT / "evidence/workflows/verification.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    processes, logs, fixtures = [], [], []
    created_database = False

    def spawn(label, args, env):
        log = (private / f"{label}-{len(logs)}.log").open("w")
        logs.append(log)
        process = subprocess.Popen(args, cwd=ROOT, env=env, stdout=log, stderr=log)
        processes.append(process)
        return process

    def stop(process, abrupt=False):
        if process.poll() is None:
            if abrupt:
                process.kill()
            else:
                process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def query(statement, parameters=()):
        with psycopg.connect(settings.conninfo("owner")) as connection:
            return connection.execute(statement, parameters).fetchone()

    def register_target(env, operation_id, endpoint):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/deployment_local.py"), operation_id, endpoint],
            env=env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        with (private / "target-registration.log").open("a") as log:
            log.write(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError("Operator target registration failed")

    def step(operation_id, expected):
        row = query("SELECT execution_step FROM catalog.operations WHERE id = %s", (operation_id,))
        return row and row[0] == expected

    def marker_seen(path, process):
        if process.poll() is not None:
            raise RuntimeError("Fault process exited before its verification boundary")
        return path.exists()

    try:
        test_xml = private / "tests.xml"
        tests = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", f"--junitxml={test_xml}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        (private / "tests.log").write_text(tests.stdout + tests.stderr)
        if tests.returncode:
            raise RuntimeError("Automated tests failed")
        report["tests"] = {
            key: sum(int(suite.get(key, 0)) for suite in ET.parse(test_xml).getroot().findall("testsuite"))
            for key in ["tests", "failures", "errors", "skipped"]
        }
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        created_database = True
        initialize(settings)
        seed_local(settings)
        port, api_port = free_port(), free_port()
        namespace = "idp-check-" + uuid4().hex
        temporal_settings = WorkflowSettings(f"127.0.0.1:{port}", namespace, "requests-v1")
        env = {
            **os.environ,
            "CATALOG_DB": name,
            "TEMPORAL_ADDRESS": temporal_settings.address,
            "TEMPORAL_NAMESPACE": namespace,
            "TEMPORAL_TASK_QUEUE": temporal_settings.task_queue,
            "IDP_API_URL": f"http://127.0.0.1:{api_port}",
            "IDP_TOKEN_FILE": str(private / "session.json"),
        }
        server_args = [
            "temporal",
            "server",
            "start-dev",
            "--headless",
            "--ip",
            "127.0.0.1",
            "--port",
            str(port),
            "--namespace",
            namespace,
            "--db-filename",
            str(private / "history.sqlite"),
        ]
        server = spawn("temporal", server_args, env)

        async def connect():
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("Temporal server exited before readiness")
                try:
                    return await asyncio.wait_for(
                        Client.connect(temporal_settings.address, namespace=namespace), 2
                    )
                except RuntimeError, TimeoutError:
                    await asyncio.sleep(0.2)
            raise RuntimeError("Temporal server did not become ready")

        client = await connect()
        api = spawn(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "platform_api.app:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
                "--no-access-log",
            ],
            env,
        )
        wait_ready(api, env["IDP_API_URL"])
        login(env, "developer")
        accepted = json.loads(cli(env, "create", "recovery-sample", "--team", "demo-team"))
        operation_id, service_id = accepted["operation_id"], accepted["service_id"]
        workflow_id = f"service-{service_id}-generation-1"
        ref = OperationRef(operation_id, 1, workflow_id)
        dispatcher_marker = private / "dispatcher-started.json"
        dispatcher_fault = spawn(
            "dispatcher-fault",
            [
                sys.executable,
                str(ROOT / "tests/workflow_process.py"),
                "dispatcher",
                "--marker",
                str(dispatcher_marker),
            ],
            env,
        )
        await eventually(lambda: marker_seen(dispatcher_marker, dispatcher_fault))
        original_run = json.loads(dispatcher_marker.read_text())["run_id"]
        stop(dispatcher_fault, abrupt=True)
        clock = time.monotonic()
        with ConnectionPool(settings.conninfo("dispatcher")) as pool:
            dispatcher = Dispatcher(WorkflowCatalog(pool), client, temporal_settings, name)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                await dispatcher.deliver_once()
                if query(
                    "SELECT delivered_at IS NOT NULL FROM catalog.outbox WHERE operation_id = %s",
                    (operation_id,),
                )[0]:
                    break
                await asyncio.sleep(0.1)
            else:
                raise RuntimeError("Dispatcher did not recover the unacknowledged workflow")
        report["measurements"]["dispatcher_restart_recovery_seconds"] = round(time.monotonic() - clock, 3)
        handle = client.get_workflow_handle(workflow_id, run_id=original_run)
        if (await handle.describe()).run_id != original_run:
            raise RuntimeError("Dispatcher started a different run")
        report["checks"]["dispatcher_death_after_start_reattaches_original_run"] = True
        prepare_marker = private / "preparation-committed.json"
        prepare_fault = spawn(
            "worker-prepare-fault",
            [
                sys.executable,
                str(ROOT / "tests/workflow_process.py"),
                "worker",
                "--boundary",
                "prepare",
                "--marker",
                str(prepare_marker),
            ],
            env,
        )
        await eventually(lambda: marker_seen(prepare_marker, prepare_fault))
        stop(prepare_fault, abrupt=True)
        clock = time.monotonic()
        worker = spawn("worker", [sys.executable, "-m", "platform_worker.main"], env)
        await eventually(lambda: step(operation_id, "waiting_deployment"))
        report["measurements"]["worker_restart_after_prepare_seconds"] = round(time.monotonic() - clock, 3)
        if (
            query("SELECT count(*) FROM catalog.prepared_requests WHERE operation_id = %s", (operation_id,))[
                0
            ]
            != 1
        ):
            raise RuntimeError("Preparation was duplicated")
        report["checks"]["worker_death_after_prepare_preserves_one_receipt"] = True
        inspected = json.loads(cli(env, "inspect", service_id))
        if inspected["observed_health"] != "unknown" or inspected["observed_at"] is not None:
            raise RuntimeError("Preparation was reported as deployment readiness")
        try:
            await asyncio.wait_for(handle.result(), 0.2)
            raise RuntimeError("Workflow completed without a verified deployment")
        except TimeoutError:
            pass
        if query("SELECT state FROM catalog.operations WHERE id = %s", (operation_id,))[0] != "running":
            raise RuntimeError("Observer timeout ended the operation")
        report["checks"]["observer_timeout_leaves_operation_active_and_health_unknown"] = True
        clock = time.monotonic()
        stop(server)
        server = spawn("temporal-restarted", server_args, env)
        client = await connect()
        handle = client.get_workflow_handle(workflow_id, run_id=original_run)
        description = await handle.describe()
        if description.run_id != original_run or description.status.name != "RUNNING":
            raise RuntimeError("Temporal persistence did not preserve the waiting workflow")
        report["measurements"]["temporal_restart_recovery_seconds"] = round(time.monotonic() - clock, 3)
        report["checks"]["temporal_restart_preserves_history_and_run_identity"] = True
        stop(worker)
        fixture = EndpointFixture(service_id)
        fixture.ready = True
        fixtures.append(fixture)
        complete_marker = private / "completion-committed.json"
        complete_fault = spawn(
            "worker-complete-fault",
            [
                sys.executable,
                str(ROOT / "tests/workflow_process.py"),
                "worker",
                "--boundary",
                "complete",
                "--marker",
                str(complete_marker),
            ],
            env,
        )
        register_target(env, operation_id, fixture.url)
        report["checks"]["operator_target_registration_only_requests_verification"] = True
        await eventually(lambda: marker_seen(complete_marker, complete_fault))
        stop(complete_fault, abrupt=True)
        fixture.ready = False
        original_result = query("SELECT result FROM catalog.operations WHERE id = %s", (operation_id,))[0]
        query(
            "UPDATE catalog.services SET observed_health = 'unhealthy', observed_at = clock_timestamp() WHERE id = %s RETURNING id",
            (service_id,),
        )
        clock = time.monotonic()
        worker = spawn("worker-result-recovery", [sys.executable, "-m", "platform_worker.main"], env)
        result = await asyncio.wait_for(handle.result(), 30)
        report["measurements"]["worker_restart_after_completion_seconds"] = round(time.monotonic() - clock, 3)
        if result != original_result:
            raise RuntimeError("Recorded success was replaced after a lost activity response")
        if (
            query("SELECT observed_health FROM catalog.services WHERE id = %s", (service_id,))[0]
            != "unhealthy"
        ):
            raise RuntimeError("Historical retry overwrote the newer observation")
        report["checks"]["lost_completion_response_recovers_result_without_overwriting_health"] = True
        history = await handle.fetch_history()
        if (
            sum(
                event.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_STARTED
                for event in history.events
            )
            != 1
        ):
            raise RuntimeError("Workflow history contains multiple starts")
        (private / "completed-history.json").write_text(history.to_json())
        await Replayer(workflows=[ServiceRequestWorkflowV1]).replay_workflow(history)
        report["checks"]["completed_history_replays_with_versioned_workflow"] = True
        try:
            await client.start_workflow(
                WORKFLOW_TYPE,
                ref,
                id=workflow_id,
                task_queue=temporal_settings.task_queue,
                id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
            )
            raise RuntimeError("Closed workflow ID was incorrectly reused")
        except WorkflowAlreadyStartedError:
            pass
        report["checks"]["completed_workflow_id_reuse_rejected"] = True
        wrong = json.loads(cli(env, "create", "wrong-identity", "--team", "demo-team"))
        wrong_id = f"service-{wrong['service_id']}-generation-1"
        with ConnectionPool(settings.conninfo("dispatcher")) as pool:
            await Dispatcher(WorkflowCatalog(pool), client, temporal_settings, name).deliver_once()
        await eventually(lambda: step(wrong["operation_id"], "waiting_deployment"))
        bad_endpoint = EndpointFixture(str(uuid4()))
        bad_endpoint.ready = True
        fixtures.append(bad_endpoint)
        wrong_handle = client.get_workflow_handle(wrong_id)
        register_target(env, wrong["operation_id"], bad_endpoint.url)
        try:
            await asyncio.wait_for(wrong_handle.result(), 20)
            raise RuntimeError("Wrong endpoint identity was accepted")
        except WorkflowFailureError:
            pass
        wrong_result = query(
            "SELECT state, result FROM catalog.operations WHERE id = %s", (wrong["operation_id"],)
        )
        if wrong_result[0] != "failed" or wrong_result[1]["error_code"] != "ENDPOINT_IDENTITY_MISMATCH":
            raise RuntimeError("Permanent identity failure was not recorded")
        report["checks"]["wrong_endpoint_identity_fails_permanently"] = True
        conflict = json.loads(cli(env, "create", "delivery-conflict", "--team", "demo-team"))
        conflict_id = f"service-{conflict['service_id']}-generation-1"
        foreign = await client.start_workflow(
            "UnregisteredFixtureWorkflow",
            id=conflict_id,
            task_queue="unpolled-fixture",
            memo={"catalog": "different-catalog"},
        )
        try:
            with ConnectionPool(settings.conninfo("dispatcher")) as pool:
                await Dispatcher(WorkflowCatalog(pool), client, temporal_settings, name).deliver_once()
            if (
                query(
                    "SELECT last_error_code FROM catalog.outbox WHERE operation_id = %s",
                    (conflict["operation_id"],),
                )[0]
                != "WORKFLOW_ID_CONFLICT"
            ):
                raise RuntimeError("Foreign workflow identity was not quarantined")
        finally:
            await foreign.terminate("Local verification cleanup")
        report["checks"]["foreign_workflow_collision_quarantined"] = True
        rows = []
        for path in private.glob("*.log"):
            for line in path.read_text().splitlines():
                try:
                    item = json.loads(line)
                    if isinstance(item, dict) and item.get("component") in {"api", "dispatcher", "worker"}:
                        rows.append(item)
                except ValueError:
                    pass
        if not any(row.get("event") == "request_prepared" and row.get("attempt", 0) >= 2 for row in rows):
            raise RuntimeError("Preparation retry was not observed")
        if not any(
            row.get("event") == "recorded_result_recovered" and row.get("attempt", 0) >= 2 for row in rows
        ):
            raise RuntimeError("Completion retry was not observed")
        rows.sort(key=lambda row: row.get("timestamp", ""))
        report["correlated_events"] = [
            {
                key: row[key]
                for key in [
                    "timestamp",
                    "component",
                    "event",
                    "operation_id",
                    "workflow_id",
                    "run_id",
                    "attempt",
                    "error_code",
                ]
                if key in row
            }
            for row in rows
            if row.get("operation_id") == operation_id
        ]
        report["checks"]["activity_retries_observed_in_correlated_logs"] = True
        if source_checksums() != input_checksums:
            raise RuntimeError("Verification source changed during execution")
        report["checks"]["source_unchanged_during_check"] = True
        report["outcome"] = "passed"
    except Exception as error:
        report["outcome"] = "failed"
        report["error_type"] = type(error).__name__
        raise
    finally:
        cleanup_errors = []
        for process in reversed(processes):
            try:
                stop(process)
            except Exception as error:
                cleanup_errors.append(type(error).__name__)
        for fixture in fixtures:
            fixture.close()
        for log in logs:
            log.close()
        report["test_database_removed"] = False
        try:
            if created_database:
                with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
                    connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
                report["test_database_removed"] = True
        except Exception as error:
            cleanup_errors.append(type(error).__name__)
        (private / "session.json").unlink(missing_ok=True)
        if cleanup_errors:
            report["outcome"] = "failed"
            report["cleanup_errors"] = cleanup_errors
        report["verification_processes_stopped"] = all(process.poll() is not None for process in processes)
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        output.write_text(json.dumps(report, indent=2) + "\n")
        if cleanup_errors:
            raise RuntimeError("Verification cleanup failed")
    print(f"Verified durable workflows. Sanitized evidence: {output.relative_to(ROOT)}")


if __name__ == "__main__":
    asyncio.run(verify())
