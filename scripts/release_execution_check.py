"""Recover an actual release-worker container and Temporal run using synthetic deployment evidence."""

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

import psycopg
import release_worker_image
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.worker import Replayer

from platform_core.admin import initialize, seed_local
from platform_core.application_delivery import WRITE_ID, ApplicationCatalog, observation, select_manifest
from platform_core.build_admission import BuildCatalog
from platform_core.catalog import Catalog
from platform_core.cloud_delivery import application
from platform_core.config import Settings
from platform_core.endpoint_verification import EndpointCatalog, notify_completions
from platform_core.git_delivery import DeliveryCatalog
from platform_core.publication import build_request
from platform_core.release_execution import ReleaseCatalog
from platform_core.runner_contract import digest
from platform_core.runner_jobs import job_manifest
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings, local_docker_network
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_dispatcher.main import Dispatcher
from platform_worker.cloud import CloudCatalog
from platform_worker.release_workflow import AwsServiceReleaseWorkflowV1

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".local/release-execution"
JOURNAL = PRIVATE / "fixture.json"
REPORT = ROOT / "evidence/service-releases/execution-check.json"
V1 = ["src/platform_worker/workflows.py", "src/platform_worker/cloud_workflow.py"]
INPUTS = release_worker_image.FILES + [
    "scripts/release_execution_check.py",
    "src/platform_core/admin.py",
    "scripts/bootstrap_local.py",
    "src/platform_dispatcher/main.py",
    "src/platform_core/endpoint_verification.py",
    "src/platform_core/catalog.py",
    "src/platform_core/application_delivery.py",
    "src/platform_core/cloud_delivery.py",
    "src/platform_core/build_admission.py",
    "src/platform_core/publication.py",
    "src/platform_core/git_delivery.py",
    "src/platform_worker/cloud.py",
    "src/platform_core/cloud_runner.py",
    "src/platform_core/runner_jobs.py",
    "src/platform_core/runner_contract.py",
    "deploy/cloud-worker/runtime-lock.json",
    "tests/test_release_execution.py",
    "tests/test_release_protocol.py",
    "tests/test_release_fixture.py",
    *V1,
]
INPUTS += [str(p.relative_to(ROOT)) for p in sorted((ROOT / "migrations").rglob("*.py"))]


def write_private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n")
    path.chmod(0o600)


def preflight():
    if REPORT.exists():
        raise RuntimeError("preserve_original_release_execution_report")
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_release_execution_first")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    checksums = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in sorted(set(INPUTS))}
    for name, checksum in checksums.items():
        if (
            hashlib.sha256(
                subprocess.check_output(["git", "show", source + ":" + name], cwd=ROOT)
            ).hexdigest()
            != checksum
        ):
            raise RuntimeError("commit_release_execution_inputs_first")
    selected = json.loads((ROOT / ".local/cloud/release-worker-image.json").read_text())
    if selected["input_checksums"] != release_worker_image.inputs():
        raise RuntimeError("build_current_release_worker_first")
    relative = Path(selected["receipt_file"])
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or relative.parent != Path("evidence/service-releases/worker-images")
    ):
        raise RuntimeError("release_worker_receipt_outside_selected_directory")
    receipt = ROOT / relative
    if not receipt.is_file() or json.loads(receipt.read_text()) != {
        k: v for k, v in selected.items() if k != "receipt_file"
    }:
        raise RuntimeError("release_worker_receipt_mismatch")
    if not selected["success"] or not all(selected["checks"].values()):
        raise RuntimeError("release_worker_checks_incomplete")
    return source, checksums, selected


async def eventually(check, seconds=90):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        value = check()
        if value:
            return value
        await asyncio.sleep(0.25)
    raise RuntimeError("release_execution_condition_timeout")


def synthetic_deployment(settings, operation, service, generation, source, fixture, uid):
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_build_request(%s,%s,'1417915690',%s,clock_timestamp()+interval '20 minutes')",
            (operation, source, "d" * 64),
        )
        c.execute("SELECT catalog.bind_build_run(%s,%s,%s)", (operation, str(100 + generation), "1"))
    receipt = build_request(service, operation, str(generation), source, str(100 + generation), "1")
    receipt.pop("repository_name")
    receipt.update(
        repository_id="1417915690",
        publisher_principal_sha256="d" * 64,
        image_digest="sha256:" + str(generation) * 64,
        image_config_digest="sha256:" + "c" * 64,
        artifact_id=str(900 + generation),
        archive_sha256="sha256:" + "e" * 64,
        receipt_sha256="f" * 64,
        workflow_path=".github/workflows/publish.yml",
        ref="refs/heads/main",
    )
    with ConnectionPool(settings.conninfo("build_verifier")) as pool:
        BuildCatalog(pool).admit(operation, receipt)
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("SELECT catalog.select_git_target(%s,%s)", (operation, "delivery-check-" + fixture))
    with ConnectionPool(settings.conninfo("git_publisher")) as pool:
        git = DeliveryCatalog(pool)
        candidate = str(generation + 1) * 40
        pending = git.reserve(operation, str(generation) * 40, candidate, "a" * 64)
        git.resolve(operation, pending, candidate, "published")
        snapshot = git.snapshot(operation)
    anchor = application(snapshot, "123456789012")
    anchor["metadata"].update(uid=uid, resourceVersion="synthetic-before-" + str(generation))
    _, manifest = select_manifest(snapshot, "123456789012", anchor)
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_application(%s,%s,%s::jsonb)", (operation, uid, json.dumps(manifest))
        )
    with ConnectionPool(settings.conninfo("app_publisher")) as pool:
        apps = ApplicationCatalog(pool)
        pending = apps.reserve(operation, uid, anchor["metadata"]["resourceVersion"])
        applied = json.loads(json.dumps(manifest))
        applied["metadata"].update(uid=uid, resourceVersion="synthetic-applied-" + str(generation))
        applied["metadata"]["annotations"][WRITE_ID] = pending["id"]
        apps.resolve(pending["id"], observation(applied, applied["metadata"]["name"]))
    with psycopg.connect(settings.conninfo("owner")) as c:
        if generation == 1:
            c.execute(
                "SELECT catalog.select_endpoint_verification(%s,%s,'aws_http',%s)",
                (
                    operation,
                    pending["id"],
                    "http://synthetic-release.us-east-1.elb.amazonaws.com/health/ready",
                ),
            )
        else:
            c.execute("SELECT catalog.select_release_endpoint(%s,%s)", (operation, pending["id"]))
    return pending["id"]


def synthetic_proof(snapshot):
    return {
        k: snapshot[k]
        for k in [
            "service_id",
            "generation",
            "source_commit",
            "image_digest",
            "git_commit",
            "application_write_id",
        ]
    } | {
        "application_uid": snapshot["anchor_uid"],
        "application_resource_version": "synthetic-observed-version",
        "argo_revision": snapshot["git_commit"],
        "argo_health": "Healthy",
        "ready": {
            "service_id": snapshot["service_id"],
            "generation": snapshot["generation"],
            "status": "ready",
        },
        "version": {
            "service_id": snapshot["service_id"],
            "generation": snapshot["generation"],
            "version": "build-" + snapshot["source_commit"][:12],
        },
    }


async def check():
    source, checksums, image = preflight()
    fixture = uuid4().hex[:12]
    directory = PRIVATE / fixture
    directory.mkdir(parents=True, mode=0o700)
    admin_settings = Settings.load(ROOT)
    settings = replace(admin_settings, database="idp_release_check_" + fixture)
    namespace = "release-check-" + fixture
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
        "classification": "Actual isolated release-worker container, PostgreSQL and Temporal recovery with synthetic deployment evidence",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": 18,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "success": False,
        "worker_image_source": image["source_commit"],
        "limits": [
            "Prior create, repository postcondition and build/Git/Application/endpoint observations are synthetic. No application image is published, Kubernetes workload changed or AWS endpoint/release observed.",
            "The actual isolated worker consumes constrained proof and recovers the same release workflow after exit 47 following result commit. Notification acknowledgement is deliberately interrupted after signal acceptance.",
            "Signal-only refusal and recovery intervals are local protocol observations, not deployment speed, continuous hosting, field admission, rotation, TLS or independent learner proficiency.",
            "Only owned local containers/catalog are removed after result/history reconciliation. Private histories/backups and shared local/AWS services remain; final shared teardown requires explicit approval.",
        ],
    }
    checks = report["checks"]
    write_private(JOURNAL, journal)

    def save():
        write_private(JOURNAL, journal)

    def docker(args, label, allowed=(0,)):
        result = subprocess.run(["docker", *args], cwd=ROOT, capture_output=True, text=True, timeout=120)
        (directory / (label + ".log")).write_text(result.stdout + result.stderr)
        (directory / (label + ".log")).chmod(0o600)
        if result.returncode not in allowed:
            raise RuntimeError("release_fixture_docker_command_failed_" + label)
        return result.stdout

    def query(statement, args=()):
        with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
            return c.execute(statement, args).fetchone()

    def require(name, condition):
        checks[name] = bool(condition)
        if not condition:
            raise RuntimeError(name)

    def container(name):
        return json.loads(docker(["inspect", name], "inspect-" + name))[0]

    def start_worker(label, fault=False):
        name = "idp-release-" + label + "-" + fixture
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
            + str(ROOT / ".local/secrets/catalog-release-worker-password")
            + ",target=/app/.local/secrets/catalog-release-worker-password,readonly",
        ]
        for key, value in {
            "CATALOG_HOST": "postgres",
            "CATALOG_PORT": "5432",
            "CATALOG_DB": settings.database,
            "RELEASE_TEMPORAL_ADDRESS": temporal + ":7233",
            "RELEASE_TEMPORAL_NAMESPACE": namespace,
            "RELEASE_TASK_QUEUE": activation["task_queue"],
            **({"RELEASE_CHECK_EXIT_AFTER_RESULT": "1"} if fault else {}),
        }.items():
            args += ["-e", key + "=" + value]
        docker(args + [image["image_id"]], "start-" + label)
        return name

    try:
        actual_image = json.loads(docker(["image", "inspect", image["image_id"]], "image-inspect"))[0]
        require(
            "selected_worker_image_and_offline_receipt_match",
            actual_image["Id"] == image["image_id"] and all(image["checks"].values()),
        )
        with psycopg.connect(admin_settings.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
        journal["database_created"] = True
        save()
        initialize(settings)
        seed_local(settings)
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            prior = Catalog(pool).create(
                settings.issuer,
                "a7912dd0-4c7d-4261-b61a-d31d737eb29d",
                str(uuid4()),
                {
                    "name": "release-" + fixture,
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        sid, prior_op = str(prior["service_id"]), str(prior["operation_id"])
        prior_ref = ActivityRef(
            OperationRef(prior_op, 1, "service-" + sid + "-generation-1"), str(uuid4()), namespace
        )
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.route_cloud_request(%s,%s,%s)", (prior_op, namespace, "synthetic-create")
            )
        with ConnectionPool(settings.conninfo("cloud_worker")) as pool:
            cloud = CloudCatalog(pool)
            cloud.action(prior_ref, "begin")
            cloud.action(prior_ref, "prepare")
            job, _ = job_manifest(
                "idp-run-" + sid.replace("-", ""),
                "synthetic@sha256:" + "0" * 64,
                {"service_id": sid, "operation_id": prior_op, "generation": 1},
                "a" * 64,
            )
            with psycopg.connect(settings.conninfo("owner")) as c:
                c.execute(
                    "SELECT catalog.select_runner_job(%s,%s::jsonb,%s,%s,clock_timestamp()+interval '20 minutes')",
                    (prior_op, json.dumps(job), digest(job), "a" * 64),
                )
            cloud.cloud(prior_ref, "start")
            cloud.cloud(prior_ref, "uid", {"job_uid": "synthetic-original-job"})
            cloud.cloud(prior_ref, "complete", {"job_uid": "synthetic-original-job"})
            uid = str(uuid4())
            synthetic_deployment(settings, prior_op, sid, 1, "a" * 40, fixture, uid)
            with ConnectionPool(settings.conninfo("endpoint_verifier")) as ep:
                verifier = EndpointCatalog(ep)
                snapshot = verifier.snapshot(prior_op)
                verifier.admit(prior_op, synthetic_proof(snapshot), datetime.now(UTC))
            target = cloud.action(prior_ref, "target")
            cloud.action(
                prior_ref,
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
        with ConnectionPool(settings.conninfo("endpoint_verifier")) as pool:
            EndpointCatalog(pool).acknowledge(target["deployment_observation_id"])
        query(
            "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s RETURNING operation_id",
            (prior_op,),
        )
        prior_row = query("SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s", (prior_op,))[
            "value"
        ]
        runner_row = query(
            "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s", (prior_op,)
        )["value"]
        write_private(directory / "synthetic-prior-operation.json", prior_row)
        require(
            "synthetic_prior_create_recorded_as_verified",
            prior_row["state"] == "succeeded" and runner_row["state"] == "provisioned",
        )
        started = time.monotonic()
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).change(
                settings.issuer, prior_row["subject"], UUID(sid), str(uuid4()), "release", 1, source
            )
        report["request_acceptance_seconds"] = time.monotonic() - started
        op = accepted["operation_id"]
        journal.update(service_id=sid, operation_id=op, prior_operation_id=prior_op)
        save()
        report.update(service_id=sid, operation_id=op, prior_operation_id=prior_op, requested_generation=2)
        require(
            "release_request_initially_held",
            accepted["generation"] == 2 and accepted["dispatch_state"] == "held",
        )
        activation = query("SELECT catalog.activate_release(%s) AS value", (op,))["value"]
        require(
            "activation_pins_previous_identity_route_and_provisioning",
            activation["provisioning_operation_id"] == prior_op
            and activation["anchor_uid"] == uid
            and activation["source_commit"] == source,
        )
        require(
            "activation_replay_retains_one_record",
            query("SELECT catalog.activate_release(%s) AS value", (op,))["value"] == activation,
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
            raise RuntimeError("release_temporal_not_ready")
        fault_worker = start_worker("fault", True)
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
                "SELECT * FROM catalog.operations WHERE id=%s AND state='running' AND execution_step='waiting_deployment'",
                (op,),
            )
        )
        run_id = row["workflow_run_id"]
        report["workflow_run_id"] = run_id
        journal["workflow_run_id"] = run_id
        save()
        ref = ActivityRef(OperationRef(op, 2, row["workflow_id"]), run_id, namespace)
        handle = client.get_workflow_handle(row["workflow_id"], run_id=run_id)
        require(
            "dedicated_original_release_run_begins",
            (await handle.describe()).workflow_type == "AwsServiceReleaseWorkflowV1",
        )
        require(
            "no_new_runner_selection_for_release",
            query("SELECT count(*) AS n FROM catalog.runner_selections")["n"] == 1,
        )
        await handle.signal("deployment_ready")
        for _ in range(100):
            h = await handle.fetch_history()
            scheduled = [
                e.activity_task_scheduled_event_attributes.activity_type.name
                for e in h.events
                if e.HasField("activity_task_scheduled_event_attributes")
            ]
            if scheduled.count("wait_for_deployment_v1") >= 2:
                break
            await asyncio.sleep(0.2)
        require(
            "signal_without_proof_returns_to_waiting",
            scheduled.count("wait_for_deployment_v1") >= 2
            and query("SELECT state FROM catalog.operations WHERE id=%s", (op,))["state"] == "running",
        )
        synthetic_deployment(settings, op, sid, 2, source, fixture, uid)
        with ConnectionPool(settings.conninfo("endpoint_verifier")) as pool:
            verifier = EndpointCatalog(pool)
            snapshot = verifier.snapshot(op)
            require(
                "release_selection_reuses_anchor_route_and_requested_source",
                snapshot["anchor_uid"] == uid
                and snapshot["endpoint"] == activation["endpoint"]
                and snapshot["source_commit"] == source,
            )
            receipt = verifier.admit(op, synthetic_proof(snapshot), datetime.now(UTC))
            require("generation_two_proof_commits_before_notification", bool(receipt["id"]))

            async def lose_ack(_):
                raise InterruptedError("controlled_notification_ack_interruption")

            try:
                await notify_completions(verifier, client, settings.database, namespace, lose_ack)
            except InterruptedError:
                pass
            else:
                raise RuntimeError("notification_ack_fault_not_reached")
        success = await eventually(
            lambda: query("SELECT * FROM catalog.operations WHERE id=%s AND state='succeeded'", (op,))
        )
        await eventually(lambda: container(fault_worker)["State"]["Status"] == "exited")
        require(
            "worker_exits_47_after_durable_result_before_reply",
            container(fault_worker)["State"]["ExitCode"] == 47
            and (await handle.describe()).status == WorkflowExecutionStatus.RUNNING,
        )
        write_private(directory / "committed-result.json", success["result"])
        started = time.monotonic()
        replacement = start_worker("recovered")
        result = await asyncio.wait_for(handle.result(), timeout=80)
        report["replacement_start_through_original_result_seconds"] = time.monotonic() - started
        require(
            "replacement_recovers_same_original_run_result",
            result == success["result"]
            and result["generation"] == 2
            and result["source_commit"] == source
            and result["deployment_observation_id"] == receipt["id"],
        )
        journal["workflow_result_observed"] = True
        save()
        h = await handle.fetch_history()
        signals_before = sum(e.HasField("workflow_execution_signaled_event_attributes") for e in h.events)
        with ConnectionPool(settings.conninfo("endpoint_verifier")) as pool:
            delivered = await notify_completions(EndpointCatalog(pool), client, settings.database, namespace)
        after = await handle.fetch_history()
        require(
            "closed_run_ack_recovery_adds_no_signal",
            delivered == 1
            and signals_before
            == sum(e.HasField("workflow_execution_signaled_event_attributes") for e in after.events),
        )
        await Replayer(workflows=[AwsServiceReleaseWorkflowV1]).replay_workflow(after)
        (directory / "completed-history.json").write_text(after.to_json())
        (directory / "completed-history.json").chmod(0o600)
        scheduled = [
            e.activity_task_scheduled_event_attributes.activity_type.name
            for e in after.events
            if e.HasField("activity_task_scheduled_event_attributes")
        ]
        report["history_events"] = len(after.events)
        report["scheduled_activities"] = scheduled
        require(
            "actual_release_history_replays_without_provisioning_commands",
            not any("repository" in name or "runner" in name for name in scheduled),
        )
        journal["history_exported_and_replayed"] = True
        save()
        require(
            "original_create_and_runner_rows_unchanged",
            query("SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s", (prior_op,))["value"]
            == prior_row
            and query(
                "SELECT to_jsonb(r) AS value FROM catalog.runner_selections r WHERE operation_id=%s",
                (prior_op,),
            )["value"]
            == runner_row,
        )
        with ConnectionPool(settings.conninfo("release_worker")) as pool:
            require(
                "terminal_worker_retry_returns_recorded_result",
                ReleaseCatalog(pool).action(ref, "target")["result"] == result,
            )
        report["accepted_to_catalog_result_seconds"] = (
            datetime.fromisoformat(str(success["finished_at"]))
            - datetime.fromisoformat(str(success["accepted_at"]))
        ).total_seconds()
        report["result_summary"] = {k: v for k, v in result.items() if k != "endpoint"}
        report["private_full_result_sha256"] = hashlib.sha256(
            (directory / "committed-result.json").read_bytes()
        ).hexdigest()
        report["result_selection"] = (
            "The complete SDK/catalog result is retained privately; endpoint is omitted from the public summary."
        )
        report["worker_replacement_same_image"] = (
            container(replacement)["Image"] == container(fault_worker)["Image"] == image["image_id"]
        )
        require(
            "v1_definitions_unchanged_and_worker_image_retained",
            report["worker_replacement_same_image"]
            and all(
                subprocess.check_output(
                    ["git", "show", "b654b8a4b8a0ccffba90baf53ffefd9f5f52c55d:" + n], cwd=ROOT
                )
                == (ROOT / n).read_bytes()
                for n in V1
            ),
        )
        write_private(
            directory / "completed-catalog.json",
            {
                "operations": query("SELECT jsonb_agg(to_jsonb(o)) AS value FROM catalog.operations o")[
                    "value"
                ],
                "release": activation,
                "result": result,
                "runner": runner_row,
            },
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        (directory / "failure.log").write_text(traceback.format_exc())
        (directory / "failure.log").chmod(0o600)
        raise
    finally:
        safe = not journal["dispatch_attempted"] or journal.get("history_exported_and_replayed", False)
        try:
            if safe:
                for name in reversed(journal["containers"]):
                    actual = container(name)
                    if actual["Config"]["Labels"].get("Fixture") != fixture:
                        raise RuntimeError("release_fixture_container_owner_changed")
                    docker(["logs", name], "retained-logs-" + name, allowed=(0, 1))
                    docker(["rm", "-f", name], "remove-" + name)
                if journal["database_created"]:
                    with psycopg.connect(admin_settings.conninfo("admin"), autocommit=True) as c:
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
                checks["owned_containers_and_catalog_removed_after_history_reconciliation"] = journal[
                    "completed"
                ]
            else:
                report["retained_for_original_run_reconciliation"] = True
        except Exception as error:
            report["cleanup_failure_type"] = type(error).__name__
            (directory / "cleanup-failure.log").write_text(traceback.format_exc())
            (directory / "cleanup-failure.log").chmod(0o600)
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
    if not report["success"]:
        raise RuntimeError("release_execution_check_incomplete")
    show()


def show():
    report = json.loads(REPORT.read_text())
    selected = {
        k: report[k]
        for k in [
            "classification",
            "source_commit",
            "fixture_id",
            "service_id",
            "prior_operation_id",
            "operation_id",
            "workflow_run_id",
            "started_at",
            "finished_at",
            "requested_generation",
            "result_summary",
            "request_acceptance_seconds",
            "accepted_to_catalog_result_seconds",
            "replacement_start_through_original_result_seconds",
            "history_events",
            "worker_replacement_same_image",
            "limits",
            "success",
        ]
        if k in report
    }
    selected["passing_checks"] = f"{sum(report['checks'].values())}/{report['expected_checks']}"
    print(json.dumps(selected, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "show"])
    asyncio.run(check()) if parser.parse_args().action == "check" else show()
