"""Fixed local service manifests. Operator bootstrap owns namespaces and permissions."""

import re
from uuid import UUID

NAMESPACE = "idp-apps"
REPOSITORY = "git://git-source.argocd.svc.cluster.local:9418/platform.git"


def service_name(service_id):
    return "svc-" + UUID(str(service_id)).hex


def manifests(service_id, generation, image):
    service_id = str(UUID(str(service_id)))
    if type(generation) is not int or generation < 1:
        raise ValueError("Generation must be a positive integer")
    if not re.fullmatch(r"idp-python-http:[0-9a-f]{64}", image):
        raise ValueError("Only a recorded local template image is supported")
    name = service_name(service_id)
    labels = {"app.kubernetes.io/name": name, "idp.local/service-id": service_id}
    common = {"name": name, "namespace": NAMESPACE, "labels": labels}
    return {
        "service-account.json": {
            "apiVersion": "v1",
            "kind": "ServiceAccount",
            "metadata": common,
            "automountServiceAccountToken": False,
        },
        "service.json": {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": common,
            "spec": {"selector": labels, "ports": [{"port": 8080, "targetPort": "http"}]},
        },
        "deployment.json": {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": common,
            "spec": {
                "replicas": 1,
                "revisionHistoryLimit": 2,
                "progressDeadlineSeconds": 20,
                "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}},
                "selector": {"matchLabels": labels},
                "template": {
                    "metadata": {"labels": labels},
                    "spec": {
                        "serviceAccountName": name,
                        "automountServiceAccountToken": False,
                        "securityContext": {
                            "runAsNonRoot": True,
                            "runAsUser": 10001,
                            "runAsGroup": 10001,
                            "seccompProfile": {"type": "RuntimeDefault"},
                        },
                        "containers": [
                            {
                                "name": "app",
                                "image": image,
                                "imagePullPolicy": "Never",
                                "ports": [{"name": "http", "containerPort": 8080}],
                                "env": [
                                    {"name": "SERVICE_ID", "value": service_id},
                                    {"name": "SERVICE_GENERATION", "value": str(generation)},
                                ],
                                "securityContext": {
                                    "allowPrivilegeEscalation": False,
                                    "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]},
                                },
                                "resources": {
                                    "requests": {"cpu": "25m", "memory": "32Mi"},
                                    "limits": {"cpu": "250m", "memory": "96Mi"},
                                },
                                "readinessProbe": {
                                    "httpGet": {"path": "/health/ready", "port": "http"},
                                    "periodSeconds": 2,
                                },
                                "livenessProbe": {
                                    "httpGet": {"path": "/health/live", "port": "http"},
                                    "initialDelaySeconds": 3,
                                    "periodSeconds": 5,
                                },
                            }
                        ],
                    },
                },
            },
        },
    }


def application(service_id):
    name = service_name(service_id)
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {
            "name": name,
            "namespace": "argocd",
            "finalizers": ["resources-finalizer.argocd.argoproj.io"],
        },
        "spec": {
            "project": "local-delivery",
            "source": {
                "repoURL": REPOSITORY,
                "targetRevision": "main",
                "path": "services/" + str(UUID(str(service_id))),
            },
            "destination": {"server": "https://kubernetes.default.svc", "namespace": NAMESPACE},
            "syncPolicy": {
                "automated": {"prune": True, "selfHeal": True},
                "retry": {"limit": 3, "backoff": {"duration": "2s", "factor": 2, "maxDuration": "10s"}},
            },
        },
    }
