"""Isolated operator tooling for local Kubernetes and GitOps experiments."""

import hashlib
import json
import re
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

from platform_core.local_manifests import NAMESPACE, REPOSITORY, application, manifests, service_name

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / ".local/delivery"
CONFIG = ROOT / ".local/kubeconfig"
REPOS = ROOT / ".local/gitops/repos"
WORKTREE = ROOT / ".local/gitops/worktree"
CLUSTER = "idp-local"


def run(*args, cwd=ROOT, input=None, timeout=300, check=True):
    result = subprocess.run(args, cwd=cwd, input=input, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr.strip()[-1800:]}")
    return result


def kubectl(*args, **kwargs):
    if not CONFIG.is_file():
        raise RuntimeError("Create the isolated project cluster first")
    return run("kubectl", "--kubeconfig", str(CONFIG), "--context", "kind-idp-local", *args, **kwargs)


def apply(value):
    kubectl("apply", "-f", "-", input=json.dumps(value))


def read(kind, name=None, namespace=None):
    args = ["get", kind]
    if name:
        args.append(name)
    if namespace:
        args += ["-n", namespace]
    return json.loads(kubectl(*args, "-o", "json").stdout)


def initialize_source():
    REPOS.mkdir(parents=True, exist_ok=True)
    REPOS.chmod(0o755)
    PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    bare = REPOS / "platform.git"
    if not bare.exists():
        run("git", "init", "--bare", "--initial-branch=main", str(bare))
    if not WORKTREE.exists():
        run("git", "clone", str(bare), str(WORKTREE))
        for option in ["user.name", "user.email"]:
            value = run("git", "config", "--get", option).stdout.strip()
            if not value:
                raise RuntimeError("Set the verified repository commit identity first")
            run("git", "config", option, value, cwd=WORKTREE)
        (WORKTREE / "README.md").write_text(
            "# Local desired application configuration\n\nDisposable GitOps source for local delivery checks.\n"
        )
        commit_source("Initialize local application configuration")


def commit_source(message):
    run("git", "add", "-A", cwd=WORKTREE)
    changed = run("git", "diff", "--cached", "--quiet", cwd=WORKTREE, check=False)
    if changed.returncode == 1:
        run("git", "commit", "-m", message, cwd=WORKTREE)
        run("git", "push", "origin", "main", cwd=WORKTREE)
    elif changed.returncode != 0:
        raise RuntimeError("Cannot inspect local Git changes")
    return run("git", "rev-parse", "HEAD", cwd=WORKTREE).stdout.strip()


def create_cluster():
    initialize_source()
    clusters = run("kind", "get", "clusters").stdout.splitlines()
    if CLUSTER in clusters:
        if not CONFIG.is_file():
            raise RuntimeError(
                "Existing project cluster has no private configuration; inspect before adoption"
            )
        kubectl("wait", "--for=condition=Ready", "nodes", "--all", "--timeout=60s")
        return
    lock = json.loads((ROOT / "deploy/local/delivery-lock.json").read_text())
    configuration = {
        "kind": "Cluster",
        "apiVersion": "kind.x-k8s.io/v1alpha4",
        "name": CLUSTER,
        "networking": {"apiServerAddress": "127.0.0.1"},
        "nodes": [
            {
                "role": "control-plane",
                "image": lock["kind_node"],
                "extraMounts": [{"hostPath": str(REPOS), "containerPath": "/gitops", "readOnly": True}],
            }
        ],
    }
    path = PRIVATE / "kind.json"
    path.write_text(json.dumps(configuration, indent=2))
    run(
        "kind",
        "create",
        "cluster",
        "--name",
        CLUSTER,
        "--config",
        str(path),
        "--kubeconfig",
        str(CONFIG),
        "--wait",
        "120s",
        timeout=360,
    )
    CONFIG.chmod(0o600)
    kubectl("wait", "--for=condition=Ready", "nodes", "--all", "--timeout=60s")


def download_manifests():
    lock = json.loads((ROOT / "deploy/local/delivery-lock.json").read_text())
    folder = PRIVATE / "argocd"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with httpx.Client(timeout=30) as client:
        for name, expected in lock["upstream_checksums"].items():
            response = client.get(
                f"https://raw.githubusercontent.com/argoproj/argo-cd/{lock['argocd_version']}/manifests/{name}"
            )
            response.raise_for_status()
            if hashlib.sha256(response.content).hexdigest() != expected:
                raise RuntimeError("Upstream Argo CD manifest checksum changed")
            text = response.text
            if name == "namespace-install.yaml":
                observed = set(re.findall(r"^\s+image:\s*(\S+)", text, re.M))
                if observed != set(lock["images"]):
                    raise RuntimeError("Argo CD manifest contains an unrecorded image")
                for original, pinned in lock["images"].items():
                    text = text.replace("image: " + original, "image: " + pinned)
            (folder / Path(name).name).write_text(text)
    return lock, folder


def install_delivery():
    lock, folder = download_manifests()
    for name in ["argocd", NAMESPACE]:
        labels = {"idp.local/owner": "local-delivery"}
        if name == NAMESPACE:
            labels.update(
                {
                    "pod-security.kubernetes.io/enforce": "restricted",
                    "pod-security.kubernetes.io/enforce-version": "v1.36",
                }
            )
        apply({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": name, "labels": labels}})
    for name in ["application", "applicationset", "appproject"]:
        kubectl(
            "apply", "--server-side", "--field-manager=idp-bootstrap", "-f", str(folder / f"{name}-crd.yaml")
        )
    kubectl(
        "wait",
        "--for=condition=Established",
        "crd/applications.argoproj.io",
        "crd/appprojects.argoproj.io",
        "crd/applicationsets.argoproj.io",
        "--timeout=60s",
    )
    kubectl(
        "apply",
        "--server-side",
        "--field-manager=idp-bootstrap",
        "-n",
        "argocd",
        "-f",
        str(folder / "namespace-install.yaml"),
    )
    config = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": "argocd-cm", "namespace": "argocd"},
        "data": {
            "resource.respectRBAC": "normal",
            "timeout.reconciliation": "15s",
            "timeout.reconciliation.jitter": "0s",
        },
    }
    apply(config)
    verbs = ["get", "list", "watch", "create", "update", "patch", "delete"]
    apply(
        {
            "apiVersion": "rbac.authorization.k8s.io/v1",
            "kind": "Role",
            "metadata": {"name": "application-reconciler", "namespace": NAMESPACE},
            "rules": [
                {"apiGroups": ["apps"], "resources": ["deployments"], "verbs": verbs},
                {"apiGroups": [""], "resources": ["services", "serviceaccounts"], "verbs": verbs},
                {
                    "apiGroups": ["rbac.authorization.k8s.io"],
                    "resources": ["roles"],
                    "verbs": ["get", "list", "watch"],
                },
                {
                    "apiGroups": ["", "apps", "discovery.k8s.io"],
                    "resources": ["pods", "events", "endpoints", "replicasets", "endpointslices"],
                    "verbs": ["get", "list", "watch"],
                },
            ],
        }
    )
    apply(
        {
            "apiVersion": "rbac.authorization.k8s.io/v1",
            "kind": "RoleBinding",
            "metadata": {"name": "application-reconciler", "namespace": NAMESPACE},
            "roleRef": {
                "apiGroup": "rbac.authorization.k8s.io",
                "kind": "Role",
                "name": "application-reconciler",
            },
            "subjects": [
                {"kind": "ServiceAccount", "name": "argocd-application-controller", "namespace": "argocd"}
            ],
        }
    )
    apply(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": "local-managed-namespaces",
                "namespace": "argocd",
                "labels": {"argocd.argoproj.io/secret-type": "cluster"},
            },
            "stringData": {
                "name": "local-managed-namespaces",
                "server": "https://kubernetes.default.svc",
                "namespaces": "argocd," + NAMESPACE,
                "clusterResources": "false",
                "config": "{}",
            },
        }
    )
    apply(
        {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "AppProject",
            "metadata": {"name": "local-delivery", "namespace": "argocd"},
            "spec": {
                "sourceRepos": [REPOSITORY],
                "destinations": [{"server": "https://kubernetes.default.svc", "namespace": NAMESPACE}],
                "clusterResourceWhitelist": [],
                "namespaceResourceWhitelist": [
                    {"group": "apps", "kind": "Deployment"},
                    {"group": "", "kind": "Service"},
                    {"group": "", "kind": "ServiceAccount"},
                ],
            },
        }
    )
    apply(
        {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "AppProject",
            "metadata": {"name": "default", "namespace": "argocd"},
            "spec": {"sourceRepos": [], "destinations": [], "clusterResourceWhitelist": []},
        }
    )
    image = lock["images"]["quay.io/argoproj/argocd:v3.5.5"]
    apply(
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": "git-source", "namespace": "argocd"},
            "spec": {
                "replicas": 1,
                "selector": {"matchLabels": {"app": "git-source"}},
                "template": {
                    "metadata": {"labels": {"app": "git-source"}},
                    "spec": {
                        "automountServiceAccountToken": False,
                        "securityContext": {
                            "runAsNonRoot": True,
                            "runAsUser": 999,
                            "runAsGroup": 999,
                            "seccompProfile": {"type": "RuntimeDefault"},
                        },
                        "containers": [
                            {
                                "name": "git",
                                "image": image,
                                "command": [
                                    "git",
                                    "-c",
                                    "safe.directory=/git/platform.git",
                                    "daemon",
                                    "--reuseaddr",
                                    "--export-all",
                                    "--base-path=/git",
                                    "--listen=0.0.0.0",
                                    "--port=9418",
                                    "/git",
                                ],
                                "ports": [{"containerPort": 9418}],
                                "securityContext": {
                                    "allowPrivilegeEscalation": False,
                                    "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]},
                                },
                                "resources": {
                                    "requests": {"cpu": "10m", "memory": "32Mi"},
                                    "limits": {"cpu": "100m", "memory": "128Mi"},
                                },
                                "readinessProbe": {"tcpSocket": {"port": 9418}, "periodSeconds": 2},
                                "volumeMounts": [{"name": "source", "mountPath": "/git", "readOnly": True}],
                            }
                        ],
                        "volumes": [{"name": "source", "hostPath": {"path": "/gitops", "type": "Directory"}}],
                    },
                },
            },
        }
    )
    apply(
        {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": "git-source", "namespace": "argocd"},
            "spec": {"selector": {"app": "git-source"}, "ports": [{"port": 9418}]},
        }
    )
    for name in ["argocd-repo-server", "argocd-redis", "git-source", "argocd-server"]:
        kubectl("rollout", "status", "deployment/" + name, "-n", "argocd", "--timeout=180s", timeout=190)
    kubectl(
        "rollout",
        "status",
        "statefulset/argocd-application-controller",
        "-n",
        "argocd",
        "--timeout=120s",
        timeout=130,
    )


def build_image(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Use a numeric application version such as 1.0.0")
    folder = ROOT / "templates/python-http"
    fingerprint = hashlib.sha256(version.encode())
    for name in ["app.py", "Dockerfile", ".dockerignore"]:
        fingerprint.update(name.encode() + b"\0" + (folder / name).read_bytes())
    image = "idp-python-http:" + fingerprint.hexdigest()
    run("docker", "build", "--build-arg", "APP_VERSION=" + version, "--tag", image, str(folder), timeout=300)
    identity = run("docker", "image", "inspect", image, "--format", "{{.Id}}").stdout.strip()
    run("kind", "load", "docker-image", image, "--name", CLUSTER, timeout=120)
    return {"image": image, "image_id": identity, "version": version}


def publish(service_id, generation, image, message):
    initialize_source()
    resources = manifests(service_id, generation, image)
    folder = WORKTREE / "services" / str(service_id)
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in resources.items():
        (folder / name).write_text(json.dumps(data, indent=2) + "\n")
    revision = commit_source(message)
    apply(application(service_id))
    refresh(service_id)
    return revision


def refresh(service_id):
    kubectl(
        "annotate",
        "application",
        service_name(service_id),
        "-n",
        "argocd",
        "argocd.argoproj.io/refresh=hard",
        "--overwrite",
    )


def wait_synced(service_id, revision, health="Healthy", timeout=90):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = read("application", service_name(service_id), "argocd").get("status", {})
        if (
            last.get("sync", {}).get("revision") == revision
            and last.get("sync", {}).get("status") == "Synced"
            and last.get("health", {}).get("status") == health
        ):
            return {"revision": revision, "sync": "Synced", "health": health}
        time.sleep(0.5)
    raise RuntimeError(
        "Argo CD did not reach the requested revision and health: "
        + json.dumps(
            {"sync": last.get("sync"), "health": last.get("health"), "conditions": last.get("conditions")}
        )
    )


@contextmanager
def forward(service_id, port):
    log = (PRIVATE / ("forward-" + service_name(service_id) + ".log")).open("w")
    process = subprocess.Popen(
        [
            "kubectl",
            "--kubeconfig",
            str(CONFIG),
            "--context",
            "kind-idp-local",
            "-n",
            NAMESPACE,
            "port-forward",
            "service/" + service_name(service_id),
            f"{port}:8080",
            "--address",
            "127.0.0.1",
        ],
        stdout=log,
        stderr=log,
    )
    try:
        deadline = time.monotonic() + 10
        ready = None
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Local endpoint forwarding exited")
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/health/ready", timeout=1)
                if response.status_code == 200:
                    ready = response.json()
                    break
            except httpx.RequestError:
                pass
            time.sleep(0.1)
        if ready is None:
            raise RuntimeError("Local endpoint forwarding did not become ready")
        yield ready
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        log.close()


def remove(service_id):
    name = service_name(service_id)
    kubectl(
        "delete",
        "application",
        name,
        "-n",
        "argocd",
        "--ignore-not-found",
        "--wait=true",
        "--timeout=90s",
        timeout=100,
    )
    for kind in ["deployment", "service", "serviceaccount"]:
        result = kubectl("get", kind, name, "-n", NAMESPACE, "--ignore-not-found", "-o", "name")
        if result.stdout.strip():
            raise RuntimeError("Argo CD left a managed resource after application deletion")
    result = kubectl(
        "get",
        "pods,replicasets",
        "-n",
        NAMESPACE,
        "-l",
        "idp.local/service-id=" + str(service_id),
        "-o",
        "json",
    )
    if json.loads(result.stdout)["items"]:
        raise RuntimeError("Workload dependents remain after deletion")
    folder = WORKTREE / "services" / str(service_id)
    if folder.exists():
        for path in folder.iterdir():
            path.unlink()
        folder.rmdir()
    return commit_source("Remove the local service configuration")
