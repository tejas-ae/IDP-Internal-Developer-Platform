"""Check a named read-only token on retained EKS using paused disposable Applications."""

import argparse
import base64
import hashlib
import json
import time
from datetime import UTC, datetime
from uuid import uuid4

from platform_core.application_delivery import application_client
from platform_core.application_observer import observer_objects
from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.cloud_delivery import APPS, CONTROL, LOCK, kube
from platform_core.cloud_foundation import committed
from platform_core.local_manifests import service_name

DIRECTORY = PRIVATE / "application-observer"
JOURNAL = DIRECTORY / "fixture.json"
REPORT = ROOT / "evidence/continuous-delivery/application-observer-check.json"
INPUTS = [
    "src/platform_core/application_observer.py",
    "src/platform_core/application_delivery.py",
    "src/platform_core/cloud_delivery.py",
    "src/platform_core/cloud_system_network.py",
    "scripts/application_observer_check.py",
    "tests/test_application_observer.py",
    "deploy/aws/gitops-lock.json",
]
PATHS = {
    "Application": "/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/",
    "ServiceAccount": "/api/v1/namespaces/argocd/serviceaccounts/",
    "Role": "/apis/rbac.authorization.k8s.io/v1/namespaces/argocd/roles/",
    "RoleBinding": "/apis/rbac.authorization.k8s.io/v1/namespaces/argocd/rolebindings/",
}


def save(journal):
    write_private(JOURNAL, journal)


def read(kind, name):
    result = kube(
        ["get", kind, name, "-n", CONTROL, "--ignore-not-found", "-o", "json"], name="observer-read"
    )
    return json.loads(result.stdout) if result.stdout.strip() else None


def create(journal, value):
    value["metadata"]["labels"] = {"idp.local/observer-fixture": journal["fixture_id"]}
    entry = {"kind": value["kind"], "name": value["metadata"]["name"], "create_attempted": True}
    # Record intent before sending; an unknown response must keep this fixture blocked.
    journal["owned"].append(entry)
    save(journal)
    if read(entry["kind"], entry["name"]) is not None:
        entry["collision"] = True
        save(journal)
        raise RuntimeError("observer_fixture_name_already_exists")
    result = kube(["create", "-f", "-", "-o", "json"], value=value, name="observer-create")
    actual = json.loads(result.stdout)
    entry["uid"] = actual["metadata"]["uid"]
    save(journal)
    return actual


def remove(journal, entry):
    if entry.get("collision"):
        raise RuntimeError("observer_fixture_collision_requires_review")
    actual = read(entry["kind"], entry["name"])
    if actual is None:
        entry["absent"] = True
        save(journal)
        return
    metadata = actual["metadata"]
    if metadata.get("labels", {}).get("idp.local/observer-fixture") != journal["fixture_id"] or (
        entry.get("uid") and entry["uid"] != metadata["uid"]
    ):
        raise RuntimeError("observer_fixture_ownership_changed")
    entry["uid"] = metadata["uid"]
    save(journal)
    kube(
        ["delete", "--raw", PATHS[entry["kind"]] + entry["name"], "-f", "-"],
        value={"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": {"uid": entry["uid"]}},
        name="observer-delete",
    )
    entry["absent"] = read(entry["kind"], entry["name"]) is None
    save(journal)
    if not entry["absent"]:
        raise RuntimeError("observer_fixture_deletion_not_observed")


def cleanup(journal):
    for entry in reversed(journal["owned"]):
        remove(journal, entry)
    journal["completed"] = all(entry.get("absent") for entry in journal["owned"])
    save(journal)


def paused_application(service_id, revision):
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {
            "name": service_name(service_id),
            "namespace": CONTROL,
            "annotations": {"argocd.argoproj.io/skip-reconcile": "true"},
        },
        "spec": {
            "project": "aws-delivery",
            "source": {
                "repoURL": json.loads(LOCK.read_text())["repository_ssh"],
                "targetRevision": revision,
                "path": "services/" + service_id,
            },
            "destination": {"server": "https://kubernetes.default.svc", "namespace": APPS},
        },
    }


def profile(directory, sa, index):
    config = json.loads(
        kube(["config", "view", "--minify", "--raw", "-o", "json"], name="observer-connection").stdout
    )
    cluster = config["clusters"][0]["cluster"]
    if cluster.get("insecure-skip-tls-verify") or not cluster.get("certificate-authority-data"):
        raise RuntimeError("observer_requires_explicit_cluster_ca")
    ca = directory / "ca.pem"
    write_private(ca, base64.b64decode(cluster["certificate-authority-data"], validate=True).decode())
    request = {
        "apiVersion": "authentication.k8s.io/v1",
        "kind": "TokenRequest",
        "spec": {"expirationSeconds": 600},
    }
    token = json.loads(
        kube(
            ["create", "--raw", PATHS["ServiceAccount"] + sa + "/token", "-f", "-"],
            value=request,
            name="observer-token",
        ).stdout
    )
    expires = datetime.fromisoformat(token["status"]["expirationTimestamp"].replace("Z", "+00:00"))
    if not 0 < (expires - datetime.now(UTC)).total_seconds() <= 900:
        raise RuntimeError("observer_server_token_lifetime_requires_review")
    token_file = directory / ("token-" + str(index))
    write_private(token_file, token["status"]["token"])
    target = directory / ("profile-" + str(index) + ".json")
    write_private(target, {"server": cluster["server"], "ca_file": str(ca), "token_file": str(token_file)})
    return target, expires.isoformat()


def status(profile_path, path, method="GET", body=None, content_type=None):
    with application_client(profile_path) as client:
        headers = {"Content-Type": content_type} if content_type else {}
        response = client.request(
            method, path, content=json.dumps(body) if body is not None else None, headers=headers
        )
        return response.status_code, response.json() if response.status_code == 200 else None


def await_status(profiles, path, expected, seconds=75):
    start = time.monotonic()
    while True:
        codes = [status(p, path)[0] for p in profiles]
        if codes == [expected] * len(profiles):
            return time.monotonic() - start
        if time.monotonic() - start > seconds:
            raise RuntimeError("observer_revocation_not_observed")
        time.sleep(0.5)


def check():
    if REPORT.exists():
        raise RuntimeError("preserve_original_observer_report_before_new_experiment")
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_observer_fixture_first")
    inputs = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in INPUTS}
    revision = committed(inputs)
    fixture = uuid4().hex[:12]
    directory = DIRECTORY / fixture
    directory.mkdir(parents=True, mode=0o700)
    sid, peer = str(uuid4()), str(uuid4())
    journal = {
        "fixture_id": fixture,
        "service_id": sid,
        "peer_service_id": peer,
        "directory": str(directory),
        "owned": [],
        "completed": False,
    }
    save(journal)
    report = {
        "classification": "Actual EKS named Application read-only token and revocation checks; paused metadata only",
        "source_commit": revision,
        "input_checksums": inputs,
        "fixture_id": fixture,
        "service_id": sid,
        "peer_service_id": peer,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": 17,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "success": False,
        "limits": [
            "Two disposable Applications remain paused and contain no automated sync or finalizer; no new workload, hosted build, public endpoint or workflow completion is established.",
            "A second token overlaps the first until permissions are removed. Actual binding removal and account deletion are observed; natural expiry and a continuously hosted rotation controller are not tested.",
            "The operator provisions this named read-only identity on the retained EKS cluster. Host/process isolation, Application writer field admission and the full AWS lifecycle remain separate work.",
            "Only the five disposable metadata/RBAC objects are removed. Shared local/AWS services and private records remain retained; final shared teardown requires explicit owner approval.",
        ],
    }

    def require(name, condition):
        report["checks"][name] = bool(condition)
        if not condition:
            raise RuntimeError("unproven_observer_" + name)

    try:
        app = create(journal, paused_application(sid, revision))
        other = create(journal, paused_application(peer, revision))
        sa, role, binding = observer_objects(sid, "idp-observe-" + fixture)
        for value in [sa, role, binding]:
            create(journal, value)
        report["application_uid"] = app["metadata"]["uid"]
        require(
            "both_applications_paused_without_sync_or_finalizer",
            all(
                x["metadata"]["annotations"].get("argocd.argoproj.io/skip-reconcile") == "true"
                and not x["metadata"].get("finalizers")
                and not x["spec"].get("syncPolicy")
                for x in [app, other]
            ),
        )
        first, expires = profile(directory, sa["metadata"]["name"], 1)
        second, expires2 = profile(directory, sa["metadata"]["name"], 2)
        report["tokens"] = {
            "requested_lifetime_seconds": 600,
            "first_expires_at": expires,
            "second_expires_at": expires2,
            "token_values_published": False,
        }
        require(
            "two_distinct_short_lived_tokens_issued",
            (directory / "token-1").read_bytes() != (directory / "token-2").read_bytes(),
        )
        path = PATHS["Application"] + app["metadata"]["name"]
        code, value = status(first, path)
        require(
            "first_token_reads_exact_application_uid",
            code == 200 and value["metadata"]["uid"] == app["metadata"]["uid"],
        )
        require("replacement_token_reads_same_application", status(second, path)[0] == 200)
        require("rotation_does_not_claim_old_token_revocation", status(first, path)[0] == 200)
        probes = {
            "other_application_read_denied": (
                PATHS["Application"] + other["metadata"]["name"],
                "GET",
                None,
                None,
            ),
            "application_list_denied": (PATHS["Application"].rstrip("/"), "GET", None, None),
            "application_patch_denied": (
                path,
                "PATCH",
                [{"op": "test", "path": "/metadata/uid", "value": app["metadata"]["uid"]}],
                "application/json-patch+json",
            ),
            "application_delete_dry_run_denied": (
                path + "?dryRun=All",
                "DELETE",
                {
                    "apiVersion": "v1",
                    "kind": "DeleteOptions",
                    "preconditions": {"uid": app["metadata"]["uid"]},
                },
                "application/json",
            ),
            "secret_list_denied": ("/api/v1/namespaces/argocd/secrets", "GET", None, None),
            "role_list_denied": (
                "/apis/rbac.authorization.k8s.io/v1/namespaces/argocd/roles",
                "GET",
                None,
                None,
            ),
            "token_mint_dry_run_denied": (
                PATHS["ServiceAccount"] + sa["metadata"]["name"] + "/token?dryRun=All",
                "POST",
                {
                    "apiVersion": "authentication.k8s.io/v1",
                    "kind": "TokenRequest",
                    "spec": {"expirationSeconds": 600},
                },
                "application/json",
            ),
            "cluster_nodes_denied": ("/api/v1/nodes", "GET", None, None),
        }
        report["denial_status_codes"] = {}
        for name, (target, method, body, kind) in probes.items():
            code = status(first, target, method, body, kind)[0]
            report["denial_status_codes"][name] = code
            require(name, code == 403)
        remove(journal, journal["owned"][-1])
        report["binding_removal_to_both_denied_seconds"] = await_status([first, second], path, 403)
        require(
            "binding_removal_denies_both_unexpired_tokens",
            all(datetime.fromisoformat(t) > datetime.now(UTC) for t in [expires, expires2]),
        )
        remove(journal, journal["owned"][2])
        report["account_deletion_to_both_unauthorized_seconds"] = await_status([first, second], path, 401)
        require("account_deletion_invalidates_both_tokens", True)
        current = read("Application", app["metadata"]["name"])
        require(
            "application_uid_spec_and_pause_unchanged",
            current["metadata"]["uid"] == app["metadata"]["uid"]
            and current["spec"] == app["spec"]
            and current["metadata"]["annotations"] == app["metadata"]["annotations"],
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        report["failure_step"] = (
            str(error) if isinstance(error, RuntimeError) else "observer_fixture_request_failed"
        )
    finally:
        try:
            cleanup(journal)
            require("all_five_owned_objects_absent", journal["completed"] and len(journal["owned"]) == 5)
        except Exception as error:
            report["cleanup_failure_type"] = type(error).__name__
            report["reconciliation_required"] = True
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            len(report["checks"]) == report["expected_checks"]
            and all(report["checks"].values())
            and "failure_type" not in report
            and not report.get("reconciliation_required")
        )
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show():
    r = json.loads(REPORT.read_text())
    keys = [
        "classification",
        "source_commit",
        "fixture_id",
        "service_id",
        "peer_service_id",
        "application_uid",
        "started_at",
        "finished_at",
        "tokens",
        "denial_status_codes",
        "binding_removal_to_both_denied_seconds",
        "account_deletion_to_both_unauthorized_seconds",
        "limits",
        "success",
    ]
    result = {key: r[key] for key in keys if key in r}
    result["passing_checks"] = str(sum(r["checks"].values())) + "/" + str(r["expected_checks"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "show", "cleanup"])
    args = parser.parse_args()
    if args.command == "cleanup":
        cleanup(json.loads(JOURNAL.read_text()))
        print(json.dumps({"owned_metadata_cleanup_complete": True}))
    else:
        result = check() if args.command == "check" else show()
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result["success"] else 1)
