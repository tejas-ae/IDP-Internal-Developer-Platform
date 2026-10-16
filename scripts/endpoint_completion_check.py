"""Recover real local HTTP/SQL/Temporal boundaries using explicitly synthetic deployment inputs."""

import argparse
import asyncio
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio import activity
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client
from temporalio.worker import Replayer, Worker

from platform_core.admin import initialize, seed_local
from platform_core.application_delivery import WRITE_ID, select_manifest
from platform_core.catalog import Catalog
from platform_core.cloud_delivery import application
from platform_core.config import Settings
from platform_core.endpoint_verification import (
    EndpointCatalog,
    EndpointRejected,
    notify_completions,
    verify_release,
)
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings
from platform_core.workflow_models import ActivityRef
from platform_dispatcher.main import Dispatcher
from platform_worker.activities import Activities
from platform_worker.workflows import ServiceRequestWorkflowV1

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".local/endpoint-completion"
REPORT = ROOT / "evidence/continuous-delivery/endpoint-completion-check.json"
INPUTS = [
    "src/platform_core/endpoint_verification.py",
    "src/platform_core/application_delivery.py",
    "src/platform_core/config.py",
    "src/platform_core/admin.py",
    "src/platform_worker/activities.py",
    "src/platform_worker/cloud.py",
    "src/platform_worker/workflows.py",
    "src/platform_worker/cloud_workflow.py",
    "src/platform_dispatcher/main.py",
    "migrations/versions/catalog_endpoint_proof.py",
    "scripts/bootstrap_local.py",
    "scripts/endpoint_verifier.py",
    "scripts/endpoint_completion_check.py",
    "tests/test_endpoint_catalog.py",
    "tests/test_endpoint_protocol.py",
]


def private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(value)
    path.chmod(0o600)


class HttpFixture:
    def __init__(self, service, source):
        self.service = service
        self.source = source
        self.ready = True
        self.wrong_version = False
        self.requests = 0
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                fixture.requests += 1
                body = {"service_id": fixture.service, "generation": 1}
                body |= (
                    {"status": "ready"}
                    if self.path == "/health/ready"
                    else {"version": "wrong" if fixture.wrong_version else "build-" + fixture.source[:12]}
                )
                self.send_response(200 if fixture.ready else 503)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/health/ready"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


class SyntheticApplication:
    def __init__(self, value):
        self.value = value
        self.name = value["metadata"]["name"]

    def read(self):
        return deepcopy(self.value)


async def child(args):
    values = json.loads(args.session.read_text())
    settings = replace(Settings.load(ROOT), database=values["database"])
    if args.command == "worker-child":

        class ExitActivities(Activities):
            @activity.defn(name="verify_endpoint_v1")
            def verify(self, ref: ActivityRef) -> dict:
                answer = super().verify(ref)
                private(
                    args.session.parent / "worker-committed.json",
                    json.dumps(
                        {
                            "at": datetime.now(UTC).isoformat(),
                            "monotonic": time.monotonic(),
                            "operation_id": ref.operation.operation_id,
                        }
                    ),
                )
                os._exit(89)
                return answer

        client = await Client.connect(values["address"], namespace=values["namespace"])
        with (
            ConnectionPool(settings.conninfo("worker")) as pool,
            ThreadPoolExecutor(max_workers=4) as executor,
        ):
            activities = ExitActivities(WorkflowCatalog(pool))
            await Worker(
                client,
                task_queue=values["queue"],
                workflows=[ServiceRequestWorkflowV1],
                activities=[
                    activities.begin,
                    activities.prepare,
                    activities.wait,
                    activities.verify,
                    activities.fail,
                ],
                activity_executor=executor,
            ).run()
    else:
        with ConnectionPool(settings.conninfo("endpoint_verifier"), min_size=1, max_size=1) as pool:
            catalog = EndpointCatalog(pool)
            if args.command == "verify-child":
                receipt = verify_release(
                    catalog, values["operation_id"], SyntheticApplication(values["application"])
                )
                private(
                    args.session.parent / "proof-committed.json",
                    json.dumps(
                        {
                            "at": datetime.now(UTC).isoformat(),
                            "monotonic": time.monotonic(),
                            "observation_id": receipt["id"],
                        }
                    ),
                )
                os._exit(87)
            else:
                client = await Client.connect(values["address"], namespace=values["namespace"])

                async def after_signal(row):
                    private(
                        args.session.parent / "signal-accepted.json",
                        json.dumps(
                            {"at": datetime.now(UTC).isoformat(), "observation_id": row["observation_id"]}
                        ),
                    )
                    os._exit(88)

                await notify_completions(
                    catalog, client, settings.database, values["namespace"], after_signal
                )
        raise RuntimeError("fault_checkpoint_not_reached")


async def eventually(check, seconds=20):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        await asyncio.sleep(0.1)
    raise RuntimeError("endpoint_completion_condition_timeout")


async def check():
    if REPORT.exists():
        raise RuntimeError("preserve_original_endpoint_completion_report")
    journal_path = PRIVATE / "fixture.json"
    if journal_path.exists() and not json.loads(journal_path.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_endpoint_fixture_first")
    if subprocess.check_output(["git", "status", "--porcelain", "--", *INPUTS], cwd=ROOT, text=True).strip():
        raise RuntimeError("commit_endpoint_check_inputs_first")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    fixture = uuid4().hex[:12]
    directory = PRIVATE / fixture
    directory.mkdir(parents=True, mode=0o700)
    base = Settings.load(ROOT)
    settings = replace(base, database="idp_endpoint_check_" + fixture)
    journal = {"fixture_id": fixture, "database": settings.database, "completed": False, "pids": []}
    private(journal_path, json.dumps(journal, indent=2))
    report = {
        "classification": "Actual local HTTP, PostgreSQL and Temporal process recovery with synthetic build/Git/Application evidence",
        "source_commit": source,
        "input_checksums": {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in INPUTS},
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": 18,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "limits": [
            "Build, Git publication and Application/Argo-health inputs are synthetic; this experiment establishes no new Kubernetes workload, ECR publication or AWS endpoint.",
            "The actual HTTP fixture, catalog and original V1 Temporal execution exercise proof/notification/result recovery. Signal acceptance alone is not application success.",
            "Opt-in completion requires a fresh selected release proof. Existing workflow command sequences and non-opted-in behavior remain unchanged; unattended hosting and field admission remain open.",
            "Only disposable local fixture processes/database are removed. Private histories and the working local/AWS environment remain retained; final shared teardown requires explicit owner approval.",
        ],
    }
    processes = []
    logs = []
    http = None
    server = None
    worker = None
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_"))} | {
        "CATALOG_DB": settings.database
    }

    def spawn(label, command):
        log = (directory / (label + ".log")).open("w")
        logs.append(log)
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=log)
        processes.append(process)
        journal["pids"].append(process.pid)
        private(journal_path, json.dumps(journal, indent=2))
        return process

    def stop(process):
        if process and process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    def query(statement, params=()):
        with psycopg.connect(settings.conninfo("owner")) as c:
            return c.execute(statement, params).fetchone()

    def record(name, passed):
        report["checks"][name] = passed is True
        if not passed:
            raise RuntimeError("endpoint_check_failed_" + name)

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
                    "name": "endpoint-" + fixture,
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        sid, op = str(accepted["service_id"]), str(accepted["operation_id"])
        report.update(service_id=sid, operation_id=op)
        http = HttpFixture(sid, source)
        write_id = str(uuid4())
        uid = str(uuid4())
        snapshot = {
            "service_id": sid,
            "operation_id": op,
            "generation": 1,
            "source_commit": source,
            "image_digest": "sha256:" + "b" * 64,
            "branch": "delivery-check-" + fixture,
            "publication": {
                "state": "published",
                "service_id": sid,
                "operation_id": op,
                "generation": 1,
                "branch": "delivery-check-" + fixture,
                "candidate_commit": "2" * 40,
            },
        }
        anchor = application(snapshot, "123456789012")
        anchor["metadata"].update(uid=uid, resourceVersion="synthetic-application-version")
        _, manifest = select_manifest(snapshot, "123456789012", anchor)
        app = deepcopy(manifest)
        app["metadata"].update(uid=uid, resourceVersion="synthetic-applied-version")
        app["metadata"]["annotations"][WRITE_ID] = write_id
        app["status"] = {"sync": {"status": "Synced", "revision": "2" * 40}, "health": {"status": "Healthy"}}
        # Owner-only synthetic rows isolate completion; no build or Kubernetes observation is claimed here.
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "INSERT INTO catalog.build_requests(operation_id,service_id,generation,source_commit,repository_id,publisher_principal_sha256,expires_at) VALUES(%s,%s,1,%s,'1417915690',%s,clock_timestamp()+interval '20 minutes')",
                (op, sid, source, "d" * 64),
            )
            c.execute(
                "INSERT INTO catalog.build_results(operation_id,image_digest,proof) VALUES(%s,%s,'{}')",
                (op, snapshot["image_digest"]),
            )
            c.execute(
                "INSERT INTO catalog.deployment_outbox(operation_id,image_digest,state) VALUES(%s,%s,'published')",
                (op, snapshot["image_digest"]),
            )
            c.execute(
                "INSERT INTO catalog.git_targets(operation_id,branch) VALUES(%s,%s)", (op, snapshot["branch"])
            )
            c.execute(
                "INSERT INTO catalog.git_publications(operation_id,service_id,generation,branch,expected_commit,candidate_commit,bundle_sha256,state,observed_head,resolved_at) VALUES(%s,%s,1,%s,%s,%s,%s,'published',%s,clock_timestamp())",
                (op, sid, snapshot["branch"], "1" * 40, "2" * 40, "3" * 64, "2" * 40),
            )
            c.execute(
                "INSERT INTO catalog.application_selections(operation_id,service_id,generation,anchor_uid,manifest) VALUES(%s,%s,1,%s,%s::jsonb)",
                (op, sid, uid, json.dumps(manifest)),
            )
            c.execute(
                "INSERT INTO catalog.application_writes(id,operation_id,service_id,expected_version,state,observation,resolved_at) VALUES(%s,%s,%s,'synthetic-before','applied',%s::jsonb,clock_timestamp())",
                (write_id, op, sid, json.dumps(app)),
            )
            c.execute(
                "SELECT catalog.select_endpoint_verification(%s,%s,'local_fixture',%s)",
                (op, write_id, http.url),
            )
        with socket.socket() as available:
            available.bind(("127.0.0.1", 0))
            port = available.getsockname()[1]
        temporal = WorkflowSettings(
            "127.0.0.1:" + str(port), "idp-endpoint-" + fixture, "endpoint-completion"
        )
        env |= {
            "TEMPORAL_ADDRESS": temporal.address,
            "TEMPORAL_NAMESPACE": temporal.namespace,
            "TEMPORAL_TASK_QUEUE": temporal.task_queue,
        }
        server = spawn(
            "temporal",
            [
                "temporal",
                "server",
                "start-dev",
                "--headless",
                "--ip",
                "127.0.0.1",
                "--port",
                str(port),
                "--namespace",
                temporal.namespace,
                "--db-filename",
                str(directory / "history.sqlite"),
            ],
        )
        client = None
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError("owned_temporal_server_exited")
            try:
                client = await asyncio.wait_for(
                    Client.connect(temporal.address, namespace=temporal.namespace), 1
                )
                break
            except RuntimeError, TimeoutError:
                await asyncio.sleep(0.2)
        if client is None:
            raise RuntimeError("isolated_temporal_not_ready")
        if server.poll() is not None:
            raise RuntimeError("owned_temporal_server_exited")
        session = directory / "session.json"
        private(
            session,
            json.dumps(
                {
                    "database": settings.database,
                    "operation_id": op,
                    "application": app,
                    "address": temporal.address,
                    "namespace": temporal.namespace,
                    "queue": temporal.task_queue,
                }
            ),
        )
        worker = spawn(
            "worker-before-result-exit",
            [sys.executable, str(Path(__file__).resolve()), "worker-child", "--session", str(session)],
        )
        with ConnectionPool(settings.conninfo("dispatcher")) as pool:
            await Dispatcher(WorkflowCatalog(pool), client, temporal, settings.database).deliver_once()
        await eventually(
            lambda: (
                query("SELECT execution_step FROM catalog.operations WHERE id=%s", (op,))[0]
                == "waiting_deployment"
            )
        )
        run_id = query("SELECT workflow_run_id FROM catalog.operations WHERE id=%s", (op,))[0]
        report["workflow_run_id"] = run_id
        handle = client.get_workflow_handle("service-" + sid + "-generation-1", run_id=run_id)
        record(
            "original_v1_workflow_waits_with_unknown_health",
            query(
                "SELECT o.state,s.observed_health FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id WHERE o.id=%s",
                (op,),
            )
            == ("running", "unknown"),
        )
        with ConnectionPool(settings.conninfo("endpoint_verifier")) as pool:
            catalog = EndpointCatalog(pool)
            http.wrong_version = True
            try:
                verify_release(catalog, op, SyntheticApplication(app))
                wrong_rejected = False
            except EndpointRejected:
                wrong_rejected = True
            record(
                "wrong_endpoint_release_creates_no_proof_or_notice",
                wrong_rejected
                and query("SELECT count(*) FROM catalog.endpoint_observations")[0] == 0
                and not catalog.pending(temporal.namespace),
            )
            http.wrong_version = False
        verifier = spawn(
            "verifier-after-proof-exit",
            [sys.executable, str(Path(__file__).resolve()), "verify-child", "--session", str(session)],
        )
        await eventually(lambda: verifier.poll() is not None)
        record(
            "verifier_exits_after_proof_commit",
            verifier.returncode == 87 and (directory / "proof-committed.json").exists(),
        )
        record(
            "proof_and_pending_notification_survive_process_exit",
            query(
                "SELECT (SELECT count(*) FROM catalog.endpoint_observations),(SELECT count(*) FROM catalog.completion_notifications WHERE delivered_at IS NULL)"
            )
            == (1, 1),
        )
        record(
            "proof_alone_does_not_complete_workflow",
            query("SELECT state FROM catalog.operations WHERE id=%s", (op,))[0] == "running"
            and (await handle.describe()).status.name == "RUNNING",
        )
        notifier = spawn(
            "notifier-after-signal-exit",
            [sys.executable, str(Path(__file__).resolve()), "notify-child", "--session", str(session)],
        )
        await eventually(lambda: notifier.poll() is not None)
        record(
            "notifier_exits_after_accepted_signal_before_ack",
            notifier.returncode == 88
            and (directory / "signal-accepted.json").exists()
            and query("SELECT count(*) FROM catalog.completion_notifications WHERE delivered_at IS NULL")[0]
            == 1,
        )
        await eventually(lambda: worker.poll() is not None)
        record(
            "worker_exits_after_catalog_result_commit",
            worker.returncode == 89
            and (directory / "worker-committed.json").exists()
            and query("SELECT state FROM catalog.operations WHERE id=%s", (op,))[0] == "succeeded",
        )
        requests_before = http.requests
        http.ready = False
        restart_start = time.monotonic()
        worker = spawn("worker-recovery", [sys.executable, "-m", "platform_worker.main"])
        result = await asyncio.wait_for(handle.result(), 20)
        report["worker_restart_to_workflow_result_seconds"] = time.monotonic() - restart_start
        record(
            "original_run_recovers_committed_result",
            result == query("SELECT result FROM catalog.operations WHERE id=%s", (op,))[0]
            and (await handle.describe()).run_id == run_id,
        )
        record("terminal_recovery_performs_no_new_http_probe", http.requests == requests_before)
        record(
            "result_contains_exact_release_and_observation_identity",
            result["source_commit"] == source
            and result["image_digest"] == snapshot["image_digest"]
            and result["git_commit"] == "2" * 40
            and result["application_write_id"] == write_id
            and result["deployment_observation_id"]
            == query("SELECT id::text FROM catalog.endpoint_observations")[0],
        )
        history = await handle.fetch_history()
        private(directory / "history.json", history.to_json())
        await Replayer(workflows=[ServiceRequestWorkflowV1]).replay_workflow(history)
        record("original_v1_history_replays", True)
        before_signals = sum(
            e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED for e in history.events
        )
        with ConnectionPool(settings.conninfo("endpoint_verifier")) as pool:
            recovered = await notify_completions(
                EndpointCatalog(pool), client, settings.database, temporal.namespace
            )
            record(
                "closed_original_run_recovers_lost_notification_ack",
                recovered == 1 and not EndpointCatalog(pool).pending(temporal.namespace),
            )
        after_history = await handle.fetch_history()
        record(
            "ack_recovery_sends_no_duplicate_signal_to_closed_run",
            before_signals == 1
            and sum(
                e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED for e in after_history.events
            )
            == 1,
        )
        record(
            "one_proof_and_one_immutable_result_remain",
            query("SELECT count(*) FROM catalog.endpoint_observations")[0] == 1
            and query("SELECT state FROM catalog.operations WHERE id=%s", (op,))[0] == "succeeded",
        )
        checkpoint = json.loads((directory / "proof-committed.json").read_text())
        report["proof_to_final_ack_recovery"] = {
            "started_at": checkpoint["at"],
            "finished_at": datetime.now(UTC).isoformat(),
            "seconds": time.monotonic() - checkpoint["monotonic"],
            "boundary": "After endpoint proof/notification commit before verifier exit through acknowledgement recovery; includes signal, result-commit process exit and worker replacement.",
        }
        report["observation_id"] = result["deployment_observation_id"]
        report["result_summary"] = {
            k: result[k]
            for k in [
                "status",
                "environment",
                "service_id",
                "generation",
                "source_commit",
                "image_digest",
                "git_commit",
                "application_write_id",
                "deployment_observation_id",
            ]
        }
        stop(worker)
        stop(server)
        http.close()
        record(
            "all_owned_processes_and_http_thread_stopped",
            all(p.poll() is not None for p in processes) and not http.thread.is_alive(),
        )
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(settings.database)))
            record(
                "isolated_database_removed",
                c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (settings.database,)).fetchone()
                is None,
            )
        record(
            "private_persisted_history_retained",
            (directory / "history.sqlite").exists() and (directory / "history.json").exists(),
        )
        record(
            "existing_v1_workflow_definitions_unchanged",
            all(
                (ROOT / name).read_bytes()
                == subprocess.check_output(
                    ["git", "show", "bb58f2447b5bb7f8f28612c4629de714db6e0568:" + name], cwd=ROOT
                )
                for name in ["src/platform_worker/workflows.py", "src/platform_worker/cloud_workflow.py"]
            ),
        )
        journal["completed"] = True
        private(journal_path, json.dumps(journal, indent=2))
        report["success"] = len(report["checks"]) == report["expected_checks"] and all(
            report["checks"].values()
        )
    except BaseException as error:
        report["success"] = False
        report["error_type"] = type(error).__name__
        raise
    finally:
        for process in processes:
            stop(process)
        if http and http.thread.is_alive():
            http.close()
        for log in logs:
            log.close()
        report["finished_at"] = datetime.now(UTC).isoformat()
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show():
    r = json.loads(REPORT.read_text())
    return {
        k: r.get(k)
        for k in [
            "classification",
            "source_commit",
            "fixture_id",
            "service_id",
            "operation_id",
            "workflow_run_id",
            "observation_id",
            "started_at",
            "finished_at",
            "result_summary",
            "worker_restart_to_workflow_result_seconds",
            "proof_to_final_ack_recovery",
            "limits",
        ]
    } | {
        "passing_checks": str(sum(r["checks"].values())) + "/" + str(r["expected_checks"]),
        "success": r["success"],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["check", "show", "verify-child", "notify-child", "worker-child"])
    p.add_argument("--session", type=Path)
    args = p.parse_args()
    if args.command.endswith("child"):
        asyncio.run(child(args))
    else:
        print(json.dumps(asyncio.run(check()) if args.command == "check" else show(), indent=2))
