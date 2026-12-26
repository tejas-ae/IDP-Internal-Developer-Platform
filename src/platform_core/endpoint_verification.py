"""Verify an exact release, then persist evidence and a retryable workflow notification."""

import ipaddress
import json
import re
import socket
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from temporalio.client import WorkflowExecutionStatus

from platform_core.application_delivery import WRITE_ID, identity
from platform_core.local_manifests import service_name
from platform_core.templates import FORMATS
from platform_core.workflow_models import execution_protocol

# The web service of the platform answers here with its own identity. An app of a developer names its path.
READY = "/health/ready"


class EndpointRejected(RuntimeError):
    pass


def base_address(endpoint):
    """The address that people open: without the path that only shows whether the service is ready."""
    url = urlsplit(endpoint)
    return url.scheme + "://" + url.netloc


def target_address(endpoint, profile, resolver=socket.getaddrinfo):
    url = urlsplit(endpoint)
    own = profile == "aws_app"
    if (
        url.scheme != "http"
        or url.username
        or url.password
        or url.query
        or url.fragment
        or (not re.fullmatch(FORMATS["path"], url.path) if own else url.path != READY)
    ):
        raise EndpointRejected("endpoint_outside_selected_profile")
    try:
        port = url.port or 80
    except ValueError:
        raise EndpointRejected("invalid_endpoint_port") from None
    if profile == "local_fixture":
        if url.hostname != "127.0.0.1" or url.port is None or not 1 <= port <= 65535:
            raise EndpointRejected("invalid_local_fixture_endpoint")
        addresses = ["127.0.0.1"]
    elif profile in {"aws_http", "aws_app"}:
        if port != 80 or not re.fullmatch(
            r"[a-z0-9-]+\.(?:us-east-1\.elb|elb\.us-east-1)\.amazonaws\.com", url.hostname or ""
        ):
            raise EndpointRejected("invalid_public_aws_endpoint")
        addresses = sorted(
            {x[4][0] for x in resolver(url.hostname, port, family=socket.AF_INET, type=socket.SOCK_STREAM)}
        )
        if not addresses or any(
            not isinstance(ipaddress.ip_address(x), ipaddress.IPv4Address)
            or not ipaddress.ip_address(x).is_global
            for x in addresses
        ):
            raise EndpointRejected("public_endpoint_resolved_outside_global_addresses")
    else:
        raise EndpointRejected("unknown_endpoint_profile")
    address = addresses[0]
    literal = "[" + address + "]" if ":" in address else address
    # Connect to the validated literal; do not resolve the hostname again at connection time.
    return "http://" + literal + ":" + str(port), url.netloc


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise EndpointRejected("duplicate_endpoint_json_key")
        value[key] = item
    return value


def answers(client, url, host, deadline):
    """Whether an app says 200 at the path that its developer named. What it says is its own business."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return False
    with client.stream(
        "GET", url, headers={"Host": host}, timeout=min(4, remaining), follow_redirects=False
    ) as response:
        return response.status_code == 200


def release_response(client, url, host, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise EndpointRejected("endpoint_probe_deadline_exceeded")
    with client.stream(
        "GET", url, headers={"Host": host}, timeout=min(3, remaining), follow_redirects=False
    ) as response:
        if response.status_code != 200:
            raise EndpointRejected("endpoint_not_ready")
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > 32768 or time.monotonic() > deadline:
                raise EndpointRejected("endpoint_response_outside_bounds")
    try:
        value = json.loads(body, object_pairs_hook=unique_object)
    except ValueError, UnicodeError:
        raise EndpointRejected("invalid_endpoint_json") from None
    if not isinstance(value, dict) or type(value.get("generation")) is not int:
        raise EndpointRejected("invalid_endpoint_identity")
    return value


def probe_release(snapshot, client=None, resolver=socket.getaddrinfo):
    base, host = target_address(snapshot["endpoint"], snapshot["profile"], resolver)
    if client is None:
        with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as endpoint_client:
            return _probe(snapshot, endpoint_client, base, host)
    return _probe(snapshot, client, base, host)


def _probe(snapshot, client, base, host):
    deadline = time.monotonic() + 8
    if snapshot["profile"] == "aws_app":
        path = urlsplit(snapshot["endpoint"]).path
        if not answers(client, base + path, host, deadline):
            raise EndpointRejected("endpoint_not_ready")
        return {"answer": {"path": path, "status": 200}}
    ready = release_response(client, base + "/health/ready", host, deadline)
    version = release_response(client, base + "/version", host, deadline)
    expected = {"service_id": snapshot["service_id"], "generation": snapshot["generation"]}
    if ready != expected | {"status": "ready"} or version != expected | {
        "version": "build-" + snapshot["source_commit"][:12]
    }:
        raise EndpointRejected("endpoint_release_identity_mismatch")
    return {"ready": ready, "version": version}


class ApplicationObserver:
    def __init__(self, client, service_id):
        self.client = client
        self.name = service_name(service_id)
        self.path = "/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/" + self.name

    def read(self):
        deadline = time.monotonic() + 4
        with self.client.stream("GET", self.path, timeout=3, follow_redirects=False) as response:
            if response.status_code != 200:
                raise EndpointRejected("selected_application_read_unavailable")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 1048576 or time.monotonic() > deadline:
                    raise EndpointRejected("selected_application_response_outside_bounds")
        try:
            return json.loads(body, object_pairs_hook=unique_object)
        except ValueError, UnicodeError:
            raise EndpointRejected("invalid_application_observation") from None


def check_application(snapshot, value):
    metadata = identity(value, snapshot["manifest"]["metadata"]["name"])
    status = value.get("status", {})
    annotations = snapshot["manifest"]["metadata"]["annotations"] | {
        WRITE_ID: snapshot["application_write_id"]
    }
    if (
        metadata["uid"] != snapshot["anchor_uid"]
        or metadata.get("deletionTimestamp")
        or metadata.get("labels", {}).get("idp.local/owner") != "aws-delivery"
        or metadata.get("annotations", {}).get("argocd.argoproj.io/skip-reconcile") == "true"
        or value.get("spec") != snapshot["manifest"]["spec"]
        or any(metadata.get("annotations", {}).get(k) != v for k, v in annotations.items())
        or status.get("sync", {}).get("status") != "Synced"
        or status.get("sync", {}).get("revision") != snapshot["git_commit"]
        or status.get("health", {}).get("status") != "Healthy"
        or status.get("conditions")
    ):
        raise EndpointRejected("selected_application_not_healthy_at_exact_release")
    return metadata["resourceVersion"]


def running_images(pods):
    """The images that really run, as the machine reports them for every Pod, also for one that is ending.

    Argo CD does not know them here. It may read Pods only where it deploys, and then it leaves them out.
    """
    reported = [
        c.get("imageID", "") for pod in pods for c in pod.get("status", {}).get("containerStatuses", [])
    ]
    return sorted({image.rpartition("@")[2] for image in reported})


class EndpointCatalog:
    def __init__(self, pool):
        self.pool = pool

    def snapshot(self, operation):
        with self.pool.connection() as c:
            value = c.execute("SELECT catalog.endpoint_snapshot(%s)", (operation,)).fetchone()[0]
        if value is None:
            raise EndpointRejected("operator_endpoint_selection_required")
        if (
            value["state"] != "running"
            or value["desired_state"] != "present"
            or value["generation"] != value["service_generation"]
            or value["application_write_state"] != "applied"
        ):
            raise EndpointRejected("stale_endpoint_request")
        return value

    def admit(self, operation, proof, observed):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.admit_endpoint_observation(%s,%s::jsonb,%s)",
                (operation, json.dumps(proof), observed),
            ).fetchone()[0]

    def pending(self, namespace):
        with self.pool.connection() as c:
            return [
                r[0]
                for r in c.execute("SELECT catalog.pending_completion_notifications(%s,100)", (namespace,))
            ]

    def acknowledge(self, observation):
        with self.pool.connection() as c:
            c.execute("SELECT catalog.ack_completion_notification(%s)", (observation,))


def verify_release(
    catalog, operation, application_api, endpoint_client=None, resolver=socket.getaddrinfo, pods=lambda: []
):
    """`pods` reads the Pods of this service. Only an app of a developer needs that."""
    observed = datetime.now(UTC)
    started = time.monotonic()
    snapshot = catalog.snapshot(operation)
    if application_api.name != snapshot["manifest"]["metadata"]["name"]:
        raise EndpointRejected("application_observer_target_mismatch")
    check_application(snapshot, application_api.read())
    answer = probe_release(snapshot, endpoint_client, resolver)
    resource_version = check_application(snapshot, application_api.read())
    if app := snapshot.get("app"):
        # An app does not tell which version it is. The images of its Pods do.
        answer |= {"images": running_images(pods())}
        answer |= {"app_repository": app["repository"], "app_commit": app["commit"]}
        if answer["images"] != [snapshot["image_digest"]]:
            raise EndpointRejected("another_image_is_still_running")
    if time.monotonic() - started > 12:
        raise EndpointRejected("deployment_observation_interval_exceeded")
    proof = {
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
        "application_resource_version": resource_version,
        "argo_revision": snapshot["git_commit"],
        "argo_health": "Healthy",
        **answer,
    }
    # The server locks and rechecks intent after both network observations.
    return catalog.admit(operation, proof, observed)


async def notify_completions(catalog, client, database, namespace, after_signal=None):
    delivered = 0
    for row in catalog.pending(namespace):
        if row["namespace"] != namespace:
            raise EndpointRejected("notification_namespace_mismatch")
        handle = client.get_workflow_handle(row["workflow_id"], run_id=row["run_id"])
        description = await handle.describe(rpc_timeout=timedelta(seconds=3))
        if row["workflow_type"] not in {
            "ServiceRequestWorkflowV1",
            "AwsServiceRequestWorkflowV1",
            "AwsServiceReleaseWorkflowV1",
        }:
            raise EndpointRejected("unsupported_notification_execution_profile")
        try:
            protocol = execution_protocol(row["workflow_type"])
        except ValueError:
            raise EndpointRejected("unsupported_notification_execution_profile") from None
        memo = {
            "operation_id": row["operation_id"],
            "generation": row["generation"],
            "catalog": database,
            "protocol": protocol,
        }
        if (
            description.workflow_type != row["workflow_type"]
            or description.run_id != row["run_id"]
            or await description.memo() != memo
        ):
            raise EndpointRejected("notification_workflow_binding_mismatch")
        if description.status == WorkflowExecutionStatus.RUNNING:
            await handle.signal("deployment_ready", rpc_timeout=timedelta(seconds=3))
            if after_signal is not None:
                await after_signal(row)
        elif row["operation_state"] not in {"succeeded", "failed", "cancelled"}:
            raise EndpointRejected("workflow_closed_before_catalog_result")
        catalog.acknowledge(row["observation_id"])
        delivered += 1
    return delivered
