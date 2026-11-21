import json
from pathlib import Path

import pytest

from platform_core.runner_contract import Rejected
from platform_core.writer_context import REPOSITORY_ID, WORKFLOW
from platform_core.writer_recovery_driver import main, prepare_recovery

pytest_plugins = ("test_stopped_preparation_review",)


def rehearsal_for(case):
    return {
        "kind": "offline-rehearsal",
        "namespace": case["namespace"],
        "service_account": case["service_account"],
        "pod": case["values"]["pod"],
        "configuration": {
            "http_status": 404,
            "namespace": "original",
            "body": {
                "apiVersion": "v1",
                "kind": "Status",
                "reason": "NotFound",
                "code": 404,
                "details": {"name": "holder-profile", "kind": "secrets"},
            },
        },
        "run": {
            "id": 123,
            "workflow_id": 321,
            "run_attempt": 1,
            "head_sha": "1" * 40,
            "head_branch": "main",
            "event": "workflow_dispatch",
            "path": WORKFLOW,
            "repository": {"id": REPOSITORY_ID},
            "status": "completed",
            "conclusion": "failure",
        },
        "job": {
            "id": 456,
            "run_id": 123,
            "head_sha": "1" * 40,
            "status": "completed",
            "conclusion": "failure",
        },
        "cache": {
            "addon_status": "ACTIVE",
            "configuration": {},
            "generation": 27,
            "observed_generation": 27,
            "ready": True,
        },
    }


def test_offline_rehearsal_retains_claim_and_leaves_prospective_paths_absent(stopped):
    review = stopped["freeze"]()
    before = {name: path.read_bytes() for name, path in stopped["paths"].items()}
    check = prepare_recovery(review.path, review.digest)
    result = prepare_recovery(review.path, review.digest, rehearsal=rehearsal_for(stopped))
    assert not check["rehearsal_passed"] and result["rehearsal_passed"]
    assert check["plan_sha256"] == result["plan_sha256"]
    assert result["recovery_paths_absent"] and result["retained_configuration_claim_consumed"]
    assert result["fresh_account_observation"] is result["execution_authorized"] is False
    assert {name: path.read_bytes() for name, path in stopped["paths"].items()} == before
    with review as held:
        assert not any(Path(path).exists() for path in held.plan()["paths"].values())


@pytest.mark.parametrize(
    ("component", "path", "replacement", "reason"),
    [
        ("pod", ("metadata", "uid"), "replacement", "object_incarnation"),
        ("pod", ("spec", "nodeName"), "replacement", "retained_object_changed"),
        ("pod", ("status", "phase"), "Running", "scheduled_pending"),
        ("namespace", ("metadata", "uid"), "replacement", "object_incarnation"),
        ("service_account", ("metadata", "uid"), "replacement", "object_incarnation"),
        ("configuration", ("http_status",), 200, "absence_not_proven"),
        ("configuration", ("http_status",), 403, "absence_not_proven"),
        ("configuration", ("body", "details", "name"), "other-secret", "absence_not_proven"),
        ("configuration", ("namespace",), "elsewhere", "absence_not_proven"),
        ("run", ("status",), "in_progress", "holding_job_changed"),
        ("run", ("head_sha",), "2" * 40, "holding_job_changed"),
        ("run", ("workflow_id",), 322, "holding_job_changed"),
        ("run", ("run_attempt",), True, "holding_job_changed"),
        ("run", ("repository", "id"), 0, "holding_job_changed"),
        ("job", ("run_id",), 124, "holding_job_changed"),
        ("job", ("conclusion",), "success", "holding_job_changed"),
        ("cache", ("configuration",), {"disabled": True}, "cache_not_restored"),
        ("cache", ("generation",), 28, "cache_not_restored"),
        ("cache", ("ready",), False, "cache_not_restored"),
    ],
)
def test_rehearsal_refuses_drift(stopped, component, path, replacement, reason):
    review = stopped["freeze"]()
    inputs = rehearsal_for(stopped)
    target = inputs[component]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = replacement
    with pytest.raises(Rejected, match=reason):
        prepare_recovery(review.path, review.digest, rehearsal=inputs)


def test_driver_refuses_changed_manifest_and_occupied_plan(stopped):
    review = stopped["freeze"]()
    with pytest.raises(Rejected, match="manifest_hash"):
        prepare_recovery(review.path, "0" * 64)
    with review:
        path = Path(review.plan()["paths"]["configuration"])
    path.mkdir(parents=True)
    with pytest.raises(Rejected, match="already_started"):
        prepare_recovery(review.path, review.digest)


def test_cli_only_emits_offline_receipt_and_keeps_private_data_out_of_errors(stopped, capsys, tmp_path):
    review = stopped["freeze"]()
    fixture = tmp_path / "observations.json"
    fixture.write_text(json.dumps(rehearsal_for(stopped)))
    fixture.chmod(0o600)
    args = ["--manifest", str(review.path), "--manifest-sha256", review.digest, "--rehearsal", str(fixture)]
    assert main(args) == 0
    result = capsys.readouterr()
    assert json.loads(result.out)["rehearsal_passed"] is True
    assert str(tmp_path) not in result.out and "holder-profile" not in result.out
    fixture.write_text('{"kind": "private-value", "kind": "offline-rehearsal"}')
    assert main(args) == 1
    result = capsys.readouterr()
    assert not result.out and "private-value" not in result.err
    with pytest.raises(SystemExit) as refused:
        main([*args, "--execute"])
    assert refused.value.code == 2
