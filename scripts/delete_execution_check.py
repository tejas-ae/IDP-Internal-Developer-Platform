"""Exercise the deletion proof protocol with actual local workers and synthetic external absence."""

import argparse
import asyncio
import hashlib
import json
import os
import socket
import subprocess
import time
import traceback
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import delete_worker_image
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from release_execution_check import synthetic_deployment, synthetic_proof
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.worker import Replayer

from platform_core.admin import initialize, seed_local
from platform_core.catalog import Catalog
from platform_core.config import Settings
from platform_core.delete_execution import CHECKS, STEPS, DeleteVerifier, deletion_plan, notify_deletions
from platform_core.endpoint_verification import EndpointCatalog
from platform_core.runner_contract import digest
from platform_core.runner_jobs import job_manifest
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings, local_docker_network
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_dispatcher.main import Dispatcher
from platform_worker.cloud import CloudCatalog
from platform_worker.delete_workflow import AwsServiceDeleteWorkflowV1

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".local/delete-execution"
JOURNAL = PRIVATE / "fixture.json"
REPORT = ROOT / "evidence/service-deletions/execution-check.json"
V1 = [
    "src/platform_worker/workflows.py",
    "src/platform_worker/cloud_workflow.py",
    "src/platform_worker/release_workflow.py",
]
INPUTS = delete_worker_image.FILES + [
    "Makefile",
    "scripts/delete_execution_check.py",
    "scripts/release_execution_check.py",
    "src/platform_core/admin.py",
    "src/platform_core/catalog.py",
    "scripts/bootstrap_local.py",
    "src/platform_core/application_delivery.py",
    "src/platform_core/cloud_delivery.py",
    "src/platform_core/build_admission.py",
    "src/platform_core/publication.py",
    "src/platform_core/git_delivery.py",
    "src/platform_core/endpoint_verification.py",
    "src/platform_core/runner_contract.py",
    "src/platform_core/runner_jobs.py",
    "src/platform_core/cloud_runner.py",
    "src/platform_worker/cloud.py",
    "src/platform_dispatcher/main.py",
    "deploy/cloud-worker/runtime-lock.json",
    "tests/test_delete_execution.py",
    "tests/test_delete_protocol.py",
    "tests/test_delete_fixture.py",
    *V1,
]
INPUTS += [str(p.relative_to(ROOT)) for p in sorted((ROOT / "migrations").rglob("*.py"))]


def write_private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n")
    path.chmod(0o600)


def preflight():
    if REPORT.exists():
        raise RuntimeError("preserve_original_deletion_execution_report")
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_deletion_execution_first")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    checksums = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(set(INPUTS))}
    for name, checksum in checksums.items():
        if (
            hashlib.sha256(
                subprocess.check_output(["git", "show", source + ":" + name], cwd=ROOT)
            ).hexdigest()
            != checksum
        ):
            raise RuntimeError("commit_deletion_execution_inputs_first")
    image = json.loads((ROOT / ".local/cloud/delete-worker-image.json").read_text())
    if image["input_checksums"] != delete_worker_image.inputs():
        raise RuntimeError("build_current_deletion_worker_first")
    relative = Path(image["receipt_file"])
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or relative.parent != Path("evidence/service-deletions/worker-images")
    ):
        raise RuntimeError("deletion_worker_receipt_outside_selected_directory")
    receipt = ROOT / relative
    if not receipt.is_file() or json.loads(receipt.read_text()) != {
        k: v for k, v in image.items() if k != "receipt_file"
    }:
        raise RuntimeError("deletion_worker_receipt_mismatch")
    if not image["success"] or len(image["checks"]) != 8 or not all(image["checks"].values()):
        raise RuntimeError("deletion_worker_checks_incomplete")
    return source, checksums, image


async def eventually(read, timeout=60):
    stop = time.monotonic() + timeout
    while time.monotonic() < stop:
        result = read()
        if result:
            return result
        await asyncio.sleep(0.2)
    raise RuntimeError("deletion_fixture_condition_not_observed")


def seed_prior(settings, namespace, fixture, query):
    with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
        prior = Catalog(pool).create(
            settings.issuer,
            "a7912dd0-4c7d-4261-b61a-d31d737eb29d",
            str(uuid4()),
            {
                "name": "delete-" + fixture,
                "team": "demo-team",
                "template": "python-http",
                "environment": "dev",
            },
        )
    sid, op = str(prior["service_id"]), str(prior["operation_id"])
    ref = ActivityRef(OperationRef(op, 1, "service-" + sid + "-generation-1"), str(uuid4()), namespace)
    query("SELECT catalog.route_cloud_request(%s,%s,%s)", (op, namespace, "synthetic-create"))
    with ConnectionPool(settings.conninfo("cloud_worker")) as pool:
        catalog = CloudCatalog(pool)
        catalog.action(ref, "begin")
        catalog.action(ref, "prepare")
        job, _ = job_manifest(
            "idp-run-" + sid.replace("-", ""),
            "synthetic@sha256:" + "0" * 64,
            {"service_id": sid, "operation_id": op, "generation": 1},
            "a" * 64,
        )
        query(
            "SELECT catalog.select_runner_job(%s,%s::jsonb,%s,%s,clock_timestamp()+interval '20 minutes')",
            (op, json.dumps(job), digest(job), "a" * 64),
        )
        catalog.cloud(ref, "start")
        catalog.cloud(ref, "uid", {"job_uid": "synthetic-original-job"})
        catalog.cloud(ref, "complete", {"job_uid": "synthetic-original-job"})
        uid = str(uuid4())
        synthetic_deployment(settings, op, sid, 1, "a" * 40, fixture, uid)
        with ConnectionPool(settings.conninfo("endpoint_verifier")) as ep:
            verifier = EndpointCatalog(ep)
            snapshot = verifier.snapshot(op)
            observation = verifier.admit(op, synthetic_proof(snapshot), datetime.now(UTC))
            verifier.acknowledge(observation["id"])
        target = catalog.action(ref, "target")
        catalog.action(
            ref,
            "complete",
            {
                "status": "verified",
                "environment": "aws",
                "service_id": sid,
                "generation": 1,
                "endpoint": target["endpoint"],
                "deployment_observation_id": target["deployment_observation_id"],
            },
        )
    query(
        "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s RETURNING operation_id",
        (op,),
    )
    row = query("SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s", (op,))["value"]
    runner = query(
        "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s", (op,)
    )["value"]
    ownership = {
        k: "synthetic-" + k
        for k in [
            "application_uid",
            "binding_uid",
            "deployment_uid",
            "service_uid",
            "publisher_role_id",
            "repository_arn",
            "repository_created_at",
            "load_balancer_arn",
            "target_group_arn",
        ]
    }
    ownership.update(
        application_uid=uid, endpoint=row["result"]["endpoint"], branch="delivery-check-" + fixture
    )
    return sid, op, row, runner, ownership


async def check():
    source, checksums, image = preflight()
    fixture = uuid4().hex[:12]
    directory = PRIVATE / fixture
    directory.mkdir(parents=True, mode=0o700)
    base = Settings.load(ROOT)
    settings = replace(base, database="idp_delete_check_" + fixture)
    namespace = "delete-check-" + fixture
    temporal = "idp-temporal-" + fixture
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    journal = {
        "fixture_id": fixture,
        "database": settings.database,
        "database_created": False,
        "containers": [],
        "directory": str(directory),
        "namespace": namespace,
        "port": port,
        "completed": False,
        "dispatch_attempted": False,
    }
    report = {
        "classification": "Actual isolated deletion-worker, PostgreSQL and Temporal recovery with synthetic prior create and external absence evidence",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": 22,
        "success": False,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "worker_image_source": image["source_commit"],
        "limits": [
            "Prior create, physical ownership, external removal and absence checks are synthetic. No AWS service, route, image, Git branch or Kubernetes workload is removed by this experiment.",
            "Actual isolated SQL and Temporal use ordered durable action/proof records. A real worker exits 47 after the tombstone result commits; the same-image replacement recovers the original run. Notification acknowledgement interruption is a callback fault.",
            "Recorded acceptance/result/replacement intervals overlap and include setup, deliberate faults and scheduling. They are not AWS deletion speed, a normal-operation objective, manual effort, a speedup or independent learner proficiency.",
            "Only owned local fixture containers/catalog are removed after history reconciliation. Real project service, route, shared local/AWS environment, private histories and backups remain retained; final shared teardown requires explicit owner approval and retained resources continue charging.",
        ],
    }
    checks = report["checks"]

    def save():
        write_private(JOURNAL, journal)

    def require(k, v):
        checks[k] = bool(v)
        if not v:
            raise RuntimeError(k)

    def query(statement, args=()):
        with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
            return c.execute(statement, args).fetchone()

    def docker(args, label, allowed=(0,)):
        result = subprocess.run(["docker", *args], cwd=ROOT, capture_output=True, text=True, timeout=120)
        p = directory / (label + ".log")
        p.write_text(result.stdout + result.stderr)
        p.chmod(0o600)
        if result.returncode not in allowed:
            raise RuntimeError("deletion_fixture_docker_failed_" + label)
        return result.stdout

    def inspect(name):
        return json.loads(docker(["inspect", name], "inspect-" + name))[0]

    def start_worker(label, fault=False):
        name = "idp-delete-" + label + "-" + fixture
        journal["containers"].append(name)
        save()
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
            + str(ROOT / ".local/secrets/catalog-delete-worker-password")
            + ",target=/app/.local/secrets/catalog-delete-worker-password,readonly",
        ]
        values = {
            "CATALOG_HOST": "postgres",
            "CATALOG_PORT": "5432",
            "CATALOG_DB": settings.database,
            "DELETE_TEMPORAL_ADDRESS": temporal + ":7233",
            "DELETE_TEMPORAL_NAMESPACE": namespace,
            "DELETE_TASK_QUEUE": activation["task_queue"],
        }
        if fault:
            values["DELETE_CHECK_EXIT_AFTER_RESULT"] = "1"
        for key, value in values.items():
            args += ["-e", key + "=" + value]
        docker(args + [image["image_id"]], "start-" + label)
        return name

    save()
    try:
        actual = json.loads(docker(["image", "inspect", image["image_id"]], "selected-image"))[0]
        require(
            "selected_worker_image_and_offline_receipt_match",
            actual["Id"] == image["image_id"] and all(image["checks"].values()),
        )
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
        journal["database_created"] = True
        save()
        initialize(settings)
        seed_local(settings)
        sid, prior_op, prior, runner, ownership = seed_prior(settings, namespace, fixture, query)
        write_private(
            directory / "synthetic-prior.json", {"operation": prior, "runner": runner, "ownership": ownership}
        )
        require(
            "synthetic_prior_create_preserved_for_scope",
            prior["state"] == "succeeded" and runner["state"] == "provisioned",
        )
        started = time.monotonic()
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).change(
                settings.issuer, prior["subject"], UUID(sid), str(uuid4()), "delete", 1, None
            )
        report["request_method_seconds"] = time.monotonic() - started
        op = str(accepted["operation_id"])
        journal.update(service_id=sid, operation_id=op, prior_operation_id=prior_op)
        save()
        report.update(service_id=sid, operation_id=op, prior_operation_id=prior_op, generation=2)
        require(
            "delete_request_initially_held",
            accepted["generation"] == 2 and accepted["dispatch_state"] == "held",
        )
        plan = deletion_plan(sid, 2, prior_op, prior_op, ownership, "synthetic")
        activation = query("SELECT catalog.activate_deletion(%s,%s::jsonb) AS value", (op, json.dumps(plan)))[
            "value"
        ]
        write_private(directory / "activated-plan.json", activation)
        require(
            "plan_pins_original_service_and_retention",
            activation["provisioning_operation_id"] == prior_op
            and activation["plan"]["ownership"] == ownership
            and activation["plan"]["retention"] == "preserve-catalog-history-and-state",
        )
        require(
            "activation_retry_preserves_one_plan",
            query("SELECT catalog.activate_deletion(%s,%s::jsonb) AS value", (op, json.dumps(plan)))["value"]
            == activation,
        )
        require(
            "absent_intent_does_not_claim_observed_removal",
            query("SELECT desired_state,observed_health FROM catalog.services WHERE id=%s", (sid,))
            == {"desired_state": "absent", "observed_health": "unknown"},
        )
        history_dir = directory / "temporal"
        history_dir.mkdir(mode=0o700)
        lock = json.loads((ROOT / "deploy/cloud-worker/runtime-lock.json").read_text())
        journal["containers"].append(temporal)
        save()
        docker(
            [
                "run",
                "-d",
                "--name",
                temporal,
                "--network",
                local_docker_network(),
                "--label",
                "Fixture=" + fixture,
                "--user",
                str(os.getuid()) + ":" + str(os.getgid()),
                "-e",
                "HOME=/tmp",
                "-e",
                "USER=idp-check",
                "-p",
                "127.0.0.1:" + str(port) + ":7233",
                "--mount",
                "type=bind,source=" + str(history_dir) + ",target=/state",
                lock["temporal_image"],
                "server",
                "start-dev",
                "--ip",
                "0.0.0.0",
                "--namespace",
                namespace,
                "--db-filename",
                "/state/history.sqlite",
                "--headless",
            ],
            "start-temporal",
        )
        client = None
        for _ in range(100):
            try:
                client = await Client.connect("127.0.0.1:" + str(port), namespace=namespace)
                break
            except Exception:
                await asyncio.sleep(0.3)
        if client is None:
            raise RuntimeError("deletion_temporal_not_ready")
        fault = start_worker("fault", True)
        journal["dispatch_attempted"] = True
        save()
        with ConnectionPool(settings.conninfo("dispatcher")) as pool:
            await Dispatcher(
                WorkflowCatalog(pool),
                client,
                WorkflowSettings("127.0.0.1:" + str(port), namespace, activation["task_queue"]),
                settings.database,
            ).deliver_once()
        row = await eventually(
            lambda: query(
                "SELECT * FROM catalog.operations WHERE id=%s AND state='running' AND execution_step='waiting_deletion'",
                (op,),
            )
        )
        run_id = row["workflow_run_id"]
        report["workflow_run_id"] = run_id
        journal["workflow_run_id"] = run_id
        save()
        handle = client.get_workflow_handle(row["workflow_id"], run_id=run_id)
        require(
            "original_delete_workflow_starts_for_absent_intent",
            (await handle.describe()).workflow_type == "AwsServiceDeleteWorkflowV1",
        )
        require(
            "no_new_provisioning_runner_selected",
            query("SELECT count(*) AS n FROM catalog.runner_selections")["n"] == 1,
        )
        await handle.signal("deletion_verified")
        for _ in range(120):
            h = await handle.fetch_history()
            names = [
                e.activity_task_scheduled_event_attributes.activity_type.name
                for e in h.events
                if e.HasField("activity_task_scheduled_event_attributes")
            ]
            if names.count("wait_for_aws_deletion_v1") >= 2:
                break
            await asyncio.sleep(0.2)
        require(
            "signal_without_absence_returns_to_waiting",
            names.count("wait_for_aws_deletion_v1") >= 2
            and query("SELECT state FROM catalog.operations WHERE id=%s", (op,))["state"] == "running",
        )
        first = query(
            "SELECT catalog.reserve_delete_step(%s,%s,%s) AS value", (op, STEPS[0], activation["plan_sha256"])
        )["value"]
        require(
            "reservation_recovery_uses_original_action",
            query(
                "SELECT catalog.reserve_delete_step(%s,%s,%s) AS value",
                (op, STEPS[0], activation["plan_sha256"]),
            )["value"]
            == first,
        )
        try:
            query("SELECT catalog.reserve_delete_step(%s,%s,%s)", (op, STEPS[-1], activation["plan_sha256"]))
        except psycopg.errors.RaiseException as error:
            require("out_of_order_removal_is_refused", error.diag.message_primary == "DELETE_STEP_NOT_READY")
        else:
            raise RuntimeError("out_of_order_step_was_reserved")
        observations = []
        with ConnectionPool(settings.conninfo("delete_verifier")) as pool:
            observer = DeleteVerifier(pool)
            for step in STEPS:
                action = query(
                    "SELECT catalog.reserve_delete_step(%s,%s,%s) AS value",
                    (op, step, activation["plan_sha256"]),
                )["value"]
                snapshot = {
                    "classification": "Synthetic external postcondition fixture; no resource removed",
                    "step": step,
                    "action_id": action["id"],
                    "plan_sha256": activation["plan_sha256"],
                    "checks": dict.fromkeys(CHECKS[step], True),
                }
                p = directory / (step + "-synthetic.json")
                write_private(p, snapshot)
                proof = {
                    "evidence_mode": "synthetic",
                    "observed_at": datetime.now(UTC).isoformat(),
                    "snapshot_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "checks": snapshot["checks"],
                }
                observations.append(observer.admit(op, action["id"], activation["plan_sha256"], proof))
            require(
                "seven_ordered_synthetic_receipts_admitted",
                len(observations) == 7 and len(observer.notices(namespace)) == 1,
            )

            previous_notice = observer.notices(namespace)[0]
            refresh_path = directory / "absence-verified-refresh-synthetic.json"
            refreshed_snapshot = {
                "classification": "New synthetic final inventory; no external removal repeated",
                "action_id": action["id"],
                "checks": dict.fromkeys(CHECKS[STEPS[-1]], True),
                "plan_sha256": activation["plan_sha256"],
            }
            write_private(refresh_path, refreshed_snapshot)
            refreshed_proof = {
                "evidence_mode": "synthetic",
                "observed_at": datetime.now(UTC).isoformat(),
                "snapshot_sha256": hashlib.sha256(refresh_path.read_bytes()).hexdigest(),
                "checks": refreshed_snapshot["checks"],
            }
            refreshed = observer.admit(op, action["id"], activation["plan_sha256"], refreshed_proof)
            observations.append(refreshed)
            require(
                "final_inventory_refresh_preserves_action_and_fences_old_ack",
                refreshed["id"] != previous_notice["observation_id"]
                and observer.notices(namespace, previous_notice["observation_id"]) == {"acknowledged": False}
                and observer.notices(namespace)[0]["observation_id"] == refreshed["id"]
                and query("SELECT count(*) AS n FROM catalog.delete_actions")["n"] == 7,
            )
            report["final_inventory_observations"] = 2

            async def lose_ack(_):
                raise InterruptedError("controlled_deletion_notification_ack_interruption")

            try:
                await notify_deletions(observer, client, settings.database, namespace, lose_ack)
            except InterruptedError:
                require(
                    "accepted_signal_ack_interruption_retains_notice", len(observer.notices(namespace)) == 1
                )
            else:
                raise RuntimeError("deletion_ack_fault_not_reached")
        result_row = await eventually(
            lambda: query("SELECT * FROM catalog.operations WHERE id=%s AND state='succeeded'", (op,))
        )
        await eventually(lambda: inspect(fault)["State"]["Status"] == "exited")
        fault_snapshot = inspect(fault)
        write_private(directory / "fault-container.json", fault_snapshot)
        require(
            "actual_worker_exits_after_tombstone_before_reply",
            fault_snapshot["State"]["ExitCode"] == 47
            and (await handle.describe()).status == WorkflowExecutionStatus.RUNNING,
        )
        started = time.monotonic()
        replacement = start_worker("recovered")
        result = await asyncio.wait_for(handle.result(), timeout=80)
        report["replacement_launch_through_original_result_seconds"] = time.monotonic() - started
        require(
            "same_original_run_recovers_committed_result",
            result == result_row["result"] and result["deletion_observation_id"] == observations[-1]["id"],
        )
        journal["workflow_result_observed"] = True
        save()
        before = await handle.fetch_history()
        signals = sum(e.HasField("workflow_execution_signaled_event_attributes") for e in before.events)
        with ConnectionPool(settings.conninfo("delete_verifier")) as pool:
            delivered = await notify_deletions(DeleteVerifier(pool), client, settings.database, namespace)
        h = await handle.fetch_history()
        require(
            "closed_original_run_ack_adds_no_signal",
            delivered == 1
            and signals == sum(e.HasField("workflow_execution_signaled_event_attributes") for e in h.events),
        )
        await Replayer(workflows=[AwsServiceDeleteWorkflowV1]).replay_workflow(h)
        p = directory / "completed-history.json"
        p.write_text(h.to_json())
        p.chmod(0o600)
        names = [
            e.activity_task_scheduled_event_attributes.activity_type.name
            for e in h.events
            if e.HasField("activity_task_scheduled_event_attributes")
        ]
        report.update(history_events=len(h.events), scheduled_activities=names, history_replays=True)
        require(
            "history_replays_only_deletion_completion_activities",
            set(names) == {"begin_aws_deletion_v1", "wait_for_aws_deletion_v1", "complete_aws_deletion_v1"},
        )
        journal["history_exported_and_replayed"] = True
        save()
        require(
            "original_create_and_runner_rows_unchanged",
            query("SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s", (prior_op,))["value"]
            == prior
            and query(
                "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s",
                (prior_op,),
            )["value"]
            == runner,
        )
        require(
            "synthetic_result_and_tombstone_retention_are_explicit",
            result["evidence_mode"] == "synthetic"
            and result["status"] == "deleted"
            and result["verified_steps"] == 7
            and query("SELECT desired_state,observed_health FROM catalog.services WHERE id=%s", (sid,))
            == {"desired_state": "absent", "observed_health": "absent"},
        )
        recovered = inspect(replacement)
        write_private(directory / "replacement-container.json", recovered)
        report["same_worker_image"] = fault_snapshot["Image"] == recovered["Image"] == image["image_id"]
        require(
            "same_image_and_original_v1_definitions_preserved",
            report["same_worker_image"]
            and all(
                (ROOT / n).read_bytes() == subprocess.check_output(["git", "show", "5cf7f14:" + n], cwd=ROOT)
                for n in V1
            ),
        )
        report.update(
            result_summary=result,
            plan_sha256=activation["plan_sha256"],
            verified_steps=list(STEPS),
            accepted_through_catalog_result_seconds=(
                result_row["finished_at"] - result_row["accepted_at"]
            ).total_seconds(),
        )
        write_private(
            directory / "completed-catalog.json",
            {
                "operations": query("SELECT jsonb_agg(to_jsonb(o)) AS value FROM catalog.operations o")[
                    "value"
                ],
                "execution": activation,
                "actions": query(
                    "SELECT jsonb_agg(to_jsonb(a) ORDER BY ordinal) AS value FROM catalog.delete_actions a"
                )["value"],
                "observations": observations,
                "result": result,
                "runner": runner,
            },
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        p = directory / "failure.log"
        p.write_text(traceback.format_exc())
        p.chmod(0o600)
    finally:
        safe = not journal["dispatch_attempted"] or journal.get("history_exported_and_replayed", False)
        try:
            if safe:
                for name in reversed(journal["containers"]):
                    actual = inspect(name)
                    if actual["Config"]["Labels"].get("Fixture") != fixture:
                        raise RuntimeError("deletion_container_owner_changed")
                    docker(["logs", name], "retained-logs-" + name, allowed=(0, 1))
                    docker(["rm", "-f", name], "remove-" + name)
                if journal["database_created"]:
                    with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
                        c.execute(
                            sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(settings.database))
                        )
                        absent = (
                            c.execute(
                                "SELECT 1 FROM pg_database WHERE datname=%s", (settings.database,)
                            ).fetchone()
                            is None
                        )
                    journal["completed"] = absent
                else:
                    journal["completed"] = True
                checks["owned_local_fixture_removed_after_reconciliation"] = journal["completed"]
            else:
                report["retained_for_original_run_reconciliation"] = True
        except Exception as error:
            report["cleanup_failure_type"] = type(error).__name__
            p = directory / "cleanup-failure.log"
            p.write_text(traceback.format_exc())
            p.chmod(0o600)
        save()
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            len(checks) == report["expected_checks"]
            and all(checks.values())
            and "failure_type" not in report
            and "cleanup_failure_type" not in report
        )
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    show()
    return report["success"]


def show():
    recovered = REPORT.with_name("execution-recovery-check.json")
    if recovered.exists():
        from delete_execution_recovery import show as recovered_show

        recovered_show()
        return
    report = json.loads(REPORT.read_text())
    result = {k: v for k, v in report.items() if k not in {"input_checksums", "checks"}}
    result["passing_checks"] = str(sum(report["checks"].values())) + "/" + str(report["expected_checks"])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "show"])
    args = parser.parse_args()
    if args.action == "show":
        show()
    else:
        raise SystemExit(0 if asyncio.run(check()) else 1)
