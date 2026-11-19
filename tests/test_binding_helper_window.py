"""Offline review-driver checks; no native client or retained runtime is opened."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_unstarted_helper_window import Operations

from platform_core.runner_contract import Rejected


@pytest.fixture
def controller(tmp_path, monkeypatch):
    for key, name in [
        ("IDP_WRITER_LEDGER", "ledger"),
        ("IDP_RETAINED_RUNTIME", "runtime"),
        ("IDP_VERIFIED_CODE", "code"),
    ]:
        monkeypatch.setenv(key, str(tmp_path / name))
    source = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/binding-helper-window.py"
    )
    spec = importlib.util.spec_from_file_location("binding_helper_window", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.FOLDER.mkdir(parents=True, mode=0o700)
    module.CACHE.mkdir(parents=True, mode=0o700)
    return module


def arguments(m, fail=None, restore_fail=False):
    scope = {"bounds": deepcopy(m.BOUNDS)}
    approval = {
        "scope_sha256": m.checksum(scope),
        "controller_sha256": "c" * 64,
        "published_scope_commit": "d" * 40,
        "explicit_owner_approval": True,
    }
    return scope, approval, Operations(scope, fail, restore_fail)


def test_binding_window_consumes_one_claim_and_never_replays(controller):
    m = controller
    scope, approval, ops = arguments(m)
    assert m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)["state"] == "verified"
    assert ops.calls == [
        "current",
        "reuse_helper",
        "prepare_delivery",
        "apply_cache",
        "verify_writers",
        "restore",
    ]
    raw = (m.FOLDER / "window-execution.json").read_bytes()
    with pytest.raises(FileExistsError):
        m.execute_combined(m.FOLDER, scope, approval, Operations(scope), "c" * 64)
    assert (m.FOLDER / "window-execution.json").read_bytes() == raw


@pytest.mark.parametrize(
    "stage", ["current", "reuse_helper", "prepare_delivery", "apply_cache", "verify_writers"]
)
def test_binding_window_stops_each_failure_and_restores_only_through_owned_path(controller, stage):
    m = controller
    scope, approval, ops = arguments(m, fail=stage)
    with pytest.raises(RuntimeError, match="simulated-" + stage):
        m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)
    if stage == "current":
        assert not (m.FOLDER / "window-execution.json").exists()
        assert ops.calls == ["current"]
    else:
        record = json.loads((m.FOLDER / "window-execution.json").read_bytes())
        assert record["state"] == "stopped_requires_review" and record["stage"] == stage
        assert record["proofs_admitted"] == record["application_resource_deletions"] == 0
        assert record["shared_teardown"] is False and ops.calls[-1] == "restore"


@pytest.mark.parametrize(
    "field",
    [
        "credential_agent_updates",
        "workflow_dispatches",
        "holder_secrets",
        "credential_samples",
        "proof_admissions",
        "shared_teardown",
        "startup_seconds",
        "operator_handshake_seconds",
        "helper_pods",
    ],
)
def test_binding_window_refuses_changed_bounds_before_claim(controller, field):
    m = controller
    scope, approval, ops = arguments(m)
    scope["bounds"][field] = True if field == "shared_teardown" else scope["bounds"][field] + 1
    approval["scope_sha256"] = m.checksum(scope)
    ops.scope = deepcopy(scope)
    with pytest.raises(AssertionError):
        m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)
    assert not ops.calls and not (m.FOLDER / "window-execution.json").exists()


def test_binding_restore_failure_remains_unresolved(controller):
    m = controller
    scope, approval, ops = arguments(m, restore_fail=True)
    with pytest.raises(RuntimeError, match="simulated-restore"):
        m.execute_combined(m.FOLDER, scope, approval, ops, "c" * 64)
    assert (
        json.loads((m.FOLDER / "window-execution.json").read_bytes())["state"]
        == "cache_restoration_requires_review"
    )


def test_unapproved_run_stops_before_native_preparation(controller, monkeypatch):
    m = controller
    monkeypatch.setattr(sys, "argv", [str(m.HERE), "run"])
    monkeypatch.setattr(m, "original", lambda: pytest.fail("Unapproved run must not open native clients"))
    with pytest.raises((FileNotFoundError, Rejected)):
        m.main()
    assert not (m.FOLDER / "window-execution.json").exists()


def test_binding_release_delegates_to_separate_sender_without_touching_original_slot(controller, monkeypatch):
    m = controller
    operator, reservation, attachment, tls = object(), object(), object(), object()
    called = []
    live = {
        "stack": object(),
        "client": object(),
        "custody": object(),
        "preparation": object(),
        "resources": object(),
        "scope": {"secret_reservation_directory": "/tmp/reviewed-separate-reservation"},
        "tools": {"aws": Path("/tmp/aws"), "kubectl": Path("/tmp/kubectl")},
        "installed": {
            "aws_binary_sha256": "a" * 64,
            "kubectl_binary_sha256": "b" * 64,
            "attach_kubeconfig": "/tmp/kubeconfig",
            "kubeconfig_sha256": "c" * 64,
        },
    }
    sources, body = object(), object()

    def prepare(**kw):
        assert kw["configuration"] is body and kw["sources"] is sources
        assert kw["expected_reservation_directory"] == Path(live["scope"]["secret_reservation_directory"])
        assert kw["tls_context"] is tls and kw["preparation"] is live["preparation"]
        called.append(kw)
        kw["checkpoint"]("operator_assembled")
        kw["checkpoint"]("resources_bound_before_release")
        return SimpleNamespace(
            operator=operator, reservation=reservation, attachment=attachment, tls_context=tls
        )

    monkeypatch.setattr(m, "prepare_binding_holder", prepare)
    monkeypatch.setattr(m, "server_context", lambda: tls)
    monkeypatch.setattr(m, "startup_checkpoint", lambda live, name: called.append(name))
    assert m.prepare_and_release_holder(live, sources, body) is operator
    assert live["secret_reservation"] is reservation and live["prepared_attachment"] is attachment
    assert called[1:] == ["operator_assembled", "resources_bound_before_release", "secret_created"]


@pytest.mark.parametrize(
    "fault", [None, "existing_operator", "existing_delivery", "insecure_parent", "wrong_branch"]
)
def test_binding_directory_preparation_preserves_existing_leaves(controller, monkeypatch, fault):
    m = controller
    m.RUNTIME.mkdir(mode=0o700)
    (m.RUNTIME / ".local/cloud").mkdir(parents=True, mode=0o700)
    operator = m.RUNTIME / ".local/cloud/writer-binding-successors" / ("a" * 64)
    delivery = m.RUNTIME / ".local/cloud/writer-binding-deliveries" / ("b" * 64) / ("c" * 64)
    before = {"ordinary": True}
    branch = {"unissued_sha256": "d" * 64, "failed_branch_sha256": "c" * 64, "failed_run_id": 123}
    report = {"parents": [before], "branch_ancestry": branch, "directory": delivery}

    class Delivery:
        def inspect_parents(self):
            return deepcopy(report)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return None

    candidate = {"unchanged": True}
    monkeypatch.setattr(m, "retained_binding_inputs", lambda: candidate)
    monkeypatch.setattr(m, "make_delivery", lambda *a, **kw: Delivery())
    if fault in {"existing_operator", "existing_delivery"}:
        leaf = operator if fault == "existing_operator" else delivery
        leaf.mkdir(parents=True, mode=0o700)
        (leaf / "keep.txt").write_text("preserve")
    elif fault == "insecure_parent":
        delivery.parent.parent.mkdir(mode=0o755)
        delivery.parent.parent.chmod(0o755)
    elif fault == "wrong_branch":
        report["branch_ancestry"] = branch | {"failed_branch_sha256": "f" * 64}
    with ExitStack() as stack:
        live = {
            "scope": {
                "failed_deliveries": [before],
                "branch_ancestry": branch,
                "delivery_directory": str(delivery),
                "operator_child_directory": str(operator),
            },
            "binding_candidate": candidate,
            "creation": object(),
            "stack": stack,
            "preparation": SimpleNamespace(directory=operator, unprogressed=lambda: None),
        }
        ops = m.NativeOperations(live, "d" * 40)
        if fault:
            with pytest.raises(AssertionError):
                ops.prepare_delivery()
            assert "delivery" not in live
        else:
            ops.prepare_delivery()
            assert operator.is_dir() and delivery.is_dir() and not list(operator.iterdir())
            assert "delivery" in live
    if fault in {"existing_operator", "existing_delivery"}:
        assert (leaf / "keep.txt").read_text() == "preserve"


def test_optimized_interpreter_stops_before_environment_or_native_imports(controller):
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "TMPDIR"}}
    result = subprocess.run(
        [sys.executable, "-O", str(controller.HERE), "run"], env=env, capture_output=True, text=True
    )
    assert result.returncode != 0 and "binding_window_requires_assertion_checks" in result.stderr


def test_intake_file_hash_refuses_changed_metadata_before_reading_pins(controller, monkeypatch):
    m = controller
    folder = m.LEDGER / "binding-recovery-intake"
    folder.mkdir(mode=0o700)
    path = folder / "files.json"
    path.write_text('{"schema":1}')
    path.chmod(0o600)
    monkeypatch.setattr(m, "BINDING_INTAKE_FILE_SHA256", hashlib.sha256(b"different").hexdigest())
    with pytest.raises(AssertionError):
        m.retained_binding_inputs()


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "bytes",
        "replacement",
        "permissions",
        "symlink",
        "outside",
        "schema",
        "count",
        "native_change",
        "retry",
    ],
)
def test_complete_intake_checks_original_bytes_identity_scope_and_authority(controller, monkeypatch, fault):
    m = controller
    root = m.LEDGER / "binding-recovery-intake"
    root.mkdir(mode=0o700)
    records = root / "retained"
    records.mkdir(mode=0o700)
    pins = {}
    selected = None
    for number in range(116):
        path = records / str(number)
        path.write_bytes(b"original")
        path.chmod(0o600)
        i = path.lstat()
        pins[str(path)] = {
            "device": i.st_dev,
            "inode": i.st_ino,
            "size": i.st_size,
            "mode": i.st_mode & 0o777,
            "owner": i.st_uid,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        selected = path if number == 0 else selected
    value = {
        "schema": 1,
        "native_changes": 0,
        "retry_authorized": False,
        "teardown_authorized": False,
        "actual_successor_initialized": False,
        "actual_send_reserved": False,
        "retained_files": pins,
    }
    if fault == "bytes":
        selected.write_bytes(b"changed")
    elif fault == "replacement":
        other = root / "replacement"
        other.write_bytes(selected.read_bytes())
        other.chmod(0o600)
        other.replace(selected)
    elif fault == "permissions":
        selected.chmod(0o644)
    elif fault == "symlink":
        other = root / "target"
        other.write_bytes(selected.read_bytes())
        other.chmod(0o600)
        selected.unlink()
        selected.symlink_to(other)
    elif fault == "outside":
        other = m.LEDGER.parent / "outside"
        other.write_bytes(selected.read_bytes())
        other.chmod(0o600)
        i = other.lstat()
        pins.pop(str(selected))
        pins[str(other)] = {
            "device": i.st_dev,
            "inode": i.st_ino,
            "size": i.st_size,
            "mode": i.st_mode & 0o777,
            "owner": i.st_uid,
            "sha256": hashlib.sha256(other.read_bytes()).hexdigest(),
        }
    elif fault == "schema":
        value["schema"] = True
    elif fault == "count":
        pins.pop(str(selected))
    elif fault == "native_change":
        value["native_changes"] = 1
    elif fault == "retry":
        value["retry_authorized"] = True
    path = root / "files.json"
    path.write_text(json.dumps(value))
    path.chmod(0o600)
    monkeypatch.setattr(m, "BINDING_INTAKE_FILE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    if fault:
        with pytest.raises((AssertionError, Rejected)):
            m.retained_binding_inputs()
    else:
        before = {n: Path(n).read_bytes() for n in pins}
        assert m.retained_binding_inputs() == value
        assert {n: Path(n).read_bytes() for n in pins} == before


@pytest.mark.integration
def test_guard_connection_allows_row_locking_reads_without_changing_rows(controller, catalog_settings):
    with controller.catalog_guard_pool(catalog_settings) as pool:
        with pool.connection() as connection:
            with connection.transaction():
                before = connection.execute("SELECT count(*) FROM catalog.services").fetchone()[0]
                assert (
                    connection.execute("SELECT id FROM catalog.services WHERE false FOR UPDATE").fetchall()
                    == []
                )
                assert connection.execute("SELECT count(*) FROM catalog.services").fetchone()[0] == before


@pytest.mark.parametrize("case", [45, 60, 120, "extra_change"])
def test_verified_workflow_allowance_accepts_only_the_reviewed_timeout_change(controller, monkeypatch, case):
    m = controller
    path = ".github/workflows/verify.yml"
    old = b"jobs:\n  checks:\n    timeout-minutes: 20\n    steps: unchanged\n"
    minutes = 60 if case == "extra_change" else case
    current = old.replace(b"timeout-minutes: 20", f"timeout-minutes: {minutes}".encode())
    if case == "extra_change":
        current = current.replace(b"steps: unchanged", b"steps: other")

    def sha(raw):
        return hashlib.sha256(raw).hexdigest()

    image = {"source_commit": "a" * 40, "input_checksums": {path: sha(old)}}
    changed = {path: {"image": sha(old), "current": sha(current)}}
    monkeypatch.setattr(m, "committed", lambda source, name: old if source == "a" * 40 else current)
    monkeypatch.setattr(m, "_verify_retained_runtime_compatibility", lambda *args: {"runtime": "unchanged"})
    if case in {45, 60}:
        result = m.verify_retained_compatibility(image, changed, "b" * 40, "c" * 40)
        assert result["verification_workflow"]["verification_allowance_minutes"] == case
        assert result["verification_workflow"]["holder_runtime_changed"] is False
    else:
        with pytest.raises(AssertionError):
            m.verify_retained_compatibility(image, changed, "b" * 40, "c" * 40)


@pytest.fixture
def ci_metadata():
    import re

    root = Path(__file__).resolve().parents[1]
    after = {name: (root / name).read_bytes() for name in ("pyproject.toml", "uv.lock")}
    before = dict(after)
    before["pyproject.toml"] = before["pyproject.toml"].replace(b'    "pytest-xdist>=3.8.0",\n', b"")
    lock = before["uv.lock"].decode()
    for name in ("execnet", "pytest-xdist"):
        lock, count = re.subn(
            r'\n\[\[package\]\]\nname = "' + name + r'"\n.*?(?=\n\[\[package\]\]|\Z)', "", lock, flags=re.S
        )
        assert count == 1
    lock = lock.replace('    { name = "pytest-xdist" },\n', "")
    lock = lock.replace('    { name = "pytest-xdist", specifier = ">=3.8.0" },\n', "")
    before["uv.lock"] = lock.encode()
    return before, after


@pytest.mark.parametrize("fault", [None, "runtime_project", "runtime_lock", "new_package_hash"])
def test_parallel_ci_metadata_preserves_all_runtime_resolution(controller, ci_metadata, fault):
    before, after = ci_metadata
    if fault == "runtime_project":
        after["pyproject.toml"] = after["pyproject.toml"].replace(
            b'name = "internal-developer-platform"', b'name = "other-platform"'
        )
    elif fault == "runtime_lock":
        after["uv.lock"] = after["uv.lock"].replace(b'name = "alembic"', b'name = "other-alembic"', 1)
    elif fault == "new_package_hash":
        after["uv.lock"] = after["uv.lock"].replace(
            b"63d83bfdd9a23e35b9c6a3261412324f964c2ec8dcd8d3c6916ee9373e0befcd", b"f" * 64, 1
        )
    if fault is None:
        controller.verify_parallel_ci_metadata(before, after)
    else:
        with pytest.raises((AssertionError, ValueError)):
            controller.verify_parallel_ci_metadata(before, after)


@pytest.mark.parametrize("fault", [None, "extra_workflow_change", "larger_timeout"])
def test_parallel_ci_workflow_allowance_stays_exact(controller, ci_metadata, monkeypatch, fault):
    before, after = ci_metadata
    workflow = ".github/workflows/verify.yml"
    before[workflow] = (
        b"jobs:\n  checks:\n    timeout-minutes: 20\n    run: uv run --locked python -m pytest --junitxml=.local/ci/tests.xml\n"
    )
    after[workflow] = (
        before[workflow]
        .replace(b"timeout-minutes: 20", b"timeout-minutes: 60")
        .replace(b"python -m pytest --junitxml=.local/ci/tests.xml", b"python scripts/ci_python_check.py")
    )
    if fault == "extra_workflow_change":
        after[workflow] += b"    unexpected: change\n"
    elif fault == "larger_timeout":
        after[workflow] = after[workflow].replace(b"timeout-minutes: 60", b"timeout-minutes: 120")

    def sha(raw):
        return hashlib.sha256(raw).hexdigest()

    image = dict(source_commit="a" * 40, input_checksums={k: sha(v) for k, v in before.items()})
    changed = {k: dict(image=sha(before[k]), current=sha(after[k])) for k in before}
    monkeypatch.setattr(
        controller, "committed", lambda source, name: before[name] if source == "a" * 40 else after[name]
    )
    monkeypatch.setattr(
        controller, "_verify_retained_runtime_compatibility", lambda *args: {"runtime": "unchanged"}
    )
    if fault:
        with pytest.raises(AssertionError):
            controller.verify_retained_compatibility(image, changed, "b" * 40, "c" * 40)
    else:
        result = controller.verify_retained_compatibility(image, changed, "b" * 40, "c" * 40)
        assert result["verification_workflow"]["holder_runtime_changed"] is False
        assert result["verification_workflow"]["verification_allowance_minutes"] == 60
