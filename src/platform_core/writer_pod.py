"""Prepare one original-action holder Pod and its later immutable configuration.

These in-memory proposals make no Kubernetes writes and grant no admission
exception. Trusted orchestration must journal/review installation separately.
"""

import base64
import re
from copy import deepcopy

from platform_core.delete_guard import canonical_uuid, fresh, validate_snapshot
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.runner_fence import _validate_selected
from platform_core.writer_attach import (
    CONFIG_DIRECTORY,
    HOLDER_ARGS,
    HOLDER_COMMAND,
    HOLDER_DIRECTORY,
    PodStdioHoldingReader,
)
from platform_core.writer_auth import HolderTokenVerifier
from platform_core.writer_bootstrap import WriterBootstrapSources
from platform_core.writer_context import WriterHoldingContexts
from platform_core.writer_exchange import _canonical, _client_endpoint
from platform_core.writer_operator import WriterOperatorCatalog

IDENTITY_DIRECTORY = "/var/run/secrets/pods.eks.amazonaws.com/serviceaccount"
IDENTITY_TOKEN_MIN_SECONDS = 79200
IDENTITY_TOKEN_MAX_SECONDS = 86400
IDENTITY_LABELS = {"eks.amazonaws.com/pod-identity": "enabled"}
TOPOLOGY_LABEL_KEYS = {"topology.kubernetes.io/region", "topology.kubernetes.io/zone"}
IDENTITY_VOLUME = {
    "name": "eks-pod-identity-token",
    "projected": {
        "defaultMode": 0o644,
        "sources": [
            {
                "serviceAccountToken": {
                    "audience": "pods.eks.amazonaws.com",
                    "expirationSeconds": 86400,
                    "path": "eks-pod-identity-token",
                }
            }
        ],
    },
}
BASE_ENV = [
    {"name": "AWS_DEFAULT_REGION", "value": "us-east-1"},
    {"name": "AWS_REGION", "value": "us-east-1"},
    {"name": "AWS_STS_REGIONAL_ENDPOINTS", "value": "regional"},
]
IDENTITY_ENV = [
    {"name": "AWS_CONTAINER_CREDENTIALS_FULL_URI", "value": "http://169.254.170.23/v1/credentials"},
    {
        "name": "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE",
        "value": IDENTITY_DIRECTORY + "/eks-pod-identity-token",
    },
]
IDENTITY_MOUNT = {"name": "eks-pod-identity-token", "mountPath": IDENTITY_DIRECTORY, "readOnly": True}


def identity_projection_seconds(spec):
    """Validate the provider's projection while preserving its observed TTL."""
    require(isinstance(spec, dict), "holder_pod_identity_projection")
    volumes = spec.get("volumes", [])
    require(isinstance(volumes, list), "holder_pod_identity_projection")
    selected = [v for v in volumes if isinstance(v, dict) and v.get("name") == IDENTITY_VOLUME["name"]]
    require(len(selected) == 1, "holder_pod_identity_projection")
    projected = selected[0].get("projected", {})
    require(isinstance(projected, dict), "holder_pod_identity_projection")
    sources = projected.get("sources", [])
    require(
        isinstance(sources, list) and len(sources) == 1 and isinstance(sources[0], dict),
        "holder_pod_identity_projection",
    )
    token = sources[0].get("serviceAccountToken", {})
    require(isinstance(token, dict), "holder_pod_identity_projection")
    seconds = token.get("expirationSeconds")
    require(
        type(seconds) is int and IDENTITY_TOKEN_MIN_SECONDS <= seconds <= IDENTITY_TOKEN_MAX_SECONDS,
        "holder_pod_identity_token_lifetime",
    )
    expected = deepcopy(IDENTITY_VOLUME)
    expected["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] = seconds
    require(selected[0] == expected, "holder_pod_identity_projection")
    return seconds


def admitted_holder_labels(manifest, *, topology=None):
    """Exact CREATE labels, plus bounded scheduling labels in a reviewed Pod pin.

    The installer independently compares any scheduling labels with the actual
    assigned Node before reviewing that pin. These labels grant no authority.
    """
    topology = {} if topology is None else topology
    require(
        isinstance(topology, dict)
        and (
            not topology
            or set(topology) == TOPOLOGY_LABEL_KEYS
            and topology["topology.kubernetes.io/region"] == "us-east-1"
            and isinstance(topology["topology.kubernetes.io/zone"], str)
            and re.fullmatch(r"us-east-1[a-f]", topology["topology.kubernetes.io/zone"])
        ),
        "holder_pod_scheduling_labels",
    )
    return deepcopy(manifest["metadata"]["labels"]) | IDENTITY_LABELS | deepcopy(topology)


def validate_pending_holder(pod):
    """Check scheduled and never-started status without a catalog or API call."""
    spec, status = pod.get("spec", {}), pod.get("status", {})
    require(
        status.get("phase") == "Pending"
        and isinstance(spec.get("nodeName"), str)
        and bool(spec["nodeName"])
        and any(
            c.get("type") == "PodScheduled" and c.get("status") == "True"
            for c in status.get("conditions", [])
        )
        and not status.get("initContainerStatuses")
        and not status.get("ephemeralContainerStatuses"),
        "holder_pod_scheduled_pending_required",
    )
    states = status.get("containerStatuses", [])
    require(
        states == []
        or len(states) == 1
        and states[0].get("name") == "holder"
        and type(states[0].get("restartCount")) is int
        and states[0]["restartCount"] == 0
        and states[0].get("started", False) is False
        and states[0].get("ready") is False
        and not states[0].get("containerID")
        and not states[0].get("lastState")
        and set(states[0].get("state", {})) == {"waiting"},
        "holder_pod_must_never_have_started",
    )


class RunnerHolderPod:
    """Select a scheduled, never-started Pod before making its private profile.

    A missing required Secret is the startup dependency. It is not an access
    boundary against other authorized cluster writers. Post-admission review,
    current catalog checks and later running/process/token checks are separate.
    """

    def __init__(self, catalog, image, *, preserved_replacement=None):
        require(isinstance(catalog, WriterOperatorCatalog), "holder_pod_original_catalog")
        require(catalog.inspect()["current_action_observed"], "holder_pod_original_action_required")
        self.catalog, self.binding = catalog, deepcopy(catalog.binding)
        require(
            isinstance(image, str) and re.fullmatch(r"[^\s@]+@sha256:[a-f0-9]{64}", image),
            "holder_pod_registry_manifest_required",
        )
        self.image = image
        self.preserved_replacement = self._original_preserved_replacement = preserved_replacement
        self.scope = self._plan_scope()
        self.namespace = "idp-run-" + self.binding["service_id"].replace("-", "")
        self.name, self.secret_name = self._names()
        self.selected = self.selection_sha256 = None
        self._current()

    def __repr__(self):
        return "RunnerHolderPod(in_memory_only=True, installation_approved=False)"

    def _plan_scope(self):
        value = {"binding": self.binding, "image": self.image}
        if self.preserved_replacement is not None:
            value["preserved_replacement_sha256"] = self.preserved_replacement.scope
        return checksum(value)

    def _names(self):
        replacement = self.preserved_replacement
        if replacement is None:
            return "writer-holder-" + self.binding["action_id"], "writer-profile-" + self.binding["action_id"]
        from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement

        require(
            type(replacement) is AcknowledgedSuccessorReplacement
            and replacement.parent.plan.catalog is self.catalog
            and replacement.parent.binding == self.binding
            and replacement.parent.plan.image == self.image,
            "holder_pod_distinct_recovery_lineage",
        )
        return replacement.distinct_names()

    def _current(self):
        require(
            self.selected is None or checksum(self.selected) == self.selection_sha256,
            "holder_pod_selection_changed",
        )
        require(
            self.preserved_replacement is self._original_preserved_replacement
            and self._plan_scope() == self.scope
            and self.namespace == "idp-run-" + self.binding["service_id"].replace("-", "")
            and (self.name, self.secret_name) == self._names(),
            "holder_pod_proposal_changed",
        )
        validate_snapshot(self.binding, self.catalog.guard(deepcopy(self.binding)), self.catalog.clock())
        require(
            self.binding["evidence_mode"] == "aws" and self.binding["step"] == "writers_fenced",
            "holder_pod_original_writer_action",
        )

    def manifest(self):
        self._current()
        return {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {
                "name": self.name,
                "namespace": self.namespace,
                "labels": {
                    "app.kubernetes.io/part-of": "idp",
                    "writer-action": self.binding["action_id"],
                },
                "annotations": {"idp.internal/writer-binding-sha256": checksum(self.binding)},
            },
            "spec": {
                "serviceAccountName": "terraform",
                "automountServiceAccountToken": False,
                "restartPolicy": "Never",
                "terminationGracePeriodSeconds": 10,
                "enableServiceLinks": False,
                "dnsPolicy": "ClusterFirst",
                "schedulerName": "default-scheduler",
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 10000,
                    "runAsGroup": 10000,
                    "fsGroup": 10000,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "holder",
                        "image": self.image,
                        "imagePullPolicy": "IfNotPresent",
                        "command": deepcopy(HOLDER_COMMAND),
                        "args": deepcopy(HOLDER_ARGS),
                        "stdin": True,
                        "stdinOnce": True,
                        "tty": False,
                        "env": deepcopy(BASE_ENV),
                        "terminationMessagePath": "/dev/termination-log",
                        "terminationMessagePolicy": "File",
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "resources": {
                            "requests": {"cpu": "100m", "memory": "128Mi"},
                            "limits": {"cpu": "1", "memory": "512Mi"},
                        },
                        "volumeMounts": [
                            {"name": "holder-purpose", "mountPath": HOLDER_DIRECTORY, "readOnly": True},
                            *[
                                {
                                    "name": "holder-config",
                                    "mountPath": CONFIG_DIRECTORY + "/" + name,
                                    "subPath": name,
                                    "readOnly": True,
                                }
                                for name in ("profile.json", "ca.pem")
                            ],
                            {"name": "tmp", "mountPath": "/tmp"},
                        ],
                    }
                ],
                "volumes": [
                    {
                        "name": "holder-purpose",
                        "projected": {
                            "defaultMode": 0o440,
                            "sources": [
                                {
                                    "serviceAccountToken": {
                                        "audience": "urn:idp:writer-holder:" + checksum(self.binding),
                                        "expirationSeconds": 600,
                                        "path": "token",
                                    }
                                }
                            ],
                        },
                    },
                    {
                        "name": "holder-config",
                        "secret": {
                            "secretName": self.secret_name,
                            "optional": False,
                            "defaultMode": 0o440,
                            "items": [{"key": k, "path": k} for k in ("profile.json", "ca.pem")],
                        },
                    },
                    {"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "32Mi"}},
                ],
            },
        }

    def select(self, namespace, service_account, pod, issuer, *, reviewed_pod_pin):
        """Accept trusted API observations only after independent definition review.

        No API is called here. The complete post-admission pin must be reviewed
        separately; known defaults and EKS injection are also checked below.
        A second selection refuses, even if the replacement uses the same name.
        """
        self._current()
        require(self.selected is None, "holder_pod_already_selected")
        candidate, actual = self.manifest(), deepcopy(pod)
        meta, spec = actual.get("metadata", {}), actual.get("spec", {})
        pin = object_pin(actual, "Pod", self.name, self.namespace)
        require(pin == reviewed_pod_pin and canonical_uuid(pin["uid"]), "holder_pod_reviewed_definition")
        require(
            actual.get("apiVersion") == "v1"
            and not meta.get("ownerReferences")
            and isinstance(meta.get("labels"), dict)
            and meta["labels"]
            == admitted_holder_labels(
                candidate,
                topology={k: v for k, v in meta["labels"].items() if k in TOPOLOGY_LABEL_KEYS},
            )
            and meta.get("annotations") == candidate["metadata"]["annotations"],
            "holder_pod_owned_metadata",
        )
        # Include nodeName in the final pin: scheduling must precede profile bytes.
        validate_pending_holder(actual)
        expected = candidate["spec"]
        containers = spec.get("containers")
        require(
            isinstance(containers, list)
            and len(containers) == 1
            and isinstance(containers[0], dict)
            and containers[0].get("tty", False) is False,
            "holder_pod_admitted_spec_changed",
        )
        # The core API omits this non-pointer bool when false. Keep the raw
        # observed definition pin; normalize only this known expected default.
        if "tty" not in containers[0]:
            expected["containers"][0].pop("tty")
        expected["nodeName"] = spec["nodeName"]
        expected["containers"][0]["env"] += deepcopy(IDENTITY_ENV)
        expected["containers"][0]["volumeMounts"].append(deepcopy(IDENTITY_MOUNT))
        projection = deepcopy(IDENTITY_VOLUME)
        projection["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] = (
            identity_projection_seconds(spec)
        )
        expected["volumes"].insert(0, projection)
        # These API defaults still remain part of the independently reviewed pin.
        if "serviceAccount" in spec:
            expected["serviceAccount"] = "terraform"
        if "preemptionPolicy" in spec:
            expected["preemptionPolicy"] = "PreemptLowerPriority"
        if "priority" in spec:
            expected["priority"] = 0
        if "tolerations" in spec:
            expected["tolerations"] = [
                {
                    "key": "node.kubernetes.io/" + k,
                    "operator": "Exists",
                    "effect": "NoExecute",
                    "tolerationSeconds": 300,
                }
                for k in ("not-ready", "unreachable")
            ]
        require(spec == expected, "holder_pod_admitted_spec_changed")
        ns_pin = object_pin(namespace, "Namespace", self.namespace, None)
        sa_pin = object_pin(service_account, "ServiceAccount", "terraform", self.namespace)
        require(
            namespace.get("apiVersion") == service_account.get("apiVersion") == "v1"
            and namespace.get("status", {}).get("phase") == "Active"
            and namespace.get("metadata", {}).get("labels", {}).get("idp-runner") == "controlled"
            and service_account.get("automountServiceAccountToken") is False
            and canonical_uuid(ns_pin["uid"])
            and canonical_uuid(sa_pin["uid"])
            and isinstance(issuer, str)
            and re.fullmatch(r"https://oidc\.eks\.us-east-1\.amazonaws\.com/id/[A-Za-z0-9]{32}", issuer),
            "holder_pod_original_namespace_identity",
        )
        selected = {
            "context": {
                "issuer": issuer,
                "namespace": self.namespace,
                "service_account_uid": sa_pin["uid"],
                "pod_name": self.name,
                "pod_uid": pin["uid"],
            },
            "namespace": ns_pin,
            "service_account": sa_pin,
            "pod": pin,
        }
        self._current()
        self.selected, self.selection_sha256 = selected, checksum(selected)
        return deepcopy(selected)

    def configuration(self, sources, endpoint, ca_pem):
        """Return sensitive Secret bytes, never install them or start a holder.

        Callers must retain these bytes privately and consume a durable external
        write slot. Repeated rendering is not a safe retry of Secret creation.
        """
        self._current()
        require(
            self.selected is not None
            and checksum(self.selected) == self.selection_sha256
            and isinstance(sources, WriterBootstrapSources)
            and isinstance(sources.runner_holder, PodStdioHoldingReader)
            and sources.runner_holder.selected == self.selected
            and sources.runner_holder.guard == sources.publisher_holder.guard == self.catalog.guard
            and sources.runner_holder.binding == sources.publisher_holder.binding == self.binding,
            "holder_pod_original_operator_selection",
        )
        source_scope = sources.scope()
        _validate_selected(sources.runner_selected, self.binding["service_id"])
        fresh(sources.runner_selected["selected_at"], self.catalog.clock())
        fresh(sources.runner_selected["state_observation"]["observed_at"], self.catalog.clock())
        contexts = WriterHoldingContexts(sources.publisher_holder, sources.runner_holder)
        verifier = HolderTokenVerifier(contexts, clock=self.catalog.clock)
        verifier._current("publisher")
        address, _ = _client_endpoint(endpoint, ca_pem)
        require(address.is_loopback, "holder_pod_stdio_loopback_required")
        role = {k: sources.runner_selected["role"][k] for k in ("name", "arn", "id")}
        account = sources.runner_selected["backend"]["allowed_account_ids"][0]
        profile = {
            "schema": 1,
            "binding": deepcopy(self.binding),
            "holder_selection_sha256": verifier.scope,
            "kind": "runner",
            "account": account,
            "role": role,
            "context": deepcopy(self.selected["context"]),
            "check_run_id": None,
            "endpoint": deepcopy(endpoint),
            "lifetime_seconds": 900,
        }
        self._current()
        require(
            sources.scope() == source_scope
            and checksum(verifier._selection()) == verifier.scope
            and sources.runner_holder.guard == sources.publisher_holder.guard == self.catalog.guard,
            "holder_pod_sources_changed",
        )
        return {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": self.secret_name,
                "namespace": self.namespace,
                "labels": {"writer-action": self.binding["action_id"]},
                "ownerReferences": [
                    {"apiVersion": "v1", "kind": "Pod", "name": self.name, "uid": self.selected["pod"]["uid"]}
                ],
            },
            "type": "Opaque",
            "immutable": True,
            "data": {
                "profile.json": base64.b64encode(_canonical(profile)).decode("ascii"),
                "ca.pem": base64.b64encode(ca_pem.encode("ascii")).decode("ascii"),
            },
        }
