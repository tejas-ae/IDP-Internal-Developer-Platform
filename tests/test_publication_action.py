# ruff: noqa: F811
"""Mocked policy writes under a fresh in-memory AWS-mode action, never cloud proof."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from test_delete_guard import case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401

from platform_core.publication_action import ActionPublicationFence
from platform_core.publication_fence import policies
from platform_core.runner_contract import Rejected


@pytest.fixture
def setup(case, policy_case):
    binding, catalog, *_ = deepcopy(case)
    # Generated contract data only; no activated plan or saved journal is converted.
    binding["evidence_mode"] = "aws"
    catalog["binding"] = deepcopy(binding)
    catalog["execution"]["plan"]["evidence_mode"] = "aws"
    _, api, _, selected = policy_case
    old_sid, sid = selected["service_id"], binding["service_id"]
    selected = deepcopy(selected)
    selected["service_id"] = sid
    for value in (selected["role"], selected["repository"]):
        for key in ("name", "arn"):
            value[key] = (
                value[key].replace(old_sid, sid).replace(old_sid.replace("-", ""), sid.replace("-", ""))
            )
        value["tags"] = {"Project": "idp", "ManagedBy": "terraform", "ServiceId": sid}
    api.value.update(deepcopy(selected))
    api.value.pop("service_id")
    ownership = catalog["execution"]["plan"]["ownership"]
    ownership.update(
        {
            "publisher_role_id": selected["role"]["id"],
            "repository_arn": selected["repository"]["arn"],
            "repository_created_at": selected["repository"]["created_at"],
        }
    )
    saved, reads = [], []

    def guard(value):
        reads.append(deepcopy(value))
        return deepcopy(catalog)

    def save(value):
        saved.append(deepcopy(value))

    def open_controller(journal=None, persist=save):
        return ActionPublicationFence(binding, selected, api, guard, persist, journal=journal)

    return open_controller, api, saved, binding, catalog, selected, reads


def test_both_policy_steps_keep_original_action_and_never_repeat(setup):
    open_controller, api, saved, binding, _, selected, reads = setup
    c = open_controller()
    assert c.install("identity") and c.install("repository")
    restarted = open_controller(saved[-1])
    assert restarted.install("identity") and restarted.install("repository")
    assert api.writes == ["identity", "repository"] and all(r == binding for r in reads)
    assert saved[-1]["binding"] == binding and saved[-1]["component"]["target"] == selected


@pytest.mark.parametrize("kind", ["identity", "repository"])
def test_lost_policy_reply_recovers_only_by_reading_the_same_dispatch(setup, kind):
    open_controller, api, saved, *_ = setup
    c = open_controller()
    if kind == "repository":
        assert c.install("identity")
    api.lost = True
    with pytest.raises(TimeoutError):
        c.install(kind)
    api.lost = False
    assert open_controller(saved[-1]).install(kind)
    assert api.writes.count(kind) == 1


def test_absent_uncertain_write_blocks_resend_until_original_readback_appears(setup):
    open_controller, api, saved, _, _, selected, _ = setup
    c = open_controller()
    api.visible = False
    assert c.install("identity") is False
    assert open_controller(saved[-1]).install("identity") is False
    assert api.writes == ["identity"]
    api.value["identity_fence"] = policies(selected["repository"]["arn"])["identity"]
    assert open_controller(saved[-1]).reconcile("identity")
    assert api.writes == ["identity"]


@pytest.mark.parametrize("kind", ["identity", "repository"])
@pytest.mark.parametrize("change", ["intent", "generation", "run", "role", "repository"])
def test_change_during_dispatch_persistence_stops_before_any_policy_call(setup, kind, change):
    open_controller, api, saved, _, catalog, _, _ = setup

    def save(value):
        saved.append(deepcopy(value))
        if value["component"]["steps"].get(kind, {}).get("state") != "dispatched":
            return
        if change == "intent":
            catalog["service"]["desired_state"] = "present"
        elif change == "generation":
            catalog["service"]["generation"] += 1
        elif change == "run":
            catalog["operation"]["workflow_run_id"] = "another-run"
        elif change == "role":
            api.value["role"]["id"] = "AROA" + "B" * 17
        else:
            api.value["repository"]["created_at"] = "2026-10-17T00:00:00Z"

    c = open_controller(persist=save)
    if kind == "repository":
        assert c.install("identity")
    before = deepcopy(api.writes)
    with pytest.raises(Rejected):
        c.install(kind)
    assert api.writes == before
    assert saved[-1]["component"]["steps"][kind]["state"] == "dispatched"


@pytest.mark.parametrize("field", ["publisher_role_id", "repository_arn", "repository_created_at"])
def test_selection_must_match_original_plan_before_saving_or_reading_aws(setup, field):
    open_controller, api, saved, _, catalog, _, _ = setup
    catalog["execution"]["plan"]["ownership"][field] = "different"
    api.snapshot = lambda: pytest.fail("must refuse before AWS read")
    with pytest.raises(Rejected, match="publication_action_plan_ownership_changed"):
        open_controller()
    assert not saved and not api.writes


@pytest.mark.parametrize("fault", ["synthetic", "wrong_step", "stale", "unresolved"])
def test_unready_action_refuses_before_a_journal_or_aws_read(setup, fault):
    open_controller, api, saved, binding, catalog, _, _ = setup
    if fault == "synthetic":
        binding["evidence_mode"] = "synthetic"
    elif fault == "wrong_step":
        binding["step"] = "git_retired"
    elif fault == "stale":
        catalog["observed_at"] = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    else:
        catalog["git_writes"][0]["state"] = "writing"
    api.snapshot = lambda: pytest.fail("must refuse before AWS read")
    with pytest.raises(Rejected):
        open_controller()
    assert not saved and not api.writes


@pytest.mark.parametrize("fault", ["legacy", "binding", "schema", "component"])
def test_original_or_tampered_journals_are_refused_without_rewriting(setup, fault):
    open_controller, api, saved, *_ = setup
    open_controller()
    journal = deepcopy(saved[-1])
    if fault == "legacy":
        journal = journal["component"]
    elif fault == "binding":
        journal["binding"]["action_id"] = "foreign"
    elif fault == "schema":
        journal["schema"] = True
    else:
        journal["component"]["target_sha256"] = "changed"
    original, count = deepcopy(journal), len(saved)
    with pytest.raises(Rejected):
        open_controller(journal)
    assert journal == original and len(saved) == count and not api.writes


@pytest.mark.parametrize("point", ["intent", "dispatched", "observed"])
def test_uncertain_persistence_requires_a_new_controller(setup, point):
    open_controller, api, saved, *_ = setup

    def save(value):
        saved.append(deepcopy(value))
        if value["component"]["steps"].get("identity", {}).get("state") == point:
            raise OSError("saved but acknowledgement lost")

    c = open_controller(persist=save)
    with pytest.raises(OSError):
        c.install("identity")
    for operation in (c.read, lambda: c.install("identity"), lambda: c.reconcile("identity")):
        with pytest.raises(Rejected, match="publication_action_restart_required"):
            operation()
    before = len(api.writes)
    recovered = open_controller(saved[-1])
    assert recovered.install("identity") == (point != "dispatched")
    assert len(api.writes) == before + (1 if point == "intent" else 0)


def test_unknown_kind_and_repository_order_refuse_without_writes(setup):
    open_controller, api, *_ = setup
    c = open_controller()
    with pytest.raises(Rejected, match="fence_order"):
        c.install("repository")
    with pytest.raises(Rejected, match="fence_unknown_step"):
        c.install("other")
    assert not api.writes


@pytest.mark.parametrize("surface", ["role", "repository"])
@pytest.mark.parametrize("key", ["Project", "ManagedBy"])
def test_foreign_owner_tags_refuse_before_persistence(setup, surface, key):
    open_controller, api, saved, _, _, selected, _ = setup
    selected[surface]["tags"][key] = "other"
    with pytest.raises(Rejected, match="publication_action_plan_ownership_changed"):
        open_controller()
    assert not saved and not api.writes


def test_action_change_during_ownership_collection_refuses_before_dispatch(setup):
    open_controller, api, saved, _, catalog, *_ = setup
    c = open_controller()
    snapshot = api.snapshot

    def read():
        value = snapshot()
        catalog["service"]["desired_state"] = "present"
        return value

    api.snapshot = read
    with pytest.raises(Rejected, match="delete_guard_current_intent_or_run_changed"):
        c.install("identity")
    assert not api.writes and saved[-1]["component"]["steps"] == {}
