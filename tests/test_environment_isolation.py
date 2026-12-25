"""A second environment must not reach the first one's account, state, containers or database."""

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from platform_core import cloud_bootstrap, cloud_foundation, local_environment
from platform_core.workflow_config import local_docker_network


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("AWS_") or key in {"COMPOSE_PROJECT_NAME", "IDP_DOCKER_NETWORK"}:
            monkeypatch.delenv(key)
    # Registers the variable so that a selection made by the code under test is undone afterwards.
    monkeypatch.setenv("AWS_PROFILE", "placeholder")
    monkeypatch.delenv("AWS_PROFILE")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cloud_bootstrap, "ROOT", tmp_path)
    monkeypatch.setattr(cloud_bootstrap, "PRIVATE", tmp_path / ".local/cloud")
    (tmp_path / ".env").write_text("AWS_PROFILE=idp-new\nCOMPOSE_PROJECT_NAME=idp-new\n")
    return tmp_path


def test_the_named_profile_reaches_the_aws_command(checkout, monkeypatch):
    seen = []

    def run(args, **kwargs):
        seen.append(os.environ["AWS_PROFILE"])
        return subprocess.CompletedProcess(args, 0, "{}", "")

    monkeypatch.setattr(cloud_bootstrap.subprocess, "run", run)
    cloud_bootstrap.aws(["sts", "get-caller-identity"], name="identity")
    assert seen == ["idp-new"]


@pytest.mark.parametrize(
    "name", [*sorted(local_environment.INHERITED_CREDENTIALS), "AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_S3"]
)
def test_credentials_left_in_the_shell_stop_the_command(checkout, monkeypatch, name):
    monkeypatch.setenv(name, "left-over-value")
    monkeypatch.setattr(cloud_bootstrap.subprocess, "run", lambda *a, **k: pytest.fail("AWS was called"))
    with pytest.raises(RuntimeError, match="Unset " + name) as refused:
        cloud_bootstrap.aws(["sts", "get-caller-identity"], name="identity")
    assert "left-over-value" not in str(refused.value)


@pytest.mark.parametrize("line", ["", "AWS_PROFILE=\n", "AWS_PROFILE=default\n"])
def test_an_unnamed_profile_is_refused(checkout, line):
    (checkout / ".env").write_text(line)
    with pytest.raises(RuntimeError, match="own named profile"):
        local_environment.select_profile(checkout)


def test_a_different_profile_in_the_shell_is_refused(checkout, monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "idp-old")
    with pytest.raises(RuntimeError, match="different AWS profiles"):
        local_environment.select_profile(checkout)


@pytest.mark.parametrize("arn", ["arn:aws:iam::111122223333:root", "arn:aws:iam::444455556666:user/operator"])
def test_root_and_other_accounts_are_refused(checkout, monkeypatch, arn):
    current = {"Account": arn.split(":")[4], "Arn": arn}
    monkeypatch.setattr(cloud_bootstrap, "aws", lambda *a, **k: current)
    with pytest.raises(RuntimeError, match="non-root operator"):
        cloud_bootstrap.identity("111122223333")


def bootstrap_state(checkout, bucket):
    path = checkout / ".local/terraform/bootstrap.tfstate"
    path.parent.mkdir(parents=True)
    instances = [{"attributes": {"bucket": bucket}}]
    path.write_text(json.dumps({"resources": [{"mode": "managed", "instances": instances}]}))


def test_state_from_another_environment_is_refused(checkout):
    selected = {"state_bucket_name": "idp-state-newaccount01"}
    cloud_bootstrap.check_local_state(selected)
    bootstrap_state(checkout, "idp-state-oldaccount01")
    with pytest.raises(RuntimeError, match="another environment"):
        cloud_bootstrap.check_local_state(selected)


def test_own_state_is_accepted(checkout):
    bootstrap_state(checkout, "idp-state-newaccount01")
    cloud_bootstrap.check_local_state({"state_bucket_name": "idp-state-newaccount01"})


@pytest.mark.parametrize(
    "change",
    [{}, {"account_id": "444455556666"}, {"report_sha256": "0" * 64}],
    ids=["own", "account", "report"],
)
def test_prerequisites_count_only_for_the_account_they_were_read_from(checkout, monkeypatch, change):
    report = json.dumps({"observed_at": datetime.now(UTC).isoformat(), "success": True}).encode()
    public = checkout / "evidence/aws-foundations/preflight.json"
    public.parent.mkdir(parents=True)
    public.write_bytes(report)
    receipt = {"account_id": "111122223333", "report_sha256": hashlib.sha256(report).hexdigest()} | change
    cloud_foundation.write_private(checkout / ".local/cloud/foundation-preflight.json", receipt)
    monkeypatch.setattr(cloud_foundation, "ROOT", checkout)
    monkeypatch.setattr(cloud_foundation, "PRIVATE", checkout / ".local/cloud")
    monkeypatch.setattr(cloud_foundation, "config", lambda: {"account_id": "111122223333"})
    monkeypatch.setattr(cloud_foundation, "identity", lambda account: {"Account": account})

    def reached_terraform(*args, **kwargs):
        raise LookupError("accepted")

    monkeypatch.setattr(cloud_foundation, "run", reached_terraform)
    with pytest.raises(LookupError if not change else RuntimeError, match="accepted|another account"):
        cloud_foundation.prepare()


def docker_reports(monkeypatch, *folders):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "".join(f"{folder}\n" for folder in folders), "")

    monkeypatch.setattr(local_environment.subprocess, "run", run)
    return calls


def test_containers_of_another_checkout_are_refused(checkout, monkeypatch):
    docker_reports(monkeypatch, checkout, "/another/checkout")
    with pytest.raises(RuntimeError, match="idp-new belongs to another checkout"):
        local_environment.require_own_project(checkout)


@pytest.mark.parametrize("started", [False, True])
def test_own_or_unused_project_is_accepted(checkout, monkeypatch, started):
    calls = docker_reports(monkeypatch, *([checkout] if started else []))
    assert local_environment.require_own_project(checkout) == "idp-new"
    assert "label=com.docker.compose.project=idp-new" in calls[0]


def test_worker_network_follows_the_selected_project(checkout):
    assert local_docker_network() == "idp-new_default"


def test_state_backups_survive_a_restart(checkout, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: checkout / "home")
    monkeypatch.setattr(cloud_bootstrap, "config", lambda: {"state_bucket_name": "idp-state-newaccount01"})
    bootstrap_state(checkout, "idp-state-newaccount01")
    saved = cloud_bootstrap.backup_state()
    assert saved.is_relative_to(checkout / "home") and not saved.is_relative_to("/private/tmp/idp")
    assert saved.stat().st_mode & 0o077 == 0 and saved.parent.parent.stat().st_mode & 0o077 == 0
