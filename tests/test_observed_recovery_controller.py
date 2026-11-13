"""Offline one-use orchestration; no native operations are constructed here."""

import importlib.util
from pathlib import Path

import pytest
from test_preparation_continuation_window import Operations, args, execute, record


@pytest.fixture
def window(tmp_path, monkeypatch):
    for key, name in [
        ("IDP_WRITER_LEDGER", "ledger"),
        ("IDP_RETAINED_RUNTIME", "runtime"),
        ("IDP_VERIFIED_CODE", "code"),
    ]:
        monkeypatch.setenv(key, str(tmp_path / name))
    path = (
        Path(__file__).resolve().parents[1]
        / "evidence/aws-rebuild/writer-startup/observed-recovery-window.py"
    )
    spec = importlib.util.spec_from_file_location("observed_recovery_controller", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.FOLDER.mkdir(parents=True, mode=0o700)
    return module


def test_one_use_recovery_orders_replacement_before_preparation_and_restores_cache(window):
    scope, approval, ops = args(window)
    result = execute(window, scope, approval, ops)
    assert ops.calls == [
        "current",
        "replace_helper",
        "prepare_delivery",
        "apply_cache",
        "verify_writers",
        "restore",
    ]
    assert (
        result["state"] == "verified"
        and result["proofs_admitted"] == result["application_resource_deletions"] == 0
    )
    assert result["shared_teardown"] is False
    with pytest.raises(FileExistsError):
        execute(window, scope, approval, ops)
    assert ops.calls.count("replace_helper") == 1


@pytest.mark.parametrize(
    "failure", ["current", "replace_helper", "prepare_delivery", "apply_cache", "verify_writers"]
)
def test_each_failure_stops_remaining_effects_and_preserves_claim(window, failure):
    scope, approval, ops = args(window, fail=failure)
    with pytest.raises(RuntimeError, match="simulated-" + failure):
        execute(window, scope, approval, ops)
    order = ["current", "replace_helper", "prepare_delivery", "apply_cache", "verify_writers"]
    assert ops.calls == order[: order.index(failure) + 1] + ([] if failure == "current" else ["restore"])
    if failure != "current":
        assert record(window)["state"] == "stopped_requires_review"
        with pytest.raises(FileExistsError):
            execute(window, scope, approval, Operations(scope))


@pytest.mark.parametrize("fault", ["scope", "controller", "owner", "publication"])
def test_scope_or_approval_drift_never_claims_execution(window, fault):
    scope, approval, ops = args(window)
    if fault == "scope":
        scope["changed"] = True
    elif fault == "controller":
        approval["controller_sha256"] = "e" * 64
    elif fault == "owner":
        approval["explicit_owner_approval"] = False
    else:
        approval["published_scope_commit"] = "main"
    with pytest.raises(AssertionError):
        execute(window, scope, approval, ops)
    assert not ops.calls and not (window.FOLDER / "window-execution.json").exists()


def test_cache_restoration_failure_cannot_report_success(window):
    scope, approval, ops = args(window, restore_fail=True)
    with pytest.raises(RuntimeError, match="simulated-restore"):
        execute(window, scope, approval, ops)
    assert record(window)["state"] == "cache_restoration_requires_review"


@pytest.mark.parametrize("failure", [False, True])
def test_open_helper_uses_original_connection_factory_and_closes_owned_context(window, monkeypatch, failure):
    from contextlib import ExitStack
    from types import SimpleNamespace

    calls = []

    class Attachment:
        def __enter__(self):
            calls.append("attach")
            return self

        def __exit__(self, *args):
            calls.append("detach")

    class Connection:
        def open(self):
            calls.append("open")
            if failure:
                raise RuntimeError("simulated-authentication-stop")

        def close(self):
            calls.append("close")

    op = SimpleNamespace(remote=object(), observations=object())
    attachment = Attachment()
    context = object()
    connection = Connection()

    def factory(remote, journal, owned, ssl_context):
        assert (
            remote is op.remote
            and journal is op.observations
            and owned is attachment
            and ssl_context is context
        )
        calls.append("factory")
        return connection

    monkeypatch.setattr(window, "prepared_runner_connection", factory)
    with ExitStack() as stack:
        live = {
            "stack": stack,
            "prepared_attachment": attachment,
            "runner_tls_context": context,
            "budget": SimpleNamespace(state="prepared"),
            "release": SimpleNamespace(state="waiting"),
        }
        if failure:
            with pytest.raises(RuntimeError, match="authentication-stop"):
                window.open_prepared_runner(live, op)
        else:
            assert window.open_prepared_runner(live, op) is connection
        assert live["runner_connection"] is connection and calls == ["attach", "factory", "open"]
    assert calls == ["attach", "factory", "open", "close", "detach"]


@pytest.mark.parametrize("fault", [None, "record", "repin", "missing"])
def test_published_manifest_pin_refuses_drift_even_when_new_hashes_match(
    window, tmp_path, monkeypatch, fault
):
    from platform_core.deletion_inventory import checksum

    history = {}
    for i in range(84):
        path = tmp_path / (str(i) + ".json")
        path.write_text("retained-" + str(i))
        history[str(path)] = window.digest(path)
    monkeypatch.setattr(window, "RETAINED_HISTORY_MANIFEST_SHA256", checksum(history))
    window.verify_retained_history(history)
    name = next(iter(history))
    if fault in {"record", "repin"}:
        Path(name).write_text("changed")
        if fault == "repin":
            history[name] = window.digest(Path(name))
    elif fault == "missing":
        history.pop(name)
    if fault:
        with pytest.raises(AssertionError):
            window.verify_retained_history(history)
    else:
        window.verify_retained_history(history)


@pytest.mark.parametrize("extra_change", [False, True])
def test_retained_image_exception_accepts_only_exact_ci_allowance_change(window, monkeypatch, extra_change):
    import hashlib

    path = ".github/workflows/verify.yml"
    original = b"name: Verify platform\njobs:\n  checks:\n    timeout-minutes: 20\n"
    current = original.replace(b"timeout-minutes: 20", b"timeout-minutes: 45")
    if extra_change:
        current += b"    permissions: write-all\n"
    before, after = hashlib.sha256(original).hexdigest(), hashlib.sha256(current).hexdigest()
    monkeypatch.setattr(window, "committed", lambda commit, name: original if commit == "image" else current)

    def runtime(image, changes, source, head):
        assert changes == {} and source == "source" and head == "head"
        return {"unchanged": True}

    monkeypatch.setattr(window, "_verify_retained_runtime_compatibility", runtime)
    image = {"source_commit": "image", "input_checksums": {path: before}}
    changes = {path: {"image": before, "current": after}}
    if extra_change:
        with pytest.raises(AssertionError):
            window.verify_retained_compatibility(image, changes, "source", "head")
    else:
        report = window.verify_retained_compatibility(image, changes, "source", "head")
        assert report["runtime_compatibility"] == {"unchanged": True}
        assert report["verification_workflow"]["holder_runtime_changed"] is False


@pytest.mark.parametrize("fail_bind", [False, True])
def test_resource_binding_failure_cannot_release_holder_configuration(window, monkeypatch, fail_bind):
    from contextlib import ExitStack
    from types import SimpleNamespace

    calls = []
    operator = object()

    class Handoff:
        def __init__(self, *args, **kwargs):
            calls.append("handoff")

        def reserve(self):
            calls.append("reserve")
            return self

    class Operator:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            calls.append("assemble")
            return operator

        def __exit__(self, *args):
            calls.append("close")

    def attachment(*args, **kwargs):
        calls.append("static_attachment")
        return object()

    def bind(value):
        assert value is operator
        calls.append("bind")
        if fail_bind:
            raise RuntimeError("simulated-binding-stop")

    def release(value):
        assert isinstance(value, Handoff)
        calls.append("release")

    monkeypatch.setattr(window, "PreparedSecretRelease", Handoff)
    monkeypatch.setattr(window, "OriginalWriterOperator", Operator)
    monkeypatch.setattr(window, "PreparedHolderAttachment", attachment)
    monkeypatch.setattr(window, "server_context", lambda: calls.append("tls"))
    monkeypatch.setattr(window, "startup_checkpoint", lambda *args: None)
    with ExitStack() as stack:
        live = dict(
            stack=stack,
            client=SimpleNamespace(release_prepared_holder=release),
            preparation=object(),
            selection=object(),
            catalog=object(),
            budget=object(),
            resources=SimpleNamespace(bind=bind),
            tools={"kubectl": object(), "aws": object()},
            installed={
                "kubectl_binary_sha256": "a" * 64,
                "aws_binary_sha256": "b" * 64,
                "attach_kubeconfig": "/offline/test",
                "kubeconfig_sha256": "c" * 64,
            },
        )
        if fail_bind:
            with pytest.raises(RuntimeError, match="binding-stop"):
                window.prepare_and_release_holder(live, SimpleNamespace(runner_holder=object()), {})
            assert "release" not in calls
        else:
            assert (
                window.prepare_and_release_holder(live, SimpleNamespace(runner_holder=object()), {})
                is operator
            )
            assert calls.index("bind") < calls.index("release")
    assert calls[-1] == "close"


def test_historical_helper_reconstruction_uses_the_retained_prepared_view(window):
    """An extra coordinator layer must not shift earlier replacement reviews."""
    import ast
    import inspect

    function = ast.parse(inspect.getsource(window.prepare_helper))
    constructors = [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"HolderReplacementReview", "AcknowledgedSuccessorReplacement"}
    ]
    inherited = []
    fresh = []
    for call in constructors:
        values = [k.value for k in call.keywords if k.arg == "writer_preparation"]
        if not values:
            continue
        keyword = values[0]
        is_existing = any(
            k.arg == "existing_only" and isinstance(k.value, ast.Constant) and k.value.value is True
            for k in call.keywords
        )
        if is_existing:
            inherited.append(ast.unparse(keyword))
        else:
            fresh.append(ast.unparse(keyword))
    assert sorted(inherited) == sorted(
        [
            "preparation.retained_preparation.retained_preparation.retained_preparation.retained_preparation",
            "preparation.retained_preparation.retained_preparation.retained_preparation",
            "preparation.retained_preparation.retained_preparation",
            "preparation",
        ]
    )
    assert fresh == ["live['preparation']"]
    assignment = function.body[0].body[1]
    assert (
        isinstance(assignment, ast.Assign)
        and ast.unparse(assignment.value) == "live['preparation'].retained_preparation"
    )


@pytest.mark.parametrize("count", [7, 8, 9])
@pytest.mark.parametrize("creation_authorized", [False, True])
def test_delivery_inventory_matches_the_selected_eight_parents_without_mutation(
    window, count, creation_authorized
):
    from copy import deepcopy

    expected = [str(i) * 64 for i in range(1, 9)]
    report = {
        "parents": [{"sha256": str(i) * 64, "run_id": 100 + i} for i in range(1, count + 1)],
        "creation_authorized": creation_authorized,
    }
    before = deepcopy(report)
    if count == 8 and creation_authorized is False:
        window.verify_retained_delivery_history(report, expected[0], tuple(expected[1:]))
    else:
        with pytest.raises(AssertionError):
            window.verify_retained_delivery_history(report, expected[0], tuple(expected[1:]))
    assert report == before


def test_eight_parent_count_alone_cannot_accept_a_foreign_digest(window):
    expected = [str(i) * 64 for i in range(1, 9)]
    report = {
        "parents": [{"sha256": v, "run_id": 100 + i} for i, v in enumerate(expected)],
        "creation_authorized": False,
    }
    report["parents"][-1]["sha256"] = "f" * 64
    with pytest.raises(AssertionError):
        window.verify_retained_delivery_history(report, expected[0], tuple(expected[1:]))


@pytest.fixture
def receipt_case(window, tmp_path, monkeypatch):
    import hashlib
    import json
    import os
    import subprocess

    repository = tmp_path / "receipt-repository"
    repository.mkdir()
    environment = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*arguments):
        return subprocess.check_output(
            ["git", *arguments], cwd=repository, env=environment, stderr=subprocess.PIPE
        )

    git("init", "-q", "-b", "main", "--template=")
    (repository / "src").mkdir()
    (repository / "src/unit.py").write_bytes(b"value = 1\n")

    def commit(*paths):
        git("add", "--", *paths)
        git(
            "-c",
            "user.name=Receipt fixture",
            "-c",
            "user.email=receipt@example.invalid",
            "commit",
            "--no-gpg-sign",
            "-qm",
            "Record fixture inputs",
        )
        return git("rev-parse", "HEAD").decode().strip()

    (repository / "src/dependency.py").write_bytes(b"dependency = 1\n")
    source = commit("src/unit.py", "src/dependency.py")
    window.LEDGER = repository / ".local/accounts/idp-new"
    parent = window.LEDGER / "verified-sources"
    parent.mkdir(mode=0o700, parents=True)
    folder = parent / source
    folder.mkdir(mode=0o700)
    inputs = {
        name: hashlib.sha256((repository / name).read_bytes()).hexdigest()
        for name in ("src/unit.py", "src/dependency.py")
    }
    archive = git("archive", "--format=tar.gz", source, "--", *inputs)
    proof = {
        "success": True,
        "source_commit": source,
        "source_input_count": 2,
        "python_counts": {"tests": 1, "failures": 0, "errors": 0, "skipped": 0},
        "source_archive_sha256": hashlib.sha256(archive).hexdigest(),
    }

    def save(name, value):
        path = folder / name
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        path.chmod(0o600)

    save("verification.json", proof)
    save("input-hashes.json", inputs)
    save("source.tar.gz", archive)
    monkeypatch.setattr(window, "VERIFIED_SOURCE", source)
    return dict(
        repository=repository,
        folder=folder,
        source=source,
        inputs=inputs,
        proof=proof,
        save=save,
        commit=commit,
    )


def test_explicit_receipt_keeps_implementation_pinned_across_documentation_updates(
    window, receipt_case, monkeypatch
):
    from types import SimpleNamespace

    s = receipt_case
    original = window.subprocess.check_output
    commands = []

    def checked(command, **kwargs):
        commands.append(command)
        return original(command, **kwargs)

    monkeypatch.setattr(window, "subprocess", SimpleNamespace(check_output=checked))
    proof, inputs, selection = window.selected_source_receipt()
    before = {p.name: p.read_bytes() for p in s["folder"].iterdir()}
    assert proof["source_commit"] == s["source"]
    assert selection["directory"] == "verified-sources/" + s["source"]
    window.committed_inputs(s["source"], inputs)
    (s["repository"] / "README.md").write_text("Documentation only\n")
    head = s["commit"]("README.md")
    assert head != s["source"]
    window.committed_inputs(head, inputs)
    assert before == {p.name: p.read_bytes() for p in s["folder"].iterdir()}
    (s["repository"] / "src/unit.py").write_text("value = 2\n")
    changed = s["commit"]("src/unit.py")
    with pytest.raises(AssertionError, match="inputs_changed"):
        window.committed_inputs(changed, inputs)
    assert len(commands) == 3
    assert all(command[:3] == ["git", "--literal-pathspecs", "archive"] for command in commands)


@pytest.mark.parametrize("selection", ["", "main", "../other", "A" * 40, "a" * 39])
def test_receipt_selection_requires_an_explicit_commit_without_fallback(window, receipt_case, selection):
    window.VERIFIED_SOURCE = selection
    with pytest.raises(AssertionError, match="verified_source_commit_required"):
        window.selected_source_receipt()


@pytest.mark.parametrize(
    "fault",
    [
        "source",
        "success",
        "failures",
        "skipped",
        "archive",
        "archive_link",
        "folder_link",
        "escape",
        "absolute",
        "noncanonical",
        "hash",
    ],
)
def test_explicit_receipt_refuses_changed_or_unverified_inputs(window, receipt_case, fault):
    s = receipt_case
    if fault == "source":
        s["proof"]["source_commit"] = "f" * 40
    elif fault == "success":
        s["proof"]["success"] = False
    elif fault in {"failures", "skipped"}:
        s["proof"]["python_counts"][fault] = 1
    elif fault == "archive":
        archive = s["folder"] / "source.tar.gz"
        archive.write_bytes(archive.read_bytes() + b"changed")
    elif fault == "archive_link":
        archive = s["folder"] / "source.tar.gz"
        retained = s["folder"].parent / "retained.tar.gz"
        archive.rename(retained)
        archive.symlink_to(retained)
    elif fault == "folder_link":
        retained = s["folder"].with_name("retained")
        s["folder"].rename(retained)
        s["folder"].symlink_to(retained, target_is_directory=True)
    elif fault in {"escape", "absolute", "noncanonical"}:
        names = {"escape": "../unit.py", "absolute": "/tmp/unit.py", "noncanonical": "src//unit.py"}
        selected = s["inputs"].pop("src/unit.py")
        s["inputs"][names[fault]] = selected
        s["save"]("input-hashes.json", s["inputs"])
    else:
        s["inputs"]["src/unit.py"] = "f" * 64
        s["save"]("input-hashes.json", s["inputs"])
    if fault in {"source", "success", "failures", "skipped"}:
        s["save"]("verification.json", s["proof"])
    with pytest.raises(AssertionError):
        _, inputs, _ = window.selected_source_receipt()
        window.committed_inputs(s["source"], inputs)


def test_receipt_byte_changes_are_bound_even_if_json_values_match(window, receipt_case):
    s = receipt_case
    proof, inputs, first = window.selected_source_receipt()
    path = s["folder"] / "verification.json"
    path.write_bytes(path.read_bytes() + b"\n")
    same_proof, same_inputs, second = window.selected_source_receipt()
    assert (same_proof, same_inputs) == (proof, inputs)
    assert first["verification_receipt_sha256"] != second["verification_receipt_sha256"]
    assert window.checksum(first) != window.checksum(second)


@pytest.mark.parametrize("fault", ["extra", "duplicate", "link", "missing"])
def test_git_archive_validation_refuses_wrong_inventory_without_extracting(
    window, receipt_case, monkeypatch, fault
):
    import io
    import tarfile
    from types import SimpleNamespace

    s = receipt_case
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        if fault != "missing":
            member = tarfile.TarInfo("foreign.py" if fault == "extra" else "src/unit.py")
            content = b"value = 1\n"
            if fault == "link":
                member.type = tarfile.SYMTYPE
                member.linkname = "/tmp/foreign.py"
                archive.addfile(member)
            else:
                member.size = len(content)
                archive.addfile(member, io.BytesIO(content))
                if fault == "duplicate":
                    archive.addfile(member, io.BytesIO(content))
    monkeypatch.setattr(window, "subprocess", SimpleNamespace(check_output=lambda *a, **k: buffer.getvalue()))
    with pytest.raises(AssertionError):
        window.committed_inputs(s["source"], s["inputs"])


def test_missing_selected_commit_never_uses_legacy_receipts(window, receipt_case):
    s = receipt_case
    legacy = window.LEDGER / "observed-inventory-source"
    legacy.mkdir(mode=0o700)
    for path in s["folder"].iterdir():
        target = legacy / path.name
        target.write_bytes(path.read_bytes())
        target.chmod(0o600)
    window.VERIFIED_SOURCE = "f" * 40
    with pytest.raises(FileNotFoundError):
        window.selected_source_receipt()


@pytest.mark.parametrize("optimization", ["-O", "-OO"])
def test_optimized_interpreter_refuses_before_controller_configuration(window, tmp_path, optimization):
    import os
    import subprocess
    import sys

    environment = {k: v for k, v in os.environ.items() if not k.startswith("IDP_")}
    before = {p for p in tmp_path.rglob("*")}
    result = subprocess.run(
        [sys.executable, optimization, str(window.HERE), "review"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        timeout=15,
    )
    assert result.returncode != 0
    assert b"observed_recovery_requires_assertion_checks" in result.stderr
    assert b"IDP_WRITER_LEDGER" not in result.stderr
    assert before == {p for p in tmp_path.rglob("*")}
