import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_foundation_plan import backend, record, selected

from platform_core import cloud_foundation as foundation


def test_competing_operator_does_not_enter_running_operation(tmp_path, monkeypatch):
    monkeypatch.setattr(foundation, "PRIVATE", tmp_path)
    monkeypatch.setattr(foundation, "PATIENCE", 0)
    with foundation.operation_lock():
        with pytest.raises(RuntimeError, match="Another foundation operation"):
            with foundation.operation_lock():
                pytest.fail("A second operator entered the protected operation.")
    with foundation.operation_lock():
        pass


def test_the_next_operator_waits_until_the_running_operation_is_finished(tmp_path, monkeypatch, capsys):
    """An app that somebody asked for while a database was created stopped here, and nobody could go on."""
    monkeypatch.setattr(foundation, "PRIVATE", tmp_path)
    first, waited = foundation.operation_lock(), []
    first.__enter__()

    def pause(seconds):
        waited.append(seconds)
        if len(waited) == 3:
            first.__exit__(None, None, None)

    monkeypatch.setattr(foundation.time, "sleep", pause)
    with foundation.operation_lock():
        assert len(waited) == 3
    assert capsys.readouterr().err.count("Waiting until another operation is finished") == 1


def test_cli_injection_is_removed_from_apply_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(foundation, "PRIVATE", tmp_path)
    for key in ("TF_VAR_account_id", "TF_CLI_ARGS", "TF_CLI_ARGS_apply", "TF_LOG_PATH"):
        monkeypatch.setenv(key, "unreviewed")
    monkeypatch.setenv("TF_WORKSPACE", "another-service")
    env = foundation.terraform_environment()
    assert env["TF_WORKSPACE"] == "default"
    assert not any(key.startswith(("TF_VAR_", "TF_CLI_ARGS", "TF_LOG")) for key in env)


def test_initial_absent_state_is_not_called_a_verified_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(foundation, "aws", lambda *args, **kwargs: {})
    result = foundation.state_snapshot(backend(), tmp_path, "before")
    assert result["state_present"] is False
    assert result["backup_verified"] is False
    assert not (tmp_path / "before.tfstate").exists()


def test_partial_state_download_uses_the_exact_retained_version(tmp_path, monkeypatch):
    def aws(args, **kwargs):
        if args[1] == "list-object-versions":
            return {"Versions": [{"Key": backend()["key"], "IsLatest": True, "VersionId": "actual-version"}]}
        assert args[1] == "get-object"
        assert args[args.index("--version-id") + 1] == "actual-version"
        Path(args[-1]).write_text(
            json.dumps(
                {
                    "version": 4,
                    "serial": 3,
                    "resources": [
                        {"mode": "managed", "instances": [{}, {}]},
                        {"mode": "data", "instances": [{}]},
                    ],
                }
            )
        )
        return {}

    monkeypatch.setattr(foundation, "aws", aws)
    result = foundation.state_snapshot(backend(), tmp_path, "after")
    assert result["backup_verified"] is True
    assert result["state_serial"] == 3
    assert result["tracked_resource_count"] == 2
    assert (tmp_path / "after.tfstate").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "inventory",
    [
        {"IsTruncated": True},
        {"NextToken": "more"},
        {"Versions": [{"Key": backend()["key"], "IsLatest": True, "VersionId": "null"}]},
    ],
)
def test_incomplete_or_unversioned_state_is_rejected(tmp_path, monkeypatch, inventory):
    monkeypatch.setattr(foundation, "aws", lambda *args, **kwargs: inventory)
    with pytest.raises(RuntimeError):
        foundation.state_snapshot(backend(), tmp_path, "before")


@pytest.fixture
def prepared_apply(tmp_path, monkeypatch):
    private = tmp_path / ".local/cloud"
    private.mkdir(parents=True)
    (tmp_path / "evidence/aws-foundations").mkdir(parents=True)
    values = selected() | {"state_bucket_name": backend()["bucket"]}
    foundation.write_private(private / "foundation.tfvars.json", values)
    foundation.write_private(private / "foundation.s3.tfbackend.json", backend())
    (private / "foundation.tfplan").write_bytes(b"reviewed-plan")
    review = record() | {
        "planned_at": datetime.now(UTC).isoformat(),
        "source_commit": "reviewed-source",
        "plan_sha256": hashlib.sha256(b"reviewed-plan").hexdigest(),
        "private_inputs_sha256": hashlib.sha256(
            (private / "foundation.tfvars.json").read_bytes()
        ).hexdigest(),
        "backend_sha256": hashlib.sha256((private / "foundation.s3.tfbackend.json").read_bytes()).hexdigest(),
    }
    foundation.write_private(private / "foundation-plan-record.json", review)
    monkeypatch.setattr(foundation, "ROOT", tmp_path)
    monkeypatch.setattr(foundation, "PRIVATE", private)
    monkeypatch.setattr(foundation, "inputs", lambda: review["input_checksums"])
    monkeypatch.setattr(foundation, "committed", lambda snapshot: "reviewed-source")
    monkeypatch.setattr(
        foundation,
        "identity",
        lambda account: {
            "Account": account,
            "Arn": values["operator_principal_arn"],
            "UserId": "operator-id",
        },
    )
    monkeypatch.setattr(foundation, "current_public_cidr", lambda: "1.1.1.1/32")
    monkeypatch.setattr(foundation, "run", lambda *args, **kwargs: "")
    backup = tmp_path / "outside-checkout"
    backup.mkdir()
    monkeypatch.setattr(foundation.tempfile, "mkdtemp", lambda **kwargs: str(backup))
    return private, backup, review


def test_wrong_selected_checksum_never_starts_apply(prepared_apply, monkeypatch):
    monkeypatch.setattr(foundation, "execute_apply", lambda *args: pytest.fail("Unexpected apply"))
    with pytest.raises(ValueError, match="exact checksum"):
        foundation.apply("different-plan")


@pytest.mark.parametrize("failure", [1, TimeoutError("Private diagnostic")])
def test_failed_operation_preserves_partial_state_and_truthful_receipt(prepared_apply, monkeypatch, failure):
    private, backup, review = prepared_apply

    def execute(*args):
        if isinstance(failure, Exception):
            raise failure
        return failure

    def snapshot(backend, directory, label):
        foundation.write_private(directory / f"{label}.tfstate", {"serial": 4})
        return {
            "state_present": label == "after",
            "backup_verified": label == "after",
            "tracked_resource_count": 17 if label == "after" else 0,
        }

    monkeypatch.setattr(foundation, "execute_apply", execute)
    monkeypatch.setattr(foundation, "state_snapshot", snapshot)
    with pytest.raises(RuntimeError, match="did not finish successfully"):
        foundation.apply(review["plan_sha256"])
    receipt = json.loads((private / "foundation-apply-receipt.json").read_text())
    assert receipt["success"] is False and receipt["recovery_required"] is True
    assert receipt["after"]["tracked_resource_count"] == 17
    assert (backup / "after.tfstate").exists()
    published = json.loads((foundation.ROOT / "evidence/aws-foundations/foundation-apply.json").read_text())
    assert "backup_directory" not in published and "Private diagnostic" not in json.dumps(published)


def test_state_backup_failure_is_reported_even_after_zero_exit(prepared_apply, monkeypatch):
    private, _, review = prepared_apply
    monkeypatch.setattr(foundation, "execute_apply", lambda *args: 0)

    def snapshot(backend, directory, label):
        if label == "after":
            raise PermissionError("private state access")
        return {"state_present": False, "backup_verified": False, "tracked_resource_count": 0}

    monkeypatch.setattr(foundation, "state_snapshot", snapshot)
    with pytest.raises(RuntimeError):
        foundation.apply(review["plan_sha256"])
    receipt = json.loads((private / "foundation-apply-receipt.json").read_text())
    assert receipt["exit_code"] == 0 and receipt["success"] is False
    assert receipt["state_preservation_error_type"] == "PermissionError"


def test_observer_timeout_stops_the_original_process_group(prepared_apply, monkeypatch):
    private, backup, _ = prepared_apply
    signals = []

    class Process:
        pid = 12345
        returncode = None

        def wait(self, timeout=None):
            if not signals:
                raise subprocess.TimeoutExpired("private apply", timeout)
            self.returncode = -2
            return self.returncode

        def poll(self):
            return self.returncode

    monkeypatch.setattr(foundation.subprocess, "Popen", lambda *args, **kwargs: Process())
    monkeypatch.setattr(foundation.os, "killpg", lambda pid, sig: signals.append((pid, sig)))
    with pytest.raises(TimeoutError):
        foundation.execute_apply(backup / "reviewed.tfplan", {}, backup, timeout=0)
    assert signals == [(12345, foundation.signal.SIGINT)]
    assert json.loads((private / "foundation-process.json").read_text())["status"] == "stopped"
