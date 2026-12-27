"""Exercise the real renderer, including the private repository-name substitution."""

import json
import re
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from platform_core.git_delivery import bundle


@pytest.mark.parametrize("private_binding", [False, True])
def test_actual_kustomize_preserves_git_digest_and_resource_scope(tmp_path, private_binding):
    selected = {
        "service_id": str(uuid4()),
        "operation_id": str(uuid4()),
        "generation": 3,
        "source_commit": "a" * 40,
        "image_digest": "sha256:" + "b" * 64,
    }
    for path, contents in bundle(selected).items():
        (tmp_path / Path(path).name).write_text(contents)
    if private_binding:
        path = tmp_path / "kustomization.yaml"
        config = json.loads(path.read_text())
        config["images"] = [{"name": "service-image", "newName": "example.invalid/services/check"}]
        path.write_text(json.dumps(config))
    result = subprocess.run(
        ["kubectl", "kustomize", str(tmp_path)], capture_output=True, text=True, check=True
    )
    expected = (
        ("example.invalid/services/check" if private_binding else "service-image")
        + "@"
        + selected["image_digest"]
    )
    assert re.findall(r"^\s+image: (.+)$", result.stdout, re.M) == [expected]
    assert sorted(re.findall(r"^kind: (.+)$", result.stdout, re.M)) == [
        "Deployment",
        "Service",
        "ServiceAccount",
    ]
    assert selected["operation_id"] in result.stdout
    assert selected["source_commit"] in result.stdout
    assert "runAsNonRoot: true" in result.stdout and "automountServiceAccountToken: false" in result.stdout


def test_an_app_with_a_database_reads_it_from_its_secret(tmp_path):
    app = {
        "repository": "tejas-ae/idp-example-app",
        "commit": "1" * 40,
        "health_path": "/healthz",
        "memory": "256",
    }
    selected = {
        "service_id": str(uuid4()),
        "operation_id": str(uuid4()),
        "generation": 3,
        "source_commit": "a" * 40,
        "image_digest": "sha256:" + "b" * 64,
    }

    def rendered(**more):
        files = bundle(selected | {"app": app | more})
        for path, contents in files.items():
            (tmp_path / Path(path).name).write_text(contents)
        shown = subprocess.run(
            ["kubectl", "kustomize", str(tmp_path)], capture_output=True, text=True, check=True
        ).stdout
        deployment = json.loads(files[f"services/{selected['service_id']}/deployment.json"])
        return shown, deployment["spec"]["template"]["spec"]

    without, plain = rendered()
    shown, pod = rendered(database={"service_id": str(uuid4()), "secret": "database-1"})
    assert "secretKeyRef" not in without and shown.count("name: database-1") == 8
    assert "secretName: database-1" in shown and "mountPath: /etc/platform" in shown
    [container], [before] = pod["containers"], plain["containers"]
    # Everything else is the same as without one: its rights, its limits and its checks.
    assert {k: v for k, v in container.items() if k not in ("env", "volumeMounts")} == {
        k: v for k, v in before.items() if k not in ("env", "volumeMounts")
    }
    assert container["env"][: len(before["env"])] == before["env"]
    assert [m["name"] for m in container["volumeMounts"]] == ["tmp", "database"]
