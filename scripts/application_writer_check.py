"""Exercise writer recovery with real PostgreSQL and a paused local Kubernetes Application."""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_core.admin import initialize, seed_local
from platform_core.application_delivery import (
    WRITE_ID,
    ApplicationApi,
    ApplicationCatalog,
    application_client,
    publish_application,
    publisher_role,
    select_manifest,
    write_patch,
)
from platform_core.catalog import Catalog
from platform_core.cloud_delivery import application
from platform_core.config import Settings
from platform_core.local_manifests import service_name
from platform_core.publication import build_request

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "evidence/continuous-delivery/application-writer-check.json"
PRIVATE = ROOT / ".local/application-writer"
PREFIX = [
    "kubectl",
    "--kubeconfig",
    str(ROOT / ".local/kubeconfig"),
    "--context",
    "kind-idp-local",
    "--request-timeout=10s",
]
INPUTS = [
    "src/platform_core/application_delivery.py",
    "src/platform_core/cloud_delivery.py",
    "src/platform_core/config.py",
    "src/platform_core/admin.py",
    "migrations/versions/catalog_app_delivery.py",
    "scripts/bootstrap_local.py",
    "scripts/publish_application.py",
    "scripts/select_application.py",
    "scripts/application_writer_check.py",
    "tests/test_application_delivery.py",
    "tests/test_application_contract.py",
]


def private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(value)
    path.chmod(0o600)


def kube(*args, value=None):
    r = subprocess.run(
        PREFIX + list(args),
        input=json.dumps(value) if value is not None else None,
        text=True,
        capture_output=True,
        timeout=20,
    )
    if r.returncode:
        raise RuntimeError("local_application_fixture_request_failed")
    return json.loads(r.stdout) if r.stdout.strip().startswith("{") else None


def get(kind, name):
    return kube("get", kind, name, "-n", "argocd", "--ignore-not-found", "-o", "json")


def create(value):
    # Names are fresh; create must never adopt or overwrite another object.
    return kube("create", "-f", "-", "-o", "json", value=value)


def remove(kind, name, uid):
    resource = {
        "Application": "applications",
        "ServiceAccount": "serviceaccounts",
        "Role": "roles",
        "RoleBinding": "rolebindings",
    }[kind]
    group = (
        "/apis/argoproj.io/v1alpha1"
        if kind == "Application"
        else "/api/v1"
        if kind == "ServiceAccount"
        else "/apis/rbac.authorization.k8s.io/v1"
    )
    kube(
        "delete",
        "--raw",
        group + "/namespaces/argocd/" + resource + "/" + name,
        "-f",
        "-",
        value={"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": {"uid": uid}},
    )


def retained():
    result = {}
    for kind, name in [
        ("StatefulSet", "argocd-application-controller"),
        ("Deployment", "argocd-repo-server"),
        ("Deployment", "argocd-redis"),
    ]:
        value = get(kind, name)
        result[name] = {
            "uid": value["metadata"]["uid"],
            "ready": value.get("status", {}).get("readyReplicas", 0),
        }
    return result


def child(path):
    values = json.loads(path.read_text())
    settings = replace(Settings.load(ROOT), database=values["database"])
    with (
        ConnectionPool(settings.conninfo("app_publisher"), min_size=1, max_size=1) as pool,
        application_client(Path(values["profile"])) as client,
    ):
        api = ApplicationApi(client, values["service_id"])
        send = api.patch

        def accepted_then_exit(patch):
            send(patch)
            observed = api.read()
            if observed["metadata"]["annotations"].get(WRITE_ID) != patch[2]["value"][WRITE_ID]:
                raise RuntimeError("accepted_patch_not_observed_before_exit")
            private(
                path.parent / "accepted-checkpoint.json",
                json.dumps({"at": datetime.now(UTC).isoformat(), "monotonic": time.monotonic()}),
            )
            os._exit(87)

        api.patch = accepted_then_exit
        publish_application(ApplicationCatalog(pool), values["operation_id"], api)
    raise RuntimeError("fault_checkpoint_not_reached")


def check():
    if REPORT.exists():
        raise RuntimeError("preserve_original_application_writer_report")
    journal_path = PRIVATE / "fixture.json"
    if journal_path.exists() and not json.loads(journal_path.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_application_fixture_first")
    status = subprocess.check_output(["git", "status", "--porcelain", "--", *INPUTS], cwd=ROOT, text=True)
    if status.strip():
        raise RuntimeError("commit_fixture_inputs_before_running")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    fixture = uuid4().hex[:12]
    directory = PRIVATE / fixture
    directory.mkdir(parents=True, mode=0o700)
    base = Settings.load(ROOT)
    settings = replace(base, database="idp_application_check_" + fixture)
    checks = {}
    report = {
        "classification": "Actual PostgreSQL and local Kubernetes metadata recovery; synthetic build/Git fixture; Application reconciliation paused",
        "source_commit": source,
        "input_checksums": {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in INPUTS},
        "fixture_id": fixture,
        "expected_checks": 21,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": checks,
        "limits": [
            "Synthetic admitted build and Git publication rows isolate the Application writer; no hosted build authentication, image deployment or AWS endpoint is established by this experiment.",
            "Argo reconciliation is explicitly paused; applied means the selected Application metadata/spec write was observed, not application health or workflow completion.",
            "This is a local operator-launched process with a short-lived named read/patch token; unattended hosting, admission field restrictions and endpoint completion remain open.",
            "Shared local and AWS resources remain deployed; only this disposable fixture is removed. Final shared teardown requires explicit owner approval.",
        ],
    }
    journal = {"fixture_id": fixture, "database": settings.database, "completed": False, "owned": []}
    private(journal_path, json.dumps(journal, indent=2))
    before = retained()

    def record(name, passed):
        checks[name] = passed is True
        if not passed:
            raise RuntimeError("application_writer_check_failed_" + name)

    try:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
        initialize(settings)
        seed_local(settings)
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).create(
                settings.issuer,
                "a7912dd0-4c7d-4261-b61a-d31d737eb29d",
                str(uuid4()),
                {
                    "name": "writer-check-" + fixture,
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        sid, operation = str(accepted["service_id"]), str(accepted["operation_id"])
        report.update(service_id=sid, operation_id=operation)
        proof = build_request(sid, operation, "1", source, "123", "1")
        proof.pop("repository_name")
        proof |= {
            "repository_id": "1417915690",
            "publisher_principal_sha256": "d" * 64,
            "image_digest": "sha256:" + "b" * 64,
            "image_config_digest": "sha256:" + "c" * 64,
            "artifact_id": "987",
            "archive_sha256": "sha256:" + "e" * 64,
            "receipt_sha256": "f" * 64,
            "workflow_path": ".github/workflows/publish.yml",
            "ref": "refs/heads/main",
        }
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.route_cloud_request(%s,'application-check','application-check')", (operation,)
            )
            c.execute(
                "SELECT catalog.select_build_request(%s,%s,%s,%s,%s)",
                (
                    operation,
                    source,
                    proof["repository_id"],
                    proof["publisher_principal_sha256"],
                    datetime.now(UTC) + timedelta(minutes=20),
                ),
            )
            c.execute("SELECT catalog.bind_build_run(%s,'123','1')", (operation,))
            c.execute("SELECT catalog.admit_build_result(%s,%s::jsonb)", (operation, json.dumps(proof)))
            c.execute("SELECT catalog.select_git_target(%s,%s)", (operation, "delivery-check-" + fixture))
            c.execute(
                "SELECT catalog.reserve_git_publication(%s,%s,%s,%s)",
                (operation, "1" * 40, "2" * 40, "3" * 64),
            )
            c.execute(
                "SELECT catalog.resolve_git_publication(%s,%s,%s,'published')",
                (operation, "2" * 40, "2" * 40),
            )
            snapshot = c.execute("SELECT catalog.git_snapshot(%s)", (operation,)).fetchone()[0]
        anchor = application(snapshot, "123456789012")
        anchor["metadata"].pop("finalizers")
        anchor["metadata"]["annotations"] = {"argocd.argoproj.io/skip-reconcile": "true"}
        anchor["spec"].pop("syncPolicy")
        name = service_name(sid)
        sa = "idp-app-" + fixture
        resources = [
            anchor,
            {
                "apiVersion": "v1",
                "kind": "ServiceAccount",
                "metadata": {"name": sa, "namespace": "argocd"},
                "automountServiceAccountToken": False,
            },
            *publisher_role(sid, sa),
        ]
        for value in resources:
            created = create(value)
            journal["owned"].append(
                {"kind": value["kind"], "name": value["metadata"]["name"], "uid": created["metadata"]["uid"]}
            )
            private(journal_path, json.dumps(journal, indent=2))
        anchor = get("Application", name)
        uid, manifest = select_manifest(snapshot, "123456789012", anchor)
        manifest["metadata"]["annotations"]["argocd.argoproj.io/skip-reconcile"] = "true"
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute(
                "SELECT catalog.select_application(%s,%s,%s::jsonb)", (operation, uid, json.dumps(manifest))
            )
        raw = kube("config", "view", "--raw", "--minify", "-o", "json")
        cluster = raw["clusters"][0]["cluster"]
        ca = directory / "ca.pem"
        token = directory / "token"
        profile = directory / "profile.json"
        private(ca, base64.b64decode(cluster["certificate-authority-data"]).decode())
        r = subprocess.run(
            PREFIX + ["create", "token", sa, "-n", "argocd", "--duration=10m"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if r.returncode:
            raise RuntimeError("scoped_application_token_unavailable")
        private(token, r.stdout.strip())
        private(
            profile, json.dumps({"server": cluster["server"], "ca_file": str(ca), "token_file": str(token)})
        )
        with application_client(profile) as client:
            api = ApplicationApi(client, sid)
            for label, method, path, data in [
                (
                    "create_denied",
                    "POST",
                    "/apis/argoproj.io/v1alpha1/namespaces/argocd/applications",
                    anchor,
                ),
                ("delete_denied", "DELETE", api.path, {}),
                ("other_application_denied", "GET", api.path + "-other", None),
                ("secret_read_denied", "GET", "/api/v1/namespaces/argocd/secrets", None),
            ]:
                response = client.request(method, path, json=data)
                record(label, response.status_code == 403)
            with ConnectionPool(settings.conninfo("app_publisher"), min_size=1, max_size=1) as pool:
                catalog = ApplicationCatalog(pool)
                selected = catalog.snapshot(operation)
                current = api.read()
                pending = catalog.reserve(
                    operation, current["metadata"]["uid"], current["metadata"]["resourceVersion"]
                )
                old_patch = write_patch(selected, pending)
                private(directory / "delayed-patch.json", json.dumps(old_patch))
                # A real operator update changes resourceVersion before the old request arrives.
                kube("annotate", "application", name, "-n", "argocd", "idp.local/check-conflict=" + fixture)
                conflict = publish_application(catalog, operation, api)
                record("competing_version_resolved_conflicted", conflict["state"] == "conflicted")
                record(
                    "delayed_old_version_patch_rejected",
                    client.patch(
                        api.path,
                        content=json.dumps(old_patch),
                        headers={"Content-Type": "application/json-patch+json"},
                    ).status_code
                    in {409, 422},
                )
        session = directory / "session.json"
        private(
            session,
            json.dumps(
                {
                    "database": settings.database,
                    "profile": str(profile),
                    "service_id": sid,
                    "operation_id": operation,
                }
            ),
        )
        exited = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "child", "--session", str(session)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        private(directory / "child.log", exited.stdout + exited.stderr)
        with (
            ConnectionPool(settings.conninfo("app_publisher"), min_size=1, max_size=1) as pool,
            application_client(profile) as client,
        ):
            catalog = ApplicationCatalog(pool)
            api = ApplicationApi(client, sid)
            pending = catalog.snapshot(operation)["write"]
            current = api.read()
            record(
                "child_exited_after_accepted_patch",
                exited.returncode == 87
                and pending["state"] == "writing"
                and current["metadata"]["annotations"].get(WRITE_ID) == pending["id"],
            )
            denied = []
            for change in ["generation=2", "desired_state='absent'"]:
                try:
                    with psycopg.connect(settings.conninfo("owner")) as c:
                        c.execute("UPDATE catalog.services SET " + change)
                except psycopg.errors.RaiseException as error:
                    denied.append(error.diag.message_primary == "APPLICATION_WRITER_UNRESOLVED")
            record("uncertain_writer_blocks_new_generation_and_delete_intent", denied == [True, True])
            api.patch = lambda *_: (_ for _ in ()).throw(RuntimeError("replay_must_not_write"))
            recovered = publish_application(catalog, operation, api)
            checkpoint = json.loads((directory / "accepted-checkpoint.json").read_text())
            report["recovery"] = {
                "started_at": checkpoint["at"],
                "finished_at": datetime.now(UTC).isoformat(),
                "seconds": time.monotonic() - checkpoint["monotonic"],
                "boundary": "Accepted patch readback before child exit through applied catalog resolution observed in the recovery process; includes intervening denial probes.",
            }
            record(
                "new_process_connection_adopts_original_write",
                recovered["id"] == pending["id"] and recovered["state"] == "applied",
            )
            record(
                "duplicate_recovery_is_unchanged", publish_application(catalog, operation, api) == recovered
            )
            report["write_id"] = recovered["id"]
            report["selected_revision"] = manifest["spec"]["source"]["targetRevision"]
            record(
                "exact_pinned_spec_and_release_annotations",
                current["spec"] == manifest["spec"]
                and all(
                    current["metadata"]["annotations"].get(k) == v
                    for k, v in manifest["metadata"]["annotations"].items()
                ),
            )
            record(
                "reconciliation_remains_paused",
                current["metadata"]["annotations"].get("argocd.argoproj.io/skip-reconcile") == "true",
            )
            record(
                "old_patch_stays_fenced_after_recovery",
                client.patch(
                    api.path,
                    content=json.dumps(old_patch),
                    headers={"Content-Type": "application/json-patch+json"},
                ).status_code
                in {409, 422},
            )
            # Deletion/replacement is operator-only; a delayed named PATCH cannot recreate anything.
            original = journal["owned"][0]
            remove("Application", name, original["uid"])
            record(
                "missing_anchor_rejects_old_patch",
                api.read() is None
                and client.patch(
                    api.path,
                    content=json.dumps(old_patch),
                    headers={"Content-Type": "application/json-patch+json"},
                ).status_code
                == 404,
            )
            replacement = create(
                anchor
                | {
                    "metadata": {
                        k: v
                        for k, v in anchor["metadata"].items()
                        if k in {"name", "namespace", "labels", "annotations"}
                    }
                }
            )
            journal["owned"][0]["uid"] = replacement["metadata"]["uid"]
            private(journal_path, json.dumps(journal, indent=2))
            record(
                "new_uid_rejects_old_patch",
                replacement["metadata"]["uid"] != uid
                and client.patch(
                    api.path,
                    content=json.dumps(old_patch),
                    headers={"Content-Type": "application/json-patch+json"},
                ).status_code
                in {409, 422},
            )
        with psycopg.connect(settings.conninfo("owner")) as c:
            row = c.execute(
                "SELECT o.state,s.observed_health FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id"
            ).fetchone()
            record("metadata_write_does_not_claim_application_health", row == ("accepted", "unknown"))
            c.execute("UPDATE catalog.services SET desired_state='absent'")
        record("intent_unblocked_after_resolution", True)
        for item in reversed(journal["owned"]):
            remove(item["kind"], item["name"], item["uid"])
        record(
            "owned_application_and_identity_absent",
            all(get(x["kind"], x["name"]) is None for x in journal["owned"]),
        )
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(settings.database)))
            record(
                "isolated_database_removed",
                c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (settings.database,)).fetchone()
                is None,
            )
        after = retained()
        record(
            "shared_local_controllers_retained",
            before == after and all(v["ready"] == 1 for v in after.values()),
        )
        token.unlink()
        profile.unlink()
        record("temporary_token_and_profile_removed", not token.exists() and not profile.exists())
        journal["completed"] = True
        private(journal_path, json.dumps(journal, indent=2))
        report["success"] = len(checks) == report["expected_checks"] and all(checks.values())
    except BaseException as error:
        report["success"] = False
        report["error_type"] = type(error).__name__
        raise
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show():
    r = json.loads(REPORT.read_text())
    return {
        k: r.get(k)
        for k in [
            "source_commit",
            "fixture_id",
            "service_id",
            "operation_id",
            "started_at",
            "finished_at",
            "write_id",
            "selected_revision",
            "recovery",
            "limits",
        ]
    } | {"passing_checks": f"{sum(r['checks'].values())}/{r['expected_checks']}", "success": r["success"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["check", "show", "child"])
    p.add_argument("--session", type=Path)
    args = p.parse_args()
    if args.command == "child":
        child(args.session)
    else:
        r = check() if args.command == "check" else show()
        print(json.dumps({k: v for k, v in r.items() if k != "input_checksums"}, indent=2))
