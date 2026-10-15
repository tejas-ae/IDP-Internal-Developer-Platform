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
