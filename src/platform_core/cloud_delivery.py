"""Owned, namespace-scoped AWS GitOps bootstrap and fixed application bindings."""

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.cloud_foundation import committed, serialized
from platform_core.cloud_system_network import PREFIX, check_policies
from platform_core.git_delivery import branch_name, oid
from platform_core.local_manifests import service_name

CONTROL = "argocd"
APPS = "idp-apps"
OWNER = "aws-delivery"
DIRECTORY = PRIVATE / "delivery"
LOCK = ROOT / "deploy/aws/gitops-lock.json"
REPORT = ROOT / "evidence/continuous-delivery/aws-gitops-install.json"


def inputs():
    names = [
        "src/platform_core/cloud_delivery.py",
        "scripts/cloud_delivery.py",
        "deploy/aws/gitops-lock.json",
        "deploy/local/delivery-lock.json",
    ]
    return {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in names}


def kube(args, *, value=None, name="delivery", check=True, timeout=60):
    prefix = [part for part in PREFIX if not part.startswith("--request-timeout=")]
    result = subprocess.run(
        prefix + ["--request-timeout=" + str(max(1, timeout - 5)) + "s"] + args,
        input=json.dumps(value) if value is not None else None,
        capture_output=True,
        text=True,
        timeout=timeout,
    )

    def contains_secret(obj):
        return isinstance(obj, dict) and (
            obj.get("kind") == "Secret" or any(contains_secret(x) for x in obj.get("items", []))
        )

    sensitive = contains_secret(value) or any(a.lower() in {"secret", "secrets"} for a in args)
    write_private(
        DIRECTORY / (name + ".log"),
        ("Secret response omitted; exit=" + str(result.returncode))
        if sensitive
        else result.stdout + result.stderr,
    )
    if check and result.returncode:
        raise RuntimeError("aws_gitops_step_failed_" + name)
    return result


def get(kind, name, namespace=None):
    args = ["get", kind, name, "--ignore-not-found", "-o", "json"]
    if namespace:
        args += ["-n", namespace]
    out = kube(args, name="read-" + name).stdout
    return json.loads(out) if out.strip() else None


def apply(value):
    return kube(
        ["apply", "--server-side", "--field-manager=idp-aws-gitops", "-f", "-"], value=value, name="apply"
    )


def own(value):
    result = deepcopy(value)
    result["metadata"].setdefault("labels", {})["idp.local/owner"] = OWNER
    return result


def ensure_owned(value):
    m = value["metadata"]
    existing = get(value["kind"], m["name"], m.get("namespace"))
    if existing and existing["metadata"].get("labels", {}).get("idp.local/owner") != OWNER:
        raise RuntimeError("refuse_unowned_gitops_object")


def parse_documents(data):
    decoder, items = json.JSONDecoder(), []
    while data.strip():
        data = data.lstrip()
        value, n = decoder.raw_decode(data)
        items.extend(value["items"] if value.get("kind") == "List" else [value])
        data = data[n:]
    keys = [(o["kind"], o["metadata"]["name"]) for o in items]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate upstream objects")
    return items


def controllers(objects, lock):
    wanted = {
        "ServiceAccount": {"argocd-application-controller", "argocd-repo-server", "argocd-redis"},
        "Role": {"argocd-application-controller"},
        "RoleBinding": {"argocd-application-controller"},
        "ConfigMap": {
            "argocd-cm",
            "argocd-cmd-params-cm",
            "argocd-gpg-keys-cm",
            "argocd-ssh-known-hosts-cm",
            "argocd-tls-certs-cm",
        },
        "Secret": {"argocd-secret"},
        "Service": {"argocd-repo-server", "argocd-redis"},
        "Deployment": {"argocd-repo-server", "argocd-redis"},
        "StatefulSet": {"argocd-application-controller"},
    }
    selected = [own(o) for o in objects if o["metadata"]["name"] in wanted.get(o["kind"], set())]
    if {(o["kind"], o["metadata"]["name"]) for o in selected} != {
        (k, n) for k, names in wanted.items() for n in names
    }:
        raise ValueError("The pinned controller inventory is incomplete")
    for obj in selected:
        obj["metadata"]["namespace"] = CONTROL
        name = obj["metadata"]["name"]
        if obj["kind"] == "ConfigMap" and name == "argocd-cm":
            obj["data"] = {
                "resource.respectRBAC": "normal",
                "timeout.reconciliation": "15s",
                "timeout.reconciliation.jitter": "0s",
            }
        if obj["kind"] not in {"Deployment", "StatefulSet"}:
            continue
        spec = obj["spec"]["template"]["spec"]
        obj["spec"]["replicas"] = 1
        if name == "argocd-redis":
            spec.pop("initContainers", None)
        spec["automountServiceAccountToken"] = name == "argocd-application-controller"
        spec["securityContext"] = {
            "runAsNonRoot": True,
            "runAsUser": 999,
            "runAsGroup": 999,
            "seccompProfile": {"type": "RuntimeDefault"},
        }
        for c in spec["containers"] + spec.get("initContainers", []):
            c["image"] = lock["images"][c["image"]]
            c["resources"] = {
                "requests": {
                    "cpu": "25m" if name == "argocd-redis" else "100m",
                    "memory": "64Mi" if name == "argocd-redis" else "256Mi",
                },
                "limits": {
                    "cpu": "100m" if name == "argocd-redis" else "750m",
                    "memory": "128Mi" if name == "argocd-redis" else "768Mi",
                },
            }
    return selected


def policy(name, namespace, selector, ingress=None, egress=None):
    return own(
        {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "NetworkPolicy",
            "metadata": {"name": name, "namespace": namespace},
            "spec": {
                "podSelector": {"matchLabels": selector},
                "policyTypes": ["Ingress", "Egress"],
                "ingress": ingress or [],
                "egress": egress or [],
            },
        }
    )


def network():
    def peer(name):
        return {"podSelector": {"matchLabels": {"app.kubernetes.io/name": name}}}

    def port(number, protocol="TCP"):
        return {"protocol": protocol, "port": number}

    dns = {
        "to": [
            {
                "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
            }
        ],
        "ports": [port(53, "UDP"), port(53)],
    }
    redis = {"to": [peer("argocd-redis")], "ports": [port(6379)]}
    return [
        policy("idp-delivery-deny", CONTROL, {}),
        policy("idp-apps-deny", APPS, {}),
        policy(
            "idp-controller",
            CONTROL,
            {"app.kubernetes.io/name": "argocd-application-controller"},
            egress=[
                dns,
                redis,
                {"to": [peer("argocd-repo-server")], "ports": [port(8081)]},
                {
                    "to": [{"ipBlock": {"cidr": "10.42.0.0/16"}}, {"ipBlock": {"cidr": "172.20.0.1/32"}}],
                    "ports": [port(443)],
                },
            ],
        ),
        policy(
            "idp-repository",
            CONTROL,
            {"app.kubernetes.io/name": "argocd-repo-server"},
            ingress=[{"from": [peer("argocd-application-controller")], "ports": [port(8081)]}],
            egress=[
                dns,
                redis,
                {
                    "to": [
                        {
                            "ipBlock": {
                                "cidr": "0.0.0.0/0",
                                "except": [
                                    "10.0.0.0/8",
                                    "172.16.0.0/12",
                                    "192.168.0.0/16",
                                    "169.254.0.0/16",
                                    "127.0.0.0/8",
                                ],
                            }
                        }
                    ],
                    "ports": [port(443)],
                },
            ],
        ),
        policy(
            "idp-redis",
            CONTROL,
            {"app.kubernetes.io/name": "argocd-redis"},
            ingress=[
                {
                    "from": [peer("argocd-application-controller"), peer("argocd-repo-server")],
                    "ports": [port(6379)],
                }
            ],
        ),
    ]


def configuration():
    repo = json.loads(LOCK.read_text())["repository_ssh"]
    verbs = ["get", "list", "watch", "create", "update", "patch", "delete"]
    return [
        own(o)
        for o in [
            {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "Role",
                "metadata": {"name": "application-reconciler", "namespace": APPS},
                "rules": [
                    {"apiGroups": ["apps"], "resources": ["deployments"], "verbs": verbs},
                    {"apiGroups": [""], "resources": ["services", "serviceaccounts"], "verbs": verbs},
                    {
                        "apiGroups": ["", "apps", "discovery.k8s.io"],
                        "resources": ["pods", "events", "endpoints", "replicasets", "endpointslices"],
                        "verbs": ["get", "list", "watch"],
                    },
                ],
            },
            {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "RoleBinding",
                "metadata": {"name": "application-reconciler", "namespace": APPS},
                "roleRef": {
                    "apiGroup": "rbac.authorization.k8s.io",
                    "kind": "Role",
                    "name": "application-reconciler",
                },
                "subjects": [
                    {"kind": "ServiceAccount", "name": "argocd-application-controller", "namespace": CONTROL}
                ],
            },
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {
                    "name": "idp-managed-namespaces",
                    "namespace": CONTROL,
                    "labels": {"argocd.argoproj.io/secret-type": "cluster"},
                },
                "stringData": {
                    "name": "idp-managed-namespaces",
                    "server": "https://kubernetes.default.svc",
                    "namespaces": CONTROL + "," + APPS,
                    "clusterResources": "false",
                    "config": "{}",
                },
            },
            {
                "apiVersion": "argoproj.io/v1alpha1",
                "kind": "AppProject",
                "metadata": {"name": "aws-delivery", "namespace": CONTROL},
                "spec": {
                    "sourceRepos": [repo],
                    "destinations": [{"server": "https://kubernetes.default.svc", "namespace": APPS}],
                    "clusterResourceWhitelist": [],
                    "namespaceResourceWhitelist": [
                        {"group": "apps", "kind": "Deployment"},
                        {"group": "", "kind": "Service"},
                        {"group": "", "kind": "ServiceAccount"},
                    ],
                },
            },
            {
                "apiVersion": "argoproj.io/v1alpha1",
                "kind": "AppProject",
                "metadata": {"name": "default", "namespace": CONTROL},
                "spec": {"sourceRepos": [], "destinations": [], "clusterResourceWhitelist": []},
            },
        ]
    ]


def application(snapshot, account):
    sid = str(UUID(snapshot["service_id"]))
    publication = snapshot["publication"]
    if not re.fullmatch(r"[0-9]{12}", account) or publication is None or publication["state"] != "published":
        raise ValueError("An operator-selected registry and published result are required")
    branch_name(snapshot["branch"])
    oid(publication["candidate_commit"])
    if (
        publication["service_id"] != sid
        or publication["operation_id"] != str(UUID(snapshot["operation_id"]))
        or publication["generation"] != snapshot["generation"]
        or publication["branch"] != snapshot["branch"]
    ):
        raise ValueError("Publication does not match the selected service")
    oid(snapshot["source_commit"])
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", snapshot["image_digest"]):
        raise ValueError("An admitted digest is required")
    repository = account + ".dkr.ecr.us-east-1.amazonaws.com/idp/services/" + sid
    return own(
        {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "Application",
            "metadata": {
                "name": service_name(sid),
                "namespace": CONTROL,
                "finalizers": ["resources-finalizer.argocd.argoproj.io"],
            },
            "spec": {
                "project": "aws-delivery",
                "source": {
                    "repoURL": json.loads(LOCK.read_text())["repository_ssh"],
                    "targetRevision": snapshot["branch"],
                    "path": "services/" + sid,
                    "kustomize": {"images": ["service-image=" + repository]},
                },
                "destination": {"server": "https://kubernetes.default.svc", "namespace": APPS},
                "syncPolicy": {
                    "automated": {"prune": True, "selfHeal": True},
                    "retry": {"limit": 3, "backoff": {"duration": "2s", "factor": 2, "maxDuration": "10s"}},
                },
            },
        }
    )


def github(path="", body=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_"))}
    args = ["gh", "api", "repos/" + json.loads(LOCK.read_text())["repository"] + "/keys" + path]
    if body is not None:
        args += ["--method", "POST", "--input", "-"]
    r = subprocess.run(
        args,
        input=json.dumps(body) if body is not None else None,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    if r.returncode:
        raise RuntimeError("gitops_deploy_key_request_requires_reconciliation")
    return json.loads(r.stdout)


def credentials():
    DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    key_path = DIRECTORY / "repository-key"
    if not key_path.exists():
        key = Ed25519PrivateKey.generate()
        descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.OpenSSH,
                    serialization.NoEncryption(),
                )
            )
    key = serialization.load_ssh_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise RuntimeError("unexpected_gitops_private_key_type")
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        .decode()
    )
    fingerprint = hashlib.sha256(public.encode()).hexdigest()
    state_path = DIRECTORY / "repository-registration.json"
    state = (
        json.loads(state_path.read_text())
        if state_path.exists()
        else {"public_key_sha256": fingerprint, "registration_pending": True}
    )
    if state["public_key_sha256"] != fingerprint:
        raise RuntimeError("preserve_original_gitops_deploy_key")
    write_private(state_path, state)
    inventory = github("?per_page=100")
    if len(inventory) >= 100:
        raise RuntimeError("gitops_deploy_key_inventory_incomplete")
    matching = [k for k in inventory if " ".join(k["key"].split()[:2]) == public]
    if not matching:
        if state.get("key_id"):
            raise RuntimeError("registered_gitops_deploy_key_missing")
        github(body={"title": "idp-aws-gitops-read", "key": public, "read_only": True})
        matching = [k for k in github("?per_page=100") if " ".join(k["key"].split()[:2]) == public]
    if (
        len(matching) != 1
        or matching[0]["read_only"] is not True
        or matching[0]["title"] != "idp-aws-gitops-read"
    ):
        raise RuntimeError("gitops_deploy_key_scope_mismatch")
    state.update(key_id=matching[0]["id"], registration_pending=False)
    write_private(state_path, state)
    password = DIRECTORY / "redis-password"
    if not password.exists():
        write_private(password, secrets.token_urlsafe(32))
    lock = json.loads(LOCK.read_text())
    key_data = base64.b64decode(lock["github_host_key"].split()[1])
    actual = "SHA256:" + base64.b64encode(hashlib.sha256(key_data).digest()).decode().rstrip("=")
    if actual != lock["github_host_fingerprint"]:
        raise RuntimeError("github_host_key_fingerprint_mismatch")
    return [
        own(
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {
                    "name": "idp-git-source",
                    "namespace": CONTROL,
                    "labels": {"argocd.argoproj.io/secret-type": "repository"},
                },
                "stringData": {
                    "type": "git",
                    "url": lock["repository_ssh"],
                    "sshPrivateKey": key_path.read_text(),
                    "project": "aws-delivery",
                },
            }
        ),
        own(
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {"name": "argocd-redis", "namespace": CONTROL},
                "stringData": {"auth": password.read_text().strip()},
            }
        ),
    ], state


@serialized
def install():
    snapshot = inputs()
    source = committed(snapshot)
    proof = check_policies()
    started = datetime.now(UTC)
    lock = json.loads((ROOT / "deploy/local/delivery-lock.json").read_text())
    DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    upstream = {}
    with httpx.Client(timeout=30) as client:
        for name, checksum in lock["upstream_checksums"].items():
            response = client.get(
                f"https://raw.githubusercontent.com/argoproj/argo-cd/{lock['argocd_version']}/manifests/{name}"
            )
            response.raise_for_status()
            if hashlib.sha256(response.content).hexdigest() != checksum:
                raise RuntimeError("pinned_argocd_upstream_changed")
            path = DIRECTORY / name.replace("/", "-")
            path.write_bytes(response.content)
            path.chmod(0o600)
            upstream[name] = path
    parsed = parse_documents(
        kube(
            [
                "create",
                "--dry-run=client",
                "--validate=false",
                "-f",
                str(upstream["namespace-install.yaml"]),
                "-o",
                "json",
            ],
            name="parse-upstream",
        ).stdout
    )
    selected = controllers(parsed, lock)
    for namespace in [CONTROL, APPS]:
        obj = own(
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {
                    "name": namespace,
                    "labels": {
                        "pod-security.kubernetes.io/enforce": "restricted",
                        "pod-security.kubernetes.io/enforce-version": "v1.36",
                    },
                },
            }
        )
        ensure_owned(obj)
        apply(obj)
    for name, path in upstream.items():
        if name == "namespace-install.yaml":
            continue
        value = json.loads(
            kube(
                ["create", "--dry-run=client", "--validate=false", "-f", str(path), "-o", "json"],
                name="parse-crd",
            ).stdout
        )
        value = own(value)
        ensure_owned(value)
        apply(value)
    kube(
        [
            "wait",
            "--for=condition=Established",
            "crd/applications.argoproj.io",
            "crd/appprojects.argoproj.io",
            "crd/applicationsets.argoproj.io",
            "--timeout=60s",
        ],
        name="crds",
        timeout=70,
    )
    credentials_objects, key_state = credentials()
    host_config = next(
        o
        for o in selected
        if o["kind"] == "ConfigMap" and o["metadata"]["name"] == "argocd-ssh-known-hosts-cm"
    )
    host_config["data"] = {
        "ssh_known_hosts": "[ssh.github.com]:443 " + json.loads(LOCK.read_text())["github_host_key"] + "\n"
    }
    objects = network() + configuration() + credentials_objects + selected
    for obj in objects:
        ensure_owned(obj)
    value = {"apiVersion": "v1", "kind": "List", "items": objects}
    kube(
        ["apply", "--server-side", "--field-manager=idp-aws-gitops", "--dry-run=server", "-f", "-"],
        value=value,
        name="dry-run",
    )
    if inputs() != snapshot:
        raise RuntimeError("aws_gitops_source_changed")
    apply(value)
    for kind, name in [
        ("deployment", "argocd-redis"),
        ("deployment", "argocd-repo-server"),
        ("statefulset", "argocd-application-controller"),
    ]:
        kube(
            ["rollout", "status", kind + "/" + name, "-n", CONTROL, "--timeout=180s"],
            name="rollout-" + name,
            timeout=190,
        )
    report = {
        "classification": "Real namespace-scoped headless Argo bootstrap on the retained AWS cluster",
        "source_commit": source,
        "input_checksums": snapshot,
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "argocd_version": lock["argocd_version"],
        "controller_workloads": 3,
        "namespaces": [CONTROL, APPS],
        "network_policies": len(network()),
        "read_only_deploy_key_registered": not key_state["registration_pending"],
        "deploy_key_public_sha256": key_state["public_key_sha256"],
        "server_dry_run_passed": True,
        "system_policies": proof,
        "success": True,
        "limits": [
            "Namespace permissions and traffic enforcement need the separate real application experiment.",
            "Three single-replica components run on the retained node; this is not high availability.",
            "No public UI, load balancer, application endpoint or full lifecycle is established by installation.",
            "The read-only repository key and controller are retained; final shared teardown requires explicit owner approval.",
        ],
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report
