import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("aws_completion_check")
    monkeypatch.setattr(module, "free_port", lambda: 12345)
    return module


def test_existing_completion_report_blocks_all_external_actions(fixture, monkeypatch, tmp_path):
    report = tmp_path / "report.json"
    report.write_text("{}")
    monkeypatch.setattr(fixture, "REPORT", report)
    monkeypatch.setattr(
        fixture.publisher, "api", lambda *_a, **_k: pytest.fail("External action before preservation guard")
    )
    with pytest.raises(RuntimeError, match="preserve_original"):
        fixture.check()


def test_unpublished_source_blocks_registry_and_runtime_setup(fixture, monkeypatch):
    monkeypatch.setattr(fixture.publisher, "api", lambda _: {"object": {"sha": "a" * 40}})
    with pytest.raises(RuntimeError, match="published_main"):
        fixture.preflight("b" * 40)


def test_cli_flag_check_rejects_partial_name_match(fixture):
    with pytest.raises(RuntimeError, match="selected_flags"):
        fixture.require_cli_flags("--ui-disable-news-fetch\n--headless\n", ["--ui-disable"])


def test_cli_flag_check_accepts_exact_documented_flags(fixture):
    fixture.require_cli_flags(
        "  --headless Disable UI\n-f, --db-filename string\n-n, --namespace stringArray\n--ip string",
        ["--headless", "--db-filename", "--namespace", "--ip"],
    )


@pytest.mark.parametrize("conclusion", ["failure", "cancelled"])
def test_failed_source_verification_blocks_setup(fixture, monkeypatch, conclusion):
    def api(path):
        if path.startswith("git/"):
            return {"object": {"sha": "a" * 40}}
        return {
            "workflow_runs": [
                {
                    "head_sha": "a" * 40,
                    "head_branch": "main",
                    "path": ".github/workflows/verify.yml",
                    "conclusion": conclusion,
                }
            ]
        }

    monkeypatch.setattr(fixture.publisher, "api", api)
    with pytest.raises(RuntimeError, match="exact_source_verification"):
        fixture.preflight("a" * 40)


def test_incomplete_original_publisher_blocks_new_completion(fixture, monkeypatch, tmp_path):
    journal = tmp_path / "fixture.json"
    journal.write_text('{"completed":false}')
    monkeypatch.setattr(fixture, "REPORT", tmp_path / "absent.json")
    monkeypatch.setattr(fixture.publisher, "JOURNAL", journal)
    monkeypatch.setattr(
        fixture.publisher, "api", lambda *_a, **_k: pytest.fail("Original writer must be reconciled")
    )
    with pytest.raises(RuntimeError, match="original_publisher"):
        fixture.check()


def test_incomplete_workflow_blocks_runtime_cleanup(fixture, monkeypatch, tmp_path):
    session = fixture.CompletionSession(
        None,
        {
            "directory": str(tmp_path),
            "service_id": "service",
            "operation_id": "operation",
            "fixture": "example",
            "completion_runtime": {},
        },
    )
    monkeypatch.setattr(session, "docker", lambda *_: pytest.fail("Original runtime must remain"))
    with pytest.raises(RuntimeError, match="original_completion"):
        session.cleanup()


def test_replaced_application_identity_blocks_cleanup(fixture, monkeypatch, tmp_path):
    runtime = {
        "result": {"success": True},
        "containers": [],
        "application_objects": [{"kind": "Role", "name": "owned", "uid": "original"}],
    }
    session = fixture.CompletionSession(
        None,
        {
            "directory": str(tmp_path),
            "service_id": "service",
            "operation_id": "operation",
            "fixture": "example",
            "completion_runtime": runtime,
        },
    )
    monkeypatch.setattr(
        fixture,
        "get",
        lambda *_: {"metadata": {"uid": "replacement", "labels": {"idp.local/observer-fixture": "example"}}},
    )
    monkeypatch.setattr(fixture, "kube", lambda *_a, **_k: pytest.fail("Cannot delete replacement"))
    with pytest.raises(RuntimeError, match="identity_changed"):
        session.cleanup()


def test_stale_or_completed_operation_cannot_select_endpoint(fixture, monkeypatch, tmp_path):
    session = fixture.CompletionSession(
        None,
        {
            "directory": str(tmp_path),
            "service_id": "service",
            "operation_id": "operation",
            "fixture": "example",
        },
    )
    monkeypatch.setattr(session, "state", lambda: {"state": "succeeded", "observed_health": "healthy"})
    with pytest.raises(RuntimeError, match="waiting_original"):
        session.complete({}, "http://unused.invalid")


def test_durable_application_callback_runs_after_operator_transaction(fixture, monkeypatch, tmp_path):
    delivery = importlib.import_module("aws_delivery_fixture")
    (tmp_path / "context.json").write_text(json.dumps({"account_id": "123456789012"}))
    active = []
    observed = []

    class Connection:
        def __enter__(self):
            active.append(True)
            return self

        def __exit__(self, *_):
            active.pop()

        def execute(self, *_):
            return SimpleNamespace(fetchone=lambda: (1, "present", "running"))

    class Pool:
        def __init__(self, *_a, **_k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    snapshot = {
        "generation": 1,
        "image_digest": "sha256:" + "b" * 64,
        "publication": {"candidate_commit": "a" * 40},
    }
    monkeypatch.setattr(delivery, "ConnectionPool", Pool)
    monkeypatch.setattr(delivery, "DeliveryCatalog", lambda _: SimpleNamespace(snapshot=lambda _: snapshot))
    monkeypatch.setattr(delivery, "PRIVATE", tmp_path)
    monkeypatch.setattr(delivery, "application", lambda *_: {})
    monkeypatch.setattr(delivery.psycopg, "connect", lambda *_: Connection())
    monkeypatch.setattr(delivery, "ensure_owned", lambda _: None)
    monkeypatch.setattr(delivery, "apply", lambda _: pytest.fail("Durable callback replaces raw apply"))
    monkeypatch.setattr(
        delivery, "wait_ready", lambda *_: (_ for _ in ()).throw(StopIteration("after-submission"))
    )

    def callback(*_):
        assert not active
        observed.append(True)

    with pytest.raises(StopIteration):
        delivery.run_check(
            SimpleNamespace(conninfo=lambda _: "unused"),
            {"service_id": "service", "operation_id": "operation", "directory": str(tmp_path)},
            tmp_path / "journal.json",
            submit_application=callback,
        )
    assert observed == [True]
