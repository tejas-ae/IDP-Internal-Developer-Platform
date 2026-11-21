# ruff: noqa: F811
"""Offline operator boundary tests. All approvals and claims are temporary."""

import ast
import importlib.util
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_acknowledged_native import wired  # noqa: F401
from test_acknowledged_window import case  # noqa: F401
from test_binding_helper_window import controller as base_controller  # noqa: F401


@pytest.fixture
def entry():
    path = Path(__file__).with_name("frozen-account-entry.py")
    spec = importlib.util.spec_from_file_location("offline_frozen_entry", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def boundary(entry, wired, case, monkeypatch):
    """Borrow the real core adapter with simulated provider hooks and originals."""
    t = case
    adapter = wired["adapter"]
    adapter.write_review()
    monkeypatch.setattr(entry, "SCOPE", adapter.scope_sha256)
    monkeypatch.setattr(entry, "CONTROLLER", adapter.controller_sha256)
    bundle = object.__new__(entry.Bundle)
    bundle.project, bundle.runtime = t["ledger"], t["cap"].selection.root
    bundle.review_directory = adapter.review_directory
    bundle.claim_path = adapter.review_directory / "bounded-entry.json"
    bundle.approval_path = adapter.review_directory / "window-approval.json"
    bundle.pins = {}
    bundle.review = {"scope": deepcopy(adapter.scope)}
    events, faults = [], {}

    def current():
        events.append("current")

    def unconsumed():
        entry.require(not bundle.claim_path.exists(), "entry_consumed")

    def check(publication):
        events.append("source_publication")
        if faults.get("check"):
            raise ValueError("simulated_source_change")

    @contextmanager
    def opened(*args):
        events.append("account_intake")
        if faults.get("intake"):
            raise ValueError("simulated_account_mismatch")
        try:
            if faults.get("approval"):
                bundle.approval_path.write_text("{}")
            yield faults.get("adapter", adapter)
        finally:
            events.append("owners_closed")

    bundle.current, bundle.unconsumed, bundle.check = current, unconsumed, check
    monkeypatch.setattr(entry, "open_frame", opened)

    def approve():
        t["approve"](adapter)

    return SimpleNamespace(
        entry=entry,
        bundle=bundle,
        adapter=adapter,
        wired=wired,
        t=t,
        events=events,
        faults=faults,
        approve=approve,
        publication="3" * 40,
    )


def test_missing_approval_has_no_claim_account_intake_or_native_hook(boundary):
    b = boundary
    b.t["calls"].clear()
    with pytest.raises(FileNotFoundError):
        b.entry.execute(b.bundle, b.publication)
    assert not b.bundle.claim_path.exists()
    assert b.events == ["current"]
    assert not b.t["calls"] and not b.adapter.execution.exists()


@pytest.mark.parametrize("fault", ["scope", "controller", "commit", "extra", "false", "integer", "duplicate"])
def test_foreign_or_ambiguous_approval_never_opens_intake(boundary, fault):
    b = boundary
    b.approve()
    row = json.loads(b.bundle.approval_path.read_bytes())
    changes = {
        "scope": ("scope_sha256", "f" * 64),
        "controller": ("controller_sha256", "f" * 64),
        "commit": ("published_scope_commit", "f" * 40),
        "extra": ("extra", True),
        "false": ("explicit_owner_approval", False),
        "integer": ("explicit_owner_approval", 1),
    }
    if fault == "duplicate":
        raw = json.dumps(row)[:-1] + ', "explicit_owner_approval": true}'
    else:
        key, value = changes[fault]
        row[key] = value
        raw = json.dumps(row)
    b.bundle.approval_path.write_text(raw)
    with pytest.raises(ValueError):
        b.entry.execute(b.bundle, b.publication)
    assert b.events == ["current"] and not b.bundle.claim_path.exists()
    assert not b.adapter.execution.exists()


@pytest.mark.parametrize("fault", ["check", "intake", "approval", "adapter"])
def test_failed_entry_is_consumed_across_new_entry_objects(boundary, fault):
    b = boundary
    b.approve()
    b.faults[fault] = (
        True
        if fault != "adapter"
        else SimpleNamespace(
            scope={},
            scope_sha256="f" * 64,
            controller_sha256=b.entry.CONTROLLER,
            review_directory=b.bundle.review_directory,
        )
    )
    with pytest.raises(ValueError):
        b.entry.execute(b.bundle, b.publication)
    assert json.loads(b.bundle.claim_path.read_bytes())["state"] == "stopped_requires_review"
    assert not b.adapter.execution.exists()
    old = list(b.events)
    # A fresh module and reconstructed Bundle cannot make the same claim again.
    other = deepcopy(b.bundle)
    other.current = lambda: None
    other.unconsumed = lambda: b.entry.require(not other.claim_path.exists(), "entry_consumed")
    with pytest.raises(ValueError, match="entry_consumed"):
        b.entry.execute(other, b.publication)
    assert b.events == old


def test_real_adapter_runs_once_and_does_not_claim_native_proof(boundary):
    b = boundary
    b.approve()
    result = b.entry.execute(b.bundle, b.publication)
    assert result["state"] == "completed" and result["native_writer_proof_claimed"] is False
    assert (b.adapter.review_directory / "launch-entry.json").exists()
    assert (b.adapter.execution / "window-execution.json").exists()
    assert b.events.count("account_intake") == b.events.count("owners_closed") == 1
    assert json.loads(b.bundle.claim_path.read_bytes())["native_writer_proof_claimed"] is False
    original_calls = list(b.wired["calls"])
    with pytest.raises(ValueError, match="entry_consumed"):
        b.entry.execute(b.bundle, b.publication)
    assert b.wired["calls"] == original_calls


@pytest.mark.parametrize("fault", ["replacement", "cache_unknown", "result"])
def test_real_core_failure_preserves_claims_and_closes_originals(boundary, fault):
    b = boundary
    b.approve()
    b.wired["faults"][fault] = True
    with pytest.raises(Exception):
        b.entry.execute(b.bundle, b.publication)
    assert json.loads(b.bundle.claim_path.read_bytes())["state"] == "stopped_requires_review"
    assert b.events[-1] == "owners_closed"
    assert (b.adapter.review_directory / "launch-entry.json").exists()
    assert b.adapter.execution.exists()
    with pytest.raises(ValueError, match="entry_consumed"):
        b.entry.execute(b.bundle, b.publication)


def test_exclusive_entry_cannot_overwrite_an_uncertain_existing_record(entry, tmp_path):
    path = tmp_path / "entry.json"
    path.write_bytes(b"retained uncertain record")
    with pytest.raises(FileExistsError):
        entry.exclusive_record(path, {"state": "entered"})
    assert path.read_bytes() == b"retained uncertain record"


def test_failed_record_replacement_preserves_the_original_claim(entry, tmp_path):
    path = tmp_path / "entry.json"
    entry.exclusive_record(path, {"state": "entered"})
    entry.exclusive_record(path.with_name(path.name + ".next"), {"state": "uncertain"})
    with pytest.raises(FileExistsError):
        entry.save_record(path, {"state": "returned"})
    assert json.loads(path.read_bytes()) == {"state": "entered"}


@pytest.mark.parametrize(
    "fault", ["symlink", "hardlink", "public", "replace", "edit", "directory", "outside"]
)
def test_private_input_reader_rejects_changed_or_unsafe_inputs(entry, tmp_path, fault):
    root = tmp_path / "project"
    root.mkdir()
    path = root / "private.json"
    path.write_text('{"original":true}')
    path.chmod(0o600)
    bundle = object.__new__(entry.Bundle)
    bundle.project, bundle.runtime, bundle.pins = root, root / "runtime", {}
    bundle.private_raw(path)
    if fault == "symlink":
        path.rename(root / "original.json")
        path.symlink_to(root / "original.json")
    elif fault == "hardlink":
        os.link(path, root / "copy.json")
    elif fault == "public":
        path.chmod(0o644)
    elif fault == "replace":
        replacement = root / "replacement"
        replacement.write_bytes(path.read_bytes())
        replacement.chmod(0o600)
        replacement.replace(path)
    elif fault == "edit":
        path.write_text('{"different":true}')
    elif fault == "directory":
        path.unlink()
        path.mkdir()
    else:
        path = tmp_path / "outside.json"
        path.write_text("{}")
        path.chmod(0o600)
    with pytest.raises((ValueError, OSError)):
        bundle.private_raw(path)


@pytest.mark.parametrize(
    "variable",
    ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "SSLKEYLOGFILE", "AWS_DATA_PATH"],
)
def test_ambient_instrumentation_is_refused_before_loading_the_frame(entry, monkeypatch, variable):
    monkeypatch.setenv(variable, "test-only")
    with pytest.raises(ValueError, match="ambient_credentials_or_instrumentation"):
        entry.open_frame(None, "3" * 40)


def test_importing_entry_uses_only_standard_library_and_no_native_or_account_modules(entry):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import importlib.util,sys; "
            f"s=importlib.util.spec_from_file_location('entry',{str(entry.HERE)!r}); "
            "m=importlib.util.module_from_spec(s);s.loader.exec_module(m); "
            "assert not any(n.startswith(('platform_core','boto','psycopg','httpx')) for n in sys.modules)",
        ],
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr.decode()


def test_check_cli_does_not_create_approval_claim_or_open_frame(entry, monkeypatch, tmp_path, capsys):
    calls = []
    fake = SimpleNamespace(
        check=lambda p: calls.append("check"), unconsumed=lambda: calls.append("unconsumed")
    )
    monkeypatch.setattr(entry, "Bundle", lambda root: fake)
    monkeypatch.setattr(entry, "open_frame", lambda *a: pytest.fail("account import in check mode"))
    monkeypatch.setattr(entry, "exclusive_record", lambda *a: pytest.fail("claim in check mode"))
    assert entry.main(["check", "--project", str(tmp_path), "--publication", "3" * 40]) == 0
    assert calls == ["check", "unconsumed"]
    result = json.loads(capsys.readouterr().out)
    assert result["native_calls"] == 0 and result["approval_granted"] is False


def test_frame_contains_no_execution_proposal_regeneration_or_mutating_api_calls(entry):
    tree = ast.parse(entry.HERE.with_name("frozen-account-frame.py").read_text())
    forbidden = {
        "execute",
        "write_review",
        "mkdir",
        "write_text",
        "write_bytes",
        "unlink",
        "rmdir",
        "create_namespaced_pod",
        "create_namespaced_secret",
        "delete_namespaced_pod",
        "delete_namespaced_secret",
        "update_addon",
        "put_role_policy",
        "set_repository_policy",
        "uuid4",
    }
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    names = {getattr(n.func, "attr", getattr(n.func, "id", "")) for n in calls}
    assert not forbidden.intersection(names)
    assert "_call" in names and "call" not in names
    for node in calls:
        if isinstance(node.func, ast.Attribute) and node.func.attr == "_run":
            # GitHub metadata requests are explicitly GET; no dispatch hidden in reconstruction.
            assert '"GET"' in ast.unparse(node) or "'GET'" in ast.unparse(node)


def test_frame_uses_actual_verified_reader_and_constructor_signatures(entry):
    import inspect

    from platform_core.writer_acknowledged_native import WorkingAccountHooks
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
    from platform_core.writer_acknowledged_window import AcknowledgedExecutionAdapter
    from platform_core.writer_connections import OriginalAwsReads

    assert hasattr(OriginalAwsReads, "_call") and not hasattr(OriginalAwsReads, "call")
    inspect.signature(AcknowledgedPreparationSuccessor).bind(object(), object())
    inspect.signature(AcknowledgedExecutionAdapter).bind(
        object(), {}, object(), source_commit=entry.SOURCE, native_scope={}
    )
    inspect.signature(WorkingAccountHooks).bind(
        *(object() for _ in range(6)),
        cache_directory=Path("/test"),
        native_scope={},
        scope_document="docs/FINAL_WRITER_REVIEW.md",
    )


@pytest.fixture
def frozen_bundle(entry, tmp_path, monkeypatch):
    """A complete synthetic frozen bundle; no original account files are used."""
    project = tmp_path / "project"
    project.mkdir()
    runtime = tmp_path / "account-runtimes/idp-new/IDP-Internal-Developer-Platform"
    runtime.mkdir(parents=True)
    supplemental = tmp_path / "supplemental"
    supplemental.mkdir()
    original_here = entry.HERE
    for name in (original_here.name, "frozen-account-frame.py"):
        (supplemental / name).write_bytes(original_here.with_name(name).read_bytes())
    monkeypatch.setattr(entry, "HERE", supplemental / original_here.name)
    controller = b"test controller"
    monkeypatch.setattr(entry, "CONTROLLER", entry.sha(controller))
    plan = {"consumed_scope_sha256": "a" * 64, "parent_digests": {"claim": "b" * 64}}
    key = entry.sha(
        json.dumps(
            {"scope": plan["consumed_scope_sha256"], **plan["parent_digests"]},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    )
    ledger = project / ".local/accounts/idp-new"
    plan["paths"] = {"window_review": str(ledger / "writer-acknowledged-binding-windows" / key)}
    scope = {
        "recovery_plan_sha256": entry.sha(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()),
        "native": {"helper": {"canonical_child_directory": str(runtime / "future-child")}},
    }
    monkeypatch.setattr(
        entry, "SCOPE", entry.sha(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode())
    )
    review = dict(
        scope=scope, scope_sha256=entry.SCOPE, controller_sha256=entry.CONTROLLER, execution_authorized=False
    )
    directory = ledger / "writer-acknowledged-binding-reviews" / key / entry.SCOPE
    directory.mkdir(parents=True, mode=0o700)
    assembled = dict(
        scope=scope, scope_sha256=entry.SCOPE, controller_sha256=entry.CONTROLLER, recovery_plan=plan
    )
    code = project / ".local/verified-code"
    code.mkdir()
    inputs = {}
    for i in range(487):
        name = f"input-{i}.txt"
        (code / name).write_bytes(b"verified test source")
        inputs[name] = entry.sha(b"verified test source")
    receipt = dict(
        success=True,
        source_commit=entry.SOURCE,
        python_counts=dict(tests=5080, failures=0, errors=0, skipped=0),
        terraform_mock_passed=49,
        application_container_checks=6,
        holder_container_checks=22,
        source_input_count=487,
        source_archive_sha256=entry.sha(b"synthetic archive"),
    )
    values = dict(
        assembled=assembled,
        review=review,
        source_inputs=inputs,
        source_receipt=receipt,
        source_archive=b"synthetic archive",
        cache_review={"test": True},
    )
    files = {}
    for name, value in values.items():
        path = directory / ("window-review.json" if name == "review" else name + ".json")
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        path.write_bytes(raw)
        path.chmod(0o600)
        files[name] = dict(path=str(path.relative_to(project)), sha256=entry.sha(raw))
    spec = dict(
        schema=1,
        source=entry.SOURCE,
        scope_sha256=entry.SCOPE,
        controller_sha256=entry.CONTROLLER,
        base_review_commit="1" * 40,
        code_directory=".local/verified-code",
        runtime_directory="../account-runtimes/idp-new/IDP-Internal-Developer-Platform",
        scope_document="docs/FINAL_WRITER_REVIEW.md",
        private_files=files,
    )
    (supplemental / "frozen-entry.json").write_text(json.dumps(spec))
    bundle = entry.Bundle(project)
    faults, calls = {}, []

    def git(args):
        calls.append(args)
        if args == ["rev-parse", "refs/heads/main"]:
            return ("f" * 40 if faults.get("main") else entry.SOURCE).encode()
        if args[0] == "merge-base":
            entry.require(not faults.get("ancestry"), "wrong_review_ancestry")
            return b""
        relative = args[1].split(":", 1)[1]
        if relative == "src/platform_core/writer_acknowledged_window.py":
            return b"changed" if faults.get("controller") else controller
        if relative == spec["scope_document"]:
            return b"foreign scope" if faults.get("scope") else entry.SCOPE.encode()
        data = (supplemental / Path(relative).name).read_bytes()
        return data + b"changed" if faults.get("entry") else data

    bundle.git = git
    return SimpleNamespace(bundle=bundle, entry=entry, faults=faults, calls=calls, publication="2" * 40)


def test_complete_frozen_check_needs_no_approval_account_import_or_claim(frozen_bundle, monkeypatch):
    f = frozen_bundle
    monkeypatch.setattr(f.entry, "open_frame", lambda *a: pytest.fail("account opened by offline check"))
    f.bundle.check(f.publication)
    f.bundle.unconsumed()
    assert not f.bundle.approval_path.exists() and not f.bundle.claim_path.exists()
    assert len(f.bundle.inputs) == 487 and len(f.calls) == 7


@pytest.mark.parametrize("fault", ["main", "ancestry", "controller", "scope", "entry"])
def test_publication_mismatch_refuses_offline_check(frozen_bundle, fault):
    f = frozen_bundle
    f.faults[fault] = True
    with pytest.raises(ValueError):
        f.bundle.check(f.publication)
    assert not f.bundle.claim_path.exists()


@pytest.mark.parametrize("fault", ["source", "private", "spec", "frame", "memory", "path"])
def test_changed_frozen_selection_refuses_before_any_git_publication_read(frozen_bundle, fault):
    f, b = frozen_bundle, frozen_bundle.bundle
    if fault == "source":
        (b.code / "input-486.txt").write_text("changed source")
    elif fault == "private":
        b.path("assembled").write_text("{}")
    elif fault == "spec":
        f.entry.HERE.with_name("frozen-entry.json").write_text("{}")
    elif fault == "frame":
        f.entry.HERE.with_name("frozen-account-frame.py").write_text("changed frame")
    elif fault == "memory":
        b.review["scope"]["native"]["helper"]["canonical_child_directory"] += "-changed"
    else:
        b.claim_path = b.claim_path.with_name("another-entry.json")
    with pytest.raises(ValueError):
        b.check(f.publication)
    assert not f.calls and not b.claim_path.exists()


@pytest.mark.parametrize(
    "retained", ["outer", "core", "execution", "helper", "cache_approval", "cache_execution"]
)
def test_any_existing_progress_blocks_another_entry(frozen_bundle, retained):
    b = frozen_bundle.bundle
    paths = dict(
        outer=b.claim_path,
        core=b.review_directory / "launch-entry.json",
        execution=Path(b.plan["paths"]["window_review"]),
        helper=Path(b.review["scope"]["native"]["helper"]["canonical_child_directory"]),
        cache_approval=b.path("cache_review").parent / "approval.json",
        cache_execution=b.path("cache_review").parent / "execution.json",
    )
    path = paths[retained]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"retained partial state")
    with pytest.raises(ValueError, match="retained_entry_or_progress_exists"):
        b.unconsumed()


@pytest.mark.parametrize("publication", ["3" * 40, "main", "3" * 39, "3" * 40 + "/unexpected"])
def test_commit_lookup_uses_the_real_delivery_clients_explicit_get_route(entry, publication):
    from platform_core.writer_context import REPOSITORY
    from platform_core.writer_delivery import PrivateGithubDelivery

    spec = importlib.util.spec_from_file_location(
        "offline_frame_route", entry.HERE.with_name("frozen-account-frame.py")
    )
    frame = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frame)
    github = object.__new__(PrivateGithubDelivery)
    calls = []

    def send(args):
        calls.append(args)
        return json.dumps({"sha": publication, "tree": {"sha": "4" * 40}}).encode()

    github._run = send
    if publication != "3" * 40:
        with pytest.raises(ValueError, match="publication_commit"):
            frame.published_commit(github, publication)
        assert not calls
        return
    # Preserve the original stop: this is not an accepted bootstrap read route.
    with pytest.raises(Exception, match="publisher_delivery_fixed_read"):
        github.read("git/commits/" + publication)
    assert not calls
    assert frame.published_commit(github, publication)["sha"] == publication
    assert calls == [
        [
            "api",
            "--method",
            "GET",
            f"repos/{REPOSITORY}/git/commits/{publication}",
            "--hostname",
            "github.com",
        ]
    ]
