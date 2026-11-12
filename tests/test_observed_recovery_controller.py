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
