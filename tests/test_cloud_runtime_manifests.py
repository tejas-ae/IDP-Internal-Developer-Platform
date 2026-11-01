import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "example.invalid/probe@sha256:" + "a" * 64


@pytest.fixture
def runtime():
    return runpy.run_path(str(ROOT / "scripts/cloud_runtime_check.py"))


def test_explicit_image_avoids_historical_account_configuration(runtime, monkeypatch):
    def historical_reader():
        raise AssertionError("An explicit image must not read the historical account")

    monkeypatch.setitem(runtime["pod"].__globals__, "selected_image", historical_reader)
    result = runtime["deployment"]("writer", "new-check", "storage", storage="data", image=IMAGE)
    template = result["spec"]["template"]
    container = template["spec"]["containers"][0]
    assert container["image"] == IMAGE
    assert template["spec"]["automountServiceAccountToken"] is False
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert template["spec"]["volumes"] == [{"name": "data", "persistentVolumeClaim": {"claimName": "data"}}]


def test_default_image_still_uses_the_existing_account_reader(runtime, monkeypatch):
    reads = []

    def selected():
        reads.append(True)
        return IMAGE

    monkeypatch.setitem(runtime["pod"].__globals__, "selected_image", selected)
    result = runtime["pod"]("server", "existing-check", "server")
    assert reads == [True]
    assert result["spec"]["containers"][0]["image"] == IMAGE


@pytest.mark.parametrize(
    "image",
    ["example.invalid/probe:latest", IMAGE[:-1], IMAGE.replace("sha256:", "sha512:"), "bad ref"],
)
def test_mutable_or_invalid_probe_image_refuses_before_a_manifest_is_returned(runtime, image):
    with pytest.raises(ValueError, match="immutable probe image"):
        runtime["pod"]("client", "new-check", "approved", image=image)
