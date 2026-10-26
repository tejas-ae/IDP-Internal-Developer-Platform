"""Select and inspect the original holder installation without activating it.

The preparation's UID/definition pins remain authoritative. Live objects never
become their own baseline. No policy, action, journal or workload is created.
"""

import re
from copy import deepcopy
from pathlib import Path

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.runner_jobs import normalize_admission_defaults
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_messages import _json
from platform_core.writer_operator import RetainedWriterSelection, _private_json

GROUP = "admissionregistration.k8s.io"


class RetainedHolderInstallation:
    def __init__(self, selection):
        require(isinstance(selection, RetainedWriterSelection), "installation_original_selection")
        self.selection = selection
        selection.current()
        private = selection.root / ".local/cloud"
        pointer, pointer_sha = _private_json(private / "aws-delete-preparation-recovery.json")
        path = Path(pointer["directory"]) / "selection.json"
        prepared, prepared_sha = _private_json(path)
        require(
            pointer_sha == selection.inputs["original_preparation"]
            and prepared_sha == selection.inputs["original_selection"],
            "installation_original_preparation",
        )
        artifact = (
            private
            / "requests"
            / selection.expected["provisioning_operation_id"]
            / "runner-admission-objects.json"
        )
        stored, artifact_sha = _private_json(artifact)
        self.files = {
            "original_preparation_pointer": _PinnedFile(
                private / "aws-delete-preparation-recovery.json", pointer_sha
            ),
            "original_preparation_selection": _PinnedFile(path, prepared_sha),
            "original_runner_admission": _PinnedFile(artifact, artifact_sha),
        }
        self.namespace = "idp-run-" + selection.expected["service_id"].replace("-", "")
        fixture = selection.expected["provisioning_operation_id"].replace("-", "")[:12]
        self.policy_name = "idp-runner-pod-" + fixture
        expected = {
            "apiVersion": "v1",
            "kind": "List",
            "items": [
                {
                    "apiVersion": GROUP + "/v1",
                    "kind": "ValidatingAdmissionPolicyBinding",
                    "metadata": {"name": self.policy_name, "labels": {"fixture": fixture}},
                    "spec": {
                        "policyName": self.policy_name,
                        "validationActions": ["Deny"],
                        "matchResources": {
                            "namespaceSelector": {
                                "matchLabels": {
                                    "kubernetes.io/metadata.name": self.namespace,
                                    "idp-runner": "controlled",
                                }
                            }
                        },
                    },
                }
            ],
        }
        require(stored == expected, "installation_original_binding_artifact")
        self.binding_definition = deepcopy(expected["items"][0])
        definitions = {
            "namespace": ("Namespace", self.namespace, None),
            "service_account": ("ServiceAccount", "terraform", self.namespace),
            "policy": ("ValidatingAdmissionPolicy", self.policy_name, None),
            "binding": ("ValidatingAdmissionPolicyBinding", self.policy_name, None),
        }
        pins = prepared.get("kubernetes")
        require(isinstance(pins, list), "installation_original_object_pins")
        self.pins = {}
        for key, (kind, name, namespace) in definitions.items():
            chosen = [
                p
                for p in pins
                if isinstance(p, dict)
                and p.get("kind") == kind
                and p.get("name") == name
                and p.get("namespace") == namespace
            ]
            if key == "service_account" and not chosen:
                continue
            require(len(chosen) == 1, "installation_original_object_pin")
            pin = chosen[0]
            require(
                set(pin) == {"kind", "name", "namespace", "uid", "definition_sha256"}
                and canonical_uuid(pin["uid"])
                and re.fullmatch(r"[a-f0-9]{64}", pin["definition_sha256"]),
                "installation_original_object_pin",
            )
            self.pins[key] = deepcopy(pin)
        self.scope = checksum(self._state())
        self.current()

    def __repr__(self):
        return "RetainedHolderInstallation(grants=0, historical_pin_coverage_separate=True)"

    def _state(self):
        return {
            "selection": self.selection.scope,
            "namespace": self.namespace,
            "policy_name": self.policy_name,
            "pins": self.pins,
            "binding_definition": self.binding_definition,
            "inputs": {k: f.digest for k, f in self.files.items()},
        }

    def current(self):
        self.selection.current()
        require(checksum(self._state()) == self.scope, "installation_selection_changed")
        for file in self.files.values():
            file.read()
        self.selection.current()

    def paths(self):
        self.current()
        return {
            "namespace": "/api/v1/namespaces/" + self.namespace,
            "service_account": f"/api/v1/namespaces/{self.namespace}/serviceaccounts/terraform",
            "policy": f"/apis/{GROUP}/v1/validatingadmissionpolicies/{self.policy_name}",
            "binding": f"/apis/{GROUP}/v1/validatingadmissionpolicybindings/{self.policy_name}",
        }

    def definitions(self):
        self.current()
        return {
            "namespace": ("Namespace", self.namespace, None),
            "service_account": ("ServiceAccount", "terraform", self.namespace),
            "policy": ("ValidatingAdmissionPolicy", self.policy_name, None),
            "binding": ("ValidatingAdmissionPolicyBinding", self.policy_name, None),
        }

    def access_reviews(self):
        self.current()
        attrs = {
            "create_pods": {"group": "", "resource": "pods", "verb": "create", "namespace": self.namespace},
            "create_secrets": {
                "group": "",
                "resource": "secrets",
                "verb": "create",
                "namespace": self.namespace,
            },
            "read_policy": {
                "group": GROUP,
                "resource": "validatingadmissionpolicies",
                "verb": "get",
                "name": self.policy_name,
            },
            "update_policy": {
                "group": GROUP,
                "resource": "validatingadmissionpolicies",
                "verb": "update",
                "name": self.policy_name,
            },
            "read_binding": {
                "group": GROUP,
                "resource": "validatingadmissionpolicybindings",
                "verb": "get",
                "name": self.policy_name,
            },
        }
        return {
            k: {
                "apiVersion": "authorization.k8s.io/v1",
                "kind": "SelfSubjectAccessReview",
                "spec": {
                    "resourceAttributes": {
                        name: value for name, value in v.items() if name != "group" or value != ""
                    }
                },
            }
            for k, v in attrs.items()
        }


def inspect_installation(client):
    from platform_core.writer_kubernetes import OriginalKubernetesClient

    require(
        isinstance(client, OriginalKubernetesClient)
        and client.authenticated
        and isinstance(client.installation, RetainedHolderInstallation),
        "installation_authenticated_original_client",
    )
    selected = client.installation
    selected.current()
    started, tick = client.clock(), client.monotonic()
    paths = selected.paths()
    definitions = selected.definitions()

    def budget():
        selected.current()
        now, current = client.clock(), client.monotonic()
        require(
            0 <= (now - started).total_seconds() <= 60 and 0 <= current - tick <= 60,
            "installation_review_deadline",
        )

    def read(key):
        budget()
        response = client.get(paths[key], follow_redirects=False)
        value = _json(response.content)
        budget()
        if response.status_code == 404:
            require(
                value.get("apiVersion") == "v1"
                and value.get("kind") == "Status"
                and value.get("code") == 404
                and value.get("reason") == "NotFound"
                and value.get("status") == "Failure",
                "installation_missing_response",
            )
            return None, {
                "present": False,
                "original_pin_recorded": key in selected.pins,
                "original_uid_matches": False if key in selected.pins else None,
                "original_definition_matches": False if key in selected.pins else None,
            }
        require(response.status_code == 200, "installation_original_read_unavailable")
        pin = selected.pins.get(key)
        require(
            value.get("apiVersion") == ("v1" if key in {"namespace", "service_account"} else GROUP + "/v1"),
            "installation_original_object_version",
        )
        actual = object_pin(value, *definitions[key])
        require(canonical_uuid(actual["uid"]), "installation_original_object_uid")
        result = {
            "present": True,
            "original_pin_recorded": pin is not None,
            "original_uid_matches": None if pin is None else actual["uid"] == pin["uid"],
            "original_definition_matches": None
            if pin is None
            else actual["definition_sha256"] == pin["definition_sha256"],
        }
        if key == "namespace":
            result["active"] = value.get("status", {}).get("phase") == "Active"
            result["controlled_namespace_labels_match"] = (
                value.get("metadata", {}).get("labels", {}).get("idp-runner") == "controlled"
                and value["metadata"]["labels"].get("kubernetes.io/metadata.name") == selected.namespace
            )
        if key == "service_account":
            result["api_token_automount_disabled"] = value.get("automountServiceAccountToken") is False
        if key == "policy":
            meta, status = value.get("metadata", {}), value.get("status", {})
            result["typecheck_current_and_clear"] = (
                type(meta.get("generation")) is int
                and meta["generation"] > 0
                and status.get("observedGeneration") == meta["generation"]
                and status.get("typeChecking") is not None
                and not status["typeChecking"].get("expressionWarnings")
            )
            spec = value.get("spec", {})
            matcher = normalize_admission_defaults(spec, "matchConstraints").get("matchConstraints", {})
            result["basic_policy_configuration_matches"] = (
                spec.get("failurePolicy") == "Fail"
                and matcher
                == {
                    "resourceRules": [
                        {
                            "apiGroups": [""],
                            "apiVersions": ["v1"],
                            "operations": ["CREATE"],
                            "resources": ["pods"],
                        }
                    ]
                }
                and not spec.get("matchConditions")
                and not spec.get("paramKind")
                and isinstance(spec.get("validations"), list)
                and bool(spec["validations"])
            )
        if key == "binding":
            spec = normalize_admission_defaults(value.get("spec", {}), "matchResources")
            result["canonical_deny_scope_matches"] = (
                spec == selected.binding_definition["spec"]
                and value.get("metadata", {}).get("labels")
                == selected.binding_definition["metadata"]["labels"]
            )
        return actual, result

    before = {key: read(key) for key in paths}
    permissions = {}
    for key in selected.access_reviews():
        budget()
        permissions[key] = client.installation_access_review(key)
        budget()
    after = {key: read(key) for key in reversed(paths)}
    require(before == after, "installation_changed_during_review")
    budget()
    checks = {key: row[1] for key, row in before.items()}
    recorded_match = all(
        checks[key]["present"]
        and checks[key]["original_uid_matches"]
        and checks[key]["original_definition_matches"]
        for key in selected.pins
    )
    identity_fields = {"original_pin_recorded", "original_uid_matches", "original_definition_matches"}
    return {
        "classification": "Dated original installation readback and authorization queries; no admission, permission grant or holder startup",
        "observed_at": client.clock().isoformat(),
        "objects": checks,
        "all_original_objects_match": len(selected.pins) == len(paths) and recorded_match,
        "all_recorded_objects_match": recorded_match,
        "observed_configuration_checks_passed": all(
            all(v for k, v in values.items() if k not in identity_fields) for values in checks.values()
        ),
        "original_pin_coverage_complete": len(selected.pins) == len(paths),
        "access_allowed": permissions,
        "all_reviewed_access_allowed": all(permissions.values()),
        "original_installation_scope_sha256": selected.scope,
        "original_input_sha256": {k: f.digest for k, f in selected.files.items()},
        "read_requests": 8,
        "access_review_requests": 5,
        "persistent_changes": 0,
        "holder_token_reviews": 0,
        "runtime_ready": False,
        "shared_teardown": False,
    }
