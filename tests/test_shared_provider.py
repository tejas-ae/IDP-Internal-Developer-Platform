"""Every run of Terraform has a folder of its own, and all of them link to one copy of the provider."""

import stat
import sys
from pathlib import Path

import pytest

from platform_core import cloud_foundation, operator_terraform

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import terraform_job_check  # noqa: E402


@pytest.fixture
def private(tmp_path, monkeypatch):
    for module in (cloud_foundation, operator_terraform, terraform_job_check):
        monkeypatch.setattr(module, "PRIVATE", tmp_path)
    monkeypatch.setenv("TF_PLUGIN_CACHE_DIR", "/chosen/by/somebody/else")
    return tmp_path


def environments(private):
    first, second = private / "operator/service/first", private / "operator/service/second"
    return [
        cloud_foundation.terraform_environment(),
        operator_terraform.environment(first),
        operator_terraform.environment(second),
        terraform_job_check.environment(private / "requests/first"),
    ]


def test_all_runs_link_to_the_same_private_copy(private):
    shared = private / "providers"
    assert {env["TF_PLUGIN_CACHE_DIR"] for env in environments(private)} == {str(shared)}
    assert stat.S_IMODE(shared.stat().st_mode) == 0o700


def test_every_run_keeps_a_folder_of_its_own(private):
    folders = [env["TF_DATA_DIR"] for env in environments(private)]
    assert len(set(folders)) == len(folders)
    assert not any(folder.startswith(str(private / "providers")) for folder in folders)
