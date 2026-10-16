import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture
def fixture(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("aws_release_check")
    monkeypatch.setattr(module, "JOURNAL", tmp_path / "fixture.json")
    monkeypatch.setattr(module, "CREATE_REPORT", tmp_path / "create.json")
    monkeypatch.setattr(module, "RELEASE_REPORT", tmp_path / "release.json")
    monkeypatch.setattr(module, "RECOVERY_REPORT", tmp_path / "recovery.json")
    monkeypatch.setattr(module, "IDENTITY_RECOVERY_REPORT", tmp_path / "identity-recovery.json")
    monkeypatch.setattr(module.publisher, "JOURNAL", tmp_path / "publisher.json")
    return module


@pytest.mark.parametrize("action", ["create", "release"])
def test_existing_lifecycle_report_blocks_before_external_actions(fixture, action):
    (fixture.CREATE_REPORT if action == "create" else fixture.RELEASE_REPORT).write_text("{}")
    with pytest.raises(RuntimeError, match="preserve_original"):
        fixture.guard(action)


def test_existing_retained_service_blocks_a_second_create(fixture):
    fixture.JOURNAL.write_text('{"completed":false}')
    with pytest.raises(RuntimeError, match="original_aws_service"):
        fixture.guard("create")


def test_incomplete_previous_publisher_blocks_new_service(fixture):
    fixture.publisher.JOURNAL.write_text('{"completed":false}')
    with pytest.raises(RuntimeError, match="original_publisher"):
        fixture.guard("create")


def test_release_requires_an_actual_create_journal(fixture):
    with pytest.raises(RuntimeError, match="actual_create"):
        fixture.guard("release")


@pytest.mark.parametrize(
    "change", [{"create_verified": False}, {"generation": 2}, {"release_attempted": True}]
)
def test_release_does_not_replace_an_uncertain_or_advanced_operation(fixture, change):
    fixture.JOURNAL.write_text(
        json.dumps({"create_verified": True, "generation": 1, "release_attempted": False, **change})
    )
    with pytest.raises(RuntimeError, match="original_release"):
        fixture.guard("release")


def test_release_requires_successful_create_evidence(fixture):
    fixture.JOURNAL.write_text('{"create_verified":true,"generation":1,"release_attempted":false}')
    fixture.CREATE_REPORT.write_text('{"success":false}')
    with pytest.raises(RuntimeError, match="actual_create"):
        fixture.guard("release")


@pytest.mark.parametrize("report_name", ["CREATE_REPORT", "RECOVERY_REPORT", "IDENTITY_RECOVERY_REPORT"])
def test_verified_retained_create_can_enter_release_preflight(fixture, report_name):
    fixture.JOURNAL.write_text('{"create_verified":true,"generation":1,"release_attempted":false}')
    getattr(fixture, report_name).write_text('{"success":true}')
    fixture.guard("release")


@pytest.mark.parametrize("generation", [None, 2])
def test_publication_dispatch_keeps_generation_and_original_journal(
    fixture, monkeypatch, tmp_path, generation
):
    p = fixture.publisher
    writes = []
    captured = []
    path = tmp_path / "selected-journal.json"
    journal = {"service_id": "service", "operation_id": "operation", "source_commit": "a" * 40, "runs": []}
    if generation is not None:
        journal["generation"] = generation
    monkeypatch.setattr(p, "write_private", lambda dest, value: writes.append(dest))
    monkeypatch.setattr(
        p, "gh", lambda args, body: captured.append(body) or "https://github.com/owner/repo/actions/runs/123"
    )
    monkeypatch.setattr(p, "wait_run", lambda run, source, branch: {"id": run})
    assert p.dispatch(journal, "main", "publish", journal_path=path) == {"id": 123}
    assert captured[0]["generation"] == str(generation or 1)
    assert writes == [path, path] and journal["runs"] == [123] and "dispatch_pending" not in journal


def test_worker_build_refuses_to_overwrite_existing_evidence(fixture, tmp_path):
    p = tmp_path / "worker.json"
    p.write_text("original")
    with pytest.raises(RuntimeError, match="preserve_existing"):
        fixture.cloud_worker_image.build(report_path=p)
    assert p.read_text() == "original"


def test_connection_guard_stops_preflight_before_image_and_database_setup(fixture, monkeypatch):
    monkeypatch.setattr(fixture, "inputs", lambda: {})
    monkeypatch.setattr(fixture, "committed", lambda _: "a" * 40)
    monkeypatch.setattr(fixture.creation, "preflight", lambda _: None)

    def refuse():
        raise RuntimeError("operator_connection_not_selected")

    monkeypatch.setattr(fixture, "check_policies", refuse)
    with pytest.raises(RuntimeError, match="operator_connection_not_selected"):
        fixture.preflight()


def test_connection_guard_stops_images_before_any_build(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "WORKER_REPORT", tmp_path / "absent.json")

    def refuse():
        raise RuntimeError("operator_connection_not_selected")

    monkeypatch.setattr(fixture, "check_policies", refuse)
    monkeypatch.setattr(
        fixture.cloud_worker_image, "build", lambda **_: pytest.fail("Build before connection guard")
    )
    with pytest.raises(RuntimeError, match="operator_connection_not_selected"):
        fixture.images()


def test_retained_session_reuses_original_temporal_port_and_profile(fixture, tmp_path):
    journal = {
        "fixture": "0123456789ab",
        "directory": str(tmp_path),
        "service_id": "service",
        "operation_id": "operation",
        "completion_runtime": {"port": 43210, "observer_profile": str(tmp_path / "observer.json")},
    }
    session = fixture.Session(None, journal)
    assert session.port == 43210 and session.profile == tmp_path / "observer.json"


def test_existing_recovery_report_blocks_another_attempt(fixture):
    fixture.RECOVERY_REPORT.write_text("{}")
    with pytest.raises(RuntimeError, match="preserve_original"):
        fixture.guard("resume-create")


def test_resume_requires_original_failed_request_files(fixture):
    with pytest.raises(RuntimeError, match="original_unbound_create"):
        fixture.guard("resume-create")


def test_resume_refuses_a_dispatched_publication_checkpoint(fixture):
    fixture.JOURNAL.write_text('{"generation":1,"create_verified":false,"runs":[123]}')
    fixture.CREATE_REPORT.write_text('{"success":false}')
    with pytest.raises(RuntimeError, match="original_create_checkpoint"):
        fixture.guard("resume-create")


def test_failed_unbound_create_can_enter_recovery_preflight(fixture):
    fixture.JOURNAL.write_text('{"generation":1,"create_verified":false,"runs":[],"secrets":{}}')
    fixture.CREATE_REPORT.write_text('{"success":false}')
    fixture.guard("resume-create")
