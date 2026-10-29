"""Exercise a synthetic holder revision on the existing isolated local API.

Only new owned namespace/policy/RBAC objects persist temporarily. All workload
requests use server dry-run. This accepts no AWS context or alternate cluster.
"""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import yaml

from platform_core.cloud_bootstrap import ROOT
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.writer_pod import IDENTITY_ENV, IDENTITY_LABELS, IDENTITY_MOUNT, IDENTITY_VOLUME

PREFIX = [
    "kubectl",
    "--kubeconfig",
    str(ROOT / ".local/kubeconfig"),
    "--context",
    "kind-idp-local",
    "--request-timeout=15s",
]
PATHS = {
    "Namespace": "/api/v1/namespaces/",
    "ServiceAccount": "/api/v1/namespaces/{namespace}/serviceaccounts/",
    "Role": "/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/roles/",
    "RoleBinding": "/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/rolebindings/",
    "ValidatingAdmissionPolicy": "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicies/",
    "ValidatingAdmissionPolicyBinding": "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicybindings/",
}


def negative_cases(holder, creator):
    """Each changed manifest remains a valid API request; require policy denial."""
    cases = []

    def add(name, change):
        value = deepcopy(holder)
        change(value)
        cases.append((name, value, creator))

    add(
        "image", lambda p: p["spec"]["containers"][0].update(image="example.invalid/other@sha256:" + "f" * 64)
    )
    add("command", lambda p: p["spec"]["containers"][0].update(command=["/bin/sh"]))
    add("arguments", lambda p: p["spec"]["containers"][0].update(args=["--check"]))
    add("tty", lambda p: p["spec"]["containers"][0].update(tty=True))
    add("stdin", lambda p: p["spec"]["containers"][0].update(stdin=False))
    add("working_directory", lambda p: p["spec"]["containers"][0].update(workingDir="/"))
    add(
        "extra_environment",
        lambda p: p["spec"]["containers"][0]["env"].append({"name": "AWS_ACCESS_KEY_ID", "value": "other"}),
    )
    add(
        "environment_import",
        lambda p: p["spec"]["containers"][0].update(envFrom=[{"secretRef": {"name": "other"}}]),
    )
    add(
        "sidecar",
        lambda p: p["spec"]["containers"].append({"name": "extra", "image": "example.invalid/extra:v1"}),
    )
    add("service_account", lambda p: p["spec"].update(serviceAccountName="default", serviceAccount="default"))
    add("api_token", lambda p: p["spec"].update(automountServiceAccountToken=True))
    add("host_network", lambda p: p["spec"].update(hostNetwork=True))
    add("optional_configuration", lambda p: p["spec"]["volumes"][2]["secret"].update(optional=True))
    add(
        "purpose_audience",
        lambda p: p["spec"]["volumes"][1]["projected"]["sources"][0]["serviceAccountToken"].update(
            audience="foreign"
        ),
    )
    add(
        "extra_projection",
        lambda p: p["spec"]["volumes"][1]["projected"]["sources"].append({"secret": {"name": "other"}}),
    )
    add("host_mount", lambda p: p["spec"]["volumes"].append({"name": "host", "hostPath": {"path": "/"}}))
    add(
        "configuration_path",
        lambda p: p["spec"]["containers"][0]["volumeMounts"][1].update(subPath="other.json"),
    )
    add("foreign_name", lambda p: p["metadata"].update(name=p["metadata"]["name"] + "-other"))
    add("foreign_action", lambda p: p["metadata"]["labels"].update({"writer-action": str(uuid4())}))
    add("extra_annotation", lambda p: p["metadata"]["annotations"].update({"other": "value"}))
    for name, seconds in (("identity_lifetime_short", 79199), ("identity_lifetime_long", 86401)):
        add(
            name,
            lambda p, seconds=seconds: p["spec"]["volumes"][0]["projected"]["sources"][0][
                "serviceAccountToken"
            ].update(expirationSeconds=seconds),
        )
    add(
        "identity_audience",
        lambda p: p["spec"]["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"].update(
            audience="foreign"
        ),
    )
    add("identity_mount", lambda p: p["spec"]["containers"][0]["volumeMounts"][-1].update(mountPath="/other"))
    add(
        "purpose_lifetime",
        lambda p: p["spec"]["volumes"][1]["projected"]["sources"][0]["serviceAccountToken"].update(
            expirationSeconds=601
        ),
    )
    add("identity_label_missing", lambda p: p["metadata"]["labels"].pop("eks.amazonaws.com/pod-identity"))
    add(
        "identity_label_wrong",
        lambda p: p["metadata"]["labels"].update({"eks.amazonaws.com/pod-identity": "disabled"}),
    )
    add("extra_label", lambda p: p["metadata"]["labels"].update({"other": "value"}))
    add("identity_volume_order", lambda p: p["spec"]["volumes"].append(p["spec"]["volumes"].pop(0)))
    cases.append(("foreign_creator", deepcopy(holder), creator + "-other"))
    return cases


class LocalProbe:
    def __init__(self, fixture, directory):
        self.fixture, self.directory = fixture, directory
        self.owner, self.owned, self.checks = uuid4().hex, [], {}
        self.config_sha256, self.versions = None, {}
        self.root_ca = None
        self.namespace = fixture["namespace"]
        require(self.namespace.startswith("idp-run-") and len(self.namespace) == 40, "holder_probe_namespace")

    def call(self, args, *, value=None, actor=None, allowed=False):
        require(
            self.config_sha256 is not None
            and hashlib.sha256((ROOT / ".local/kubeconfig").read_bytes()).hexdigest() == self.config_sha256,
            "holder_probe_local_configuration_changed",
        )
        command = PREFIX + (["--as=" + actor] if actor else []) + args
        result = subprocess.run(
            command,
            input=None if value is None else json.dumps(value),
            capture_output=True,
            text=True,
            timeout=25,
        )
        with (self.directory / "commands.jsonl").open("a") as handle:
            handle.write(
                json.dumps(
                    {
                        "args": args,
                        "actor": actor,
                        "returncode": result.returncode,
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                    }
                )
                + "\n"
            )
        require(allowed or result.returncode == 0, "holder_probe_command_failed")
        return result

    def get(self, entry):
        args = ["get", entry["kind"], entry["name"], "--ignore-not-found", "-o", "json"]
        if entry.get("namespace"):
            args += ["--namespace", entry["namespace"]]
        raw = self.call(args).stdout
        return json.loads(raw) if raw.strip() else None

    def create(self, body):
        obj = deepcopy(body)
        meta = obj["metadata"]
        for key in ("uid", "resourceVersion", "generation"):
            meta.pop(key, None)
        obj.pop("status", None)
        require(
            obj["kind"] in PATHS
            and (
                meta.get("namespace") == self.namespace
                if "{namespace}" in PATHS[obj["kind"]]
                else meta.get("namespace") is None
            )
            and (obj["kind"] != "Namespace" or meta["name"] == self.namespace),
            "holder_probe_owned_scope_required",
        )
        meta.setdefault("labels", {})["idp.local/holder-review"] = self.owner
        if obj["kind"] == "ValidatingAdmissionPolicyBinding":
            spec = obj.get("spec", {})
            owned_policies = {
                e["name"] for e in self.owned if e["kind"] == "ValidatingAdmissionPolicy" and "pin" in e
            }
            require(
                set(spec) == {"policyName", "validationActions", "matchResources"}
                and spec.get("policyName") in owned_policies
                and meta["name"] == spec["policyName"]
                and spec.get("validationActions") == ["Deny"]
                and spec.get("matchResources")
                == {
                    "namespaceSelector": {
                        "matchLabels": {
                            "kubernetes.io/metadata.name": self.namespace,
                            "idp-runner": "controlled",
                        }
                    }
                },
                "holder_probe_binding_scope_required",
            )
        if obj["kind"] == "ValidatingAdmissionPolicy":
            # A test-only second scope prevents any binding from targeting peers.
            obj["spec"]["matchConditions"] = [
                {
                    "name": "owned-test-namespace",
                    "expression": "request.namespace == " + json.dumps(self.namespace),
                }
            ]
        entry = {"kind": obj["kind"], "name": meta["name"], "namespace": meta.get("namespace")}
        require(obj["kind"] in PATHS and self.get(entry) is None, "holder_probe_name_collision")
        self.owned.append(entry)
        self.save()
        actual = json.loads(self.call(["create", "-f", "-", "-o", "json"], value=obj).stdout)
        entry["pin"] = object_pin(actual, entry["kind"], entry["name"], entry["namespace"])
        self.save()
        return actual

    def save(self):
        (self.directory / "owned.json").write_text(
            json.dumps({"owner": self.owner, "objects": self.owned}, indent=2)
        )

    def typed(self, entry):
        for _ in range(40):
            value = self.get(entry)
            status = value.get("status", {})
            if status.get("observedGeneration") == value["metadata"]["generation"]:
                require(
                    status.get("typeChecking") is not None
                    and not status["typeChecking"].get("expressionWarnings"),
                    "holder_probe_type_warnings",
                )
                return value
            time.sleep(0.25)
        raise RuntimeError("holder_probe_typecheck_timeout")

    def dry(self, body, actor, *, denied=False):
        result = self.call(
            ["create", "--dry-run=server", "-f", "-", "-o", "json"], value=body, actor=actor, allowed=True
        )
        if denied:
            return (
                result.returncode != 0
                and self.fixture["original_policies"][2]["metadata"]["name"] in result.stderr
                and "denied" in result.stderr.lower()
            )
        return result.returncode == 0

    def check(self, name, value):
        self.checks[name] = value is True
        require(self.checks[name], "holder_probe_failed_" + name)

    def run(self):
        f, ns = self.fixture, self.namespace
        raw_config = (ROOT / ".local/kubeconfig").read_bytes()
        config = yaml.safe_load(raw_config)
        context = next(c["context"] for c in config["contexts"] if c["name"] == "kind-idp-local")
        cluster = next(c["cluster"] for c in config["clusters"] if c["name"] == context["cluster"])
        user = next(c["user"] for c in config["users"] if c["name"] == context["user"])
        server = cluster["server"]
        require(re.fullmatch(r"https://127\.0\.0\.1:[0-9]+", server), "holder_probe_loopback_only")
        require(
            set(user) == {"client-certificate-data", "client-key-data"}
            and set(cluster) == {"server", "certificate-authority-data"},
            "holder_probe_local_certificate_configuration",
        )
        self.config_sha256 = hashlib.sha256(raw_config).hexdigest()
        self.root_ca = (
            base64.b64decode(cluster["certificate-authority-data"], validate=True).decode("ascii").strip()
        )
        version = json.loads(self.call(["version", "-o", "json"]).stdout)
        self.versions = {
            "client": version["clientVersion"]["gitVersion"],
            "server": version["serverVersion"]["gitVersion"],
        }
        self.check("reviewed_server_minor", version["serverVersion"]["minor"] == "36")
        self.create(
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {"name": ns, "labels": {"idp-runner": "controlled"}},
            }
        )
        self.create(
            {
                "apiVersion": "v1",
                "kind": "ServiceAccount",
                "metadata": {"name": "terraform", "namespace": ns},
                "automountServiceAccountToken": False,
            }
        )
        for obj in f["roles"]:
            self.create(obj)
        self.create(
            {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "Role",
                "metadata": {"name": "probe-pod-create", "namespace": ns},
                "rules": [{"apiGroups": [""], "resources": ["pods"], "verbs": ["create"]}],
            }
        )
        controller = "system:kube-controller-manager"
        self.create(
            {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "RoleBinding",
                "metadata": {"name": "probe-pod-create", "namespace": ns},
                "roleRef": {
                    "apiGroup": "rbac.authorization.k8s.io",
                    "kind": "Role",
                    "name": "probe-pod-create",
                },
                "subjects": [
                    {"apiGroup": "rbac.authorization.k8s.io", "kind": "User", "name": a}
                    for a in (f["creator"], f["creator"] + "-other", controller)
                ],
            }
        )
        for obj in f["original_policies"]:
            self.create(obj)
        policies = [e for e in self.owned if e["kind"] == "ValidatingAdmissionPolicy"]
        for entry in policies:
            self.typed(entry)
        holder = deepcopy(f["holder"])
        holder["spec"] = f["admitted_holder_spec"]
        holder["metadata"]["labels"].update(IDENTITY_LABELS)
        submitter = "system:serviceaccount:" + ns + ":submitter"
        for _ in range(40):
            if self.dry(f["job"], submitter) and self.dry(holder, f["creator"], denied=True):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("holder_probe_baseline_not_enforced")
        self.check("original_job_allowed_before_revision", True)
        self.check("holder_denied_before_revision", True)
        entry = policies[1]
        current = self.get(entry)
        require(
            object_pin(current, entry["kind"], entry["name"], None) == entry["pin"],
            "holder_probe_policy_changed",
        )
        revised = deepcopy(f["revised_policy"])
        revised["metadata"] = current["metadata"]
        revised["spec"]["matchConditions"] = current["spec"]["matchConditions"]
        updated = json.loads(self.call(["replace", "-f", "-", "-o", "json"], value=revised).stdout)
        entry["pin"] = object_pin(updated, entry["kind"], entry["name"], None)
        self.save()
        self.typed(entry)
        self.check("revised_policy_typecheck_clear", True)
        for _ in range(40):
            if self.dry(holder, f["creator"]):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("holder_probe_revision_not_enforced")
        self.check("reviewed_holder_allowed", True)
        for seconds in (79200, 82346):
            changed = deepcopy(holder)
            changed["spec"]["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"][
                "expirationSeconds"
            ] = seconds
            self.check("identity_lifetime_allowed_" + str(seconds), self.dry(changed, f["creator"]))
        for name, body, actor in negative_cases(holder, f["creator"]):
            self.check("deny_" + name, self.dry(body, actor, denied=True))
        self.check("original_job_allowed_after_revision", self.dry(f["job"], submitter))
        job_pod = {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {
                "name": f["job"]["metadata"]["name"] + "-probe",
                "namespace": ns,
                "ownerReferences": [
                    {
                        "apiVersion": "batch/v1",
                        "kind": "Job",
                        "name": f["job"]["metadata"]["name"],
                        "uid": str(uuid4()),
                        "controller": True,
                    }
                ],
            },
            "spec": deepcopy(f["job"]["spec"]["template"]["spec"]),
        }
        job_pod["spec"]["containers"][0]["env"] += [
            {"name": "AWS_STS_REGIONAL_ENDPOINTS", "value": "regional"},
            *deepcopy(IDENTITY_ENV),
        ]
        job_pod["spec"]["containers"][0]["volumeMounts"].append(
            {**IDENTITY_MOUNT, "mountPath": IDENTITY_MOUNT["mountPath"].rstrip("/")}
        )
        job_pod["spec"]["volumes"].insert(0, deepcopy(IDENTITY_VOLUME))
        job_pod["metadata"]["labels"] = deepcopy(IDENTITY_LABELS)
        self.check("original_controller_pod_allowed", self.dry(job_pod, controller))
        job_pod["metadata"]["name"] = holder["metadata"]["name"]
        self.check("reserved_name_cannot_fall_back_to_runner", self.dry(job_pod, controller, denied=True))
        bad_job = deepcopy(f["job"])
        bad_job["spec"]["template"]["spec"]["containers"][0]["image"] = "example.invalid/other:latest"
        result = self.call(
            ["create", "--dry-run=server", "-f", "-", "-o", "json"],
            value=bad_job,
            actor=submitter,
            allowed=True,
        )
        self.check(
            "original_invalid_job_still_denied",
            result.returncode != 0
            and "idp-runner-job-" in result.stderr
            and "denied" in result.stderr.lower(),
        )
        for label, actor, args in [
            (
                "terraform_cannot_create_pods",
                f"system:serviceaccount:{ns}:terraform",
                ["create", "pods", "-n", ns],
            ),
            ("creator_cannot_read_secrets", f["creator"], ["get", "secrets", "-n", ns]),
            (
                "creator_cannot_attach_without_grant",
                f["creator"],
                ["create", "pods", "--subresource=attach", "-n", ns],
            ),
            ("creator_has_no_cross_namespace_create", f["creator"], ["create", "pods", "-n", "default"]),
        ]:
            result = self.call(["auth", "can-i", *args], actor=actor, allowed=True)
            self.check(label, result.returncode == 1 and result.stdout.strip() == "no")
        for kind in ("pods", "jobs"):
            values = json.loads(self.call(["get", kind, "-n", ns, "-o", "json"]).stdout)
            self.check("no_persisted_" + kind, values["items"] == [])

    def cleanup(self):
        namespace = next((e for e in self.owned if e["kind"] == "Namespace"), None)
        if namespace is not None and self.get(namespace) is not None:
            actual = self.get(namespace)
            require(
                actual["metadata"].get("labels", {}).get("idp.local/holder-review") == self.owner
                and "pin" in namespace
                and object_pin(actual, "Namespace", self.namespace, None) == namespace["pin"],
                "holder_probe_cleanup_namespace_changed",
            )
            resources = self.call(
                ["api-resources", "--namespaced=true", "--verbs=list", "-o", "name"]
            ).stdout.split()
            require(
                0 < len(resources) <= 256 and all(re.fullmatch(r"[a-z][a-z0-9.-]*", r) for r in resources),
                "holder_probe_cleanup_inventory_unavailable",
            )
            kinds = {
                "serviceaccounts": "ServiceAccount",
                "roles.rbac.authorization.k8s.io": "Role",
                "rolebindings.rbac.authorization.k8s.io": "RoleBinding",
            }
            deadline = time.monotonic() + 60
            for resource in sorted(set(resources)):
                require(time.monotonic() < deadline, "holder_probe_cleanup_inventory_timeout")
                rows = json.loads(self.call(["get", resource, "-n", self.namespace, "-o", "json"]).stdout)
                require(isinstance(rows.get("items"), list), "holder_probe_cleanup_inventory_unavailable")
                for item in rows["items"]:
                    meta = item.get("metadata", {})
                    require(meta.get("namespace") == self.namespace, "holder_probe_cleanup_foreign_namespace")
                    owned = next(
                        (
                            e
                            for e in self.owned
                            if e["kind"] == kinds.get(resource)
                            and e["name"] == meta.get("name")
                            and e.get("pin", {}).get("uid") == meta.get("uid")
                        ),
                        None,
                    )
                    if owned is not None:
                        require(
                            meta.get("labels", {}).get("idp.local/holder-review") == self.owner,
                            "holder_probe_cleanup_owner_changed",
                        )
                        continue
                    default_sa = (
                        resource == "serviceaccounts"
                        and meta.get("name") == "default"
                        and not item.get("secrets")
                        and not item.get("imagePullSecrets")
                        and item.get("automountServiceAccountToken") in (None, False)
                        and not meta.get("ownerReferences")
                    )
                    default_ca = (
                        resource == "configmaps"
                        and meta.get("name") == "kube-root-ca.crt"
                        and set(item.get("data", {})) == {"ca.crt"}
                        and self.root_ca is not None
                        and item["data"]["ca.crt"].strip() == self.root_ca
                        and not item.get("binaryData")
                        and not meta.get("ownerReferences")
                    )
                    require(default_sa or default_ca, "holder_probe_cleanup_namespace_in_use")
            require(time.monotonic() < deadline, "holder_probe_cleanup_inventory_timeout")
        for entry in reversed(self.owned):
            if entry["kind"] == "Namespace":
                continue
            value = self.get(entry)
            if value is None:
                continue
            require(
                value["metadata"].get("labels", {}).get("idp.local/holder-review") == self.owner,
                "holder_probe_cleanup_owner_changed",
            )
            require(
                "pin" in entry
                and object_pin(value, entry["kind"], entry["name"], entry["namespace"]) == entry["pin"],
                "holder_probe_cleanup_definition_changed",
            )
            path = PATHS[entry["kind"]].format(namespace=entry["namespace"]) + entry["name"]
            self.call(
                ["delete", "--raw", path, "-f", "-"],
                value={
                    "apiVersion": "v1",
                    "kind": "DeleteOptions",
                    "preconditions": {
                        "uid": entry["pin"]["uid"],
                        "resourceVersion": value["metadata"]["resourceVersion"],
                    },
                },
            )
            for _ in range(40):
                if self.get(entry) is None:
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("holder_probe_cleanup_absence_unproven")
        self.check("owned_test_admission_identity_rbac_removed", True)
        if namespace is not None:
            self.check("owned_namespace_retained_without_cascade", self.get(namespace) is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "holder_probe_output_exists")
    directory = args.output.with_suffix("")
    directory.mkdir(mode=0o700)
    fixture = json.loads(args.fixture.read_bytes())
    probe = LocalProbe(fixture, directory)
    report = {
        "started_at": datetime.now(UTC).isoformat(),
        "classification": "Actual isolated local Kubernetes admission/RBAC, simulated EKS injection and IAM usernames; workloads are server dry-run only",
        "fixture_sha256": checksum(fixture),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "input_checksums": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "scripts/holder_admission_check.py",
                "src/platform_core/holder_admission.py",
                "src/platform_core/writer_pod.py",
                "src/platform_core/runner_jobs.py",
                "deploy/writer-holder/pod-fields-v1.36.json",
                "tests/test_holder_admission.py",
            )
        },
        "checks": probe.checks,
        "success": False,
        "aws_resources_created": 0,
        "shared_teardown": False,
    }
    try:
        probe.run()
        report["success"] = True
    except Exception as error:
        report["failure"] = str(error)
    finally:
        try:
            probe.cleanup()
        except Exception as error:
            report["success"] = False
            report["cleanup_failure"] = str(error)
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["kubernetes_versions"] = probe.versions
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
