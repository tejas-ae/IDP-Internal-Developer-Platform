"""Conditional updates to operator-created Applications, with durable writer recovery."""

import json
import re
import ssl
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

import httpx

from platform_core.cloud_delivery import CONTROL, OWNER, application
from platform_core.local_manifests import service_name
from platform_core.own_app import source_url

WRITE_ID = "idp.local/application-write-id"


@contextmanager
def application_client(profile):
    path = Path(profile).resolve(strict=True)
    if not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("The application connection profile must be private")
    values = json.loads(path.read_text())
    if set(values) != {"server", "ca_file", "token_file"}:
        raise ValueError("Use the maintained Application connection profile")
    address = urlparse(values["server"])
    if (
        address.scheme != "https"
        or not address.hostname
        or address.username
        or address.password
        or address.path not in {"", "/"}
        or address.query
        or address.fragment
    ):
        raise ValueError("An operator-selected HTTPS Kubernetes API is required")
    token_path = Path(values["token_file"]).resolve(strict=True)
    ca_path = Path(values["ca_file"])
    if not token_path.is_file() or token_path.stat().st_mode & 0o077 or not ca_path.is_absolute():
        raise ValueError("Use a private token file and explicit CA path")
    token = token_path.read_text().strip()
    if not token or any(c.isspace() for c in token):
        raise ValueError("Invalid Application token file")
    with httpx.Client(
        base_url=values["server"].rstrip("/"),
        verify=ssl.create_default_context(cafile=str(ca_path)),
        headers={"Authorization": "Bearer " + token},
        timeout=httpx.Timeout(10, connect=3),
        trust_env=False,
        follow_redirects=False,
    ) as client:
        yield client


def identity(value, name):
    metadata = value.get("metadata") if isinstance(value, dict) else None
    if (
        not isinstance(value, dict)
        or not isinstance(metadata, dict)
        or value.get("apiVersion") != "argoproj.io/v1alpha1"
        or value.get("kind") != "Application"
        or value.get("metadata", {}).get("name") != name
        or value["metadata"].get("namespace") != CONTROL
        or any(
            not isinstance(value["metadata"].get(k), str) or not value["metadata"][k]
            for k in ("uid", "resourceVersion")
        )
    ):
        raise ValueError("Invalid Application observation")
    return value["metadata"]


def select_manifest(snapshot, account, anchor):
    desired = application(snapshot, account)
    metadata = identity(anchor, desired["metadata"]["name"])
    if metadata.get("deletionTimestamp") or metadata.get("labels", {}).get("idp.local/owner") != OWNER:
        raise ValueError("A retained, operator-owned Application anchor is required")
    # A branch can advance independently; this write selects one published revision.
    desired["spec"]["source"]["targetRevision"] = snapshot["publication"]["candidate_commit"]
    desired["metadata"]["annotations"] = {
        "idp.local/operation-id": snapshot["operation_id"],
        "idp.local/generation": str(snapshot["generation"]),
        "idp.local/source-commit": snapshot["source_commit"],
        "idp.local/image-digest": snapshot["image_digest"],
    }
    if app := snapshot.get("app"):
        desired["metadata"]["annotations"] |= {
            "idp.local/app-source": source_url(app["repository"]),
            "idp.local/app-commit": app["commit"],
        }
    return metadata["uid"], desired


def write_patch(selection, pending):
    marker = str(UUID(pending["id"]))
    if pending["operation_id"] != selection["operation_id"] or pending["state"] != "writing":
        raise ValueError("An unresolved selected write is required")
    annotations = selection["manifest"]["metadata"]["annotations"] | {WRITE_ID: marker}
    return [
        {"op": "test", "path": "/metadata/uid", "value": selection["anchor_uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": pending["expected_version"]},
        # Replace the annotation map atomically; extra annotations do not authorize a write.
        {"op": "add", "path": "/metadata/annotations", "value": annotations},
        {"op": "replace", "path": "/spec", "value": deepcopy(selection["manifest"]["spec"])},
    ]


def observation(value, name):
    if value is None:
        return None
    identity(value, name)
    # Status/errors and managedFields can contain unrelated or sensitive diagnostics.
    return {
        "apiVersion": value["apiVersion"],
        "kind": value["kind"],
        "metadata": {
            k: deepcopy(v)
            for k, v in value["metadata"].items()
            if k
            in {"name", "namespace", "uid", "resourceVersion", "labels", "annotations", "deletionTimestamp"}
        },
        "spec": deepcopy(value.get("spec")),
    }


class ApplicationCatalog:
    def __init__(self, pool):
        self.pool = pool

    def snapshot(self, operation):
        with self.pool.connection() as c:
            value = c.execute("SELECT catalog.application_snapshot(%s)", (operation,)).fetchone()[0]
        if value is None:
            raise RuntimeError("operator_selected_application_required")
        return value

    def reserve(self, operation, uid, version):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.reserve_application_write(%s,%s,%s)", (operation, uid, version)
            ).fetchone()[0]

    def resolve(self, write_id, observed):
        with self.pool.connection() as c:
            return c.execute(
                "SELECT catalog.resolve_application_write(%s,%s::jsonb)",
                (write_id, json.dumps(observed)),
            ).fetchone()[0]


class ApplicationApi:
    """The caller supplies TLS/authentication; the client can only get or patch one named resource."""

    def __init__(self, client: httpx.Client, service_id):
        self.client = client
        self.name = service_name(str(UUID(service_id)))
        self.path = "/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/" + self.name

    def read(self):
        response = self.client.get(self.path, follow_redirects=False)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RuntimeError("application_read_unavailable_keep_writer_blocked")
        return observation(response.json(), self.name)

    def patch(self, patch):
        response = self.client.patch(
            self.path,
            content=json.dumps(patch),
            headers={"Content-Type": "application/json-patch+json"},
            follow_redirects=False,
        )
        # A failed or lost response alone never resolves the durable gate.
        if response.status_code not in {200, 404, 409, 422}:
            raise RuntimeError("application_patch_outcome_requires_readback")


def publish_application(catalog, operation, api):
    selection = catalog.snapshot(operation)
    if api.name != selection["manifest"]["metadata"]["name"]:
        raise ValueError("Application target mismatch")
    pending = selection["write"]
    if pending is not None and pending["state"] == "applied":
        return pending
    current = api.read()
    if pending is None or pending["state"] == "conflicted":
        if current is None:
            raise RuntimeError("operator_application_anchor_missing")
        metadata = identity(current, api.name)
        if metadata.get("deletionTimestamp") or metadata.get("labels", {}).get("idp.local/owner") != OWNER:
            raise RuntimeError("operator_application_anchor_unavailable")
        # The database rechecks current service intent after the network read.
        pending = catalog.reserve(operation, metadata["uid"], metadata["resourceVersion"])
        if pending["state"] == "applied":
            return pending
    if (
        current is not None
        and current["metadata"]["uid"] == selection["anchor_uid"]
        and current["metadata"]["resourceVersion"] == pending["expected_version"]
        and not current["metadata"].get("deletionTimestamp")
    ):
        api.patch(write_patch(selection, pending))
        current = api.read()
    # An unchanged version is uncertainty, never proof that a request was not accepted.
    return catalog.resolve(pending["id"], current)


def publish_until_applied(catalog, operation, api, attempts=5):
    """Argo CD writes into the same object, most of all while a version is not healthy.

    A write that came too late was refused as a whole. So the next one can start from the newer object.
    """
    for _ in range(attempts):
        outcome = publish_application(catalog, operation, api)
        if outcome["state"] == "applied":
            return outcome
    raise RuntimeError("reconcile_original_application_write")


def publisher_role(service_id, service_account, namespace=CONTROL):
    name = service_name(str(UUID(service_id)))
    if (
        namespace != CONTROL
        or not isinstance(service_account, str)
        or len(service_account) > 63
        or not re.fullmatch(r"idp-app-[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", service_account)
    ):
        raise ValueError("An operator-selected application identity is required")
    role_name = "writer-" + name
    return [
        {
            "apiVersion": "rbac.authorization.k8s.io/v1",
            "kind": "Role",
            "metadata": {"name": role_name, "namespace": CONTROL},
            "rules": [
                {
                    "apiGroups": ["argoproj.io"],
                    "resources": ["applications"],
                    "resourceNames": [name],
                    "verbs": ["get", "patch"],
                }
            ],
        },
        {
            "apiVersion": "rbac.authorization.k8s.io/v1",
            "kind": "RoleBinding",
            "metadata": {"name": role_name, "namespace": CONTROL},
            "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": role_name},
            "subjects": [{"kind": "ServiceAccount", "name": service_account, "namespace": CONTROL}],
        },
    ]
