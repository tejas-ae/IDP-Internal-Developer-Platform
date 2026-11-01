"""One fresh owned runtime fixture; retain failures and clean only successful fixtures."""

import os, json, hashlib, subprocess, runpy, time, uuid
from pathlib import Path
from datetime import UTC, datetime
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_system_network import validate_policy_objects
from platform_core.writer_mailbox import quiet_http

quiet_http()
os.umask(0o077)
base = ROOT / ".local/accounts/idp-new"
context_raw = (base / "context.json").read_bytes()
context = json.loads(context_raw)
proof = json.loads((base / "runtime-source/verification.json").read_text())
assert proof["success"] and proof["source_commit"] == "7e4f04048510a1b1c0cbf2cd55d7f55065385cf5"
source = ROOT / "scripts/cloud_runtime_check.py"
source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
assert source_hash == proof["critical_source_hashes"]["scripts/cloud_runtime_check.py"]
assert (
    subprocess.check_output(
        ["git", "show", proof["source_commit"] + ":scripts/cloud_runtime_check.py"], cwd=ROOT
    )
    == source.read_bytes()
)
image_window = base / "runtime-image-window-2"
image = json.loads((image_window / "image.json").read_text())
assert image["image_pushed"] and image["registry_manifest_matches_source"]
assert (
    image["repository_uri"]
    == context["account_id"] + ".dkr.ecr.us-east-1.amazonaws.com/" + image["repository_name"]
    and image["image_reference"] == image["repository_uri"] + "@" + image["image_digest"]
)
window = base / "runtime-check-window"
assert not window.exists(), "Preserve original fixture state; never replay this controller"
window.mkdir(mode=0o700)
credentials_path = Path.home() / ".aws/credentials"
credential_hash = hashlib.sha256(credentials_path.read_bytes()).hexdigest()
kubeconfig_raw = (base / "kubeconfig").read_bytes()


def current():
    assert (base / "context.json").read_bytes() == context_raw and (
        base / "kubeconfig"
    ).read_bytes() == kubeconfig_raw
    assert hashlib.sha256(credentials_path.read_bytes()).hexdigest() == credential_hash
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash


session = boto3.Session(profile_name="idp-new", region_name="us-east-1")


def aws(service, method, **kwargs):
    current()
    c = session.client(
        service,
        config=Config(retries={"total_max_attempts": 1}, proxies={}, connect_timeout=3, read_timeout=8),
    )
    try:
        return getattr(c, method)(**kwargs)
    finally:
        c.close()


def save(name, data):
    raw = data if isinstance(data, bytes) else (json.dumps(data, indent=2, default=str) + "\n").encode()
    fd = os.open(window / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as h:
        h.write(raw)
        h.flush()
        os.fsync(h.fileno())


who = aws("sts", "get_caller_identity")
assert who["Account"] == context["account_id"] and who["Arn"] == context["principal_arn"]
cluster = aws("eks", "describe_cluster", name="idp-development")["cluster"]
kube = json.loads(kubeconfig_raw)
assert (
    cluster["status"] == "ACTIVE"
    and cluster["arn"].split(":")[4] == context["account_id"]
    and kube["current-context"] == "idp-new-development"
)
assert kube["clusters"][0]["cluster"] == {
    "server": cluster["endpoint"],
    "certificate-authority-data": cluster["certificateAuthority"]["data"],
}
assert kube["users"][0]["user"]["exec"]["args"] == [
    "eks",
    "get-token",
    "--cluster-name",
    "idp-development",
    "--region",
    "us-east-1",
    "--profile",
    "idp-new",
]
native = aws(
    "ecr",
    "describe_images",
    registryId=context["account_id"],
    repositoryName=image["repository_name"],
    imageIds=[{"imageTag": "probe"}],
)["imageDetails"]
assert len(native) == 1 and native[0]["imageDigest"] == image["image_digest"]
module = runpy.run_path(str(source))


def pod(name, ns, role, **kw):
    return module["pod"](name, ns, role, image=image["image_reference"], **kw)


def deployment(name, ns, role, **kw):
    return module["deployment"](name, ns, role, image=image["image_reference"], **kw)


prefix = [
    "kubectl",
    "--kubeconfig",
    str(base / "kubeconfig"),
    "--context",
    "idp-new-development",
    "--request-timeout=20s",
]
env = {k: v for k, v in os.environ.items() if k.lower() not in {"http_proxy", "https_proxy", "all_proxy"}}
counter = 0


def run(label, args, *, allow_failure=False, timeout=45):
    global counter
    current()
    counter += 1
    name = f"{counter:03d}-{label}"
    p = subprocess.run(prefix + args, cwd=ROOT, env=env, capture_output=True, timeout=timeout)
    save(name + ".stdout", p.stdout)
    save(name + ".stderr", p.stderr)
    if p.returncode and not allow_failure:
        raise RuntimeError("command_failed_" + label)
    return p


def create(label, items):
    body = items[0] if len(items) == 1 else {"apiVersion": "v1", "kind": "List", "items": items}
    name = label + "-manifest.json"
    save(name, body)
    save(
        label + "-dispatched.json",
        {
            "started_at": datetime.now(UTC).isoformat(),
            "body_sha256": hashlib.sha256((window / name).read_bytes()).hexdigest(),
            "resource_count": len(items),
        },
    )
    p = run(label, ["create", "-f", str(window / name), "-o", "json"])
    return json.loads(p.stdout) if len(items) == 1 else None


expected = json.loads((ROOT / "deploy/aws/system-network.json").read_text())["items"]
observed = json.loads(
    run("system-policies", ["get", "networkpolicies", "-n", "kube-system", "-o", "json"]).stdout
)["items"]
validate_policy_objects(expected, observed)
fixture = uuid.uuid4().hex[:12]
namespace = "idp-check-" + fixture
storage_class = namespace
marker = "idp-proof-" + fixture
report = {
    "classification": "Actual new-account disposable workload networking and encrypted-volume recovery checks",
    "source_commit": proof["source_commit"],
    "source_hashes": {
        "scripts/cloud_runtime_check.py": source_hash,
        "controller": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "deploy/aws/system-network.json": hashlib.sha256(
            (ROOT / "deploy/aws/system-network.json").read_bytes()
        ).hexdigest(),
    },
    "fixture_id": fixture,
    "started_at": datetime.now(UTC).isoformat(),
    "checks": {},
    "measurements": {},
    "success": False,
    "limits": [
        "Pod replacement proves retained-volume data, not backup restoration or zone recovery.",
        "Metadata request denial does not independently prove IMDS hop-limit enforcement.",
        "These checks do not prove service IAM boundaries, application delivery or writer removal.",
    ],
}
save("execution-intent.json", report)
stage = "namespace_create"
namespace_uid = None
storage_class_uid = None
volume_id = None
pv_name = None


def mark(name, passed):
    report["checks"][name] = bool(passed)
    if not passed:
        raise RuntimeError("check_failed_" + name)
    print(json.dumps({"status": "check_passed", "check": name}), flush=True)


def policy(name, selector, **rules):
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": name, "namespace": namespace},
        "spec": {"podSelector": selector, **rules},
    }


def request(name, command, label):
    started = time.monotonic()
    p = run(
        label, ["exec", "-n", namespace, "deployment/" + name, "--", *command], allow_failure=True, timeout=35
    )
    return p.returncode, p.stdout.decode(), p.stderr.decode(), time.monotonic() - started


try:
    owner = create(
        "namespace",
        [
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {
                    "name": namespace,
                    "labels": {
                        "app.kubernetes.io/part-of": "idp-check",
                        "fixture": fixture,
                        "pod-security.kubernetes.io/enforce": "restricted",
                        "pod-security.kubernetes.io/enforce-version": "v1.36",
                    },
                },
            }
        ],
    )
    namespace_uid = owner["metadata"]["uid"]
    save("namespace-owner.json", owner)
    stage = "admission"
    privileged = pod("privilege-check", namespace, "denied")
    privileged["spec"]["containers"][0]["securityContext"].update(
        privileged=True, allowPrivilegeEscalation=True
    )
    save("privileged-dry-run.json", privileged)
    admission = run(
        "restricted-admission",
        ["create", "--dry-run=server", "-f", str(window / "privileged-dry-run.json")],
        allow_failure=True,
    )
    mark(
        "restricted_namespace_rejects_privileged_pod",
        admission.returncode != 0 and "violates PodSecurity" in admission.stderr.decode(),
    )
    stage = "network_fixture_create"
    dns = {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
        "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
    }
    server = {"podSelector": {"matchLabels": {"role": "server"}}}
    approved = {"podSelector": {"matchLabels": {"role": "approved"}}}
    create(
        "network-fixtures",
        [
            policy("default-deny", {}, policyTypes=["Ingress", "Egress"]),
            policy(
                "dns",
                {},
                policyTypes=["Egress"],
                egress=[{"to": [dns], "ports": [{"protocol": v, "port": 53} for v in ["TCP", "UDP"]]}],
            ),
            policy(
                "server",
                {"matchLabels": {"role": "server"}},
                policyTypes=["Ingress"],
                ingress=[{"from": [approved], "ports": [{"protocol": "TCP", "port": 8080}]}],
            ),
            policy(
                "approved",
                {"matchLabels": {"role": "approved"}},
                policyTypes=["Egress"],
                egress=[{"to": [server], "ports": [{"protocol": "TCP", "port": 8080}]}],
            ),
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "response", "namespace": namespace},
                "data": {"index.html": marker},
            },
            deployment("server", namespace, "server"),
            deployment("approved", namespace, "approved"),
            deployment("denied", namespace, "denied"),
        ],
    )
    stage = "network_readiness"
    run(
        "network-ready",
        ["wait", "-n", namespace, "--for=condition=Available", "deployment", "--all", "--timeout=120s"],
        timeout=150,
    )
    server_pods = json.loads(
        run("server-pod", ["get", "pods", "-n", namespace, "-l", "probe=server", "-o", "json"]).stdout
    )["items"]
    assert len(server_pods) == 1
    server_ip = server_pods[0]["status"]["podIP"]
    dns_results = []
    for name in ["approved", "denied"]:
        code, output, _, elapsed = request(
            name, ["nslookup", "kubernetes.default.svc.cluster.local"], "dns-" + name
        )
        dns_results.append(code == 0 and "172.20.0.1" in output)
        report["measurements"]["dns_" + name + "_seconds"] = elapsed
    mark("cluster_dns_resolves_for_both_clients", all(dns_results))
    stage = "network_requests"
    command = ["wget", "-T", "3", "-q", "-O", "-", f"http://{server_ip}:8080/"]
    code, output, _, elapsed = request("approved", command, "allowed-http")
    report["measurements"]["allowed_http_seconds"] = elapsed
    mark("allowed_http_returns_exact_fixture", code == 0 and output.strip() == marker)
    code, _, error, elapsed = request("denied", command, "denied-http")
    report["measurements"]["denied_http_seconds"] = elapsed
    mark("unapproved_http_times_out", code != 0 and elapsed >= 2.5 and "timed out" in error.lower())
    code, _, error, elapsed = request(
        "approved",
        ["wget", "-T", "3", "-q", "-O", "-", "http://169.254.169.254/latest/meta-data/"],
        "denied-metadata",
    )
    report["measurements"]["metadata_denial_seconds"] = elapsed
    mark(
        "ordinary_probe_metadata_http_times_out",
        code != 0 and elapsed >= 2.5 and "timed out" in error.lower(),
    )
    code, output, _, _ = request("approved", command, "allowed-http-control")
    mark("allowed_http_still_works_after_denials", code == 0 and output.strip() == marker)
    stage = "storage_fixture_create"
    started = time.monotonic()
    sc = create(
        "storage-class",
        [
            {
                "apiVersion": "storage.k8s.io/v1",
                "kind": "StorageClass",
                "metadata": {
                    "name": storage_class,
                    "labels": {"app.kubernetes.io/part-of": "idp-check", "fixture": fixture},
                },
                "provisioner": "ebs.csi.aws.com",
                "volumeBindingMode": "WaitForFirstConsumer",
                "reclaimPolicy": "Delete",
                "parameters": {
                    "type": "gp3",
                    "encrypted": "true",
                    "tagSpecification_1": "Project=idp-check",
                    "tagSpecification_2": "Fixture=" + fixture,
                },
            }
        ],
    )
    storage_class_uid = sc["metadata"]["uid"]
    save("storage-class-owner.json", sc)
    create(
        "storage-fixtures",
        [
            {
                "apiVersion": "v1",
                "kind": "PersistentVolumeClaim",
                "metadata": {"name": "data", "namespace": namespace},
                "spec": {
                    "accessModes": ["ReadWriteOnce"],
                    "storageClassName": storage_class,
                    "resources": {"requests": {"storage": "1Gi"}},
                },
            },
            deployment("writer", namespace, "storage", storage="data"),
        ],
    )
    run(
        "writer-ready",
        ["wait", "-n", namespace, "--for=condition=Available", "deployment/writer", "--timeout=120s"],
        timeout=150,
    )
    report["measurements"]["volume_provision_and_mount_seconds"] = time.monotonic() - started
    claim = json.loads(run("claim", ["get", "pvc", "data", "-n", namespace, "-o", "json"]).stdout)
    pv_name = claim["spec"]["volumeName"]
    pv = json.loads(run("pv", ["get", "pv", pv_name, "-o", "json"]).stdout)
    volume_id = pv["spec"]["csi"]["volumeHandle"]
    volume = aws("ec2", "describe_volumes", VolumeIds=[volume_id])["Volumes"][0]
    save("volume-native.json", volume)
    tags = {t["Key"]: t["Value"] for t in volume["Tags"]}
    mark(
        "one_gib_encrypted_gp3_owned_volume",
        volume["Encrypted"]
        and volume["VolumeType"] == "gp3"
        and volume["Size"] == 1
        and tags.get("Fixture") == fixture
        and tags.get("Project") == "idp-check"
        and pv["spec"]["claimRef"]["uid"] == claim["metadata"]["uid"],
    )
    stage = "storage_write"
    code, _, _, _ = request(
        "writer", ["sh", "-c", f"printf '%s' '{marker}' > /data/proof.txt; sync"], "write-marker"
    )
    assert code == 0
    writer_pods = json.loads(
        run("writer-pod", ["get", "pods", "-n", namespace, "-l", "probe=writer", "-o", "json"]).stdout
    )["items"]
    assert len(writer_pods) == 1
    writer_uid = writer_pods[0]["metadata"]["uid"]
    save(
        "fixture-owner.json",
        {
            "fixture_id": fixture,
            "namespace": namespace,
            "namespace_uid": namespace_uid,
            "storage_class": storage_class,
            "storage_class_uid": storage_class_uid,
            "pvc_uid": claim["metadata"]["uid"],
            "pv_name": pv_name,
            "volume_id": volume_id,
            "writer_pod_uid": writer_uid,
        },
    )
    stage = "replace_writer"
    started = time.monotonic()
    save(
        "writer-delete-dispatched.json",
        {
            "started_at": datetime.now(UTC).isoformat(),
            "namespace_uid": namespace_uid,
            "writer_pod_uid": writer_uid,
        },
    )
    run(
        "remove-writer",
        [
            "delete",
            "deployment",
            "writer",
            "-n",
            namespace,
            "--cascade=foreground",
            "--wait=true",
            "--timeout=90s",
        ],
        timeout=110,
    )
    assert not json.loads(
        run("writer-absence", ["get", "pods", "-n", namespace, "-l", "probe=writer", "-o", "json"]).stdout
    )["items"]
    create("reader", [deployment("reader", namespace, "storage", storage="data")])
    run(
        "reader-ready",
        ["wait", "-n", namespace, "--for=condition=Available", "deployment/reader", "--timeout=120s"],
        timeout=150,
    )
    code, output, _, _ = request("reader", ["cat", "/data/proof.txt"], "read-marker")
    reader_pods = json.loads(
        run("reader-pod", ["get", "pods", "-n", namespace, "-l", "probe=reader", "-o", "json"]).stdout
    )["items"]
    same_claim = json.loads(
        run("retained-claim", ["get", "pvc", "data", "-n", namespace, "-o", "json"]).stdout
    )
    mark(
        "data_survives_actual_pod_replacement",
        code == 0
        and output == marker
        and len(reader_pods) == 1
        and reader_pods[0]["metadata"]["uid"] != writer_uid
        and same_claim["metadata"]["uid"] == claim["metadata"]["uid"]
        and same_claim["spec"]["volumeName"] == pv_name,
    )
    report["measurements"]["pod_replacement_and_data_check_seconds"] = time.monotonic() - started
    stage = "fixture_cleanup"
    owner = json.loads(run("namespace-cleanup-owner", ["get", "namespace", namespace, "-o", "json"]).stdout)
    assert owner["metadata"]["uid"] == namespace_uid and owner["metadata"]["labels"]["fixture"] == fixture
    current_sc = json.loads(
        run("class-cleanup-owner", ["get", "storageclass", storage_class, "-o", "json"]).stdout
    )
    assert (
        current_sc["metadata"]["uid"] == storage_class_uid
        and current_sc["metadata"]["labels"]["fixture"] == fixture
    )
    save(
        "fixture-cleanup-dispatched.json",
        {
            "started_at": datetime.now(UTC).isoformat(),
            "namespace_uid": namespace_uid,
            "storage_class_uid": storage_class_uid,
            "volume_id": volume_id,
            "scope": "Only this owned test namespace, class and reclaimable one-GiB volume",
        },
    )
    run("remove-namespace", ["delete", "namespace", namespace, "--wait=true", "--timeout=120s"], timeout=150)
    run("remove-class", ["delete", "storageclass", storage_class, "--wait=true", "--timeout=60s"], timeout=80)
    namespace_absent = not run(
        "namespace-absence", ["get", "namespace", namespace, "--ignore-not-found", "-o", "json"]
    ).stdout.strip()
    class_absent = not run(
        "class-absence", ["get", "storageclass", storage_class, "--ignore-not-found", "-o", "json"]
    ).stdout.strip()
    mark("fixture_namespace_and_class_removed", namespace_absent and class_absent)
    remaining = None
    for attempt in range(60):
        remaining = aws("ec2", "describe_volumes", Filters=[{"Name": "volume-id", "Values": [volume_id]}])[
            "Volumes"
        ]
        save(f"volume-absence-{attempt:02d}.json", {"volumes": remaining})
        if not remaining:
            break
        time.sleep(2)
    mark("fixture_ebs_volume_removed", not remaining)
    mark(
        "fixture_persistent_volume_removed",
        not run("pv-absence", ["get", "pv", pv_name, "--ignore-not-found", "-o", "json"]).stdout.strip(),
    )
    stage = "registry_cleanup"
    repo = aws(
        "ecr",
        "describe_repositories",
        registryId=context["account_id"],
        repositoryNames=[image["repository_name"]],
    )["repositories"]
    assert len(repo) == 1 and repo[0]["repositoryArn"] == image["repository_arn"]
    rt = {
        v["Key"]: v["Value"]
        for v in aws("ecr", "list_tags_for_resource", resourceArn=image["repository_arn"])["tags"]
    }
    assert rt.get("Project") == "idp-check" and rt.get("Fixture") == image["fixture_id"]
    ids = aws("ecr", "list_images", registryId=context["account_id"], repositoryName=image["repository_name"])
    assert (
        not ids.get("nextToken")
        and ids["imageIds"]
        and all(
            v["imageDigest"] == image["image_digest"] and v.get("imageTag") in {None, "probe"}
            for v in ids["imageIds"]
        )
    )
    save(
        "registry-delete-dispatched.json",
        {
            "started_at": datetime.now(UTC).isoformat(),
            "repository_arn": image["repository_arn"],
            "image_digest": image["image_digest"],
        },
    )
    deleted = aws(
        "ecr",
        "delete_repository",
        registryId=context["account_id"],
        repositoryName=image["repository_name"],
        force=True,
    )
    save("registry-delete-result.json", deleted)
    from botocore.exceptions import ClientError

    try:
        aws(
            "ecr",
            "describe_repositories",
            registryId=context["account_id"],
            repositoryNames=[image["repository_name"]],
        )
        absent = False
    except ClientError as e:
        assert e.response["Error"]["Code"] == "RepositoryNotFoundException"
        absent = True
    mark("fixture_registry_removed", absent)
    report["success"] = all(report["checks"].values())
    report["finished_at"] = datetime.now(UTC).isoformat()
    report["shared_teardown"] = False
    save("result.json", report)
    print(
        json.dumps(
            {
                "status": "runtime_check_passed",
                "checks": report["checks"],
                "measurements": report["measurements"],
                "shared_teardown": False,
            }
        ),
        flush=True,
    )
except BaseException as e:
    report["failed_stage"] = stage
    report["failure_type"] = type(e).__name__
    report["finished_at"] = datetime.now(UTC).isoformat()
    report["partial_state_retained_for_review"] = True
    save("failed-result.json", report)
    print(
        json.dumps(
            {
                "status": "stopped_preserve_original_fixture",
                "stage": stage,
                "failure_type": type(e).__name__,
                "checks": report["checks"],
            }
        ),
        flush=True,
    )
    raise
