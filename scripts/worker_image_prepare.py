"""Prepare three local worker images without replacing retained image selections."""

import hashlib
import json
import re
import runpy
import secrets
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from platform_core.cloud_foundation import committed
from platform_core.config import CATALOG_REVISION

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("cloud", "release", "delete")
LABEL = "idp.local/worker-preparation"
POSTGRES = "postgres:16@sha256:ca0bd484cb98bf4b24eb1010e73fb3fcbd6714d240fbc1a10eea5b7dbecb641d"

OFFLINE = r"""import asyncio,hashlib,importlib,importlib.util,json,os,pathlib,sys
profile=sys.argv[1]
build=json.loads(pathlib.Path('/app/build.json').read_text())
worker=importlib.import_module('platform_worker.'+profile)
workflow=importlib.import_module('platform_worker.'+profile+'_workflow')
from platform_core.config import CATALOG_REVISION
expected={'cloud':'AwsServiceRequestWorkflowV1','release':'AwsServiceReleaseWorkflowV1','delete':'AwsServiceDeleteWorkflowV1'}[profile]
actual={str(p.relative_to('/app')) for p in pathlib.Path('/app/src').rglob('*') if p.is_file()}
source={n:h for n,h in build['input_checksums'].items() if n.startswith('src/')}
checks={
'exact_source_file_set':actual==set(source),
'source_bytes_match_manifest':all(hashlib.sha256(pathlib.Path('/app',n).read_bytes()).hexdigest()==h for n,h in source.items()),
'nonroot_process':os.getuid()==os.getgid()==10000,
'application_not_writable':not os.access('/app',os.W_OK),
'expected_workflow_import':hasattr(workflow,expected),
'target_catalog_revision':CATALOG_REVISION==build['catalog_revision'],
'no_embedded_credential_files':not list(pathlib.Path('/app/.local/secrets').iterdir()),
'no_cloud_credentials':all(not os.environ.get(n) for n in ['AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_PROFILE','AWS_WEB_IDENTITY_TOKEN_FILE','AWS_ROLE_ARN','KUBECONFIG']),
'explicit_null_aws_files':os.environ.get('AWS_CONFIG_FILE')==os.environ.get('AWS_SHARED_CREDENTIALS_FILE')=='/dev/null',
'no_operator_or_owner_modules':all(importlib.util.find_spec('platform_core.'+n) is None for n in ['admin','catalog_snapshot','shared_state_reservation','state_reservation','operator_terraform','operator_admission','publication','cloud_bootstrap']),
'profile_runner_module_scope':profile=='cloud' or all(importlib.util.find_spec('platform_core.'+n) is None for n in ['cloud_runner','runner_jobs','runner_kube']),
}
os.environ['AWS_ACCESS_KEY_ID']='isolated-test-value'
try:
 if profile=='cloud':asyncio.run(worker.run())
 else:worker.worker_profile()
except RuntimeError as e:checks['injected_cloud_credential_refused']='must not receive' in str(e)
else:checks['injected_cloud_credential_refused']=False
print(json.dumps({'source_commit':build['source_commit'],'input_checksums':build['input_checksums'],'catalog_revision':CATALOG_REVISION,'checks':checks,'success':all(checks.values())}))
"""

REVISION = r"""import json,os,sys
from psycopg_pool import ConnectionPool
from platform_core.config import CATALOG_REVISION
from platform_core.workflow_catalog import WorkflowCatalog
case=sys.argv[1]
with ConnectionPool(min_size=1,max_size=1,kwargs={'host':'127.0.0.1','port':5432,'dbname':'image_probe','user':'image_reader','password':os.environ['PROBE_PASSWORD'],'connect_timeout':3,'options':'-c default_transaction_read_only=on -c statement_timeout=3000'}) as pool:
 pool.wait(timeout=10)
 observed={'case':case,'catalog_revision':CATALOG_REVISION}
 try:WorkflowCatalog(pool).check_revision(CATALOG_REVISION)
 except RuntimeError as e:
  if str(e)!='Run catalog migrations before starting workflow processes':raise
  observed['accepted']=False
 else:observed['accepted']=True
print(json.dumps(observed))
"""


def profile_files(profile):
    if profile not in PROFILES:
        raise ValueError("unknown_worker_profile")
    builder = ROOT / "scripts" / (profile + "_worker_image.py")
    names = runpy.run_path(str(builder))["FILES"]
    for name in names:
        if Path(name).is_absolute() or ".." in Path(name).parts or not (ROOT / name).is_file():
            raise ValueError("worker_allowlist_path")
    return names


def owned_probe(inspect, fixture, container_id):
    if not (
        re.fullmatch(r"[a-f0-9]{12}", fixture)
        and re.fullmatch(r"[a-f0-9]{64}", container_id)
        and inspect.get("Id") == container_id
        and inspect.get("Config", {}).get("Labels", {}).get(LABEL) == fixture
        and inspect.get("HostConfig", {}).get("NetworkMode") == "none"
        and inspect.get("Config", {}).get("Image") == POSTGRES
    ):
        raise RuntimeError("probe_cleanup_identity_mismatch")


def readable_build_context(context):
    """COPY preserves modes; non-root images need readable allowlisted inputs.

    The enclosing fixture stays private. Only this credential-free build context
    receives image-readable modes; private logs and environment files do not.
    """
    paths = list(context.rglob("*"))
    if context.is_symlink() or any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in paths):
        raise RuntimeError("worker_context_special_file")
    for path in paths:
        path.chmod(0o755 if path.is_dir() else 0o644)


def prepare():
    allowlists = {p: profile_files(p) for p in PROFILES}
    names = sorted(
        {n for files in allowlists.values() for n in files}
        | {
            "scripts/worker_image_prepare.py",
            "tests/test_worker_image_prepare.py",
            "src/platform_core/cloud_foundation.py",
            "src/platform_core/cloud_bootstrap.py",
        }
    )
    snapshot = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in names}
    source = committed(snapshot)
    fixture = uuid4().hex[:12]
    directory = ROOT / ".local/worker-preparations" / fixture
    directory.mkdir(mode=0o700, parents=True)

    def run(args, name, *, input_text=None, timeout=180):
        result = subprocess.run(
            args, cwd=ROOT, input=input_text, text=True, capture_output=True, timeout=timeout
        )
        log = directory / (name + ".log")
        with log.open("x") as f:
            log.chmod(0o600)
            f.write(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError(name + " failed; inspect its private log")
        return result.stdout.strip()

    selected_paths = [ROOT / ".local/cloud" / (p + "-worker-image.json") for p in PROFILES]
    current = ROOT / ".local/catalog-cutover/current.json"
    if current.exists():
        selected_paths.append(current)
    selected = {str(p.relative_to(ROOT)): p.read_bytes() for p in selected_paths}
    ids = run(["docker", "ps", "-q", "--no-trunc"], "retained-ids").splitlines()
    template = '{"id":{{json .Id}},"image":{{json .Image}},"started_at":{{json .State.StartedAt}},"running":{{json .State.Running}}}'
    before = run(["docker", "inspect", "--format", template, *ids], "retained-before") if ids else ""
    requirements = run(["uv", "export", "--frozen", "--no-dev", "--no-emit-project"], "requirements")
    requirements = "\n".join(line for line in requirements.splitlines() if not line.startswith("#")) + "\n"
    report = {
        "classification": "Actual local allowlisted worker builds and isolated schema-marker checks; no retained rollout",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "catalog_revision": CATALOG_REVISION,
        "started_at": datetime.now(UTC).isoformat(),
        "requirements_sha256": hashlib.sha256(requirements.encode()).hexdigest(),
        "profiles": {},
        "success": False,
        "limits": [
            "SQL probes use an isolated minimal revision-marker schema, not a migrated retained catalog or its service histories.",
            "Imports and exact revision acceptance do not establish a polling worker, Temporal replay, runtime grants or end-to-end lifecycle compatibility.",
            "The image cache remains local. No registry upload, retained catalog migration, worker restart, AWS call, handoff or removal occurs.",
            "Only the newly owned isolated probe container is removed. Retained resources remain chargeable; final shared teardown requires explicit approval.",
        ],
    }
    pg_id = None
    try:
        for profile, files in allowlists.items():
            context = directory / profile
            context.mkdir(mode=0o700)
            (context / "requirements.txt").write_text(requirements)
            for name in files:
                if name.startswith("src/"):
                    target = context / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ROOT / name, target)
            shutil.copyfile(ROOT / ("deploy/" + profile + "-worker/Dockerfile"), context / "Dockerfile")
            manifest = {
                "source_commit": source,
                "catalog_revision": CATALOG_REVISION,
                "input_checksums": {n: snapshot[n] for n in files},
            }
            (context / "build.json").write_text(json.dumps(manifest))
            readable_build_context(context)
            tag = "idp-prepared-" + profile + ":" + source[:12] + "-" + fixture
            run(
                [
                    "docker",
                    "build",
                    "--platform",
                    "linux/amd64",
                    "--provenance=false",
                    "--sbom=false",
                    "--label",
                    LABEL + "=" + fixture,
                    "--label",
                    "org.opencontainers.image.revision=" + source,
                    "-t",
                    tag,
                    str(context),
                ],
                profile + "-build",
                timeout=600,
            )
            image = json.loads(run(["docker", "image", "inspect", tag], profile + "-inspect"))[0]
            if image["Architecture"] != "amd64" or image["Os"] != "linux":
                raise RuntimeError("worker_platform_mismatch")
            command = [
                "docker",
                "run",
                "--rm",
                "--platform",
                "linux/amd64",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=64",
                "--memory=512m",
                "--tmpfs",
                "/tmp:rw,size=32m,uid=10000,gid=10000",
                "--entrypoint",
                "python",
            ]
            observed = json.loads(
                run(
                    command + ["--network", "none", image["Id"], "-c", OFFLINE, profile], profile + "-offline"
                )
            )
            if not (
                observed["success"]
                and observed["source_commit"] == source
                and observed["input_checksums"] == manifest["input_checksums"]
                and observed["catalog_revision"] == CATALOG_REVISION
            ):
                raise RuntimeError("worker_manifest_or_offline_check")
            report["profiles"][profile] = {
                "image_id": image["Id"],
                "local_tag": tag,
                "platform": "linux/amd64",
                "offline_checks": observed["checks"],
                "revision_cases": [],
            }

        password = secrets.token_hex(32)
        pg_env = directory / "postgres.env"
        env_file = directory / "reader.env"
        for path, value in [
            (pg_env, "POSTGRES_PASSWORD=" + secrets.token_hex(32)),
            (env_file, "PROBE_PASSWORD=" + password),
        ]:
            with path.open("x") as f:
                path.chmod(0o600)
                f.write(value + "\n")
        pg_id = run(
            [
                "docker",
                "run",
                "-d",
                "--network",
                "none",
                "--label",
                LABEL + "=" + fixture,
                "--env-file",
                str(pg_env),
                "--tmpfs",
                "/var/lib/postgresql/data:rw,size=256m",
                POSTGRES,
            ],
            "probe-create",
        )
        if not re.fullmatch(r"[a-f0-9]{64}", pg_id):
            raise RuntimeError("probe_container_id")
        for attempt in range(40):
            ready = subprocess.run(
                ["docker", "exec", pg_id, "pg_isready", "-U", "postgres"], capture_output=True, timeout=10
            )
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("probe_not_ready")
        run(
            ["docker", "exec", "-i", pg_id, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1"],
            "probe-database",
            input_text="CREATE DATABASE image_probe;\n",
        )
        setup = (
            "CREATE ROLE image_reader LOGIN PASSWORD '"
            + password
            + "'; CREATE SCHEMA catalog; CREATE TABLE catalog.alembic_version(version_num text); GRANT USAGE ON SCHEMA catalog TO image_reader; GRANT SELECT ON catalog.alembic_version TO image_reader;"
        )
        run(
            [
                "docker",
                "exec",
                "-i",
                pg_id,
                "psql",
                "-U",
                "postgres",
                "-d",
                "image_probe",
                "-v",
                "ON_ERROR_STOP=1",
            ],
            "probe-schema",
            input_text=setup,
        )
        for case, revision in [
            ("target", CATALOG_REVISION),
            ("retained", "catalog_state_reservations"),
            ("older", "catalog_delete_execution"),
            ("empty", None),
        ]:
            statement = "TRUNCATE catalog.alembic_version;"
            if revision is not None:
                statement += " INSERT INTO catalog.alembic_version VALUES ('" + revision + "');"
            run(
                [
                    "docker",
                    "exec",
                    "-i",
                    pg_id,
                    "psql",
                    "-U",
                    "postgres",
                    "-d",
                    "image_probe",
                    "-v",
                    "ON_ERROR_STOP=1",
                ],
                "revision-" + case,
                input_text=statement,
            )
            for profile in PROFILES:
                observed = json.loads(
                    run(
                        command
                        + [
                            "--network",
                            "container:" + pg_id,
                            "--env-file",
                            str(env_file),
                            report["profiles"][profile]["image_id"],
                            "-c",
                            REVISION,
                            case,
                        ],
                        profile + "-" + case,
                    )
                )
                if observed != {
                    "case": case,
                    "catalog_revision": CATALOG_REVISION,
                    "accepted": case == "target",
                }:
                    raise RuntimeError("worker_revision_case")
                report["profiles"][profile]["revision_cases"].append(observed)
        report["success"] = True
    finally:
        if pg_id:
            ownership_template = '{"Id":{{json .Id}},"Config":{"Image":{{json .Config.Image}},"Labels":{{json .Config.Labels}}},"HostConfig":{"NetworkMode":{{json .HostConfig.NetworkMode}}}}'
            info = json.loads(
                run(["docker", "inspect", "--format", ownership_template, pg_id], "probe-cleanup-inspect")
            )
            owned_probe(info, fixture, pg_id)
            run(["docker", "rm", "-f", pg_id], "probe-owned-remove")
            report["owned_probe_removed"] = True
        after = run(["docker", "inspect", "--format", template, *ids], "retained-after") if ids else ""
        report["retained_running_container_count"] = len(ids)
        report["retained_container_identity_image_start_unchanged"] = before == after
        report["retained_image_selections_unchanged"] = all(
            p.read_bytes() == selected[str(p.relative_to(ROOT))] for p in selected_paths
        )
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            report["success"]
            and report["retained_container_identity_image_start_unchanged"]
            and report["retained_image_selections_unchanged"]
        )
        output = directory / "report.json"
        output.write_text(json.dumps(report, indent=2) + "\n")
        for p in directory.rglob("*"):
            p.chmod(0o700 if p.is_dir() else 0o600)
    if not report["success"]:
        raise RuntimeError("worker_preparation_failed")
    destination = ROOT / "evidence/service-deletions/worker-preparations" / (fixture + ".json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as output:
        output.write(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "fixture_id": fixture,
                "profiles": 3,
                "offline_checks": 36,
                "actual_revision_cases": 12,
                "success": True,
            }
        )
    )


if __name__ == "__main__":
    prepare()
