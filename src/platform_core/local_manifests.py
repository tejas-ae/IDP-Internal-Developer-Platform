"""Fixed local service manifests. Operator bootstrap owns namespaces and permissions."""

import re
from uuid import UUID

from platform_core.app_database import attach
from platform_core.own_app import MOVE_SECONDS, PORT, READY_SECONDS, STEADY_SECONDS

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


def own_app(deployment, app):
    """Turn the deployment of the platform's own web service into the one for an app of a developer.

    The restrictions stay. What the app decides is where it answers when it is ready, and how much memory
    it needs. It gets that memory for sure, so that one app cannot push another one off the machine.
    """
    pod = deployment["spec"]["template"]["spec"]
    container = pod["containers"][0]
    memory = {"256": "256Mi", "512": "512Mi", "1024": "1Gi"}[app["memory"]]
    answer = {"httpGet": {"path": app["health_path"], "port": "http"}, "timeoutSeconds": 3}
    # Kubernetes would name the addresses of all other services in the environment of this one.
    pod["enableServiceLinks"] = False
    pod["volumes"] = [{"name": "tmp", "emptyDir": {"sizeLimit": "128Mi"}}]
    container["volumeMounts"] = [{"name": "tmp", "mountPath": "/tmp"}]
    container["env"] += [
        {"name": "PORT", "value": str(PORT)},
        {"name": "APP_COMMIT", "value": app["commit"]},
    ]
    container["resources"] = {
        "requests": {"cpu": "50m", "memory": memory, "ephemeral-storage": "128Mi"},
        "limits": {"cpu": "500m", "memory": memory, "ephemeral-storage": "512Mi"},
    }
    container["startupProbe"] = answer | {"periodSeconds": 2, "failureThreshold": READY_SECONDS // 2}
    container["readinessProbe"] = answer | {"periodSeconds": 5}
    container["livenessProbe"] = answer | {"periodSeconds": 10, "failureThreshold": 3}
    # The load balancer needs about five seconds to move to the new version. An app that ends as soon as
    # it is asked to would leave requests without an answer in that time, so it is asked later.
    container["lifecycle"] = {"preStop": {"sleep": {"seconds": MOVE_SECONDS}}}
    # An app that answers once and then falls over never replaces the version that works.
    deployment["spec"]["minReadySeconds"] = STEADY_SECONDS
    if database := app.get("database"):
        attach(pod, container, database["secret"])
    return deployment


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
