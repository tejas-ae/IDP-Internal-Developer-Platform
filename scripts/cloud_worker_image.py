"""Build only the worker source allowlist, without host credentials or operator modules."""

import hashlib
import json
import shutil
import uuid

from platform_core.cloud_bootstrap import PRIVATE, ROOT, run, write_private
from platform_core.cloud_foundation import committed

FILES = ["pyproject.toml", "uv.lock", "deploy/cloud-worker/Dockerfile", "scripts/cloud_worker_image.py"]
FILES += [
    "src/platform_core/" + name + ".py"
    for name in [
        "__init__",
        "config",
        "telemetry",
        "workflow_catalog",
        "workflow_models",
        "runner_contract",
        "runner_jobs",
        "cloud_runner",
    ]
]
FILES += [
    "src/platform_worker/" + name + ".py" for name in ["__init__", "activities", "cloud", "cloud_workflow"]
]


def inputs():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


def build(*, report_path=None):
    if report_path is None:
        report_path = ROOT / "evidence/aws-foundations/cloud-worker-image.json"
    if report_path.exists():
        raise RuntimeError("preserve_existing_cloud_worker_image_report")
    snapshot = inputs()
    revision = committed(snapshot)
    context = PRIVATE / ("cloud-worker-build-" + uuid.uuid4().hex[:12])
    context.mkdir(mode=0o700)
    requirements = run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project"], name="cloud-worker-requirements"
    )
    requirements = "\n".join(line for line in requirements.splitlines() if not line.startswith("#")) + "\n"
    (context / "requirements.txt").write_text(requirements)
    for name in FILES:
        if not name.startswith("src/"):
            continue
        target = context / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    shutil.copyfile(ROOT / "deploy/cloud-worker/Dockerfile", context / "Dockerfile")
    (context / "build.json").write_text(json.dumps({"source_commit": revision, "input_checksums": snapshot}))
    tag = "idp-cloud-worker:" + revision[:12]
    run(
        [
            "docker",
            "build",
            "--provenance=false",
            "--sbom=false",
            "--label",
            "org.opencontainers.image.revision=" + revision,
            "-t",
            tag,
            str(context),
        ],
        name="cloud-worker-build",
    )
    image_id = run(
        ["docker", "image", "inspect", tag, "--format", "{{.Id}}"], name="cloud-worker-image-id"
    ).strip()
    result = {
        "source_commit": revision,
        "input_checksums": snapshot,
        "image_id": image_id,
        "local_tag": tag,
        "requirements_sha256": hashlib.sha256(requirements.encode()).hexdigest(),
        "source_allowlist_only": True,
        "operator_modules_included": False,
        "aws_credentials_included": False,
    }
    write_private(PRIVATE / "cloud-worker-image.json", result)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
