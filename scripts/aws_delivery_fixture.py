"""Observe a real AWS application from the admitted image and desired Git commit."""

import json
import socket
import subprocess
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import PRIVATE, write_private
from platform_core.cloud_delivery import (
    APPS,
    CONTROL,
    DIRECTORY,
    application,
    apply,
    ensure_owned,
    get,
    kube,
    own,
    policy,
)
from platform_core.cloud_system_network import PREFIX
from platform_core.git_delivery import DeliveryCatalog
from platform_core.local_manifests import service_name
from platform_core.rollout import NotHealthy, gave_up


def wait_ready(sid, revision, timeout=180):
    """Wait until this version runs. NotHealthy says that the cluster started it and that it does not work."""
    end, started = time.monotonic() + timeout, False
    while time.monotonic() < end:
        app = get("application", service_name(sid), CONTROL)
        deployment = get("deployment", service_name(sid), APPS)
        s = (app or {}).get("status", {})
        d = (deployment or {}).get("status", {})
        # From here on, the deployment that was read after the application asks for the new version.
        started = (
            deployment is not None
            and s.get("sync", {}).get("revision") == revision
            and s.get("sync", {}).get("status") == "Synced"
        )
        if (
            started
            and s.get("health", {}).get("status") == "Healthy"
            and deployment["spec"]["replicas"] == 1
            and d.get("observedGeneration") == deployment["metadata"]["generation"]
            and d.get("readyReplicas") == d.get("availableReplicas") == 1
        ):
            return app, deployment
        if started and gave_up(deployment):
            break
        time.sleep(1)
    raise (NotHealthy if started else RuntimeError)("aws_application_not_at_expected_healthy_revision")


def ready_active_pod(rows, previous_uid=None):
    active = [p for p in rows if not p["metadata"].get("deletionTimestamp")]
    if len(active) != 1:
        return None
    pod = active[0]
    if pod["metadata"]["uid"] == previous_uid or not any(
        c["type"] == "Ready" and c["status"] == "True" for c in pod.get("status", {}).get("conditions", [])
    ):
        return None
    return pod


def pods_of(sid):
    """Every Pod of this service, also one that is ending."""
    query = ["get", "pods", "-n", APPS, "-l", "idp.local/service-id=" + sid, "-o", "json"]
    return json.loads(kube(query, name="active-workload-pod").stdout)["items"]


def told_about(pods):
    """What Kubernetes noted about these Pods, for example what their checks got as an answer."""
    names = {pod["metadata"]["name"] for pod in pods}
    query = ["get", "events", "-n", APPS, "--field-selector", "involvedObject.kind=Pod", "-o", "json"]
    rows = json.loads(kube(query, name="workload-events").stdout)["items"]
    return [row.get("message", "") for row in rows if row["involvedObject"]["name"] in names]


def wait_active_pod(sid, previous_uid=None, timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        pod = ready_active_pod(pods_of(sid), previous_uid)
        if pod is not None:
            return pod
        time.sleep(1)
    raise NotHealthy("aws_workload_has_no_single_ready_active_pod")


@contextmanager
def endpoint(sid):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    path = DIRECTORY / ("endpoint-" + sid + ".log")
    with path.open("w") as log:
        path.chmod(0o600)
        process = subprocess.Popen(
            PREFIX
            + [
                "-n",
                APPS,
                "port-forward",
                "service/" + service_name(sid),
                f"{port}:8080",
                "--address",
                "127.0.0.1",
            ],
            stdout=log,
            stderr=log,
        )
        try:
            end = time.monotonic() + 15
            while time.monotonic() < end:
                if process.poll() is not None:
                    raise RuntimeError("aws_endpoint_tunnel_exited")
                try:
                    response = httpx.get(f"http://127.0.0.1:{port}/health/ready", timeout=1)
                    if response.status_code == 200:
                        yield f"http://127.0.0.1:{port}", response.json()
                        return
                except httpx.RequestError:
                    pass
                time.sleep(0.1)
            raise RuntimeError("aws_endpoint_tunnel_not_ready")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def probe_pod(sid, image, allowed):
    name = ("allowed-" if allowed else "denied-") + sid.replace("-", "")[:16]
    return own(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {
                "name": name,
                "namespace": APPS,
                "labels": {
                    "idp.local/probe-service": sid,
                    "idp.local/probe-access": "allowed" if allowed else "denied",
                },
            },
            "spec": {
                "automountServiceAccountToken": False,
                "restartPolicy": "Never",
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 10001,
                    "runAsGroup": 10001,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "probe",
                        "image": image,
                        "command": ["python", "-c", "import time;time.sleep(900)"],
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "resources": {
                            "requests": {"cpu": "10m", "memory": "16Mi"},
                            "limits": {"cpu": "100m", "memory": "48Mi"},
                        },
                    }
                ],
            },
        }
    )


def fixture_network(sid):
    target = {"idp.local/service-id": sid}
    ingress = policy(
        "allow-" + sid.replace("-", "")[:16],
        APPS,
        target,
        ingress=[
            {
                "from": [
                    {
                        "podSelector": {
                            "matchLabels": {
                                "idp.local/probe-service": sid,
                                "idp.local/probe-access": "allowed",
                            }
                        }
                    }
                ],
                "ports": [{"protocol": "TCP", "port": 8080}],
            }
        ],
    )
    outgoing = policy(
        "probe-" + sid.replace("-", "")[:16],
        APPS,
        {"idp.local/probe-service": sid},
        egress=[
            {"to": [{"podSelector": {"matchLabels": target}}], "ports": [{"protocol": "TCP", "port": 8080}]}
        ],
    )
    return [ingress, outgoing]


def run_check(settings, journal, journal_path, public=False, submit_application=None, on_public_ready=None):
    sid, op = journal["service_id"], journal["operation_id"]
    path = Path(journal["directory"]) / "aws-delivery-observation.json"
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "endpoint_access": "authenticated operator tunnel to AWS Service; no public routing",
        "application_complete": False,
        "success": False,
    }

    def require(name, value):
        result["checks"][name] = bool(value)
        write_private(path, result)
        if not value:
            raise RuntimeError("unproven_aws_delivery_" + name)

    journal["aws_delivery_active"] = True
    write_private(journal_path, journal)
    with ConnectionPool(settings.conninfo("git_publisher"), min_size=1, max_size=1) as pool:
        snapshot = DeliveryCatalog(pool).snapshot(op)
    account = json.loads((PRIVATE / "context.json").read_text())["account_id"]
    expected_image = (
        account + ".dkr.ecr.us-east-1.amazonaws.com/idp/services/" + sid + "@" + snapshot["image_digest"]
    )
    app = application(snapshot, account)
    with psycopg.connect(settings.conninfo("owner")) as c:
        row = c.execute(
            "SELECT s.generation,s.desired_state,o.state FROM catalog.services s JOIN catalog.operations o ON o.service_id=s.id WHERE o.id=%s FOR UPDATE OF s,o",
            (op,),
        ).fetchone()
        require(
            "current_admitted_request_before_operator_application",
            row == (snapshot["generation"], "present", "running" if submit_application else "accepted"),
        )
        ensure_owned(app)
        result["application_submission_started_at"] = datetime.now(UTC).isoformat()
        submission_timer = time.monotonic()
        if submit_application is None:
            apply(app)
    # The durable writer obtains its own service/operation locks; do not hold an
    # operator transaction while calling it through another database connection.
    if submit_application is not None:
        submit_application(snapshot, account)
    revision = snapshot["publication"]["candidate_commit"]
    observed, deployment = wait_ready(sid, revision)
    result["git_commit"] = revision
    require("argo_synced_healthy_at_original_git_commit", observed["status"]["sync"]["revision"] == revision)
    actual = deployment["spec"]["template"]["spec"]
    require(
        "private_repository_binding_preserves_admitted_digest",
        actual["containers"][0]["image"] == expected_image
        and actual["automountServiceAccountToken"] is False,
    )
    pods = json.loads(
        kube(
            ["get", "pods", "-n", APPS, "-l", "idp.local/service-id=" + sid, "-o", "json"],
            name="application-pods",
        ).stdout
    )["items"]
    require(
        "running_container_reports_expected_registry_digest",
        len(pods) == 1
        and pods[0]["status"]["containerStatuses"][0]["ready"]
        and pods[0]["status"]["containerStatuses"][0]["imageID"].endswith("@" + snapshot["image_digest"]),
    )
    result["pod_uid"] = pods[0]["metadata"]["uid"]
    expected = {
        "service_id": sid,
        "generation": snapshot["generation"],
        "version": "build-" + snapshot["source_commit"][:12],
    }
    with endpoint(sid) as (url, ready):
        version = httpx.get(url + "/version", timeout=3)
        result["endpoint_response"] = version.json()
        require(
            "aws_endpoint_returns_exact_service_generation_and_baked_source",
            ready == {"service_id": sid, "generation": snapshot["generation"], "status": "ready"}
            and version.status_code == 200
            and version.json() == expected,
        )
    result["first_verified_endpoint_at"] = datetime.now(UTC).isoformat()
    result["submission_to_verified_endpoint_seconds"] = time.monotonic() - submission_timer
    denials = {}
    for namespace, kind in [("kube-system", "secrets"), (APPS, "secrets"), (APPS, "roles")]:
        r = kube(
            [
                "get",
                kind,
                "-n",
                namespace,
                "--as=system:serviceaccount:argocd:argocd-application-controller",
                "-o",
                "name",
            ],
            name="permission-" + namespace + "-" + kind,
            check=False,
        )
        denials[namespace + "/" + kind] = r.returncode != 0 and "Forbidden" in r.stderr
    result["controller_denials"] = denials
    denied_role = kube(
        [
            "create",
            "role",
            "denied-" + sid.replace("-", "")[:16],
            "-n",
            APPS,
            "--verb=get",
            "--resource=secrets",
            "--dry-run=server",
            "--as=system:serviceaccount:argocd:argocd-application-controller",
        ],
        name="permission-create-role",
        check=False,
    )
    denials["create_rbac"] = denied_role.returncode != 0 and "Forbidden" in denied_role.stderr
    require("controller_cannot_read_unrelated_secrets_or_manage_rbac", all(denials.values()))
    policies = fixture_network(sid)
    for value in policies:
        ensure_owned(value)
        apply(value)
    probes = [probe_pod(sid, expected_image, True), probe_pod(sid, expected_image, False)]
    for value in probes:
        ensure_owned(value)
        apply(value)
        kube(
            [
                "wait",
                "--for=condition=Ready",
                "pod/" + value["metadata"]["name"],
                "-n",
                APPS,
                "--timeout=90s",
            ],
            name="probe-ready",
            timeout=100,
        )
    address = get("service", service_name(sid), APPS)["spec"]["clusterIP"]
    code = f"import http.client,json; c=http.client.HTTPConnection({address!r},8080,timeout=2);c.request('GET','/version');r=c.getresponse();print(json.dumps({{'status':r.status,'body':json.loads(r.read())}}))"
    allowed = kube(
        ["exec", "-n", APPS, probes[0]["metadata"]["name"], "--", "python", "-c", code], name="allowed-http"
    )
    answer = json.loads(allowed.stdout)
    require("allowed_pod_reaches_the_aws_service", answer == {"status": 200, "body": expected})
    denied = kube(
        ["exec", "-n", APPS, probes[1]["metadata"]["name"], "--", "python", "-c", code],
        name="denied-http",
        check=False,
    )
    require("unapproved_pod_http_times_out", denied.returncode != 0 and "TimeoutError" in denied.stderr)
    metadata = "import http.client; c=http.client.HTTPConnection('169.254.169.254',80,timeout=2);c.request('GET','/latest/meta-data/');c.getresponse()"
    blocked = kube(
        ["exec", "-n", APPS, "deployment/" + service_name(sid), "--", "python", "-c", metadata],
        name="application-metadata",
        check=False,
    )
    require(
        "application_metadata_http_times_out", blocked.returncode != 0 and "TimeoutError" in blocked.stderr
    )
    fault = datetime.now(UTC)
    timer = time.monotonic()
    kube(
        ["scale", "deployment/" + service_name(sid), "-n", APPS, "--replicas=0"], name="inject-replica-drift"
    )
    kube(
        [
            "annotate",
            "application",
            service_name(sid),
            "-n",
            CONTROL,
            "argocd.argoproj.io/refresh=hard",
            "--overwrite",
        ],
        name="refresh-drift",
    )
    wait_ready(sid, revision)
    with endpoint(sid) as (url, _):
        repaired = httpx.get(url + "/version", timeout=3)
        require(
            "argo_repairs_replica_drift_and_verifies_endpoint",
            repaired.status_code == 200 and repaired.json() == expected,
        )
    result["drift_recovery"] = {
        "injected_at": fault.isoformat(),
        "restored_at": datetime.now(UTC).isoformat(),
        "seconds": time.monotonic() - timer,
    }
    write_private(path, result)
    current_pod = wait_active_pod(sid)
    old_uid = current_pod["metadata"]["uid"]
    fault = datetime.now(UTC)
    timer = time.monotonic()
    kube(
        ["delete", "pod", current_pod["metadata"]["name"], "-n", APPS, "--wait=true", "--timeout=60s"],
        name="inject-pod-loss",
        timeout=70,
    )
    replacement = wait_active_pod(sid, old_uid)
    with endpoint(sid) as (url, _):
        response = httpx.get(url + "/version", timeout=3)
        require(
            "kubernetes_replaces_lost_pod_and_endpoint_matches_release",
            response.status_code == 200
            and response.json() == expected
            and replacement["status"]["containerStatuses"][0]["imageID"].endswith(
                "@" + snapshot["image_digest"]
            ),
        )
    result["pod_replacement"] = {
        "injected_at": fault.isoformat(),
        "verified_at": datetime.now(UTC).isoformat(),
        "seconds": time.monotonic() - timer,
        "old_uid": old_uid,
        "replacement_uid": replacement["metadata"]["uid"],
    }
    write_private(path, result)
    if public:
        from public_routing_fixture import run_check as check_public

        result["public_routing"] = check_public(
            journal, journal_path, expected, snapshot["image_digest"], on_verified=on_public_ready
        )
        result["application_complete"] = (
            result["public_routing"].get("workflow_completion", {}).get("success") is True
        )
        write_private(path, result)
    for value in probes + policies:
        kube(
            ["delete", value["kind"], value["metadata"]["name"], "-n", APPS, "--wait=true", "--timeout=60s"],
            name="remove-probe",
            timeout=70,
        )
    kube(
        ["delete", "application", service_name(sid), "-n", CONTROL, "--wait=true", "--timeout=120s"],
        name="remove-application",
        timeout=130,
    )
    remaining = json.loads(
        kube(
            [
                "get",
                "deployment,replicaset,pod,service,serviceaccount",
                "-n",
                APPS,
                "-l",
                "idp.local/service-id=" + sid,
                "-o",
                "json",
            ],
            name="removed-inventory",
        ).stdout
    )["items"]
    require(
        "owned_application_and_dependents_removed_before_registry_cleanup",
        not remaining and get("application", service_name(sid), CONTROL) is None,
    )
    journal["aws_delivery_active"] = False
    write_private(journal_path, journal)
    result.update(
        finished_at=datetime.now(UTC).isoformat(),
        success=all(result["checks"].values()),
        manual_effort_seconds=None,
        manual_baseline_seconds=None,
        public_endpoint_verified=False,
    )
    write_private(path, result)
    return result
