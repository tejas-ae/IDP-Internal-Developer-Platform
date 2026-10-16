import asyncio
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


def test_integrator_server_name_passes_the_actual_worker_profile(fixture, monkeypatch, tmp_path):
    from platform_worker import cloud

    session = fixture.CompletionSession(
        None,
        {
            "directory": str(tmp_path),
            "service_id": "service",
            "operation_id": "operation",
            "fixture": "123456abcdef",
        },
    )
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    for key in ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CLOUD_TEMPORAL_ADDRESS", session.temporal + ":7233")
    monkeypatch.setattr(cloud.Settings, "load", lambda: SimpleNamespace(conninfo=lambda _: "unused"))

    class ProfileAccepted(Exception):
        pass

    class Pool:
        check_connection = None

        def __init__(self, *_a, **_k):
            raise ProfileAccepted()

    monkeypatch.setattr(cloud, "ConnectionPool", Pool)
    with pytest.raises(ProfileAccepted):
        asyncio.run(cloud.run())


@pytest.mark.parametrize("callback_fails", [False, True])
def test_runtime_cleanup_follows_repository_removal_and_precedes_catalog_drop(
    fixture, monkeypatch, tmp_path, callback_fails
):
    p = fixture.publisher
    sid, peer = "12345678-1234-1234-1234-123456789012", "22345678-1234-1234-1234-123456789012"
    journal = {
        "directory": str(tmp_path),
        "service_id": sid,
        "denied_service_id": peer,
        "database": "fixture",
        "runs": [],
        "secrets": {},
        "completed": False,
    }
    (tmp_path / "context.json").write_text('{"account_id":"123456789012"}')
    events = []
    removed = set()
    monkeypatch.setattr(p, "PRIVATE", tmp_path)
    monkeypatch.setattr(p, "api", lambda *_a, **_k: {"workflow_runs": []})
    monkeypatch.setattr(p, "write_private", lambda *_: None)

    def aws(args, **_):
        if args[1] == "describe-repositories":
            return {"repositories": [{"repositoryArn": "fixture"}]}
        if args[1] == "list-tags-for-resource":
            return {
                "tags": [
                    {"Key": k, "Value": v}
                    for k, v in {"Project": "idp", "ServiceId": sid, "ManagedBy": "terraform"}.items()
                ]
            }
        if args[1] == "describe-images":
            return {"imageDetails": []}
        pytest.fail("Unexpected external operation")

    def execute(profile, service, mode):
        assert mode == "delete"
        events.append(profile)
        if profile == "service":
            removed.add(service)
        return {"after_state": {"tracked_resource_count": 0, "backup_verified": True}}

    monkeypatch.setattr(p, "aws", aws)
    monkeypatch.setattr(p, "execute", execute)
    monkeypatch.setattr(p, "optional_aws", lambda *_a, **_k: None)
    monkeypatch.setattr(p.Settings, "load", lambda *_: SimpleNamespace(conninfo=lambda _: "unused"))

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def execute(self, *_):
            events.append("catalog")

    monkeypatch.setattr(p.psycopg, "connect", lambda *_a, **_k: Connection())

    class CallbackFailure(Exception):
        pass

    def callback():
        assert removed == {sid, peer}
        assert "publisher" not in events and "catalog" not in events and not journal["completed"]
        events.append("runtime")
        if callback_fails:
            raise CallbackFailure()

    if callback_fails:
        with pytest.raises(CallbackFailure):
            p.cleanup(journal, before_catalog_remove=callback)
        assert events == ["service", "service", "runtime"] and not journal["completed"]
    else:
        result = p.cleanup(journal, before_catalog_remove=callback)
        assert result["isolated_catalog_removed"] and journal["completed"]
        assert events == ["service", "service", "runtime", "publisher", "catalog"]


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
