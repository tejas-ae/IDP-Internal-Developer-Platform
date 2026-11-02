"""Isolated controller effects: actual API signatures, simulated SQL/Docker/Temporal."""

import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, create_autospec

import pytest


@pytest.fixture
def window(tmp_path, monkeypatch):
    folder = Path(__file__).parent
    monkeypatch.syspath_prepend(str(folder))
    monkeypatch.syspath_prepend(str(folder.parents[2] / "scripts"))
    monkeypatch.setenv("IDP_LOCAL_WRITER_PROPOSAL", str(tmp_path))
    spec = importlib.util.spec_from_file_location("new_local_window", folder / "local-window.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    effects = []
    sid, op = "a" * 32, "b" * 32
    profile = {
        "plan_sha256": "c" * 64,
        "temporal_address": "127.0.0.1:7233",
        "namespace": "test",
        "queue": "delete-" + sid,
        "worker_command": ["docker", "run", "scoped-worker"],
        "worker_image": "sha256:" + "d" * 64,
    }
    proposal = {
        "service": {"issuer": "test", "subject": "writer"},
        "request_key": "one-use",
        "plan": {"kind": "aws"},
    }
    selection = NS(expected={"service_id": sid}, current=lambda: None)
    settings = NS(database="test_catalog", conninfo=lambda role: role)
    prior = {"workflow_id": "original", "workflow_run_id": "original-run", "id": "release"}
    server = {"State": {"Running": True}}
    monkeypatch.setattr(module, "preflight", lambda: (proposal, profile, selection, settings, prior, server))
    description = NS(
        run_id="original-run",
        status=module.WorkflowExecutionStatus.COMPLETED,
        workflow_type="AwsServiceReleaseWorkflowV1",
        memo=AsyncMock(
            return_value={
                "operation_id": "release",
                "generation": 2,
                "catalog": settings.database,
                "protocol": module.execution_protocol("AwsServiceReleaseWorkflowV1"),
            }
        ),
    )
    client = NS(get_workflow_handle=lambda *a, **kw: NS(describe=AsyncMock(return_value=description)))
    monkeypatch.setattr(module.Client, "connect", AsyncMock(return_value=client))

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, args=None):
            if "accept_service_change" in query:
                effects.append("accept")
                assert args == ("test", "writer", sid, "one-use", "delete", 2, None)
                self.row = {
                    "value": {
                        "generation": 3,
                        "kind": "delete",
                        "service_id": sid,
                        "dispatch_state": "held",
                        "replayed": False,
                        "operation_id": op,
                    }
                }
            elif "activate_deletion" in query:
                effects.append("activate")
                assert args == (op, json.dumps(proposal["plan"]))
                self.row = {
                    "value": {
                        "plan_sha256": profile["plan_sha256"],
                        "workflow_namespace": "test",
                        "task_queue": profile["queue"],
                    }
                }
            elif "reserve_delete_step" in query:
                effects.append("reserve")
                assert args == (op, "writers_fenced", profile["plan_sha256"])
                if state.get("reserve_error"):
                    raise RuntimeError("uncertain reservation")
                self.row = {"value": {"step": "writers_fenced", "ordinal": 1, "operation_id": op}}
            elif "claim_delivery" in query:
                effects.append("claim")
                self.row = ({"operation_id": op, "service_id": sid},)
            elif "alembic_version" in query:
                self.row = (module.CATALOG_REVISION,)
            else:
                raise AssertionError(query)
            return self

        def fetchone(self):
            return self.row

    monkeypatch.setattr(module.psycopg, "connect", lambda *a, **kw: Connection())

    class Pool:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def connection(self):
            return Connection()

    monkeypatch.setattr(module, "ConnectionPool", lambda *a, **kw: Pool())
    state = {}

    def run(args, **kw):
        effects.append("worker")
        assert args == profile["worker_command"]
        return NS(
            returncode=state.get("worker_exit", 0), stdout=state.get("worker_reply", ("e" * 64).encode())
        )

    monkeypatch.setattr(module.subprocess, "run", run)

    def docker(args):
        assert args == ["inspect", "e" * 64]
        return json.dumps(
            [
                {
                    "Image": profile["worker_image"],
                    "Config": {"Labels": {"idp.local/original-delete": profile["plan_sha256"]}},
                }
            ]
        ).encode()

    monkeypatch.setattr(module, "docker", docker)
    dispatcher = create_autospec(module.Dispatcher)

    async def deliver():
        effects.append("dispatch")
        catalog = dispatcher.call_args.args[0]
        assert catalog.claim("token", "test", profile["queue"], 15)["operation_id"] == op
        return True

    dispatcher.return_value.deliver_once.side_effect = deliver
    monkeypatch.setattr(module, "Dispatcher", dispatcher)

    class Reader:
        def __init__(self, *args, **kwargs):
            self.calls = 0

        def inspect(self):
            self.calls += 1
            if self.calls == 1:
                return {"status": "writer_action_required", "current_action_observed": False}
            return {
                "status": "current_action_observed",
                "current_action_observed": True,
                "service_generation": 3,
                "desired_state": "absent",
                "deletion_executions": 1,
                "reserved_actions": 1,
            }

    monkeypatch.setattr(module, "WriterOperatorCatalog", Reader)
    return NS(
        m=module,
        profile=profile,
        effects=effects,
        state=state,
        description=description,
        server=server,
        path=tmp_path,
    )


def test_complete_sequence_reserves_once_after_dispatch_and_stops_without_proof(window):
    w = window
    asyncio.run(w.m.execute(w.profile["plan_sha256"]))
    assert w.effects == ["accept", "activate", "worker", "dispatch", "claim", "reserve"]
    saved = json.loads((w.path / "activation-run.json").read_text())
    assert saved["stage"] == "waiting_at_original_writers_fenced_action"
    assert saved["cloud_changes"] == 0 and (w.path / "activation-claim.json").exists()
    with pytest.raises(FileExistsError):
        asyncio.run(w.m.execute(w.profile["plan_sha256"]))
    assert len(w.effects) == 6


def test_unapproved_plan_cannot_claim_or_dispatch(window):
    with pytest.raises(AssertionError):
        asyncio.run(window.m.execute("foreign"))
    assert not window.effects and not list(window.path.iterdir())


@pytest.mark.parametrize(
    "fault",
    ["server_stopped", "release_not_completed", "worker_failed", "worker_unknown", "reservation_uncertain"],
)
def test_failure_preserves_one_use_window_without_repeating_effects(window, fault):
    w = window
    if fault == "server_stopped":
        w.server["State"]["Running"] = False
    elif fault == "release_not_completed":
        w.description.status = w.m.WorkflowExecutionStatus.RUNNING
    elif fault == "worker_failed":
        w.state["worker_exit"] = 1
    elif fault == "worker_unknown":
        w.state["worker_reply"] = b"unknown"
    else:
        w.state["reserve_error"] = True
    with pytest.raises((AssertionError, RuntimeError)):
        asyncio.run(w.m.execute(w.profile["plan_sha256"]))
    effects = list(w.effects)
    saved = json.loads((w.path / "activation-run.json").read_text())
    assert saved["stage"] == "stopped_for_original_state_reconciliation"
    with pytest.raises(FileExistsError):
        asyncio.run(w.m.execute(w.profile["plan_sha256"]))
    assert w.effects == effects and w.effects.count("reserve") <= 1
    if fault in {"server_stopped", "release_not_completed"}:
        assert not w.effects
