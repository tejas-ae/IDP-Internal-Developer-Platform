# ruff: noqa: F811
"""Bounded successor-driver tests; native transports and approvals are simulated."""

import importlib.util
import json
import sys
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_binding_helper_window import controller as base_controller  # noqa: F401


@pytest.fixture
def driver(base_controller, monkeypatch):
    path = (
        Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup/unsent-binding-window.py"
    )
    spec = importlib.util.spec_from_file_location("unsent_window_test", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    base = base_controller
    plan = {
        "consumed_scope_sha256": "a" * 64,
        "reservation_sha256": "b" * 64,
        "failed_delivery_sha256": "c" * 64,
    }
    key = base.checksum({"scope": "a" * 64, "reservation": "b" * 64, "delivery": "c" * 64})
    plan["paths"] = {
        "window_directory": str(m.LEDGER / "writer-unsent-binding-windows" / key),
        "secret_successor_directory": str(m.RUNTIME / "secret-child"),
        "delivery_successor_directory": str(
            m.RUNTIME / ".local/cloud/writer-binding-delivery-successors" / ("d" * 64) / ("c" * 64)
        ),
    }
    monkeypatch.setattr(m, "base_driver", lambda: base)
    return m, base, plan


def test_review_paths_are_deterministic_and_create_no_execution_claim(driver):
    m, _, plan = driver
    paths = m.review_paths(plan)
    assert paths == m.review_paths(deepcopy(plan))
    assert len(set(paths.values())) == 3 and not any(p.exists() for p in paths.values())
    wrong = deepcopy(plan)
    wrong["paths"]["window_directory"] += "-another"
    with pytest.raises(AssertionError):
        m.review_paths(wrong)


@pytest.mark.parametrize("fault", ["not_approved", "scope", "controller", "publication", "consumed"])
def test_authority_rejects_foreign_or_consumed_approval(driver, monkeypatch, fault):
    m, base, plan = driver
    paths = m.review_paths(plan)
    paths["review"].mkdir(mode=0o700)
    code = m.CODE / m.RELATIVE
    code.parent.mkdir(parents=True)
    raw = m.HERE.read_bytes()
    code.write_bytes(raw)
    scope = {"new_window": True}
    review = dict(scope=scope, scope_sha256=m.checksum(scope), controller_sha256=base.digest(m.HERE))
    approval = dict(
        scope_sha256=review["scope_sha256"],
        controller_sha256=review["controller_sha256"],
        explicit_owner_approval=True,
        published_scope_commit="d" * 40,
    )
    monkeypatch.setattr(base, "committed", lambda *a: raw if fault != "publication" else b"different")
    if fault == "not_approved":
        approval["explicit_owner_approval"] = False
    elif fault == "scope":
        approval["scope_sha256"] = "e" * 64
    elif fault == "controller":
        approval["controller_sha256"] = "e" * 64
    elif fault == "consumed":
        paths["execution"].mkdir(parents=True)
    for name, value in (("window-review.json", review), ("window-approval.json", approval)):
        p = paths["review"] / name
        p.write_text(json.dumps(value))
        p.chmod(0o600)
    with pytest.raises(AssertionError):
        m.authority(base, paths)
    if fault != "consumed":
        assert not paths["execution"].exists()


def test_unapproved_run_stops_before_native_clients(driver, monkeypatch):
    m, base, plan = driver

    class Held:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def plan(self):
            return deepcopy(plan)

    monkeypatch.setattr(m, "UnsentBindingRecoveryReview", Held)
    monkeypatch.setattr(base, "digest", lambda *a: "f" * 64)
    monkeypatch.setattr(base, "original", lambda **kw: pytest.fail("Unapproved run opened native clients"))
    monkeypatch.setattr(sys, "argv", [str(m.HERE), "run", "--intake", str(m.LEDGER / "intake.json")])
    with pytest.raises(FileNotFoundError):
        m.main()
    assert not m.review_paths(plan)["execution"].exists()


def test_review_records_evidence_outside_execution_without_approval(driver, monkeypatch):
    m, base, plan = driver
    paths = m.review_paths(plan)
    paths["cache"].mkdir(mode=0o700)
    manifest = m.LEDGER / "binding-helper-claimed-window-custody.json"
    manifest.write_text("{}")
    code = m.CODE / m.RELATIVE
    code.parent.mkdir(parents=True)
    code.write_bytes(m.HERE.read_bytes())
    native_intake = dict(
        native_readback_succeeded=True,
        execution_authorized=False,
        cloud_writes=0,
        scope_sha256=plan["consumed_scope_sha256"],
        verification_source="f" * 40,
    )
    intake = m.LEDGER / "intake.json"
    intake.write_text(json.dumps(native_intake))
    intake.chmod(0o600)
    historical = m.LEDGER / "writer-binding-helper-window"
    historical.mkdir(mode=0o700, exist_ok=True)
    (historical / "catalog-before.json").write_text('{"unchanged":true}')
    (historical / "catalog-before.json").chmod(0o600)
    recovery = SimpleNamespace(plan=deepcopy(plan), scope="e" * 64, current=lambda: None)
    live = dict(
        recovery=recovery,
        settings=object(),
        custody=SimpleNamespace(observe=lambda: None),
        scope=dict(
            unsent_binding_recovery_scope=recovery.scope,
            unsent_binding_plan=deepcopy(plan),
            secret_reservation_directory=plan["paths"]["secret_successor_directory"],
            delivery_directory=plan["paths"]["delivery_successor_directory"],
            window_directory=plan["paths"]["window_directory"],
            verified_code={"source_commit": "f" * 40},
        ),
    )

    class Held:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def plan(self):
            return deepcopy(plan)

    @contextmanager
    def original(**options):
        assert options == {"recover_unsent": True}
        yield live

    monkeypatch.setattr(m, "UnsentBindingRecoveryReview", Held)
    monkeypatch.setattr(base, "original", original)
    monkeypatch.setattr(base, "catalog_rows", lambda settings: {"unchanged": True})
    monkeypatch.setattr(base, "execute_combined", lambda *a: pytest.fail("Review attempted execution"))
    monkeypatch.setenv("IDP_VERIFIED_SOURCE", "f" * 40)
    monkeypatch.setattr(sys, "argv", [str(m.HERE), "review", "--intake", str(intake)])
    m.main()
    saved = json.loads((paths["review"] / "window-review.json").read_text())
    assert saved["approved"] is saved["execution_claim_created"] is False
    assert saved["actual_read_only_preflight"] is True
    assert not paths["execution"].exists() and not (paths["review"] / "window-approval.json").exists()
    with pytest.raises(AssertionError):
        m.main()


@pytest.fixture
def prepared_delivery(driver):
    m, base, plan = driver
    operator = m.RUNTIME / "operator"
    operator.mkdir(mode=0o700, parents=True)
    (m.RUNTIME / ".local/cloud").mkdir(parents=True, mode=0o700)
    parent = operator.parent / "old-reservation.json"
    parent.write_text('{"reserved":true}')
    selected = {
        "parents": [{"sha256": "e" * 64}],
        "branch_ancestry": {"failed": True},
        "unsent_binding_ancestry": {"retained": True},
        "directory": Path(plan["paths"]["delivery_successor_directory"]),
    }
    scope = dict(
        bounds=deepcopy(base.BOUNDS),
        delivery_directory=str(selected["directory"]),
        operator_child_directory=str(operator),
        failed_deliveries=deepcopy(selected["parents"]),
        branch_ancestry=deepcopy(selected["branch_ancestry"]),
        unsent_binding_ancestry=deepcopy(selected["unsent_binding_ancestry"]),
    )
    recovery = SimpleNamespace(plan=deepcopy(plan), current=lambda: None, _delivery=None)
    live = dict(
        scope=scope,
        recovery=recovery,
        preparation=SimpleNamespace(
            directory=operator, claim_path=operator.with_suffix(".claim.json"), unprogressed=lambda: None
        ),
        custody=SimpleNamespace(observe=lambda: None),
        helper=SimpleNamespace(guard=lambda: None),
        creation=object(),
        binding_candidate={"same": True},
    )
    with ExitStack() as stack:
        live["stack"] = stack
        yield m, base, live, selected
    assert parent.read_text() == '{"reserved":true}' and not any(operator.iterdir())


@pytest.mark.parametrize(
    "fault",
    [None, "operator_progress", "existing_delivery", "wrong_ancestry", "wrong_directory", "missing_lease"],
)
def test_delivery_preparation_preserves_original_operator_and_parent(prepared_delivery, monkeypatch, fault):
    m, base, live, report = prepared_delivery
    expected = Path(live["scope"]["delivery_directory"])
    operator = live["preparation"].directory
    marker = operator / "unexpected.json"
    if fault == "operator_progress":
        marker.write_text("{}")
    elif fault == "existing_delivery":
        expected.mkdir(parents=True)
    elif fault == "wrong_ancestry":
        report["unsent_binding_ancestry"] = {"retained": False}
    elif fault == "wrong_directory":
        report["directory"] = expected.with_name("other")

    class Delivery:
        def inspect_parents(self):
            return deepcopy(report)

        def __enter__(self):
            if fault != "missing_lease":
                live["recovery"]._delivery = self
            return self

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(base, "retained_binding_inputs", lambda: {"same": True})
    monkeypatch.setattr(base, "make_delivery", lambda *a, **kw: Delivery())
    op = m.operations(base, live, "f" * 40)
    try:
        if fault:
            with pytest.raises((AssertionError, FileExistsError)):
                op.prepare_delivery()
        else:
            op.prepare_delivery()
            assert expected.is_dir() and live["recovery"]._delivery is live["delivery"]
            with pytest.raises(AssertionError):
                op.prepare_delivery()
    finally:
        if marker.exists():
            marker.unlink()
    assert not live["preparation"].claim_path.exists()


@pytest.mark.parametrize("fault", [None, "authorization", "old_scope", "writes", "wrong_child"])
def test_scoped_intake_cannot_authorize_execution(driver, fault):
    m, _, plan = driver
    recovery = SimpleNamespace(plan=deepcopy(plan), scope="d" * 64, current=lambda: None)
    scope = dict(
        unsent_binding_recovery_scope=recovery.scope,
        unsent_binding_plan=deepcopy(plan),
        secret_reservation_directory=plan["paths"]["secret_successor_directory"],
        delivery_directory=plan["paths"]["delivery_successor_directory"],
        window_directory=plan["paths"]["window_directory"],
    )
    live = dict(scope=scope, recovery=recovery, driver_sha256="f" * 64)
    intake = dict(
        native_readback_succeeded=True,
        execution_authorized=False,
        cloud_writes=0,
        scope_sha256=plan["consumed_scope_sha256"],
    )
    if fault == "authorization":
        intake["execution_authorized"] = True
    elif fault == "old_scope":
        intake["scope_sha256"] = "e" * 64
    elif fault == "writes":
        intake["cloud_writes"] = 1
    elif fault == "wrong_child":
        scope["secret_reservation_directory"] += "other"
    if fault:
        with pytest.raises(AssertionError):
            m.scoped_live(live, intake)
    else:
        result = m.scoped_live(live, intake)
        assert result["fresh_read_only_intake_sha256"] == m.checksum(intake)
        assert result["driver_sha256"] == "f" * 64
