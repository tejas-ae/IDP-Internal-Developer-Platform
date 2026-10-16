"""Build a release-only image from a committed allowlist and inspect it offline."""

import hashlib
import json
import shutil
from uuid import uuid4

from platform_core.cloud_bootstrap import PRIVATE, ROOT, run, write_private
from platform_core.cloud_foundation import committed

FILES = ["pyproject.toml", "uv.lock", "deploy/release-worker/Dockerfile", "scripts/release_worker_image.py"]
FILES += [
    "src/platform_core/" + n + ".py"
    for n in [
        "__init__",
        "config",
        "telemetry",
        "workflow_catalog",
        "workflow_models",
        "release_execution",
    ]
]
FILES += [
    "src/platform_worker/" + n + ".py" for n in ["__init__", "activities", "release", "release_workflow"]
]


def inputs():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


def build():
    snapshot = inputs()
    source = committed(snapshot)
    fixture = uuid4().hex[:12]
    context = PRIVATE / ("release-worker-build-" + fixture)
    context.mkdir(mode=0o700)
    requirements = run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project"], name="release-worker-requirements"
    )
    requirements = "\n".join(line for line in requirements.splitlines() if not line.startswith("#")) + "\n"
    (context / "requirements.txt").write_text(requirements)
    for name in FILES:
        if name.startswith("src/"):
            target = context / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
    shutil.copyfile(ROOT / "deploy/release-worker/Dockerfile", context / "Dockerfile")
    (context / "build.json").write_text(json.dumps({"source_commit": source, "input_checksums": snapshot}))
    tag = "idp-release-worker:" + source[:12] + "-" + fixture
    run(
        [
            "docker",
            "build",
            "--provenance=false",
            "--sbom=false",
            "--label",
            "org.opencontainers.image.revision=" + source,
            "--label",
            "idp.local/release-worker-fixture=" + fixture,
            "-t",
            tag,
            str(context),
        ],
        name="release-worker-build",
    )
    image = json.loads(run(["docker", "image", "inspect", tag], name="release-worker-image-inspect"))[0]
    program = """import importlib.util,json,os,pathlib
from platform_worker.release import ReleaseActivities,worker_profile
from platform_worker.release_workflow import AwsServiceReleaseWorkflowV1
from platform_core.release_execution import ReleaseCatalog
build=json.loads(pathlib.Path('/app/build.json').read_text())
checks={'nonroot_readonly_runtime':os.getuid()==10000 and not os.access('/app',os.W_OK),
'release_workflow_and_catalog_import':all([ReleaseActivities,ReleaseCatalog,AwsServiceReleaseWorkflowV1]),
'no_terraform_or_kubernetes_runner_modules':all(importlib.util.find_spec('platform_core.'+n) is None for n in ['cloud_runner','runner_kube','runner_jobs']),
'no_operator_or_publication_modules':all(importlib.util.find_spec('platform_core.'+n) is None for n in ['cloud_bootstrap','operator_terraform','publication','build_admission','git_delivery']),
'no_embedded_credentials':not list(pathlib.Path('/app/.local/secrets').iterdir()),
'explicit_null_cloud_credential_files':os.environ.get('AWS_CONFIG_FILE')==os.environ.get('AWS_SHARED_CREDENTIALS_FILE')=='/dev/null'}
try:worker_profile()
except (KeyError,RuntimeError):checks['unconfigured_profile_refused']=True
else:checks['unconfigured_profile_refused']=False
os.environ.update(RELEASE_TEMPORAL_ADDRESS='idp-temporal-0123456789ab:7233',RELEASE_TEMPORAL_NAMESPACE='offline-check',RELEASE_TASK_QUEUE='release-'+'a'*32)
checks['selected_profile_without_network']=worker_profile()==('idp-temporal-0123456789ab:7233','offline-check','release-'+'a'*32)
print(json.dumps({'source_commit':build['source_commit'],'input_checksums':build['input_checksums'],'checks':checks,'success':all(checks.values())}))
"""
    observed = json.loads(
        run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=64",
                "--memory=512m",
                "--tmpfs",
                "/tmp:rw,size=32m,uid=10000,gid=10000",
                "--entrypoint",
                "python",
                image["Id"],
                "-c",
                program,
            ],
            name="release-worker-offline-check",
        )
    )
    assert (
        observed["success"]
        and observed["source_commit"] == source
        and observed["input_checksums"] == snapshot
    )
    result = {
        "classification": "Actual local release-worker build and offline image checks; no workflow or AWS deployment",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "image_id": image["Id"],
        "local_tag": tag,
        "architecture": image["Architecture"],
        "requirements_sha256": hashlib.sha256(requirements.encode()).hexdigest(),
        "checks": observed["checks"],
        "success": True,
        "limits": [
            "Offline import/profile/allowlist checks do not establish a running release or continuous isolation.",
            "The local image cache is retained; no registry upload or AWS resource is created.",
        ],
    }
    receipt = ROOT / "evidence/service-releases/worker-images" / (fixture + ".json")
    receipt.parent.mkdir(parents=True, exist_ok=True)
    assert not receipt.exists()
    receipt.write_text(json.dumps(result, indent=2) + "\n")
    write_private(
        PRIVATE / "release-worker-image.json", {**result, "receipt_file": str(receipt.relative_to(ROOT))}
    )
    print(
        json.dumps(
            {
                "source_commit": source,
                "fixture_id": fixture,
                "passing_checks": f"{sum(observed['checks'].values())}/8",
                "success": True,
            }
        )
    )


if __name__ == "__main__":
    build()
