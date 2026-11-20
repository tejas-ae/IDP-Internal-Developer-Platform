"""Real private review/entry/claim files; native operations are simulated."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

import platform_core.writer_acknowledged_window as window
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected


def source_receipt(module, source):
    return dict(
        source_commit=source,
        success=True,
        python_counts=dict(tests=4994, failures=0, errors=0, skipped=0),
        terraform_mock_passed=49,
        application_container_checks=6,
        holder_container_checks=22,
        critical_source_hashes={
            "src/platform_core/" + name: hashlib.sha256(
                Path(module.__file__).with_name(name).read_bytes()
            ).hexdigest()
            for name in module.SOURCE_INPUTS
        },
    )


@pytest.fixture
def case(tmp_path, monkeypatch):
    ledger, runtime = tmp_path / "ledger", tmp_path / "runtime"
    ledger.mkdir(mode=0o700)
    runtime.mkdir(mode=0o700)
    binding = {"original_service": "fixed"}
    parent = dict(claim="a" * 64, reservation="b" * 64, delivery="c" * 64)
    old_scope = "d" * 64
    key = checksum(dict(scope=old_scope, **parent))
    directory = (
        runtime / ".local/cloud/writer-acknowledged-binding-successors" / checksum(binding) / parent["claim"]
    )
    current = {"open": True, "progress": False}

    class Preparation:
        def __init__(self):
            old_paths = {
                "operator_claim_path": str(ledger / "old-claim.json"),
                "secret_reservation_directory": str(ledger / "old-reservation"),
                "delivery_directory": str(ledger / "old-delivery"),
            }
            pins = {
                Path(old_paths["operator_claim_path"]): {"sha256": parent["claim"]},
                Path(old_paths["secret_reservation_directory"]) / "reservation.json": {
                    "sha256": parent["reservation"]
                },
                Path(old_paths["delivery_directory"]) / "delivery.json": {"sha256": parent["delivery"]},
            }
            self.context = SimpleNamespace(
                review=SimpleNamespace(
                    ledger=ledger, review={"scope_sha256": old_scope}, scope=old_paths, _pins=pins
                )
            )
            self.selection = SimpleNamespace(root=runtime)
            self.binding, self.directory, self.parent_claim_hash = (
                deepcopy(binding),
                directory,
                parent["claim"],
            )
            self.scope = "e" * 64
            self.retained_helper = SimpleNamespace(scope="f" * 64)

        def current(self):
            if not current["open"]:
                raise Rejected("simulated_closed_original_owner")

        def unprogressed(self):
            self.current()
            if current["progress"]:
                raise Rejected("simulated_consumed_preparation")

    monkeypatch.setattr(window, "AcknowledgedPreparationSuccessor", Preparation)
    cap = Preparation()
    plan = dict(
        consumed_scope_sha256=old_scope,
        parent_digests=parent,
        paths={
            "coordinator_review": str(directory),
            "delivery_review": str(
                runtime
                / ".local/cloud/writer-acknowledged-delivery-successors"
                / checksum(binding)
                / parent["delivery"]
            ),
            "window_review": str(ledger / "writer-acknowledged-binding-windows" / key),
        },
    )
    calls, settings = [], {"fail": None, "restore_fail": False}
    source = "1" * 40
    proof = source_receipt(window, source)

    def recorded(name):
        def callback(*args):
            calls.append(name)
            if settings["fail"] == name or name == "restore_cache_if_owned" and settings["restore_fail"]:
                raise RuntimeError("private diagnostic must not enter the window record")

        return callback

    def read_source():
        calls.append("source_current")
        return deepcopy(proof)

    hooks = window.AcknowledgedWindowHooks(
        read_source,
        recorded("published_controller"),
        recorded("native_preflight"),
        *(recorded(name) for name in (*window.STAGES, "restore_cache_if_owned")),
    )

    def make(**overrides):
        args = dict(source_commit=source, native_scope={"intake_sha256": "2" * 64})
        args.update(overrides)
        return window.AcknowledgedExecutionAdapter(cap, plan, hooks, **args)

    adapter = make()

    def approve(target=adapter):
        durable_save(
            target.review_directory / "window-approval.json",
            dict(
                scope_sha256=target.scope_sha256,
                controller_sha256=target.controller_sha256,
                published_scope_commit="3" * 40,
                explicit_owner_approval=True,
            ),
        )

    return dict(
        adapter=adapter,
        make=make,
        approve=approve,
        calls=calls,
        proof=proof,
        settings=settings,
        current=current,
        cap=cap,
        plan=plan,
        ledger=ledger,
    )


def test_review_is_separate_and_missing_approval_never_opens_native_preflight(case):
    t, adapter = case, case["adapter"]
    assert not adapter.review_directory.exists() and not adapter.execution.exists()
    adapter.write_review()
    row = json.loads((adapter.review_directory / "window-review.json").read_bytes())
    assert row["execution_authorized"] is row["native_preflight_performed"] is False
    assert adapter.execution != adapter.review_directory
    t["calls"].clear()
    with pytest.raises(FileNotFoundError):
        adapter.execute()
    assert not t["calls"] and not adapter.execution.exists()
    assert not (adapter.review_directory / "launch-entry.json").exists()


@pytest.mark.parametrize("field", ["claim", "reservation", "delivery"])
def test_rehashed_foreign_parent_cannot_mint_another_execution_location(case, field):
    t = case
    plan = deepcopy(t["plan"])
    plan["parent_digests"][field] = "9" * 64
    key = checksum(dict(scope=plan["consumed_scope_sha256"], **plan["parent_digests"]))
    plan["paths"]["window_review"] = str(t["ledger"] / "writer-acknowledged-binding-windows" / key)
    with pytest.raises(Rejected, match="original_plan"):
        window.AcknowledgedExecutionAdapter(
            t["cap"],
            plan,
            t["adapter"].hooks,
            source_commit="1" * 40,
            native_scope={"intake_sha256": "2" * 64},
        )
    assert not t["calls"] and not t["adapter"].execution.exists()


@pytest.mark.parametrize(
    "fault", ["false", "integer_true", "scope", "controller", "publication", "extra", "consumed_entry"]
)
def test_foreign_or_consumed_authority_stops_before_hooks(case, fault):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    path = adapter.review_directory / "window-approval.json"
    row = json.loads(path.read_bytes())
    if fault == "false":
        row["explicit_owner_approval"] = False
    elif fault == "integer_true":
        row["explicit_owner_approval"] = 1
    elif fault == "scope":
        row["scope_sha256"] = "9" * 64
    elif fault == "controller":
        row["controller_sha256"] = "9" * 64
    elif fault == "publication":
        row["published_scope_commit"] = "not a commit"
    elif fault == "extra":
        row["retry"] = True
    else:
        durable_save(adapter.review_directory / "launch-entry.json", {"earlier": True})
    durable_save(path, row)
    t["calls"].clear()
    with pytest.raises(Rejected):
        adapter.execute()
    assert not t["calls"] and not adapter.execution.exists()


@pytest.mark.parametrize("field", list(window.BOUNDS))
def test_changed_bounds_never_create_an_entry(case, field):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    value = adapter.scope["bounds"][field]
    adapter.scope["bounds"][field] = not value if type(value) is bool else value + 1
    t["calls"].clear()
    with pytest.raises(Rejected, match="scope_changed"):
        adapter.execute()
    assert not t["calls"] and not (adapter.review_directory / "launch-entry.json").exists()


def test_one_entry_one_execution_and_no_inferred_native_proof(case):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    t["calls"].clear()
    result = adapter.execute()
    assert [name for name in t["calls"] if name != "source_current"] == [
        "published_controller",
        "native_preflight",
        *window.STAGES,
        "restore_cache_if_owned",
    ]
    assert result["state"] == "completed" and set(result["stages"].values()) == {"returned"}
    assert result["proofs_admitted"] == result["application_resource_deletions"] == 0
    assert result["shared_teardown"] is result["native_writer_proof_claimed"] is False
    assert result["native_effect_counts_inferred"] is False
    before = (adapter.execution / "window-execution.json").read_bytes()
    calls = list(t["calls"])
    for target in (adapter, t["make"]()):
        with pytest.raises(Rejected):
            target.execute()
    assert t["calls"] == calls and (adapter.execution / "window-execution.json").read_bytes() == before


@pytest.mark.parametrize("failure", ["published_controller", "native_preflight", *window.STAGES])
def test_each_failure_is_retained_without_replay_or_unowned_restoration(case, failure):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    t["calls"].clear()
    t["settings"]["fail"] = failure
    with pytest.raises(Rejected, match="stopped_requires_review"):
        adapter.execute()
    if failure in {"published_controller", "native_preflight"}:
        assert not adapter.execution.exists()
        entry = json.loads((adapter.review_directory / "launch-entry.json").read_bytes())
        assert entry["state"] == "preflight_stopped_requires_review"
    else:
        row = json.loads((adapter.execution / "window-execution.json").read_bytes())
        assert row["state"] == "stopped_requires_review" and row["stage"] == failure
    assert ("restore_cache_if_owned" in t["calls"]) == (failure in {"apply_cache", "verify_writers"})
    before = list(t["calls"])
    with pytest.raises(Rejected):
        t["make"]().execute()
    assert t["calls"] == before


def test_preclaim_failure_requires_a_different_explicit_review_but_not_a_new_execution_path(case):
    t, old = case, case["adapter"]
    old.write_review()
    t["approve"]()
    t["settings"]["fail"] = "native_preflight"
    with pytest.raises(Rejected):
        old.execute()
    retained = (old.review_directory / "launch-entry.json").read_bytes()
    new = t["make"](native_scope={"intake_sha256": "4" * 64})
    assert new.review_directory != old.review_directory and new.execution == old.execution
    new.write_review()
    with pytest.raises(FileNotFoundError):
        new.execute()
    t["approve"](new)
    t["settings"]["fail"] = None
    assert new.execute()["state"] == "completed"
    assert (old.review_directory / "launch-entry.json").read_bytes() == retained


@pytest.mark.parametrize("fault", ["wrong_source", "missing_report", "failed_tests", "changed_input"])
def test_source_drift_consumes_entry_and_stops_before_native_preflight(case, fault):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    t["calls"].clear()
    if fault == "wrong_source":
        t["proof"]["source_commit"] = "5" * 40
    elif fault == "missing_report":
        t["proof"]["holder_container_checks"] = 0
    elif fault == "failed_tests":
        t["proof"]["python_counts"]["failures"] = 1
    else:
        t["proof"]["critical_source_hashes"]["src/platform_core/writer_acknowledged_window.py"] = "5" * 64
    with pytest.raises(Rejected):
        adapter.execute()
    assert t["calls"] == ["source_current"] and not adapter.execution.exists()
    with pytest.raises(Rejected, match="entry_consumed"):
        t["make"]().execute()


def test_restoration_failure_preserves_both_failure_boundaries(case):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    t["settings"].update(fail="verify_writers", restore_fail=True)
    with pytest.raises(Rejected):
        adapter.execute()
    row = json.loads((adapter.execution / "window-execution.json").read_bytes())
    assert row["state"] == "cache_restoration_requires_review" and row["stage"] == "verify_writers"
    assert row["stages"]["verify_writers"] == "entered"
    assert "private diagnostic" not in json.dumps(row)
    assert t["calls"].count("restore_cache_if_owned") == 1


def test_changed_plan_closed_owner_and_symlinked_review_fail_before_any_native_hook(case, tmp_path):
    t, adapter = case, case["adapter"]
    adapter.write_review()
    t["approve"]()
    t["calls"].clear()
    t["current"]["open"] = False
    with pytest.raises(Rejected):
        adapter.execute()
    t["current"]["open"] = True
    original = adapter.plan["paths"]["delivery_review"]
    adapter.plan["paths"]["delivery_review"] += "other"
    with pytest.raises(Rejected):
        adapter.execute()
    adapter.plan["paths"]["delivery_review"] = original
    original_path = adapter.review_directory
    adapter.review_directory = tmp_path / "redirect"
    adapter.review_directory.symlink_to(original_path, target_is_directory=True)
    with pytest.raises(Rejected):
        adapter.execute()
    assert not t["calls"] and not adapter.execution.exists()


def test_hook_lease_requires_active_owner_thread_and_cannot_be_recovered_after_return(case):
    import threading

    t, owned, called = case, {}, []

    def stage(name):
        def call(scope):
            adapter = owned["adapter"]
            errors = []

            def foreign():
                try:
                    adapter.authorize_hook(adapter.hooks, name, scope)
                except Rejected as error:
                    errors.append(error)

            thread = threading.Thread(target=foreign)
            thread.start()
            thread.join(5)
            assert not thread.is_alive() and len(errors) == 1
            adapter.authorize_hook(adapter.hooks, name, scope)
            with pytest.raises(Rejected):
                adapter.authorize_hook(adapter.hooks, name, scope)
            called.append(name)

        return call

    hooks = window.AcknowledgedWindowHooks(
        lambda: deepcopy(t["proof"]),
        lambda *a: None,
        stage("native_preflight"),
        *(stage(name) for name in (*window.STAGES, "restore_cache_if_owned")),
    )
    adapter = window.AcknowledgedExecutionAdapter(
        t["cap"], t["plan"], hooks, source_commit="1" * 40, native_scope={"intake_sha256": "2" * 64}
    )
    owned["adapter"] = adapter
    for name in ("native_preflight", *window.STAGES, "restore_cache_if_owned"):
        with pytest.raises(Rejected):
            adapter.authorize_hook(hooks, name, adapter.scope)
    adapter.write_review()
    t["approve"](adapter)
    assert adapter.execute()["state"] == "completed"
    assert called == ["native_preflight", *window.STAGES, "restore_cache_if_owned"]
    for name in called:
        with pytest.raises(Rejected):
            adapter.authorize_hook(hooks, name, adapter.scope)
