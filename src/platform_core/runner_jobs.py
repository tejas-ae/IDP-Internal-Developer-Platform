"""Approved Job templates, admission rules and safe existing-Job adoption."""

from copy import deepcopy

from platform_core.runner_contract import Rejected, digest

ENV_KEYS = [
    "AWS_EC2_METADATA_DISABLED",
    "AWS_DEFAULT_REGION",
    "HOME",
    "RUNNER_SERVICE_ID",
    "RUNNER_OPERATION_ID",
    "RUNNER_GENERATION",
    "RUNNER_APPROVAL_SHA256",
]


def job_manifest(namespace, image, approval, approval_sha):
    operation = approval["operation_id"].replace("-", "")
    name = "run-" + operation
    values = [
        "true",
        "us-east-1",
        "/tmp",
        approval["service_id"],
        approval["operation_id"],
        str(approval["generation"]),
        approval_sha,
    ]
    labels = {"app.kubernetes.io/part-of": "idp", "runner-operation": operation}
    job = {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {"name": name, "namespace": namespace, "labels": labels},
        "spec": {
            "parallelism": 1,
            "completions": 1,
            "backoffLimit": 0,
            "template": {
                "metadata": {"labels": labels},
                "spec": {
                    "serviceAccountName": "terraform",
                    "automountServiceAccountToken": False,
                    "restartPolicy": "Never",
                    "terminationGracePeriodSeconds": 60,
                    "dnsPolicy": "ClusterFirst",
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": 10000,
                        "runAsGroup": 10000,
                        "fsGroup": 10000,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "volumes": [
                        {"name": "input", "configMap": {"name": "approval-" + operation}},
                        {"name": "work", "emptyDir": {"sizeLimit": "256Mi"}},
                        {"name": "tmp", "emptyDir": {"sizeLimit": "64Mi"}},
                    ],
                    "containers": [
                        {
                            "name": "runner",
                            "image": image,
                            "imagePullPolicy": "IfNotPresent",
                            "command": ["/usr/local/bin/python", "/opt/runner/entry.py"],
                            "env": [
                                {"name": key, "value": value}
                                for key, value in zip(ENV_KEYS, values, strict=True)
                            ],
                            "resources": {
                                "requests": {"cpu": "100m", "memory": "256Mi"},
                                "limits": {"cpu": "1", "memory": "1Gi"},
                            },
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "volumeMounts": [
                                {"name": "input", "mountPath": "/input", "readOnly": True},
                                {"name": "work", "mountPath": "/work"},
                                {"name": "tmp", "mountPath": "/tmp"},
                            ],
                        }
                    ],
                },
            },
        },
    }
    job["metadata"]["annotations"] = {"idp.example/job-sha256": digest(job["spec"])}
    contract = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": "runner-contract", "namespace": namespace},
        "data": {
            "namespace": namespace,
            "jobName": name,
            "bundleName": "approval-" + operation,
            "image": image,
            "submitter": f"system:serviceaccount:{namespace}:submitter",
            "serviceId": approval["service_id"],
            "operationId": approval["operation_id"],
            "generation": str(approval["generation"]),
            "approvalSha": approval_sha,
        },
    }
    return job, contract


def verify_existing_job(observed, expected):
    def contains(actual, selected):
        if isinstance(selected, dict):
            return isinstance(actual, dict) and all(
                key in actual and contains(actual[key], value) for key, value in selected.items()
            )
        if isinstance(selected, list):
            return (
                isinstance(actual, list)
                and len(actual) == len(selected)
                and all(contains(a, s) for a, s in zip(actual, selected, strict=True))
            )
        return actual == selected

    if not observed.get("metadata", {}).get("uid") or not contains(observed, expected):
        raise Rejected("existing_job_mismatch")
    spec = observed["spec"]
    if (
        any(key in spec for key in ["activeDeadlineSeconds", "ttlSecondsAfterFinished"])
        or spec.get("parallelism") != 1
    ):
        raise Rejected("existing_job_lifetime_or_parallelism")
    pod = spec["template"]["spec"]
    if (
        pod.get("hostNetwork")
        or pod.get("hostPID")
        or pod.get("hostIPC")
        or pod.get("initContainers")
        or pod.get("ephemeralContainers")
    ):
        raise Rejected("existing_job_privilege")
    return observed["metadata"]["uid"]


def role_objects(namespace):
    role = {
        "apiVersion": "rbac.authorization.k8s.io/v1",
        "kind": "Role",
        "metadata": {"name": "submitter", "namespace": namespace},
        "rules": [
            {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": ["create", "get", "list"]},
            {"apiGroups": [""], "resources": ["pods"], "verbs": ["get", "list"]},
            {
                "apiGroups": [""],
                "resources": ["configmaps"],
                "resourceNames": ["runner-contract"],
                "verbs": ["get"],
            },
        ],
    }
    binding = {
        "apiVersion": "rbac.authorization.k8s.io/v1",
        "kind": "RoleBinding",
        "metadata": {"name": "submitter", "namespace": namespace},
        "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "submitter"},
        "subjects": [{"kind": "ServiceAccount", "name": "submitter", "namespace": namespace}],
    }
    controller = deepcopy(role)
    controller["metadata"]["name"] = "runner-parameter-reader"
    controller["rules"] = role["rules"][-1:]
    controller_binding = deepcopy(binding)
    controller_binding["metadata"]["name"] = "runner-parameter-reader"
    controller_binding["roleRef"]["name"] = "runner-parameter-reader"
    controller_binding["subjects"] = [
        {"kind": "User", "apiGroup": "rbac.authorization.k8s.io", "name": "system:kube-controller-manager"},
        {"kind": "ServiceAccount", "name": "job-controller", "namespace": "kube-system"},
    ]
    return [
        {
            "apiVersion": "v1",
            "kind": "ServiceAccount",
            "metadata": {"name": "submitter", "namespace": namespace},
            "automountServiceAccountToken": False,
        },
        role,
        binding,
        controller,
        controller_binding,
    ]


def admission_objects(namespace, fixture):
    common = [
        (
            "variables.p.serviceAccountName == 'terraform' && variables.p.automountServiceAccountToken == false && variables.p.restartPolicy == 'Never' && variables.p.terminationGracePeriodSeconds == 60",
            "Use the runner identity without an API token.",
        ),
        (
            "variables.p.containers.size() == 1 && (!has(variables.p.initContainers) || variables.p.initContainers.size() == 0) && (!has(variables.p.ephemeralContainers) || variables.p.ephemeralContainers.size() == 0)",
            "Only one trusted container is allowed.",
        ),
        (
            "variables.c.name == 'runner' && variables.c.image == params.data.image && variables.c.imagePullPolicy == 'IfNotPresent' && variables.c.command == ['/usr/local/bin/python', '/opt/runner/entry.py'] && (!has(variables.c.args) || variables.c.args.size() == 0) && (!has(variables.c.envFrom) || variables.c.envFrom.size() == 0)",
            "Use the reviewed image and fixed entrypoint.",
        ),
        (
            "variables.p.securityContext.runAsNonRoot && variables.p.securityContext.runAsUser == 10000 && variables.p.securityContext.runAsGroup == 10000 && variables.p.securityContext.fsGroup == 10000 && variables.p.securityContext.seccompProfile.type == 'RuntimeDefault' && (!has(variables.p.securityContext.sysctls) || variables.p.securityContext.sysctls.size() == 0)",
            "Keep the approved unprivileged pod security settings.",
        ),
        (
            "variables.c.securityContext.allowPrivilegeEscalation == false && variables.c.securityContext.readOnlyRootFilesystem && variables.c.securityContext.capabilities.drop == ['ALL'] && (!has(variables.c.securityContext.capabilities.add) || variables.c.securityContext.capabilities.add.size() == 0) && (!has(variables.c.securityContext.privileged) || !variables.c.securityContext.privileged) && (!has(variables.c.securityContext.runAsUser) || variables.c.securityContext.runAsUser == 10000)",
            "No privilege, writable root or extra capabilities.",
        ),
        (
            " && ".join(
                f"(!has(variables.p.{key}) || !variables.p.{key})"
                for key in ["hostNetwork", "hostPID", "hostIPC", "shareProcessNamespace"]
            ),
            "Host namespaces are forbidden.",
        ),
        (
            "!has(variables.p.nodeName) && (!has(variables.p.nodeSelector) || variables.p.nodeSelector.size() == 0) && !has(variables.p.affinity) && !has(variables.p.runtimeClassName) && !has(variables.p.priorityClassName) && (!has(variables.p.hostAliases) || variables.p.hostAliases.size() == 0) && (!has(variables.p.imagePullSecrets) || variables.p.imagePullSecrets.size() == 0)",
            "No scheduling, host lookup or registry credential overrides.",
        ),
        (
            "variables.p.dnsPolicy == 'ClusterFirst' && !has(variables.p.dnsConfig) && (!has(variables.c.stdin) || !variables.c.stdin) && (!has(variables.c.tty) || !variables.c.tty) && !has(variables.c.lifecycle) && (!has(variables.c.ports) || variables.c.ports.size() == 0) && (!has(variables.p.resourceClaims) || variables.p.resourceClaims.size() == 0) && variables.p.schedulerName == 'default-scheduler'",
            "No alternate DNS, device claims or interactive execution hooks.",
        ),
        (
            "variables.c.resources.requests.size() == 2 && variables.c.resources.limits.size() == 2 && variables.c.resources.requests['cpu'] == '100m' && variables.c.resources.requests['memory'] == '256Mi' && variables.c.resources.limits['cpu'] == '1' && variables.c.resources.limits['memory'] == '1Gi'",
            "Use the bounded CPU and memory profile.",
        ),
        (
            "variables.p.volumes.exists(v, v.name == 'input' && has(v.configMap) && v.configMap.name == params.data.bundleName && (!has(v.configMap.items) || v.configMap.items.size() == 0)) && variables.p.volumes.exists(v, v.name == 'work' && has(v.emptyDir) && v.emptyDir.sizeLimit == '256Mi' && (!has(v.emptyDir.medium) || v.emptyDir.medium == '')) && variables.p.volumes.exists(v, v.name == 'tmp' && has(v.emptyDir) && v.emptyDir.sizeLimit == '64Mi' && (!has(v.emptyDir.medium) || v.emptyDir.medium == ''))",
            "Mount only the approved inputs and bounded temporary storage.",
        ),
        (
            "variables.c.volumeMounts.exists(m, m.name == 'input' && m.mountPath == '/input' && m.readOnly) && variables.c.volumeMounts.exists(m, m.name == 'work' && m.mountPath == '/work') && variables.c.volumeMounts.exists(m, m.name == 'tmp' && m.mountPath == '/tmp') && variables.c.volumeMounts.all(m, !has(m.subPath) && !has(m.subPathExpr) && !has(m.mountPropagation))",
            "Keep the approved mount paths and read-only input.",
        ),
    ]
    fields = [
        "'true'",
        "'us-east-1'",
        "'/tmp'",
        "params.data.serviceId",
        "params.data.operationId",
        "params.data.generation",
        "params.data.approvalSha",
    ]
    common.append(
        (
            " && ".join(
                f"variables.c.env.exists(e, e.name == '{key}' && e.value == {value} && !has(e.valueFrom))"
                for key, value in zip(ENV_KEYS, fields, strict=True)
            ),
            "Environment must match the selected approval.",
        )
    )
    objects = []
    for kind in ["job", "pod"]:
        name = "idp-runner-" + kind + "-" + fixture
        validations = list(common)
        if kind == "job":
            validations += [
                (
                    "request.userInfo.username == params.data.submitter && object.metadata.name == params.data.jobName",
                    "Only the selected submitter and operation may create this Job.",
                ),
                (
                    "object.spec.parallelism == 1 && object.spec.completions == 1 && object.spec.backoffLimit == 0 && !has(object.spec.activeDeadlineSeconds) && !has(object.spec.ttlSecondsAfterFinished) && (!has(object.spec.suspend) || !object.spec.suspend) && (!has(object.spec.manualSelector) || !object.spec.manualSelector)",
                    "No automatic apply retry, deadline, suspension or deletion.",
                ),
                (
                    "variables.p.volumes.size() == 3 && variables.c.volumeMounts.size() == 3 && variables.c.env.size() == 7",
                    "No extra mounts or environment entries.",
                ),
            ]
        else:
            validations += [
                (
                    "request.userInfo.username in ['system:kube-controller-manager','system:serviceaccount:kube-system:job-controller'] && object.metadata.ownerReferences.size() == 1 && object.metadata.ownerReferences[0].kind == 'Job' && object.metadata.ownerReferences[0].name == params.data.jobName && object.metadata.ownerReferences[0].controller",
                    "Only the approved Job controller may create a runner pod.",
                ),
                (
                    "variables.p.volumes.size() == 4 && variables.c.volumeMounts.size() == 4 && variables.p.volumes.exists(v, v.name == 'eks-pod-identity-token' && has(v.projected) && v.projected.sources.size() == 1 && has(v.projected.sources[0].serviceAccountToken) && v.projected.sources[0].serviceAccountToken.audience == 'pods.eks.amazonaws.com' && v.projected.sources[0].serviceAccountToken.path == 'eks-pod-identity-token') && variables.c.volumeMounts.exists(m, m.name == 'eks-pod-identity-token' && m.mountPath == '/var/run/secrets/pods.eks.amazonaws.com/serviceaccount' && m.readOnly)",
                    "Allow only EKS's dedicated credential-token projection.",
                ),
                (
                    "variables.c.env.size() == 10 && variables.c.env.exists(e, e.name == 'AWS_STS_REGIONAL_ENDPOINTS' && e.value == 'regional') && variables.c.env.exists(e, e.name == 'AWS_CONTAINER_CREDENTIALS_FULL_URI' && e.value == 'http://169.254.170.23/v1/credentials') && variables.c.env.exists(e, e.name == 'AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE' && e.value == '/var/run/secrets/pods.eks.amazonaws.com/serviceaccount/eks-pod-identity-token')",
                    "Allow only the expected Pod Identity injection.",
                ),
            ]
        policy = {
            "apiVersion": "admissionregistration.k8s.io/v1",
            "kind": "ValidatingAdmissionPolicy",
            "metadata": {"name": name, "labels": {"fixture": fixture}},
            "spec": {
                "failurePolicy": "Fail",
                "paramKind": {"apiVersion": "v1", "kind": "ConfigMap"},
                "matchConstraints": {
                    "resourceRules": [
                        {
                            "apiGroups": ["batch" if kind == "job" else ""],
                            "apiVersions": ["v1"],
                            "operations": ["CREATE"],
                            "resources": ["jobs" if kind == "job" else "pods"],
                        }
                    ]
                },
                "variables": [
                    {
                        "name": "p",
                        "expression": "object.spec.template.spec" if kind == "job" else "object.spec",
                    },
                    {"name": "c", "expression": "variables.p.containers[0]"},
                ],
                "validations": [
                    {"expression": expression, "message": message} for expression, message in validations
                ],
            },
        }
        binding = {
            "apiVersion": "admissionregistration.k8s.io/v1",
            "kind": "ValidatingAdmissionPolicyBinding",
            "metadata": {"name": name, "labels": {"fixture": fixture}},
            "spec": {
                "policyName": name,
                "validationActions": ["Deny"],
                "paramRef": {
                    "name": "runner-contract",
                    "namespace": namespace,
                    "parameterNotFoundAction": "Deny",
                },
                "matchResources": {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": namespace, "idp-runner": "controlled"}
                    }
                },
            },
        }
        objects += [policy, binding]
    return objects
