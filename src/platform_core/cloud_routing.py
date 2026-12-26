"""Install a retained target registrar without AWS load-balancer creation authority."""

import hashlib
import ipaddress
import json
import os
import re
from datetime import UTC, datetime, timedelta

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_delivery import (
    APPS,
    apply,
    ensure_owned,
    internet,
    kube,
    own,
    parse_documents,
    policy,
)
from platform_core.cloud_foundation import committed, serialized, terraform_environment, validate_backend
from platform_core.cloud_system_network import check_policies
from platform_core.publication import comparable_policy
from platform_core.routing_contract import ACCOUNT, NAMESPACE, binding_name, contract, name

DIRECTORY = PRIVATE / "routing"
LOCK = ROOT / "deploy/aws/routing-lock.json"
REPORT = ROOT / "evidence/continuous-delivery/public-routing-install.json"


def inputs():
    names = [
        "src/platform_core/cloud_routing.py",
        "src/platform_core/routing_contract.py",
        "scripts/cloud_routing.py",
        "deploy/aws/routing-lock.json",
    ]
    for folder in ["routing", "routing-controller"]:
        names.extend(
            str(p.relative_to(ROOT))
            for p in (ROOT / "infra" / folder).glob("*")
            if p.suffix == ".tf" or p.name == ".terraform.lock.hcl"
        )
    return {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in sorted(names)}


@serialized
def prepare():
    check_policies()
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    backend = json.loads((PRIVATE / "foundation.s3.tfbackend.json").read_text())
    validate_backend(backend, foundation)
    actual = json.loads((PRIVATE / "foundation-data/terraform.tfstate").read_text())["backend"]["config"]
    if any(actual.get(key) != value for key, value in backend.items()):
        raise RuntimeError("routing_foundation_backend_not_selected")
    output = json.loads(
        run(
            ["terraform", "-chdir=infra/foundation", "output", "-json"],
            env=terraform_environment(),
            name="routing-foundation-output",
        )
    )
    cluster = aws(["eks", "describe-cluster", "--name", "idp-development"], name="routing-owned-cluster")[
        "cluster"
    ]
    net, connection = output["network"]["value"], output["cluster_connection"]["value"]
    if (
        net["vpc_id"] != cluster["resourcesVpcConfig"]["vpcId"]
        or connection["endpoint"] != cluster["endpoint"]
    ):
        raise RuntimeError("routing_foundation_does_not_match_cluster")
    groups = aws(
        [
            "ec2",
            "describe-security-groups",
            "--group-ids",
            *cluster["resourcesVpcConfig"]["securityGroupIds"],
        ],
        name="routing-control-plane-groups",
    )["SecurityGroups"]
    if (
        len(groups) != 1
        or groups[0]["GroupName"] != "idp-development-control-plane"
        or groups[0]["VpcId"] != net["vpc_id"]
    ):
        raise RuntimeError("routing_control_plane_group_not_selected")
    subnets = aws(
        ["ec2", "describe-subnets", "--subnet-ids", *net["public_subnet_ids"]],
        name="routing-selected-subnets",
    )["Subnets"]
    if (
        len(subnets) != 2
        or {s["AvailabilityZoneId"] for s in subnets} != {"use1-az1", "use1-az2"}
        or {s["CidrBlock"] for s in subnets} != {"10.42.0.0/24", "10.42.1.0/24"}
        or any(s["VpcId"] != net["vpc_id"] or s["AvailableIpAddressCount"] < 8 for s in subnets)
    ):
        raise RuntimeError("routing_public_subnets_or_capacity_changed")
    selected = {
        "vpc_id": net["vpc_id"],
        "public_subnet_ids": net["public_subnet_ids"],
        "public_subnet_cidrs": sorted(s["CidrBlock"] for s in subnets),
        "node_security_group_id": connection["node_security_group_id"],
        "control_plane_security_group_id": groups[0]["GroupId"],
    }
    path = DIRECTORY / "network.json"
    if path.exists() and json.loads(path.read_text()) != selected:
        raise RuntimeError("review_changed_routing_foundation_before_replacing_selection")
    write_private(path, selected)
    return {
        "selected_public_subnets": 2,
        "existing_node_group_reused": True,
        "system_policies_verified": True,
        "aws_resources_created": 0,
    }


def check_identity():
    foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    expected = contract(foundation["account_id"])
    role = aws(["iam", "get-role", "--role-name", ACCOUNT], name="routing-controller-role")["Role"]
    boundary = aws(
        ["iam", "get-policy", "--policy-arn", role["PermissionsBoundary"]["PermissionsBoundaryArn"]],
        name="routing-controller-boundary",
    )["Policy"]
    boundary_doc = aws(
        [
            "iam",
            "get-policy-version",
            "--policy-arn",
            boundary["Arn"],
            "--version-id",
            boundary["DefaultVersionId"],
        ],
        name="routing-controller-boundary-version",
    )["PolicyVersion"]["Document"]
    access = aws(
        ["iam", "get-role-policy", "--role-name", ACCOUNT, "--policy-name", "RegisterOwnedTargets"],
        name="routing-controller-access",
    )["PolicyDocument"]
    attached = aws(
        ["iam", "list-attached-role-policies", "--role-name", ACCOUNT], name="routing-controller-attached"
    )
    inline = aws(["iam", "list-role-policies", "--role-name", ACCOUNT], name="routing-controller-inline")
    associations = aws(
        [
            "eks",
            "list-pod-identity-associations",
            "--cluster-name",
            "idp-development",
            "--namespace",
            NAMESPACE,
            "--service-account",
            ACCOUNT,
        ],
        name="routing-controller-association",
    )
    if (
        comparable_policy(role["AssumeRolePolicyDocument"]) != comparable_policy(expected["trust"])
        or comparable_policy(boundary_doc) != comparable_policy(expected["boundary"])
        or comparable_policy(access) != comparable_policy(expected["access"])
        or attached.get("IsTruncated")
        or attached["AttachedPolicies"]
        or inline.get("IsTruncated")
        or inline["PolicyNames"] != ["RegisterOwnedTargets"]
        or associations.get("nextToken")
        or len(associations["associations"]) != 1
    ):
        raise RuntimeError("routing_controller_identity_differs_from_reviewed_contract")
    association = aws(
        [
            "eks",
            "describe-pod-identity-association",
            "--cluster-name",
            "idp-development",
            "--association-id",
            associations["associations"][0]["associationId"],
        ],
        name="routing-controller-association-detail",
    )["association"]
    if association["roleArn"] != role["Arn"] or association.get("disableSessionTags", False):
        raise RuntimeError("routing_association_or_session_tags_changed")
    return {
        "role_id_sha256": hashlib.sha256(role["RoleId"].encode()).hexdigest(),
        "role_arn_sha256": hashlib.sha256(role["Arn"].encode()).hexdigest(),
        "exact_boundary_access_trust_and_association": True,
    }


def certificate():
    DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    key_path, cert_path = DIRECTORY / "webhook-key.pem", DIRECTORY / "webhook-cert.pem"
    dns = [f"{ACCOUNT}.{NAMESPACE}.svc", f"{ACCOUNT}.{NAMESPACE}.svc.cluster.local"]
    if not key_path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        raw = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
    key = serialization.load_pem_private_key(key_path.read_bytes(), None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise RuntimeError("unexpected_routing_webhook_key")
    if not cert_path.exists():
        now = datetime.now(UTC)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns[0])])
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=90))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in dns]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256())
        )
        write_private(cert_path, cert.public_bytes(serialization.Encoding.PEM).decode())
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    if (
        cert.public_key().public_numbers() != key.public_key().public_numbers()
        or set(
            cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
                x509.DNSName
            )
        )
        != set(dns)
        or cert.not_valid_after_utc < datetime.now(UTC) + timedelta(days=7)
    ):
        raise RuntimeError("review_webhook_certificate_rotation_before_install")
    return {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": ACCOUNT + "-tls", "namespace": NAMESPACE},
        "type": "kubernetes.io/tls",
        "stringData": {"tls.key": key_path.read_text(), "tls.crt": cert_path.read_text()},
    }, cert


def controller_objects(network, cert_pem, api_sources):
    import base64

    def obj(kind, name, spec=None, api="v1", namespace=NAMESPACE):
        result = {"apiVersion": api, "kind": kind, "metadata": {"name": name}}
        if namespace:
            result["metadata"]["namespace"] = namespace
        if spec:
            result.update(spec)
        return own(result)

    label = {"app.kubernetes.io/name": ACCOUNT}
    source = {"kind": "ServiceAccount", "name": ACCOUNT, "namespace": NAMESPACE}

    def rule(groups, resources, verbs):
        return {"apiGroups": groups, "resources": resources, "verbs": verbs}

    read = ["get", "list", "watch"]
    roles = [
        obj(
            "ClusterRole",
            ACCOUNT,
            {
                "rules": [
                    rule([""], ["nodes", "namespaces"], read),
                    rule(["networking.k8s.io"], ["ingressclasses"], read),
                    rule(["elbv2.k8s.aws"], ["ingressclassparams"], read),
                ]
            },
            "rbac.authorization.k8s.io/v1",
            None,
        ),
        obj(
            "ClusterRoleBinding",
            ACCOUNT,
            {
                "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": ACCOUNT},
                "subjects": [source],
            },
            "rbac.authorization.k8s.io/v1",
            None,
        ),
        obj(
            "Role",
            ACCOUNT,
            {
                "rules": [
                    rule([""], ["pods", "services", "endpoints"], read),
                    rule(["discovery.k8s.io"], ["endpointslices"], read),
                    rule(["networking.k8s.io"], ["ingresses"], read),
                    rule(["elbv2.k8s.aws"], ["targetgroupbindings"], read + ["patch", "update"]),
                    rule(["elbv2.k8s.aws"], ["targetgroupbindings/status"], ["patch", "update"]),
                    rule([""], ["events"], ["create", "patch"]),
                ]
            },
            "rbac.authorization.k8s.io/v1",
            APPS,
        ),
        obj(
            "RoleBinding",
            ACCOUNT,
            {
                "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": ACCOUNT},
                "subjects": [source],
            },
            "rbac.authorization.k8s.io/v1",
            APPS,
        ),
        obj(
            "Role",
            ACCOUNT + "-leader",
            {
                "rules": [
                    rule(["coordination.k8s.io"], ["leases"], ["get", "update", "patch"])
                    | {"resourceNames": [ACCOUNT]},
                    rule([""], ["events"], ["create", "patch"]),
                ]
            },
            "rbac.authorization.k8s.io/v1",
        ),
        obj(
            "RoleBinding",
            ACCOUNT + "-leader",
            {
                "roleRef": {
                    "apiGroup": "rbac.authorization.k8s.io",
                    "kind": "Role",
                    "name": ACCOUNT + "-leader",
                },
                "subjects": [source],
            },
            "rbac.authorization.k8s.io/v1",
        ),
        obj("Lease", ACCOUNT, {"spec": {}}, "coordination.k8s.io/v1"),
    ]
    dns = {
        "to": [
            {
                "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
            }
        ],
        "ports": [{"protocol": p, "port": 53} for p in ["TCP", "UDP"]],
    }
    policies = [
        policy("idp-routing-deny", NAMESPACE, {}),
        policy(
            "idp-routing-controller",
            NAMESPACE,
            label,
            ingress=[
                {
                    "from": [{"ipBlock": {"cidr": ip + "/32"}} for ip in api_sources],
                    "ports": [{"protocol": "TCP", "port": 9443}],
                }
            ],
            egress=[
                dns,
                {
                    "to": [{"ipBlock": {"cidr": "10.42.0.0/16"}}, {"ipBlock": {"cidr": "172.20.0.1/32"}}],
                    "ports": [{"protocol": "TCP", "port": 443}],
                },
                {
                    "to": [{"ipBlock": {"cidr": "169.254.170.23/32"}}],
                    "ports": [{"protocol": "TCP", "port": 80}],
                },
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
                    "ports": [{"protocol": "TCP", "port": 443}],
                },
            ],
        ),
    ]
    lock = json.loads(LOCK.read_text())
    args = [
        "--cluster-name=idp-development",
        "--aws-region=us-east-1",
        "--aws-vpc-id=" + network["vpc_id"],
        "--watch-namespace=" + APPS,
        "--ingress-class=idp-unused",
        "--disable-ingress-class-annotation=true",
        "--disable-ingress-group-name-annotation=true",
        "--enable-backend-security-group=false",
        "--enable-manage-backend-security-group-rules=false",
        "--enable-waf=false",
        "--enable-wafv2=false",
        "--enable-shield=false",
        "--leader-election-id=" + ACCOUNT,
        "--leader-election-namespace=" + NAMESPACE,
        "--sync-period=30s",
        "--metrics-bind-addr=127.0.0.1:8080",
        "--feature-gates=EnableServiceController=false,ALBGatewayAPI=false,NLBGatewayAPI=false,GlobalAcceleratorController=false,GatewayListenerSet=false,ALBTargetControlAgent=false,EnableCertificateManagement=false,EnableRGTAPI=false,EndpointsFailOpen=false",
    ]
    pod_spec = {
        "serviceAccountName": ACCOUNT,
        "automountServiceAccountToken": True,
        "securityContext": {
            "runAsNonRoot": True,
            "runAsUser": 65532,
            "runAsGroup": 65532,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "containers": [
            {
                "name": "controller",
                "image": lock["image"],
                "args": args,
                "securityContext": {
                    "allowPrivilegeEscalation": False,
                    "readOnlyRootFilesystem": True,
                    "capabilities": {"drop": ["ALL"]},
                },
                "resources": {
                    "requests": {"cpu": "100m", "memory": "200Mi"},
                    "limits": {"cpu": "500m", "memory": "512Mi"},
                },
                "ports": [{"name": "webhook", "containerPort": 9443}],
                "livenessProbe": {"httpGet": {"path": "/healthz", "port": 61779}, "initialDelaySeconds": 30},
                "readinessProbe": {"httpGet": {"path": "/readyz", "port": 61779}, "periodSeconds": 3},
                "volumeMounts": [
                    {"name": "tls", "mountPath": "/tmp/k8s-webhook-server/serving-certs", "readOnly": True}
                ],
            }
        ],
        "volumes": [{"name": "tls", "secret": {"secretName": ACCOUNT + "-tls"}}],
        "terminationGracePeriodSeconds": 10,
    }
    workload = obj(
        "Deployment",
        ACCOUNT,
        {
            "spec": {
                "replicas": 1,
                "strategy": {"type": "Recreate"},
                "selector": {"matchLabels": label},
                "template": {"metadata": {"labels": label}, "spec": pod_spec},
            }
        },
        "apps/v1",
    )
    webhook = obj(
        "ValidatingWebhookConfiguration",
        ACCOUNT,
        {
            "webhooks": [
                {
                    "name": "vtargetgroupbinding.idp.local",
                    "admissionReviewVersions": ["v1"],
                    "sideEffects": "None",
                    "failurePolicy": "Fail",
                    "timeoutSeconds": 10,
                    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": APPS}},
                    "objectSelector": {"matchLabels": {"idp.local/owner": "aws-delivery"}},
                    "clientConfig": {
                        "caBundle": base64.b64encode(cert_pem).decode(),
                        "service": {
                            "name": ACCOUNT,
                            "namespace": NAMESPACE,
                            "path": "/validate-elbv2-k8s-aws-v1beta1-targetgroupbinding",
                            "port": 443,
                        },
                    },
                    "rules": [
                        {
                            "apiGroups": ["elbv2.k8s.aws"],
                            "apiVersions": ["v1beta1"],
                            "resources": ["targetgroupbindings"],
                            "operations": ["CREATE", "UPDATE"],
                            "scope": "Namespaced",
                        }
                    ],
                }
            ]
        },
        "admissionregistration.k8s.io/v1",
        None,
    )
    return [
        obj("ServiceAccount", ACCOUNT),
        *roles,
        *policies,
        obj("Service", ACCOUNT, {"spec": {"selector": label, "ports": [{"port": 443, "targetPort": 9443}]}}),
        workload,
        webhook,
    ]


def binding(sid, route, network, account):
    from platform_core.local_manifests import service_name

    prefix = f"arn:aws:elasticloadbalancing:us-east-1:{account}:targetgroup/{name(sid)}/"
    suffix = route["target_group_arn"].removeprefix(prefix)
    if not route["target_group_arn"].startswith(prefix) or not suffix or "/" in suffix:
        raise RuntimeError("unexpected_route_target_group")
    return own(
        {
            "apiVersion": "elbv2.k8s.aws/v1beta1",
            "kind": "TargetGroupBinding",
            "metadata": {
                "name": binding_name(sid),
                "namespace": APPS,
                "labels": {"idp.local/service-id": sid},
            },
            "spec": {
                "targetGroupARN": route["target_group_arn"],
                "targetType": "ip",
                "vpcID": network["vpc_id"],
                "serviceRef": {"name": service_name(sid), "port": 8080},
            },
        }
    )


def application_network(sid, network, outgoing=False):
    """Requests come in from the load balancer only. Nothing goes out, unless the developer asked for it."""
    return policy(
        binding_name(sid),
        APPS,
        {"idp.local/service-id": sid},
        ingress=[
            {
                "from": [{"ipBlock": {"cidr": cidr}} for cidr in network["public_subnet_cidrs"]],
                "ports": [{"protocol": "TCP", "port": 8080}],
            }
        ],
        egress=list(internet()) if outgoing else [],
    )


def crd_source(raw):
    wanted = {"targetgroupbindings.elbv2.k8s.aws", "ingressclassparams.elbv2.k8s.aws"}
    selected = {}
    for document in re.split(r"(?m)^---[ \t]*\r?$", raw):
        if not re.search(r"(?m)^kind: CustomResourceDefinition$", document):
            continue
        for crd_name in wanted:
            if re.search(r"(?m)^  name: " + re.escape(crd_name) + r"$", document):
                if crd_name in selected:
                    raise RuntimeError("duplicate_pinned_routing_crd")
                selected[crd_name] = document.strip()
    if set(selected) != wanted:
        raise RuntimeError("pinned_routing_crd_documents_missing")
    return "\n---\n".join(selected[name] for name in sorted(selected)) + "\n"


@serialized
def install():
    source_inputs = inputs()
    source = committed(source_inputs)
    proof = check_policies() | check_identity()
    started = datetime.now(UTC)
    network = json.loads((DIRECTORY / "network.json").read_text())
    lock = json.loads(LOCK.read_text())
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        response = client.get(lock["manifest_url"])
        response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != lock["manifest_sha256"]:
        raise RuntimeError("routing_upstream_manifest_changed")
    path = DIRECTORY / "upstream.yaml"
    write_private(path, response.text)
    selected_path = DIRECTORY / "selected-crds.yaml"
    write_private(selected_path, crd_source(response.text))
    upstream = parse_documents(
        kube(
            ["create", "--dry-run=client", "--validate=false", "-f", str(selected_path), "-o", "json"],
            name="routing-parse-upstream",
        ).stdout
    )
    selected = [
        own(o)
        for o in upstream
        if o["kind"] == "CustomResourceDefinition"
        and o["metadata"]["name"] in {"targetgroupbindings.elbv2.k8s.aws", "ingressclassparams.elbv2.k8s.aws"}
    ]
    if len(selected) != 2:
        raise RuntimeError("routing_crd_inventory_changed")
    namespace = own(
        {
            "apiVersion": "v1",
            "kind": "Namespace",
            "metadata": {
                "name": NAMESPACE,
                "labels": {
                    "pod-security.kubernetes.io/enforce": "restricted",
                    "pod-security.kubernetes.io/enforce-version": "v1.36",
                },
            },
        }
    )
    for value in [namespace, *selected]:
        ensure_owned(value)
        apply(value)
    kube(
        [
            "wait",
            "--for=condition=Established",
            "crd/targetgroupbindings.elbv2.k8s.aws",
            "crd/ingressclassparams.elbv2.k8s.aws",
            "--timeout=60s",
        ],
        name="routing-crds",
        timeout=70,
    )
    tls, cert = certificate()
    enis = aws(
        [
            "ec2",
            "describe-network-interfaces",
            "--filters",
            "Name=group-id,Values=" + network["control_plane_security_group_id"],
        ],
        name="routing-control-plane-interfaces",
    )["NetworkInterfaces"]
    api_sources = sorted(
        {
            eni["PrivateIpAddress"]
            for eni in enis
            if eni["VpcId"] == network["vpc_id"] and "idp-development" in eni.get("Description", "")
        }
    )
    if len(api_sources) < 2 or any(
        ipaddress.ip_address(ip) not in ipaddress.ip_network("10.42.0.0/16") for ip in api_sources
    ):
        raise RuntimeError("routing_api_source_interfaces_not_observed")
    values = [
        own(tls),
        *controller_objects(network, cert.public_bytes(serialization.Encoding.PEM), api_sources),
    ]
    for value in values:
        ensure_owned(value)
    payload = {"apiVersion": "v1", "kind": "List", "items": values}
    kube(
        ["apply", "--server-side", "--field-manager=idp-aws-gitops", "--dry-run=server", "-f", "-"],
        value=payload,
        name="routing-dry-run",
    )
    if inputs() != source_inputs:
        raise RuntimeError("routing_source_changed_before_install")
    apply(payload)
    kube(
        ["rollout", "status", "deployment/" + ACCOUNT, "-n", NAMESPACE, "--timeout=180s"],
        name="routing-controller-rollout",
        timeout=190,
    )
    result = {
        "classification": "Restricted AWS target registrar installed on the retained cluster",
        "source_commit": source,
        "input_checksums": source_inputs,
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "version": lock["version"],
        "controller_replicas": 1,
        "crds": 2,
        "namespace": NAMESPACE,
        "webhook_certificate_sha256": cert.fingerprint(hashes.SHA256()).hex(),
        "webhook_certificate_expires_at": cert.not_valid_after_utc.isoformat(),
        **proof,
        "success": True,
        "limits": [
            "No load balancer or public endpoint is established by controller installation.",
            "The role can register owned tagged target groups and read routing metadata; it cannot create load balancers or edit security groups.",
            "The webhook certificate is operator-managed and needs reviewed rotation before expiry.",
            "The single controller, identity and shared webhook rules remain retained; final shared teardown requires explicit owner approval.",
        ],
    }
    REPORT.write_text(json.dumps(result, indent=2) + "\n")
    return result
