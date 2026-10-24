# ruff: noqa: F401, F811
"""Real retained files/locks and original components; all external services simulated."""

import json
import os
import subprocess
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from test_writer_attach import (
    acquisition_case,
    barriers_case,
    case,
    certificates,
    context_case,
    policy_case,
    publication_case,
)
from test_writer_attach import setup as attachment_case
from test_writer_auth import setup as auth_case
from test_writer_operator import Pool, present
from test_writer_probe_credentials import setup as base_issuer_case
from test_writer_remote import issuer_case
from test_writer_remote import setup as remote_case

from platform_core import writer_bootstrap as bootstrap
from platform_core import writer_operator as discovery
from platform_core.deletion_inventory import checksum
from platform_core.publication_closure import PublicationRunReader
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_context import GithubHoldingReader
from platform_core.writer_exchange import _canonical


@pytest.fixture
def setup(attachment_case, remote_case, tmp_path, monkeypatch):
    s = attachment_case
    a = s["acquisition"]
    b = a["s"]
    binding, snapshot = b["binding"], b["catalog"]
    root = tmp_path / "original-operator"
    private = root / ".local/cloud"
    preparation = private / "original-preparation"
    preparation.mkdir(parents=True, mode=0o700)
    expected = {
        "service_id": binding["service_id"],
        "previous_operation_id": snapshot["execution"]["previous_operation_id"],
        "provisioning_operation_id": snapshot["execution"]["provisioning_operation_id"],
        "database": "idp_fixture",
    }
    release = {
        "service_id": expected["service_id"],
        "denied_service_id": str(uuid4()),
        "operation_id": expected["previous_operation_id"],
        "create_operation_id": expected["provisioning_operation_id"],
        "create_verified": True,
        "release_verified": True,
        "generation": 2,
        "completed": False,
        "database": expected["database"],
    }
    values = {
        private / "aws-release-fixture.json": release,
        private / "aws-delete-preparation-recovery.json": {"directory": str(preparation)},
        preparation / "selection.json": {k: v for k, v in expected.items() if k != "database"}
        | {"authorizes_removal": False},
    }
    for path, value in values.items():
        path.write_text(json.dumps(value))
        path.chmod(0o600)
    selection = discovery.RetainedWriterSelection(root)
    previous = [
        {
            "id": expected[key],
            "service_id": binding["service_id"],
            "generation": gen,
            "kind": kind,
            "state": "succeeded",
            "result": {"status": "verified"},
        }
        for gen, kind, key in [
            (1, "create", "provisioning_operation_id"),
            (2, "release", "previous_operation_id"),
        ]
    ]
    value = {
        "database": expected["database"],
        "read_only": "on",
        "revision": discovery.CATALOG_REVISION,
        "observed_at": a["issuer"].now.isoformat(),
        "service": snapshot["service"],
        "operations": previous + [snapshot["operation"]],
        "executions": [snapshot["execution"]],
        "actions": [snapshot["action"]],
        "writer_observations": 0,
        "outbox": {
            "operation_id": binding["operation_id"],
            "workflow_type": "AwsServiceDeleteWorkflowV1",
            "dispatch_state": "ready",
            "workflow_namespace": binding["namespace"],
            "task_queue": snapshot["execution"]["task_queue"],
        },
        "git_writes": snapshot["git_writes"],
        "application_writes": snapshot["application_writes"],
    }
    pool = Pool(value)
    catalog = discovery.WriterOperatorCatalog(
        pool, expected, check_selection=selection.current, clock=a["issuer"].clock
    )

    class Guard:
        def __init__(self, original):
            assert original is pool

        def snapshot(self, current):
            assert current == binding
            return deepcopy(snapshot)

    monkeypatch.setattr(discovery, "DeleteGuardCatalog", Guard)
    assert catalog.inspect()["current_action_observed"]
    publisher = GithubHoldingReader(
        binding, s["publisher"].selected, s["gh"], catalog.guard, clock=a["issuer"].clock
    )
    runner = PodStdioHoldingReader(
        binding, s["runner"].selected, s["runner"].client, catalog.guard, clock=a["issuer"].clock
    )
    barriers = b["open"]()
    sources = bootstrap.WriterBootstrapSources(
        b["publisher"].selected,
        b["p_api"],
        b["runner"].selected,
        b["r_api"],
        b["runner"].state_reader,
        b["runner"].association_reader,
        publisher,
        runner,
        PublicationRunReader(s["gh"], barriers.publications.repository_id),
        barriers.jobs,
        barriers.deployment_selection,
        barriers.deployment_reader,
    )
    directory = private / "writer-actions" / checksum(binding)
    directory.mkdir(parents=True, mode=0o700)
    return {
        "source": sources,
        "directory": directory,
        "selection": selection,
        "catalog": catalog,
        "value": value,
        "b": b,
        "a": a,
        "s": s,
        "make": lambda **kw: bootstrap.OriginalWriterOperator(selection, catalog, sources, **kw),
    }


def contents(directory):
    return {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}


def test_all_original_components_share_one_guard_and_child_history(setup):
    s = setup
    with s["make"](create=True) as op:
        assert set(contents(s["directory"])) == bootstrap.JOURNALS | bootstrap.LOCKS
        assert op.publisher.guard == op.runner.guard == op.verifier.guard == op.guard
        assert (
            op.remote.coordinator is op.observations.coordinator is op.probes.coordinator is op.acquisitions
        )
        assert op.contexts is op.acquisitions.context_reader is op.verifier.contexts
        assert op.barriers.publisher is op.acquisitions.publisher is op.publisher
        assert op.barriers.runner is op.acquisitions.runner is op.runner
        assert op.acquisitions.held == {} and not op.remote.read()["requests"]
        for name in bootstrap.JOURNALS:
            assert json.loads((s["directory"] / name).read_bytes())["binding"] == s["b"]["binding"]
        assert not s["b"]["p_api"].writes and not s["b"]["r_api"].writes
        assert not s["a"]["issuer"].requests
    with pytest.raises(Rejected, match="not_open"):
        op.publisher.read()
    with pytest.raises(Rejected, match="already_used"):
        op.__enter__()


def test_reopening_retains_exact_files_and_does_not_issue_or_install(setup):
    with setup["make"](create=True):
        pass
    before = contents(setup["directory"])
    with setup["make"]() as op:
        assert op.remote.read()["requests"] == {} and op.acquisitions.held == {}
    assert contents(setup["directory"]) == before
    assert not setup["b"]["p_api"].writes and not setup["b"]["r_api"].writes
    assert not setup["a"]["issuer"].requests


def test_competing_operator_and_actual_process_lock_are_refused(setup):
    with setup["make"](create=True):
        with pytest.raises(Rejected, match="busy"):
            setup["make"]().__enter__()
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import fcntl,sys\nf=open(sys.argv[1],'r+b')\n"
                "try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)\n"
                "except BlockingIOError: sys.exit(23)\n",
                str(setup["directory"] / "operator.lock"),
            ],
            capture_output=True,
            timeout=5,
        )
        assert result.returncode == 23 and not result.stdout and not result.stderr
    with setup["make"]():
        pass


def test_no_original_action_refuses_before_file_creation(setup):
    present(setup)
    with pytest.raises(Rejected, match="original_action_required"):
        setup["make"](create=True).__enter__()
    assert not list(setup["directory"].iterdir())


@pytest.mark.parametrize("name", sorted(bootstrap.JOURNALS | bootstrap.LOCKS))
def test_missing_original_child_is_not_recreated(setup, name):
    with setup["make"](create=True):
        pass
    (setup["directory"] / name).unlink()
    before = contents(setup["directory"])
    with pytest.raises((Rejected, FileNotFoundError)):
        setup["make"]().__enter__()
    assert contents(setup["directory"]) == before


@pytest.mark.parametrize("fault", ["permission", "symlink", "hardlink", "binding", "duplicate", "extra"])
def test_unsafe_foreign_or_unknown_original_records_refuse(setup, tmp_path, fault):
    with setup["make"](create=True):
        pass
    path = setup["directory"] / "publisher-fence.json"
    if fault == "permission":
        path.chmod(0o644)
    elif fault == "symlink":
        other = tmp_path / "saved"
        path.rename(other)
        path.symlink_to(other)
    elif fault == "hardlink":
        os.link(path, tmp_path / "alias")
    elif fault == "binding":
        value = json.loads(path.read_bytes())
        value["binding"]["action_id"] = str(uuid4())
        path.write_text(json.dumps(value))
    elif fault == "duplicate":
        path.write_text('{"binding":{},"binding":{}}')
    else:
        (setup["directory"] / "saved-copy.json").write_text("{}")
    before = contents(setup["directory"])
    with pytest.raises(Rejected):
        setup["make"]().__enter__()
    assert contents(setup["directory"]) == before


def test_lost_initial_save_keeps_partial_history_and_releases_own_lock(setup, monkeypatch):
    real = bootstrap.durable_save

    def lost(path, value):
        real(path, value)
        raise TimeoutError("private-diagnostic")

    monkeypatch.setattr(bootstrap, "durable_save", lost)
    with pytest.raises(TimeoutError):
        setup["make"](create=True).__enter__()
    assert set(contents(setup["directory"])) == {"operator.lock", "publisher-fence.json"}
    monkeypatch.setattr(bootstrap, "durable_save", real)
    before = contents(setup["directory"])
    with pytest.raises(Rejected, match="incomplete_original_history"):
        setup["make"]().__enter__()
    with pytest.raises(Rejected, match="fresh_directory_required"):
        setup["make"](create=True).__enter__()
    assert contents(setup["directory"]) == before


def test_lost_policy_reply_reopens_dispatched_record_without_resending(setup):
    with setup["make"](create=True) as op:
        setup["b"]["p_api"].lost = True
        with pytest.raises(TimeoutError):
            op.publisher.install("identity")
    setup["b"]["p_api"].lost = False
    with setup["make"]() as reopened:
        assert reopened.publisher.journal["steps"]["identity"]["state"] == "dispatched"
        assert reopened.publisher.install("identity") is True
    assert setup["b"]["p_api"].writes == ["identity"]


@pytest.mark.parametrize("fault", ["source", "selector", "lock", "directory", "follow_directory", "action"])
def test_lifetime_changes_refuse_before_policy_write(setup, fault):
    s = setup
    with s["make"](create=True) as op:
        if fault == "source":
            s["source"].publisher_selected["role"]["id"] = "foreign"
        elif fault == "selector":
            p = s["selection"].root / ".local/cloud/aws-release-fixture.json"
            p.write_text(p.read_text() + " ")
        elif fault == "lock":
            p = s["directory"] / "operator.lock"
            p.rename(s["directory"] / "old-lock")
            p.write_bytes(b"")
            p.chmod(0o600)
        elif fault in {"directory", "follow_directory"}:
            s["directory"].rename(s["directory"].with_name("moved"))
            s["directory"].mkdir(mode=0o700)
            if fault == "follow_directory":
                op.directory = s["directory"].with_name("moved")
        else:
            s["value"]["writer_observations"] = 1
        with pytest.raises(Rejected):
            op.publisher.install("identity")
        assert not s["b"]["p_api"].writes and not s["b"]["r_api"].writes


@pytest.mark.parametrize("fault", ["wrong_catalog", "reader_guard", "reader_client", "runner_kind"])
def test_mismatched_trusted_components_refuse_without_files(setup, fault):
    s = setup
    if fault == "wrong_catalog":
        s["catalog"].expected["database"] = "idp_foreign"
    elif fault == "reader_guard":
        s["source"].publisher_holder.guard = lambda _: None
    else:
        changes = (
            {"publications": s["b"]["open"]().publications}
            if fault == "reader_client"
            else {"runner_holder": s["s"]["readers"]()[1]}
        )
        sources = replace(s["source"], **changes)
        s["make"] = lambda **kw: bootstrap.OriginalWriterOperator(s["selection"], s["catalog"], sources, **kw)
    with pytest.raises(Rejected):
        s["make"](create=True).__enter__()
    assert not list(s["directory"].iterdir())


def test_remote_acquisition_and_observation_use_assembled_original_journals(setup):
    s = setup
    remote = s["s"]
    with s["make"](create=True) as op:
        assert op.verifier.scope == remote["verifier"].scope
        remote["remote_acquisition"] = op.remote
        remote["driver"] = op.acquisitions
        receipt = op.remote.collect("publisher", "old", remote["exchange"])
        row = op.acquisitions._load()["slots"]["publisher:old"]
        holder = remote["holders"]["publisher"]
        original = holder.held["old"]
        executor = holder.executor("old", row)
        envelope = op.observations.prepare("publisher", "old")
        result = op.observations.dispatch(
            envelope, lambda raw: (remote["sign"]("publisher"), executor.execute(raw))
        )
        assert holder.held["old"] is executor.session is original
        assert (
            receipt["permission_denial_verified"] is result["session"]["permission_denial_verified"] is False
        )
        assert op.acquisitions.held == {}
        assert row["state"] == "observed"
    before = contents(s["directory"])
    with s["make"]() as reopened:
        assert reopened.acquisitions.held == {}
        with pytest.raises(Rejected, match="replay"):
            reopened.remote.collect("publisher", "old", remote["exchange"])
    assert contents(s["directory"]) == before
