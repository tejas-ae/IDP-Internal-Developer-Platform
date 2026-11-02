"""One-use orchestration with real private files and simulated publisher effects."""

import importlib.util
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from platform_core.runner_contract import Rejected


@pytest.fixture
def window(tmp_path, monkeypatch):
    folder = Path(__file__).parent
    monkeypatch.syspath_prepend(str(folder.parents[2] / "scripts"))
    spec = importlib.util.spec_from_file_location("holder_publication_window", folder / "publish-window.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    proposal = {
        "publisher_source": "a" * 40,
        "preparation": "initial",
        "selection_scope_sha256": "b" * 64,
        "target": {"binding": {"action": "original"}, "image_source": "c" * 40},
        "target_sha256": "d" * 64,
        "image_report_sha256": "e" * 64,
        "image_report": str(tmp_path / "image.json"),
        "prepared_at": (datetime.now(UTC) - timedelta(days=2)).isoformat(),
    }
    path = tmp_path / "proposal.json"
    module.durable_save(path, proposal)
    original = path.read_bytes()
    canonical = tmp_path / "canonical"
    ctx = SimpleNamespace(proposal=proposal, canonical=canonical, path=path, catalog_tables=25)
    monkeypatch.setattr(module, "preflight", lambda *args: ctx)
    state = {"events": [], "fault": None}

    def execute(args):
        assert args.preparation == "initial" and args.image_report == Path(proposal["image_report"])
        if args.prepare:
            state["events"].append("prepare")
            canonical.mkdir(mode=0o700)
            if state["fault"] == "prepare_unknown":
                raise TimeoutError("read preparation unavailable")
            plan = {
                k: deepcopy(proposal[k])
                for k in [
                    "target",
                    "publisher_source",
                    "image_report_sha256",
                    "preparation",
                    "selection_scope_sha256",
                ]
            }
            plan["prepared_at"] = datetime.now(UTC).isoformat()
            if state["fault"] == "changed_target":
                plan["target"]["binding"]["action"] = "foreign"
            module.durable_save(canonical / "plan.json", plan)
        else:
            state["events"].append("publish")
            plan = json.loads((canonical / "plan.json").read_text())
            assert args.publish == module.checksum(plan)
            assert (datetime.now(UTC) - datetime.fromisoformat(plan["prepared_at"])).total_seconds() < 60
            if state["fault"] == "publish_unknown":
                raise TimeoutError("write reply lost")
            result = {
                "publisher_source": proposal["publisher_source"],
                "image_source": proposal["target"]["image_source"],
                "image_report_sha256": proposal["image_report_sha256"],
                "target_sha256": proposal["target_sha256"],
                "manifest_digest": "sha256:" + "f" * 64,
            }
            if state["fault"] == "changed_result":
                result["target_sha256"] = "0" * 64
            module.durable_save(canonical / "result.json", result)

    monkeypatch.setattr(module.publisher, "execute", execute)
    return SimpleNamespace(
        m=module, state=state, path=path, original=original, canonical=canonical, proposal=proposal
    )


def test_old_approved_proposal_gets_fresh_matching_plan_without_replacing_it(window):
    w = window
    result = w.m.execute(w.path, "reviewed", w.path.parent / "ci.json")
    assert result["stage"] == "published_pending_independent_readback"
    assert w.state["events"] == ["prepare", "publish"] and w.path.read_bytes() == w.original
    with pytest.raises(Rejected, match="preserve_canonical_history"):
        w.m.execute(w.path, "reviewed", w.path.parent / "ci.json")
    assert w.state["events"] == ["prepare", "publish"]


@pytest.mark.parametrize("fault", ["prepare_unknown", "changed_target", "publish_unknown", "changed_result"])
def test_partial_or_changed_effects_keep_the_claim_and_never_replay(window, fault):
    w = window
    w.state["fault"] = fault
    expected_error = TimeoutError if fault in {"prepare_unknown", "publish_unknown"} else Rejected
    with pytest.raises(expected_error):
        w.m.execute(w.path, "reviewed", w.path.parent / "ci.json")
    saved = json.loads((w.path.parent / "approved-window/state.json").read_text())
    assert saved["stage"] == "stopped_for_review_no_replay"
    events = list(w.state["events"])
    with pytest.raises(Rejected, match="preserve_canonical_history"):
        w.m.execute(w.path, "reviewed", w.path.parent / "ci.json")
    assert w.state["events"] == events and events.count("publish") <= 1
    if fault in {"prepare_unknown", "changed_target"}:
        assert events == ["prepare"]
    assert w.path.read_bytes() == w.original


def test_existing_canonical_history_stops_before_claim_or_effect(window):
    w = window
    w.canonical.mkdir()
    with pytest.raises(Rejected, match="preserve_canonical_history"):
        w.m.execute(w.path, "reviewed", w.path.parent / "ci.json")
    assert not w.state["events"] and not (w.path.parent / "approved-window").exists()


@pytest.mark.parametrize(
    "field", ["target", "publisher_source", "image_report_sha256", "preparation", "selection_scope_sha256"]
)
def test_fresh_plan_must_match_every_approved_scope_field(window, field):
    w = window
    plan = {
        k: deepcopy(w.proposal[k])
        for k in [
            "target",
            "publisher_source",
            "image_report_sha256",
            "preparation",
            "selection_scope_sha256",
        ]
    }
    plan[field] = {"foreign": True} if field == "target" else "foreign"
    with pytest.raises(Rejected, match="fresh_plan_changed"):
        w.m.match_plan(w.proposal, plan)
