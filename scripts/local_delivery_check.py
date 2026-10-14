"""Real local request delivery, GitOps faults, and owned-resource cleanup."""

import asyncio
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from temporalio.client import Client

from platform_core.admin import initialize, seed_local
from platform_core.config import Settings
from platform_core.local_delivery import (
    NAMESPACE,
    PRIVATE,
    WORKTREE,
    build_image,
    commit_source,
    forward,
    kubectl,
    publish,
    read,
    refresh,
    remove,
    run,
    service_name,
    wait_synced,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.catalog_check import cli, committed_inputs, login, wait_ready  # noqa: E402
from scripts.workflow_check import free_port  # noqa: E402


def inputs():
    paths = [
        ROOT / name
        for name in [
            "Makefile",
            ".env.example",
            ".python-version",
            "alembic.ini",
            "pyproject.toml",
            "uv.lock",
        ]
    ]
    for folder in ["src", "scripts", "tests", "migrations", "deploy", "templates"]:
        paths += [
            p
            for p in (ROOT / folder).rglob("*")
            if p.is_file()
            and (p.suffix in {".py", ".yaml", ".json"} or p.name in {"Dockerfile", ".dockerignore"})
        ]
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)
    }


def eventually(check, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.2)
    raise RuntimeError("Expected local delivery state was not observed")


async def verify():
    snapshot = inputs()
    token = uuid4().hex
    folder = PRIVATE / ("check-" + token)
    folder.mkdir(parents=True, mode=0o700)
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "environment": "local",
        "input_commit": run("git", "rev-parse", "HEAD").stdout.strip(),
        "source_state": "committed" if committed_inputs(snapshot) else "working-tree",
        "input_checksums": snapshot,
        "outcome": "running",
        "checks": {},
        "measurements": {},
        "sample_count": 1,
        "manual_effort_minutes": None,
        "manual_effort_note": "Active human effort was not timed.",
        "deployment_time_seconds": None,
        "scope_note": "Real local Kubernetes service and operator-controlled GitOps version updates; no AWS or trusted CI release delivery.",
        "screenshots": "Pending manual capture; instructions accompany each checkpoint.",
        "delivery_lock": json.loads((ROOT / "deploy/local/delivery-lock.json").read_text()),
    }
    output = ROOT / "evidence/local-delivery/verification.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    base = Settings.load(ROOT)
    database = "idp_delivery_check_" + token
    settings = replace(base, database=database)
    created_database, service_id = False, None
    processes, logs = [], []

    def spawn(name, args, env):
        log = (folder / (name + ".log")).open("w")
        process = subprocess.Popen(args, cwd=ROOT, env=env, stdout=log, stderr=log)
        logs.append(log)
        processes.append(process)
        return process

    def query(statement, parameters=()):
        with psycopg.connect(settings.conninfo("owner")) as connection:
            return connection.execute(statement, parameters).fetchone()

    def permission(verb, resource, account, namespace):
        answer = kubectl("auth", "can-i", verb, resource, "--as", account, "-n", namespace, check=False)
        if answer.returncode not in {0, 1} or answer.stdout.strip() not in {"yes", "no"}:
            raise RuntimeError("Permission check did not return a definitive decision")
        return answer.stdout.strip()

    try:
        nodes = read("nodes")["items"]
        if len(nodes) != 1 or nodes[0]["metadata"]["name"] != "idp-local-control-plane":
            raise RuntimeError("Verification requires the isolated project cluster")
        report["kubernetes_version"] = nodes[0]["status"]["nodeInfo"]["kubeletVersion"]
        report["checks"]["isolated_project_cluster"] = True
        original_context = run("kubectl", "config", "current-context").stdout.strip()
        junit = folder / "tests.xml"
        tests = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", f"--junitxml={junit}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        (folder / "tests.log").write_text(tests.stdout + tests.stderr)
        if tests.returncode:
            raise RuntimeError("Project tests failed")
        report["tests"] = {
            key: sum(int(s.get(key, 0)) for s in ET.parse(junit).getroot().findall("testsuite"))
            for key in ["tests", "failures", "errors", "skipped"]
        }
        image_start = time.monotonic()
        first, second = build_image("1.0.0"), build_image("1.1.0")
        if first["image_id"] == second["image_id"]:
            raise RuntimeError("Application version builds did not produce distinct images")
        report["images"] = [first, second]
        loaded_images = []
        for image in [first, second]:
            host = json.loads(run("docker", "image", "inspect", image["image"]).stdout)[0]
            runtime_id = json.loads(
                run("docker", "exec", "idp-local-control-plane", "crictl", "inspecti", image["image"]).stdout
            )["status"]["id"]
            node = json.loads(
                run(
                    "docker",
                    "exec",
                    "idp-local-control-plane",
                    "ctr",
                    "--namespace",
                    "k8s.io",
                    "content",
                    "get",
                    runtime_id,
                ).stdout
            )
            # Image IDs differ between these stores; compare filesystem digests and startup configuration.
            config_keys = ["Env", "Cmd", "Entrypoint", "User", "WorkingDir", "ExposedPorts", "Labels"]
            matches = (
                host["RootFS"]["Layers"] == node["rootfs"]["diff_ids"]
                and all(
                    (host["Config"].get(k) or None) == (node["config"].get(k) or None) for k in config_keys
                )
                and host["Architecture"] == node["architecture"]
                and host["Os"] == node["os"]
            )
            if host["Id"] != image["image_id"] or not matches:
                raise RuntimeError("Loaded node image content differs from the recorded build")
            loaded_images.append(
                {
                    "version": image["version"],
                    "docker_id": image["image_id"],
                    "node_id": runtime_id,
                    "filesystem_and_startup_configuration_match": True,
                }
            )
        report["loaded_images"] = loaded_images
        report["checks"]["loaded_node_images_match_recorded_builds"] = True
        report["measurements"]["two_local_builds_and_node_load_seconds"] = round(
            time.monotonic() - image_start, 3
        )
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        created_database = True
        initialize(settings)
        seed_local(settings)
        api_port, temporal_port, endpoint_port = free_port(), free_port(), free_port()
        namespace = "idp-delivery-" + token
        env = {
            **os.environ,
            "CATALOG_DB": database,
            "IDP_TOKEN_FILE": str(folder / "session.json"),
            "IDP_API_URL": f"http://127.0.0.1:{api_port}",
            "TEMPORAL_ADDRESS": f"127.0.0.1:{temporal_port}",
            "TEMPORAL_NAMESPACE": namespace,
            "TEMPORAL_TASK_QUEUE": "local-delivery-check",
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
                str(temporal_port),
                "--namespace",
                namespace,
                "--db-filename",
                str(folder / "history.sqlite"),
            ],
            env,
        )
        deadline = time.monotonic() + 20
        while True:
            if server.poll() is not None:
                raise RuntimeError("Verification Temporal server exited")
            try:
                await asyncio.wait_for(Client.connect(env["TEMPORAL_ADDRESS"], namespace=namespace), 2)
                break
            except RuntimeError, TimeoutError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Temporal readiness timeout") from None
                await asyncio.sleep(0.2)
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
        spawn("worker", [sys.executable, "-m", "platform_worker.main"], env)
        spawn("dispatcher", [sys.executable, "-m", "platform_dispatcher.main"], env)
        login(env, "developer")
        accepted = json.loads(cli(env, "create", "local-delivery", "--team", "demo-team"))
        service_id, operation_id = accepted["service_id"], accepted["operation_id"]
        name = service_name(service_id)
        report["service_id"], report["operation_id"] = service_id, operation_id
        eventually(
            lambda: (
                query("SELECT execution_step FROM catalog.operations WHERE id = %s", (operation_id,))[0]
                == "waiting_deployment"
            )
        )
        revision = publish(service_id, 1, first["image"], "Deploy the initial local service")
        report["initial_git_revision"] = revision
        wait_synced(service_id, revision)
        with forward(service_id, endpoint_port) as ready:
            if ready != {"service_id": service_id, "generation": 1, "status": "ready"}:
                raise RuntimeError("Real workload identity did not match the accepted request")
            registered = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/deployment_local.py"),
                    operation_id,
                    f"http://127.0.0.1:{endpoint_port}/health/ready",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            (folder / "target-registration.log").write_text(registered.stdout + registered.stderr)
            if registered.returncode:
                raise RuntimeError("Operator target registration failed")
            eventually(
                lambda: (
                    query("SELECT state FROM catalog.operations WHERE id = %s", (operation_id,))[0]
                    == "succeeded"
                )
            )
            initial_version = httpx.get(f"http://127.0.0.1:{endpoint_port}/version", timeout=2).json()
            if initial_version["version"] != "1.0.0":
                raise RuntimeError("Unexpected initial deployed version")
        record = query(
            "SELECT accepted_at, finished_at, result, workflow_id, workflow_run_id FROM catalog.operations WHERE id = %s",
            (operation_id,),
        )
        report["initial_operation"] = {
            "accepted_at": record[0].isoformat(),
            "finished_at": record[1].isoformat(),
            "result": record[2],
            "workflow_id": record[3],
            "run_id": record[4],
        }
        report["service_provisioning_seconds"] = round((record[1] - record[0]).total_seconds(), 3)
        report["checks"]["authenticated_request_to_verified_real_workload"] = True
        baseline_result = record[2]
        start = time.monotonic()
        revision = publish(service_id, 1, second["image"], "Update the local application version")
        wait_synced(service_id, revision)
        with forward(service_id, endpoint_port):
            observed = httpx.get(f"http://127.0.0.1:{endpoint_port}/version", timeout=2).json()
            if observed["version"] != "1.1.0" or observed["service_id"] != service_id:
                raise RuntimeError("New version was not verified through the endpoint")
        report["measurements"]["local_git_update_to_verified_version_seconds"] = round(
            time.monotonic() - start, 3
        )
        report["updated_git_revision"] = revision
        report["checks"]["distinct_image_update_verified"] = True
        bad_image = "idp-python-http:" + "0" * 64
        bad_revision = publish(service_id, 1, bad_image, "Exercise an unavailable local image")
        wait_synced(service_id, bad_revision, health="Degraded", timeout=60)
        pods = read("pods", namespace=NAMESPACE)["items"]
        errors = [
            container.get("state", {}).get("waiting", {}).get("reason")
            for pod in pods
            if pod["metadata"]["labels"].get("idp.local/service-id") == service_id
            for container in pod.get("status", {}).get("containerStatuses", [])
        ]
        if "ErrImageNeverPull" not in errors:
            raise RuntimeError("Expected missing-image failure was not observed")
        with forward(service_id, endpoint_port):
            if httpx.get(f"http://127.0.0.1:{endpoint_port}/version", timeout=2).json()["version"] != "1.1.0":
                raise RuntimeError("Failed update removed the healthy previous version")
        report["invalid_image"] = {
            "git_revision": bad_revision,
            "waiting_reason": "ErrImageNeverPull",
            "health": "Degraded",
            "previous_version": "1.1.0",
        }
        report["checks"]["invalid_update_preserves_previous_ready_version"] = True
        start = time.monotonic()
        revision = publish(service_id, 1, second["image"], "Restore the working local image")
        wait_synced(service_id, revision)
        report["measurements"]["invalid_image_recovery_seconds"] = round(time.monotonic() - start, 3)
        report["checks"]["git_repair_restores_healthy_revision"] = True
        forbidden = WORKTREE / "services" / service_id / "forbidden-role.json"
        forbidden.write_text(
            json.dumps(
                {
                    "apiVersion": "rbac.authorization.k8s.io/v1",
                    "kind": "Role",
                    "metadata": {"name": "unapproved-role", "namespace": NAMESPACE},
                    "rules": [],
                }
            )
        )
        restricted_revision = commit_source("Check the application resource boundary")
        refresh(service_id)

        def resource_denied():
            conditions = read("application", name, "argocd").get("status", {}).get("conditions", [])
            return any("not permitted" in c.get("message", "").lower() for c in conditions)

        eventually(resource_denied)
        if kubectl(
            "get", "role", "unapproved-role", "-n", NAMESPACE, "--ignore-not-found", "-o", "name"
        ).stdout.strip():
            raise RuntimeError("Unapproved role was created")
        report["checks"]["app_project_rejects_role_manifest"] = True
        report["rejected_resource_revision"] = restricted_revision
        forbidden.unlink()
        revision = commit_source("Remove the unapproved resource fixture")
        refresh(service_id)
        wait_synced(service_id, revision)
        controller = "system:serviceaccount:argocd:argocd-application-controller"
        app_account = "system:serviceaccount:" + NAMESPACE + ":" + name
        decisions = {
            "controller_manages_local_deployments": permission(
                "patch", "deployments.apps", controller, NAMESPACE
            ),
            "controller_cannot_read_system_secrets": permission("get", "secrets", controller, "kube-system"),
            "controller_cannot_read_application_secrets": permission("get", "secrets", controller, NAMESPACE),
            "controller_cannot_create_roles": permission(
                "create", "roles.rbac.authorization.k8s.io", controller, NAMESPACE
            ),
            "application_cannot_read_secrets": permission("get", "secrets", app_account, NAMESPACE),
            "application_cannot_change_deployments": permission(
                "patch", "deployments.apps", app_account, NAMESPACE
            ),
        }
        if list(decisions.values()) != ["yes", "no", "no", "no", "no", "no"]:
            raise RuntimeError("Local permission boundaries do not match the intended rules")
        report["permission_decisions"] = decisions
        report["checks"]["runtime_permission_denials_verified"] = True
        invalid_pod = {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": "restricted-admission-check", "namespace": NAMESPACE},
            "spec": {
                "containers": [
                    {"name": "app", "image": first["image"], "securityContext": {"privileged": True}}
                ]
            },
        }
        denied = kubectl("apply", "--dry-run=server", "-f", "-", input=json.dumps(invalid_pod), check=False)
        if denied.returncode == 0 or "violates PodSecurity" not in denied.stderr:
            raise RuntimeError("Restricted admission did not reject a privileged pod")
        report["checks"]["privileged_workload_rejected_by_admission"] = True
        start = time.monotonic()
        kubectl("scale", "deployment", name, "-n", NAMESPACE, "--replicas=0")
        eventually(lambda: read("deployment", name, NAMESPACE)["spec"]["replicas"] == 1)
        kubectl("rollout", "status", "deployment/" + name, "-n", NAMESPACE, "--timeout=60s", timeout=65)
        with forward(service_id, endpoint_port):
            if httpx.get(f"http://127.0.0.1:{endpoint_port}/version", timeout=2).json()["version"] != "1.1.0":
                raise RuntimeError("Drift recovery did not restore the desired application")
        report["measurements"]["replica_drift_recovery_seconds"] = round(time.monotonic() - start, 3)
        report["checks"]["argo_self_heals_replica_drift"] = True
        if (
            query("SELECT result FROM catalog.operations WHERE id = %s", (operation_id,))[0]
            != baseline_result
        ):
            raise RuntimeError("Later local updates changed the completed request result")
        report["checks"]["later_local_updates_preserve_initial_operation_history"] = True
        start = time.monotonic()
        report["cleanup_git_revision"] = remove(service_id)
        report["measurements"]["local_workload_deletion_seconds"] = round(time.monotonic() - start, 3)
        report["checks"]["application_and_dependents_removed"] = True
        if remove(service_id) != report["cleanup_git_revision"]:
            raise RuntimeError("Repeated cleanup changed the desired source")
        report["checks"]["repeated_workload_cleanup_is_safe"] = True
        service_id = None
        if run("kubectl", "config", "current-context").stdout.strip() != original_context:
            raise RuntimeError("Other Kubernetes contexts were changed")
        report["checks"]["other_kubernetes_context_unchanged"] = True
        if inputs() != snapshot:
            raise RuntimeError("Verification source changed during the experiment")
        report["checks"]["source_unchanged_during_check"] = True
        report["outcome"] = "passed"
    except Exception as error:
        report["outcome"], report["error_type"] = "failed", type(error).__name__
        raise
    finally:
        cleanup_errors = []
        if service_id:
            try:
                remove(service_id)
            except Exception as error:
                cleanup_errors.append(type(error).__name__)
        for process in reversed(processes):
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        for log in logs:
            log.close()
        report["temporary_catalog_removed"] = False
        if created_database:
            try:
                with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
                    connection.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                    )
                report["temporary_catalog_removed"] = True
            except Exception as error:
                cleanup_errors.append(type(error).__name__)
        (folder / "session.json").unlink(missing_ok=True)
        report["verification_processes_stopped"] = all(p.poll() is not None for p in processes)
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        if cleanup_errors:
            report["outcome"], report["cleanup_errors"] = "failed", cleanup_errors
        output.write_text(json.dumps(report, indent=2) + "\n")
        if cleanup_errors:
            raise RuntimeError("Local delivery cleanup failed")
    print(
        "Verified real local delivery and failure recovery. Reviewed report: evidence/local-delivery/verification.json"
    )


if __name__ == "__main__":
    asyncio.run(verify())
